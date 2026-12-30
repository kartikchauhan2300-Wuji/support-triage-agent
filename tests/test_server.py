"""End to end through HTTP: authentication, permissions and the three tools."""

import asyncio

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from support import auth, config, mailer, tickets
from tests.conftest import SECRET


def call(scopes, name, arguments):
    async def run():
        token = auth.issue_token(SECRET, "test", list(scopes), 60)
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=10) as http:
            async with Client(streamable_http_client(config.MCP_URL, http_client=http)) as client:
                result = await client.call_tool(name, arguments)
                assert not result.is_error, result.content
                return result.structured_content

    return asyncio.run(run())


TICKET = {"order_id": "1042", "category": "damage", "summary": "Box crushed", "priority": "high"}


def test_requests_without_a_valid_token_get_401(mcp_server):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    expired = auth.issue_token(SECRET, "test", list(auth.ALL_SCOPES), -10)
    for headers in ({}, {"Authorization": "Bearer nonsense"}, {"Authorization": f"Bearer {expired}"}):
        assert httpx2.post(config.MCP_URL, json=body, headers=headers).status_code == 401


def test_create_ticket(mcp_server):
    assert call(auth.ALL_SCOPES, "create_ticket", TICKET)["status"] == "ok"
    assert tickets.list_tickets()[0]["summary"] == "Box crushed"


def test_missing_scope_is_refused(mcp_server):
    result = call([auth.SCOPE_OPS], "create_ticket", TICKET)
    assert result["status"] == "failed" and auth.SCOPE_TICKETS in result["message"]
    assert tickets.list_tickets() == []


def test_invalid_input(mcp_server):
    assert call(auth.ALL_SCOPES, "create_ticket", {**TICKET, "priority": "urgent"})["status"] == "invalid_input"


def test_notify_ops(mcp_server):
    arguments = {"severity": "high", "message": "Test alert", "order_id": "1042"}
    assert call(auth.ALL_SCOPES, "notify_ops", arguments)["status"] == "ok"


def test_customer_email_is_only_queued(mcp_server):
    arguments = {"to": "sam@example.com", "subject": "Your order", "body": "We are on it."}
    assert call(auth.ALL_SCOPES, "send_customer_email", arguments)["status"] == "pending_approval"
    assert mailer.list_outbox()[0]["status"] == "pending"
