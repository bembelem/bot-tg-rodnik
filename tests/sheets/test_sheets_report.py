from datetime import datetime

from helpers import FORM

from rodnik.core.models import RegistrationStatus, Submitter
from rodnik.core.services import children, events, registrations
from rodnik.core.services.registrations import Guardian
from rodnik.sheets.report import ALL_TITLE, HEADER, NOTE, collect


def by_title(sheets) -> dict[str, list]:
    return {s.title: s.rows for s in sheets}


async def test_rows_from_db(session, account, event):
    reg = await registrations.register(
        session,
        account.id,
        event.id,
        participant_name="Оля Петрова",
        age_at_start=12,
        city="Казань",
        first_time=True,
        guardian=Guardian("Анна Петрова", "8 900 111-22-33"),
        submitted_by=Submitter.OTHER,
        consent=True,
    )
    await registrations.set_status(session, reg.id, RegistrationStatus.CONFIRMED)
    reg.paid = True
    reg.admin_comment = "оплата наличными"
    reg.created_at = datetime(2026, 5, 1, 9, 30)
    await session.flush()

    sheets = by_title(await collect(session))

    assert sheets[ALL_TITLE] == [
        [NOTE],
        HEADER,
        [
            reg.id,
            "Летняя смена",
            "Оля Петрова",
            12,
            "Казань",
            "да",
            "Анна Петрова",
            "+79001112233",
            "",
            "другой человек",
            "✅ Подтверждена",
            "да",
            "оплата наличными",
            "01.05.2026 09:30",
        ],
    ]


async def test_empty_fields_and_child_name(session, account, event):
    child = await children.add(session, account.id, "Петя", "Иванов")
    await registrations.register(session, account.id, event.id, child_id=child.id, **FORM)

    row = by_title(await collect(session))[ALL_TITLE][2]

    assert row[2] == "Петя Иванов"
    assert row[3:6] == ["", "", ""]
    assert row[8] == ""
    assert row[10] == "⏳ Ожидает подтверждения"
    assert row[11:13] == ["нет", ""]


async def test_cancelled_are_skipped(session, account, event):
    kept = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )
    gone = await registrations.register(
        session, account.id, event.id, participant_name="Маша", **FORM
    )
    await registrations.cancel_own(session, account.id, gone.id)

    sheets = by_title(await collect(session))

    for rows in sheets.values():
        assert [r[0] for r in rows[2:]] == [kept.id]


async def test_rows_sorted_by_registration_date(session, account, event):
    early = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )
    late = await registrations.register(
        session, account.id, event.id, participant_name="Маша", **FORM
    )
    early.created_at = datetime(2026, 5, 2)
    late.created_at = datetime(2026, 5, 1)
    await session.flush()

    rows = by_title(await collect(session))["Летняя смена"]

    assert [r[0] for r in rows[2:]] == [late.id, early.id]


async def test_sheet_per_active_event(session, account, event):
    autumn = await events.create(session, "Осенняя смена")
    closed = await events.create(session, "Прошлая смена")
    await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)
    await registrations.register(session, account.id, autumn.id, participant_name="Маша", **FORM)
    await registrations.register(session, account.id, closed.id, participant_name="Даша", **FORM)
    await events.set_active(session, closed.id, False)

    sheets = await collect(session)
    rows = by_title(sheets)

    assert sheets[0].title == ALL_TITLE
    assert set(rows) == {ALL_TITLE, "Летняя смена", "Осенняя смена"}
    assert [r[2] for r in rows["Летняя смена"][2:]] == ["Оля"]
    assert [r[2] for r in rows["Осенняя смена"][2:]] == ["Маша"]
    # общий лист со всеми неотмененными, в том числе на закрытое событие
    assert [r[2] for r in rows[ALL_TITLE][2:]] == ["Оля", "Маша", "Даша"]
    for sheet_rows in rows.values():
        assert sheet_rows[0] == [NOTE]
        assert sheet_rows[1] == HEADER


async def test_same_titles_get_unique_sheets(session, event):
    twin = await events.create(session, "Летняя смена")
    await events.create(session, ALL_TITLE)

    titles = [s.title for s in await collect(session)]

    assert len(titles) == len(set(titles)) == 4
    assert f"Летняя смена #{twin.id}" in titles


async def test_companions_column(session, account):
    family = await events.create(session, "3 смена", with_parents=True)
    await registrations.register(
        session, account.id, family.id, participant_name="Петя", companions=["Анна", "Иван"], **FORM
    )

    row = by_title(await collect(session))[ALL_TITLE][2]

    assert row[HEADER.index("Едут с ребенком")] == "Анна, Иван"
