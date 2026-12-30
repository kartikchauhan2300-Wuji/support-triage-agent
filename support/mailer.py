"""Email through Mailpit, plus the outbox of customer emails waiting for approval."""

import json
import os
import smtplib
import uuid
from datetime import datetime
from email.message import EmailMessage

from filelock import FileLock

from support import config

SUPPORT_ADDRESS = "admin@example.com"
ALERT_ADDRESS = "alerts@example.com"
OPS_ADDRESS = "ops@example.com"


def send(sender: str, to: str, subject: str, body: str) -> None:
    """Send one plain-text email. Raises OSError or smtplib.SMTPException on failure."""
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as smtp:
        smtp.send_message(message)


def _lock() -> FileLock:
    config.DATA_DIR.mkdir(exist_ok=True)
    return FileLock(str(config.OUTBOX_FILE) + ".lock", timeout=10)


def _read() -> list[dict]:
    if not config.OUTBOX_FILE.exists():
        return []
    return json.loads(config.OUTBOX_FILE.read_text(encoding="utf-8"))


def _write(items: list[dict]) -> None:
    temporary = config.OUTBOX_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(items, indent=2), encoding="utf-8")
    os.replace(temporary, config.OUTBOX_FILE)


def queue_customer_email(email: dict) -> str:
    item = {
        **email,
        "id": uuid.uuid4().hex[:8],
        "status": "pending",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    with _lock():
        _write([*_read(), item])
    return item["id"]


def list_outbox() -> list[dict]:
    with _lock():
        return _read()


def _move(item_id: str, allowed_from: tuple[str, ...], new_status: str) -> dict | None:
    with _lock():
        items = _read()
        for item in items:
            if item["id"] == item_id and item["status"] in allowed_from:
                item["status"] = new_status
                _write(items)
                return item
    return None


# approve() and reject() are called only by the interface. They are deliberately
# not MCP tools, so the model has no way to approve its own email.


def approve(item_id: str) -> str:
    # Claim the item first so a double click cannot send it twice.
    item = _move(item_id, ("pending", "failed"), "sending")
    if item is None:
        return "That email was already handled."
    try:
        send(SUPPORT_ADDRESS, item["to"], item["subject"], item["body"])
    except (OSError, smtplib.SMTPException) as error:
        _move(item_id, ("sending",), "failed")
        return f"Send failed: {error}"
    _move(item_id, ("sending",), "sent")
    return "Email sent."


def reject(item_id: str) -> str:
    if _move(item_id, ("pending", "failed"), "rejected") is None:
        return "That email was already handled."
    return "Email rejected."
