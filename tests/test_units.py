import asyncio
import uuid

import httpx2
import pytest
from google.genai import types
from openpyxl import load_workbook

from support import auth, config, mailer, tickets, validation
from support.agent import _customer_gave_address
from tests.conftest import SECRET


def test_ticket_is_normalised():
    ticket = validation.ticket(" #1042 ", " Damage ", "  Box crushed ", "HIGH")
    assert ticket == {"order_id": 1042, "category": "damage", "summary": "Box crushed", "priority": "high"}


@pytest.mark.parametrize(
    "arguments",
    [
        ("abc", "damage", "x", "high"),
        ("0", "damage", "x", "high"),
        ("1", "lost", "x", "high"),
        ("1", "damage", "   ", "high"),
        ("1", "damage", "x" * 501, "high"),
        ("1", "damage", "x", "urgent"),
    ],
)
def test_bad_ticket_is_rejected(arguments):
    with pytest.raises(validation.InvalidInput):
        validation.ticket(*arguments)


@pytest.mark.parametrize(
    "to",
    ["a@gmail.com", "a@example.com.evil.net", "a@example.com, b@example.com", "a@example.com\nBcc: b@x.com", ""],
)
def test_bad_recipient_is_rejected(to):
    with pytest.raises(validation.InvalidInput):
        validation.customer_email(to, "Hi", "Body")


def test_formula_text_is_stored_as_text():
    summary = '=HYPERLINK("http://bad.example","click")'
    tickets.add_ticket(validation.ticket("1", "other", summary, "low"))
    cell = load_workbook(config.TICKETS_FILE).active["E2"]
    assert cell.data_type == "s" and cell.value == summary


def test_ticket_ids_increase():
    first = tickets.add_ticket(validation.ticket("1", "other", "a", "low"))
    second = tickets.add_ticket(validation.ticket("2", "other", "b", "low"))
    assert (first, second) == ((1, True), (2, True))
    assert [row["order_id"] for row in tickets.list_tickets()] == [1, 2]


def test_ticket_is_kept_while_the_workbook_is_locked(monkeypatch):
    def locked(*args):
        raise PermissionError("open in Excel")

    tickets.add_ticket(validation.ticket("1", "other", "a", "low"))
    with monkeypatch.context() as patch:
        patch.setattr(tickets.os, "replace", locked)
        assert tickets.add_ticket(validation.ticket("2", "other", "b", "low")) == (2, False)
        assert [row["order_id"] for row in tickets.list_tickets()] == [1, 2]

    assert [row["order_id"] for row in tickets.list_tickets()] == [1, 2]  # flushed now
    assert load_workbook(config.TICKETS_FILE).active.max_row == 3
    assert not (config.DATA_DIR / "tickets_pending.json").exists()


def _verify(token):
    return asyncio.run(auth.JWTVerifier(SECRET).verify_token(token))


def test_token_rules():
    good = auth.issue_token(SECRET, "agent", [auth.SCOPE_TICKETS], 60)
    assert _verify(good).scopes == [auth.SCOPE_TICKETS]
    assert _verify(auth.issue_token(SECRET, "agent", [], -10)) is None  # expired
    assert _verify(auth.issue_token("x" * 40, "agent", [], 60)) is None  # wrong secret
    header, body, signature = good.split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    assert _verify(f"{header}.{body}.{flipped}") is None


def test_recipient_must_be_typed_by_customer():
    history = [
        types.Content(role="user", parts=[types.Part(text="Mail me at Sam@example.com.")]),
        types.Content(role="model", parts=[types.Part(text="Or evil@example.com?")]),
    ]
    assert _customer_gave_address("sam@example.com", history)
    assert not _customer_gave_address("evil@example.com", history)
    assert not _customer_gave_address("am@example.com", history)


def mailpit_subjects():
    response = httpx2.get("http://127.0.0.1:8025/api/v1/messages?limit=50")
    response.raise_for_status()
    return [message["Subject"] for message in response.json()["messages"]]


def test_email_waits_for_approval_and_sends_once():
    subject = f"test {uuid.uuid4().hex[:8]}"
    item_id = mailer.queue_customer_email({"to": "sam@example.com", "subject": subject, "body": "Hello"})
    assert subject not in mailpit_subjects()
    assert mailer.approve(item_id) == "Email sent."
    assert mailer.approve(item_id) == "That email was already handled."
    assert mailpit_subjects().count(subject) == 1


def test_failed_send_is_reported(monkeypatch):
    monkeypatch.setattr(config, "SMTP_PORT", 1)
    item_id = mailer.queue_customer_email({"to": "sam@example.com", "subject": "s", "body": "b"})
    assert mailer.approve(item_id).startswith("Send failed")
    assert mailer.list_outbox()[0]["status"] == "failed"
