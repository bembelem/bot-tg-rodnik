"""Односторонняя выгрузка записей в Google Таблицу раз в N минут."""

import asyncio
import json
from collections.abc import Callable, Coroutine, Sequence
from pathlib import Path
from typing import Any

import gspread
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik.config import Settings
from rodnik.sheets.report import HEADER, NOTE, Sheet, collect

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
# Google не дает закрепить все строки листа, поэтому новый лист с запасом
MIN_ROWS = 50


def open_spreadsheet(settings: Settings) -> gspread.Spreadsheet:
    """Ключ сервисного аккаунта: сам JSON или путь к файлу с ним."""
    raw = settings.GOOGLE_SERVICE_ACCOUNT_JSON.strip()
    if not raw.startswith("{"):
        raw = Path(raw).read_text(encoding="utf-8")
    client = gspread.service_account_from_dict(json.loads(raw), scopes=SCOPES)
    return client.open_by_key(settings.GOOGLE_SHEET_ID)


def _a1(title: str, cell: str = "") -> str:
    quoted = "'" + title.replace("'", "''") + "'"
    return f"{quoted}!{cell}" if cell else quoted


def write_sheets(spreadsheet: gspread.Spreadsheet, sheets: Sequence[Sheet]) -> None:
    """Переписывает листы отчета и удаляет листы событий, которых больше нет среди активных.

    Чужие листы, без пометки в первой строке, не трогает.
    """
    existing = {ws.title: ws for ws in spreadsheet.worksheets()}
    cols = len(HEADER)
    ours = []
    for sheet in sheets:
        rows = len(sheet.rows)
        ws = existing.pop(sheet.title, None)
        if ws is None:
            ws = spreadsheet.add_worksheet(sheet.title, rows=max(rows, MIN_ROWS), cols=cols)
            ws.freeze(rows=2)
        elif ws.row_count < rows or ws.col_count < cols:
            ws.resize(rows=max(ws.row_count, rows), cols=max(ws.col_count, cols))
        ours.append(ws)

    spreadsheet.values_batch_clear(body={"ranges": [_a1(s.title) for s in sheets]})
    # RAW, чтобы +7... не превратился в число или формулу
    spreadsheet.values_batch_update(
        body={
            "valueInputOption": "RAW",
            "data": [{"range": _a1(s.title, "A1"), "values": s.rows} for s in sheets],
        }
    )

    others = list(existing.values())
    if others:
        first_cells = spreadsheet.values_batch_get([_a1(ws.title, "A1") for ws in others])
        for ws, value_range in zip(others, first_cells["valueRanges"], strict=True):
            if value_range.get("values") == [[NOTE]]:
                spreadsheet.del_worksheet(ws)
                existing.pop(ws.title)
    spreadsheet.reorder_worksheets([*ours, *existing.values()])


async def sync_once(
    session_maker: async_sessionmaker[AsyncSession], spreadsheet: gspread.Spreadsheet
) -> None:
    async with session_maker() as session:
        sheets = await collect(session)
    # gspread синхронный, сеть уводим из event loop
    await asyncio.to_thread(write_sheets, spreadsheet, sheets)


async def run_forever(
    session_maker: async_sessionmaker[AsyncSession],
    settings: Settings,
    interval: float,
    opener: Callable[[Settings], gspread.Spreadsheet] = open_spreadsheet,
) -> None:
    spreadsheet = None
    while True:
        try:
            if spreadsheet is None:
                spreadsheet = await asyncio.to_thread(opener, settings)
            await sync_once(session_maker, spreadsheet)
        except Exception as e:
            logger.error(f"Ошибка выгрузки в Google Таблицу: {e!r}")
        await asyncio.sleep(interval)


def make_task(
    settings: Settings, session_maker: async_sessionmaker[AsyncSession]
) -> Coroutine[Any, Any, None] | None:
    """Задача для main или None, если не заданы ключ и id таблицы."""
    if not (settings.GOOGLE_SERVICE_ACCOUNT_JSON and settings.GOOGLE_SHEET_ID):
        logger.warning(
            "Выгрузка в Google Таблицу не запущена: "
            "задайте GOOGLE_SERVICE_ACCOUNT_JSON и GOOGLE_SHEET_ID"
        )
        return None
    return run_forever(session_maker, settings, settings.GOOGLE_SYNC_MINUTES * 60)
