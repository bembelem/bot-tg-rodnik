import asyncio

import pytest
from helpers import FORM
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import rodnik.core.models  # noqa: F401
from rodnik.config import Settings
from rodnik.core.db import Base
from rodnik.core.services import accounts, events, registrations
from rodnik.sheets import sync
from rodnik.sheets.report import ALL_TITLE, NOTE, Sheet


class FakeWorksheet:
    def __init__(self, title: str, rows: int = 1000, cols: int = 26) -> None:
        self.title = title
        self.row_count = rows
        self.col_count = cols
        self.frozen_rows = 0

    def resize(self, rows=None, cols=None):
        self.row_count, self.col_count = rows, cols

    def freeze(self, rows=None, cols=None):
        self.frozen_rows = rows


class FakeSpreadsheet:
    """Повторяет методы gspread.Spreadsheet, которые использует выгрузка."""

    def __init__(self, sheets: dict[str, list[list]] | None = None) -> None:
        self.values: dict[str, list[list]] = dict(sheets or {})
        self.order = [FakeWorksheet(t) for t in self.values]

    def worksheets(self):
        return list(self.order)

    def add_worksheet(self, title, rows, cols):
        ws = FakeWorksheet(title, rows, cols)
        self.order.append(ws)
        self.values[title] = []
        return ws

    def del_worksheet(self, ws):
        self.order.remove(ws)
        del self.values[ws.title]

    def reorder_worksheets(self, worksheets):
        assert sorted(w.title for w in worksheets) == sorted(w.title for w in self.order)
        self.order = list(worksheets)

    @staticmethod
    def _title(a1: str) -> str:
        return a1.split("'!")[0].strip("'").replace("''", "'")

    def values_batch_clear(self, params=None, body=None):
        for a1 in body["ranges"]:
            self.values[self._title(a1)] = []

    def values_batch_update(self, body=None):
        assert body["valueInputOption"] == "RAW"
        for item in body["data"]:
            self.values[self._title(item["range"])] = item["values"]

    def values_batch_get(self, ranges, params=None):
        out = []
        for a1 in ranges:
            values = self.values[self._title(a1)]
            out.append({"values": [values[0][:1]]} if values and values[0] else {})
        return {"valueRanges": out}

    @property
    def titles(self) -> list[str]:
        return [w.title for w in self.order]


def report(*titles: str) -> list[Sheet]:
    return [Sheet(t, [[NOTE], ["id"], [1]]) for t in titles]


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_creates_and_fills_sheets():
    spreadsheet = FakeSpreadsheet({"Лист1": []})

    sync.write_sheets(spreadsheet, report(ALL_TITLE, "Смена д'Артаньяна"))

    assert spreadsheet.titles == [ALL_TITLE, "Смена д'Артаньяна", "Лист1"]
    assert spreadsheet.values["Смена д'Артаньяна"] == [[NOTE], ["id"], [1]]
    assert spreadsheet.order[0].frozen_rows == 2


def test_rewrites_existing_sheet():
    spreadsheet = FakeSpreadsheet({ALL_TITLE: [[NOTE], ["id"], [1], [2], ["ручная правка"]]})

    sync.write_sheets(spreadsheet, report(ALL_TITLE))

    assert spreadsheet.values[ALL_TITLE] == [[NOTE], ["id"], [1]]


def test_grows_small_sheet():
    spreadsheet = FakeSpreadsheet({ALL_TITLE: []})
    spreadsheet.order[0].row_count = 2
    rows = [[NOTE], ["id"], *([i] for i in range(10))]

    sync.write_sheets(spreadsheet, [Sheet(ALL_TITLE, rows)])

    assert spreadsheet.order[0].row_count == 12


def test_removes_only_own_stale_sheets():
    spreadsheet = FakeSpreadsheet(
        {
            ALL_TITLE: [[NOTE]],
            "Закрытая смена": [[NOTE], ["id"]],
            "Бухгалтерия": [["сумма"]],
            "Пустой": [],
        }
    )

    sync.write_sheets(spreadsheet, report(ALL_TITLE))

    assert spreadsheet.titles == [ALL_TITLE, "Бухгалтерия", "Пустой"]


@pytest.fixture
async def session_maker():
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_sync_once_writes_db_rows(session_maker):
    async with session_maker() as session:
        account, _ = await accounts.get_or_create(session, "telegram", "1")
        event = await events.create(session, "Летняя смена")
        await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)
        await session.commit()
    spreadsheet = FakeSpreadsheet()

    await sync.sync_once(session_maker, spreadsheet)

    assert spreadsheet.titles == [ALL_TITLE, "Летняя смена"]
    assert spreadsheet.values["Летняя смена"][2][2] == "Оля"


async def test_error_does_not_stop_loop(session_maker):
    spreadsheet = FakeSpreadsheet()
    calls = []

    def opener(_):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("сеть недоступна")
        return spreadsheet

    task = asyncio.create_task(sync.run_forever(session_maker, settings(), 0, opener))
    for _ in range(100):
        await asyncio.sleep(0.01)
        if spreadsheet.titles:
            break
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(calls) == 2
    assert spreadsheet.titles == [ALL_TITLE]


def test_no_task_without_settings():
    assert sync.make_task(settings(), None) is None
    assert sync.make_task(settings(GOOGLE_SHEET_ID="abc"), None) is None
    assert sync.make_task(settings(GOOGLE_SERVICE_ACCOUNT_JSON="{}"), None) is None


def test_task_with_settings():
    task = sync.make_task(settings(GOOGLE_SERVICE_ACCOUNT_JSON="{}", GOOGLE_SHEET_ID="abc"), None)
    assert task is not None
    task.close()
