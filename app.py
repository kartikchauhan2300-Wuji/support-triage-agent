"""Streamlit interface. Run: streamlit run app.py

Text written by the model or a customer is shown with st.text, never as markdown,
so a planted link or image cannot run in the page.
"""

import asyncio

import streamlit as st

from support import mailer, tickets
from support.agent import run_turn

CHAT, TICKETS, APPROVALS = "Customer chat", "Tickets", "Email approvals"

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
EXAMPLES = {
    "Late delivery": "Order 2045 is 5 days late. Please email me at customer@example.com",
    "Damaged item": "Order 1187 arrived damaged and I would like a refund.",
    "Missing details": "My order has not arrived yet.",
}

st.set_page_config(page_title="Support triage", page_icon="🎫", layout="centered")
st.session_state.setdefault("history", [])
st.session_state.setdefault("messages", [])


def waiting_emails() -> list[dict]:
    return [item for item in mailer.list_outbox() if item["status"] in ("pending", "failed")]


def queue_message(text: str) -> None:
    st.session_state.queued = text


def new_conversation() -> None:
    st.session_state.history = []
    st.session_state.messages = []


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
    queued = st.session_state.pop("queued", None)
    typed = st.chat_input("Describe your problem and include your order number", max_chars=2000)
    message = typed or queued

    # A placeholder, so the examples disappear at once when a message is sent.
    welcome = st.empty()
    if not st.session_state.messages and not message:
        with welcome.container():
            st.subheader("How can we help?")
            st.caption("Try an example, or type your own message below. Email addresses must end in @example.com.")
            for column, (label, text) in zip(st.columns(len(EXAMPLES)), EXAMPLES.items()):
                column.button(label, on_click=queue_message, args=(text,), width="stretch")
        return

    for entry in st.session_state.messages:
        show_message(entry)

    if not message:
        st.button("New conversation", on_click=new_conversation, icon=":material/refresh:")
        return

    entry = {"role": "user", "text": message}
    st.session_state.messages.append(entry)
    show_message(entry)

    with st.spinner("The agent is working..."):
        try:
            turn = asyncio.run(run_turn(message, st.session_state.history))
        except Exception as error:
            st.error(f"Could not complete the request ({type(error).__name__}).")
            st.info("Check that server.py is running and that your token has not expired (python issue_token.py).")
            return

    st.session_state.history = turn.history
    st.session_state.messages.append({"role": "assistant", "text": turn.reply, "trace": turn.trace})
    st.rerun()  # redraws the reply and updates the approval count at the top


def tickets_page() -> None:
    try:
        rows = tickets.list_tickets()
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
                st.session_state.notice = mailer.approve(item["id"])
                st.rerun()
            if reject_column.button("Reject", key=f"reject-{item['id']}", width="stretch"):
                st.session_state.notice = mailer.reject(item["id"])
                st.rerun()

    handled = [item for item in mailer.list_outbox() if item["status"] in ("sent", "rejected")]
    if handled:
        with st.expander(f"Handled emails ({len(handled)})"):
            for item in handled[::-1]:
                st.text(f"{item['status'].upper():9} {item['to']}  |  {item['subject']}")


PAGES = {CHAT: chat_page, TICKETS: tickets_page, APPROVALS: approvals_page}


def page_label(name: str) -> str:
    count = len(waiting_emails()) if name == APPROVALS else 0
    return f"{name} ({count})" if count else name


st.title("Support triage")
st.caption("A Gemini agent that triages order problems through authenticated MCP tools")
# At the top of the page, not in a sidebar, which is hidden in narrow windows.
page = st.segmented_control(
    "Page", list(PAGES), default=CHAT, required=True, format_func=page_label, key="page", label_visibility="collapsed"
)
st.divider()
PAGES[page]()
