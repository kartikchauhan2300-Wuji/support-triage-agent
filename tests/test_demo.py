"""Demo mode: visitors are kept apart, nothing is really sent, and usage is limited."""

from support import auth, config, limits, stores
from tests.test_server import TICKET, call


def test_visitors_cannot_see_each_other(monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    first, second = stores.store_for("visitor-a"), stores.store_for("visitor-b")
    first.add_ticket({"order_id": 1, "category": "other", "summary": "a", "priority": "low"})
    assert len(first.list_tickets()) == 1 and second.list_tickets() == []


def test_server_picks_the_store_from_the_token(mcp_server, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    assert call(auth.ALL_SCOPES, "create_ticket", TICKET)["status"] == "ok"
    assert len(stores.store_for("test").list_tickets()) == 1  # "test" is the token's subject
    assert stores.store_for("someone-else").list_tickets() == []
    assert not config.TICKETS_FILE.exists()


def test_demo_email_stays_inside_the_app(monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    store = stores.store_for("visitor-c")
    item_id = store.queue_email({"to": "a@example.com", "subject": "s", "body": "b"})
    assert store.inbox == []
    store.approve(item_id)
    store.approve(item_id)
    assert [email["to"] for email in store.inbox] == ["a@example.com"]


def test_limits():
    assert limits.visitor_can_send(uses=1, messages=1)
    assert not limits.visitor_can_send(uses=limits.USES_PER_VISITOR, messages=2)
    assert not limits.visitor_can_send(uses=0, messages=limits.MESSAGES_PER_VISITOR)
    daily = limits.DailyLimit(limit=2)
    assert [daily.take(), daily.take(), daily.take()] == [True, True, False]
