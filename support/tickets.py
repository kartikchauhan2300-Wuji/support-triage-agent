"""Ticket storage in an Excel workbook (replaces the n8n data table)."""

import json
import os
from datetime import datetime

from filelock import FileLock
from openpyxl import Workbook, load_workbook

from support import config

COLUMNS = ("ticket_id", "created_at", "order_id", "category", "summary", "priority")


def _lock() -> FileLock:
    config.DATA_DIR.mkdir(exist_ok=True)
    return FileLock(str(config.TICKETS_FILE) + ".lock", timeout=10)


def _pending_file():
    """Tickets that could not be written yet, usually because Excel has the workbook open."""
    return config.DATA_DIR / "tickets_pending.json"


def _read_pending() -> list[dict]:
    if not _pending_file().exists():
        return []
    return json.loads(_pending_file().read_text(encoding="utf-8"))


def _read_workbook() -> list[dict]:
    if not config.TICKETS_FILE.exists():
        return []
    book = load_workbook(config.TICKETS_FILE, read_only=True)
    try:
        rows = list(book.active.iter_rows(values_only=True))
    finally:
        book.close()
    return [dict(zip(COLUMNS, row)) for row in rows[1:]]


def _append_to_workbook(records: list[dict]) -> None:
    if config.TICKETS_FILE.exists():
        book = load_workbook(config.TICKETS_FILE)
        sheet = book.active
    else:
        book = Workbook()
        sheet = book.active
        sheet.title = "tickets"
        sheet.append(COLUMNS)

    for record in records:
        row = sheet.max_row + 1
        for column, name in enumerate(COLUMNS, start=1):
            cell = sheet.cell(row=row, column=column, value=record[name])
            # Customer text must never run as a spreadsheet formula.
            if isinstance(record[name], str):
                cell.data_type = "s"

    # Save to a temporary file first so a crash cannot leave a half-written workbook.
    temporary = config.TICKETS_FILE.with_suffix(".tmp.xlsx")
    try:
        book.save(temporary)
        os.replace(temporary, config.TICKETS_FILE)
    finally:
        temporary.unlink(missing_ok=True)


def _flush(pending: list[dict]) -> bool:
    """Move waiting tickets into the workbook. Returns False if it is locked."""
    try:
        _append_to_workbook(pending)
    except PermissionError:
        return False
    _pending_file().unlink(missing_ok=True)
    return True


def add_ticket(ticket: dict) -> tuple[int, bool]:
    """Save one ticket. Returns its id and whether it has reached the workbook yet."""
    with _lock():
        pending = _read_pending()
        ticket_id = len(_read_workbook()) + len(pending) + 1
        record = {
            **ticket,
            "ticket_id": ticket_id,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        pending.append(record)
        # Record it first, so the ticket survives even if the workbook cannot be written.
        _pending_file().write_text(json.dumps(pending, indent=2), encoding="utf-8")
        return ticket_id, _flush(pending)


def list_tickets() -> list[dict]:
    with _lock():
        pending = _read_pending()
        if pending and _flush(pending):
            pending = []
        return _read_workbook() + pending
