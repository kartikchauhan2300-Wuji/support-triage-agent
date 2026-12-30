"""Where tickets and emails go: files and Mailpit locally, per-visitor memory in the demo."""

import threading
import time
import uuid
from datetime import datetime

from support import config, mailer, tickets

VISITOR_IDLE_SECONDS = 3600
MAX_VISITORS = 500


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class LocalStore:
    def add_ticket(self, ticket: dict) -> tuple[int, bool]:
        return tickets.add_ticket(ticket)

    def list_tickets(self) -> list[dict]:
        return tickets.list_tickets()

    def send_ops(self, subject: str, body: str) -> None:
        mailer.send(mailer.ALERT_ADDRESS, mailer.OPS_ADDRESS, subject, body)

    def queue_email(self, email: dict) -> str:
        return mailer.queue_customer_email(email)

    def list_outbox(self) -> list[dict]:
        return mailer.list_outbox()

    def approve(self, item_id: str) -> str:
        return mailer.approve(item_id)

    def reject(self, item_id: str) -> str:
        return mailer.reject(item_id)


class DemoStore:
    """One visitor's data. Nothing is written to disk and no email leaves the app."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tickets: list[dict] = []
        self._outbox: list[dict] = []
        self.inbox: list[dict] = []
        self.last_used = time.monotonic()

    def add_ticket(self, ticket: dict) -> tuple[int, bool]:
        with self._lock:
            ticket_id = len(self._tickets) + 1
            self._tickets.append({**ticket, "ticket_id": ticket_id, "created_at": _now()})
            return ticket_id, True

    def list_tickets(self) -> list[dict]:
        with self._lock:
            return list(self._tickets)

    def send_ops(self, subject: str, body: str) -> None:
        with self._lock:
            self.inbox.append({"to": mailer.OPS_ADDRESS, "subject": subject, "body": body})

    def queue_email(self, email: dict) -> str:
        item = {**email, "id": uuid.uuid4().hex[:8], "status": "pending", "created_at": _now()}
        with self._lock:
            self._outbox.append(item)
        return item["id"]

    def list_outbox(self) -> list[dict]:
        with self._lock:
            return [dict(item) for item in self._outbox]

    def _decide(self, item_id: str, status: str) -> bool:
        with self._lock:
            for item in self._outbox:
                if item["id"] == item_id and item["status"] == "pending":
                    item["status"] = status
                    if status == "sent":
                        self.inbox.append({key: item[key] for key in ("to", "subject", "body")})
                    return True
        return False

    def approve(self, item_id: str) -> str:
        if not self._decide(item_id, "sent"):
            return "That email was already handled."
        return "Approved. It now appears in the demo inbox. No real email was sent."

    def reject(self, item_id: str) -> str:
        return "Email rejected." if self._decide(item_id, "rejected") else "That email was already handled."


_local = LocalStore()
_visitors: dict[str, DemoStore] = {}
_visitors_lock = threading.Lock()


def store_for(visitor: str | None):
    """`visitor` comes from the signed token, so one visitor cannot reach another's data."""
    if not config.DEMO_MODE:
        return _local
    if not visitor:
        raise ValueError("A visitor id is required in demo mode")
    with _visitors_lock:
        now = time.monotonic()
        for key, store in list(_visitors.items()):
            if now - store.last_used > VISITOR_IDLE_SECONDS:
                del _visitors[key]
        if visitor not in _visitors and len(_visitors) >= MAX_VISITORS:
            del _visitors[min(_visitors, key=lambda key: _visitors[key].last_used)]
        store = _visitors.setdefault(visitor, DemoStore())
        store.last_used = now
        return store
