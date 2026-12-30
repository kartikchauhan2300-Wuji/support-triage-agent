"""MCP server exposing the three support tools over Streamable HTTP.

Run: python server.py
"""

import smtplib

import anyio
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer

from support import auth, config, validation
from support.stores import store_for


def _allowed(scope: str) -> bool:
    token = get_access_token()
    return token is not None and scope in token.scopes


def _result(status: str, message: str) -> dict[str, str]:
    return {"status": status, "message": message}


def _forbidden(scope: str) -> dict[str, str]:
    return _result("failed", f"This token does not have the {scope} permission.")


def _store():
    """The caller's data. The id comes from the verified token, never from the model."""
    return store_for(get_access_token().subject)


def build_server(secret: str | None = None) -> MCPServer:
    server = MCPServer(
        "support-tools",
        token_verifier=auth.JWTVerifier(secret or auth.load_secret()),
        auth=AuthSettings(
            issuer_url=config.TOKEN_ISSUER,
            resource_server_url=config.MCP_URL,
            validate_token_resource=True,
        ),
    )

    @server.tool()
    async def create_ticket(order_id: str, category: str, summary: str, priority: str) -> dict[str, str]:
        """Record a support ticket for a problem with an order.

        Args:
            order_id: The order number, for example 1042.
            category: Exactly one of: shipping, refund, damage, other.
            summary: One or two sentences describing the issue, under 500 characters.
            priority: Exactly one of: low, medium, high.
        """
        if not _allowed(auth.SCOPE_TICKETS):
            return _forbidden(auth.SCOPE_TICKETS)
        try:
            ticket = validation.ticket(order_id, category, summary, priority)
        except validation.InvalidInput as error:
            return _result("invalid_input", str(error))
        try:
            ticket_id, in_workbook = await anyio.to_thread.run_sync(_store().add_ticket, ticket)
        except (OSError, TimeoutError):
            return _result("failed", "The ticket could not be saved.")
        message = f"Ticket {ticket_id} created for order {ticket['order_id']}."
        if not in_workbook:
            message += " The Excel file is open, so it will be added to the sheet once it is closed."
        return _result("ok", message)

    @server.tool()
    async def notify_ops(severity: str, message: str, order_id: str) -> dict[str, str]:
        """Email an alert to the operations team.

        Args:
            severity: Exactly one of: low, medium, high.
            message: The alert text for the operations team, under 500 characters.
            order_id: The order number, for example 1042.
        """
        if not _allowed(auth.SCOPE_OPS):
            return _forbidden(auth.SCOPE_OPS)
        try:
            alert = validation.ops_alert(severity, message, order_id)
        except validation.InvalidInput as error:
            return _result("invalid_input", str(error))
        subject = f"{alert['severity'].upper()} support alert {alert['order_id']}"
        try:
            await anyio.to_thread.run_sync(_store().send_ops, subject, alert["message"])
        except (OSError, smtplib.SMTPException):
            return _result("failed", "The alert email could not be sent.")
        return _result("ok", "The operations team was emailed.")

    @server.tool()
    async def send_customer_email(to: str, subject: str, body: str) -> dict[str, str]:
        """Draft an email to the customer. It is sent only after a human approves it.

        Args:
            to: The customer's email address, which must end in @example.com.
            subject: A short subject line, under 150 characters.
            body: The plain-text email body, under 2000 characters.
        """
        if not _allowed(auth.SCOPE_EMAIL):
            return _forbidden(auth.SCOPE_EMAIL)
        try:
            email = validation.customer_email(to, subject, body)
        except validation.InvalidInput as error:
            return _result("invalid_input", str(error))
        try:
            item_id = await anyio.to_thread.run_sync(_store().queue_email, email)
        except (OSError, TimeoutError):
            return _result("failed", "The email could not be queued.")
        return _result("pending_approval", f"Email {item_id} is waiting for human approval. It has not been sent.")

    return server


if __name__ == "__main__":
    build_server().run(transport="streamable-http", host=config.MCP_HOST, port=config.MCP_PORT)
