"""Streamlit interface.

Local:  streamlit run app.py --server.address 127.0.0.1   (needs server.py running)
Demo:   streamlit run app.py --server.address 127.0.0.1 -- --demo

Text written by the model or a customer is shown with st.text, never as markdown,
so a planted link or image cannot run in the page.
"""

import asyncio
import os
import secrets
import threading
import time
import uuid

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

# On a host, settings come from Streamlit secrets. Copy them before support.config reads them.
try:
    for name in ("GEMINI_API_KEY", "DEMO_MODE", "DEMO_DAILY_MESSAGES"):
        if name in st.secrets:
            os.environ[name] = str(st.secrets[name])
except StreamlitSecretNotFoundError:
    pass  # local runs use .env instead

from support import auth, config, limits
from support.agent import run_turn
from support.stores import store_for

CHAT, TICKETS, APPROVALS, INBOX = "Customer chat", "Staff: tickets", "Staff: approvals", "Demo inbox"

ACTION_NAMES = {
    "create_ticket": "Create ticket",
    "notify_ops": "Alert operations team",
    "send_customer_email": "Email customer",
}
STATUS_STYLES = {
    "ok": ("Done", "green", ":material/check_circle:"),
    "pending_approval": ("Awaiting approval", "orange", ":material/schedule:"),
    "invalid_input": ("Rejected input", "red", ":material/error:"),
    "failed": ("Failed", "red", ":material/error:"),
}
st.set_page_config(page_title="Support triage", page_icon="🎫", layout="centered")

# The local version has no login and shows every ticket, so it must never be reachable from outside.
if not config.DEMO_MODE and st.get_option("server.address") not in ("127.0.0.1", "localhost"):
    st.error("Local mode only runs on this computer. Start with --server.address 127.0.0.1, or set DEMO_MODE=1.")
    st.stop()

st.session_state.setdefault("history", [])
st.session_state.setdefault("messages", [])
st.session_state.setdefault("visitor", uuid.uuid4().hex)
st.session_state.setdefault("uses", 0)
st.session_state.setdefault("sent", 0)


@st.cache_resource
def demo_server_secret() -> str:
    """Start the MCP server once, inside this app, with a secret that exists only in memory."""
    import uvicorn

    from server import build_server

    secret = secrets.token_hex(32)
    app = build_server(secret).streamable_http_app(host=config.MCP_HOST)
    server = uvicorn.Server(uvicorn.Config(app, host=config.MCP_HOST, port=config.MCP_PORT, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError(f"The tool server could not start on port {config.MCP_PORT}.")
        time.sleep(0.05)
    return secret


@st.cache_resource
def daily_limit() -> limits.DailyLimit:
    return limits.DailyLimit()


def store():
    return store_for(st.session_state.visitor)


def waiting_emails() -> list[dict]:
    return [item for item in store().list_outbox() if item["status"] in ("pending", "failed")]


def new_conversation() -> None:
    # Clears the chat only. The demo's usage count is deliberately kept.
    st.session_state.history = []
    st.session_state.messages = []


def can_send() -> bool:
    return not config.DEMO_MODE or limits.visitor_can_send(st.session_state.uses, st.session_state.sent)


def show_actions(trace: list[dict]) -> None:
    with st.container(border=True):
        st.caption("Agent actions")
        for step in trace:
            status = step["result"].get("status", "failed")
            label, color, icon = STATUS_STYLES.get(status, STATUS_STYLES["failed"])
            name_column, status_column = st.columns([3, 2], vertical_alignment="center")
            name_column.write(f"**{ACTION_NAMES.get(step['tool'], 'Unknown tool')}**")
            status_column.badge(label, color=color, icon=icon)
        with st.expander("Technical details"):
            st.json(trace, expanded=2)


def show_message(entry: dict) -> None:
    with st.chat_message(entry["role"]):
        st.text(entry["text"])
        if entry.get("trace"):
            show_actions(entry["trace"])


def chat_page() -> None:
    typed = st.chat_input(
        "Describe your problem and include your order number" if can_send() else "Demo limit reached",
        max_chars=limits.MAX_MESSAGE_LENGTH if config.DEMO_MODE else 2000,
        disabled=not can_send(),
    )
    message = typed if can_send() else None

    # A placeholder, so the welcome text disappears at once when a message is sent.
    welcome = st.empty()
    if not st.session_state.messages and not message:
        with welcome.container():
            st.subheader("How can we help?")
            st.caption("Type your message below. Email addresses must end in @example.com.")
        return

    for entry in st.session_state.messages:
        show_message(entry)

    if not message:
        if not can_send():
            st.info("You have used this demo's limit. You can still look through the staff pages and the inbox.")
        st.button("New conversation", on_click=new_conversation, icon=":material/refresh:")
        return

    entry = {"role": "user", "text": message}
    st.session_state.messages.append(entry)
    show_message(entry)

    token = None
    if config.DEMO_MODE:
        if not daily_limit().take():
            st.warning("The demo has reached its limit for today. Please try again tomorrow.")
            return
        st.session_state.sent += 1

    with st.spinner("The agent is working..."):
        try:
            if config.DEMO_MODE:
                # A short-lived token tied to this visitor.
                token = auth.issue_token(demo_server_secret(), st.session_state.visitor, list(auth.ALL_SCOPES), 300)
            turn = asyncio.run(run_turn(message, st.session_state.history, token))
        except Exception as error:
            st.error(f"Could not complete the request ({type(error).__name__}).")
            if not config.DEMO_MODE:
                st.info("Check that server.py is running and that your token has not expired (python issue_token.py).")
            return

    if turn.trace:
        st.session_state.uses += 1
    st.session_state.history = turn.history
    st.session_state.messages.append({"role": "assistant", "text": turn.reply, "trace": turn.trace})
    st.rerun()  # redraws the reply and updates the counts at the top


def tickets_page() -> None:
    try:
        rows = store().list_tickets()
    except (OSError, TimeoutError) as error:
        st.error(f"Could not read the ticket file: {error}")
        return

    total, high, waiting = st.columns(3)
    total.metric("Tickets", len(rows), border=True)
    high.metric("High priority", sum(row["priority"] == "high" for row in rows), border=True)
    waiting.metric("Emails to review", len(waiting_emails()), border=True)

    if not rows:
        st.info("No tickets yet. Start a conversation in the customer chat.")
        return
    st.dataframe(
        rows[::-1],
        hide_index=True,
        width="stretch",
        column_order=("ticket_id", "order_id", "priority", "category", "summary", "created_at"),
        column_config={
            "ticket_id": st.column_config.NumberColumn("Ticket", format="%d", width="small"),
            "order_id": st.column_config.NumberColumn("Order", format="%d", width="small"),
            "priority": st.column_config.TextColumn("Priority", width="small"),
            "category": st.column_config.TextColumn("Category", width="small"),
            "summary": st.column_config.TextColumn("Summary", width="large"),
            "created_at": st.column_config.DatetimeColumn("Created", format="D MMM, HH:mm"),
        },
    )


def approvals_page() -> None:
    if notice := st.session_state.pop("notice", None):
        st.info(notice)

    waiting = waiting_emails()
    if not waiting:
        st.success("Nothing is waiting for approval.", icon=":material/done_all:")

    for item in waiting:
        with st.container(border=True):
            st.text(f"To: {item['to']}\nSubject: {item['subject']}")
            if item["status"] == "failed":
                st.badge("Last send failed", color="red")
            st.divider()
            st.text(item["body"])
            approve_column, reject_column, _ = st.columns([2, 1, 2])
            if approve_column.button("Approve and send", key=f"approve-{item['id']}", type="primary", width="stretch"):
                st.session_state.notice = store().approve(item["id"])
                st.rerun()
            if reject_column.button("Reject", key=f"reject-{item['id']}", width="stretch"):
                st.session_state.notice = store().reject(item["id"])
                st.rerun()

    handled = [item for item in store().list_outbox() if item["status"] in ("sent", "rejected")]
    if handled:
        with st.expander(f"Handled emails ({len(handled)})"):
            for item in handled[::-1]:
                st.text(f"{item['status'].upper():9} {item['to']}  |  {item['subject']}")


def inbox_page() -> None:
    st.caption("Stands in for a mail server. Operations alerts and approved customer emails appear here.")
    emails = store().inbox
    if not emails:
        st.info("No emails yet.")
    for email in emails[::-1]:
        with st.container(border=True):
            st.text(f"To: {email['to']}\nSubject: {email['subject']}")
            st.divider()
            st.text(email["body"])


PAGES = {CHAT: chat_page, TICKETS: tickets_page, APPROVALS: approvals_page}
if config.DEMO_MODE:
    PAGES[INBOX] = inbox_page


def page_label(name: str) -> str:
    count = len(waiting_emails()) if name == APPROVALS else 0
    return f"{name} ({count})" if count else name


st.title("Support triage")
st.caption("A Gemini agent that triages order problems through authenticated MCP tools")
if config.DEMO_MODE:
    left = max(limits.USES_PER_VISITOR - st.session_state.uses, 0)
    st.warning(
        f"**Limited free-tier demo. {left} of {limits.USES_PER_VISITOR} uses left.** "
        "Use made-up details only: your messages go to Google's Gemini API. No real email is sent. "
        "You play both the customer and the support staff."
    )
# At the top of the page, not in a sidebar, which is hidden in narrow windows.
page = st.segmented_control(
    "Page", list(PAGES), default=CHAT, required=True, format_func=page_label, key="page", label_visibility="collapsed"
)
st.divider()
PAGES[page]()
