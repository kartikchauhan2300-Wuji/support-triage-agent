"""Input rules carried over from the n8n If nodes. Each function returns clean values or raises."""

import re

CATEGORIES = ("shipping", "refund", "damage", "other")
LEVELS = ("low", "medium", "high")

EMAIL_PATTERN = re.compile(r"[a-z0-9._%+\-]+@example\.com")
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class InvalidInput(ValueError):
    pass


def _text(value: str, field: str, limit: int) -> str:
    cleaned = CONTROL_CHARS.sub("", value).strip()
    if not cleaned:
        raise InvalidInput(f"{field} must not be empty")
    if len(cleaned) > limit:
        raise InvalidInput(f"{field} must be at most {limit} characters")
    return cleaned


def _choice(value: str, field: str, allowed: tuple[str, ...]) -> str:
    cleaned = value.strip().lower()
    if cleaned not in allowed:
        raise InvalidInput(f"{field} must be one of: {', '.join(allowed)}")
    return cleaned


def order_id(value: str) -> int:
    cleaned = value.strip().lstrip("#")
    if not re.fullmatch(r"[0-9]{1,12}", cleaned) or int(cleaned) == 0:
        raise InvalidInput("order_id must be a positive number")
    return int(cleaned)


def ticket(order: str, category: str, summary: str, priority: str) -> dict:
    return {
        "order_id": order_id(order),
        "category": _choice(category, "category", CATEGORIES),
        "summary": _text(summary, "summary", 500),
        "priority": _choice(priority, "priority", LEVELS),
    }


def ops_alert(severity: str, message: str, order: str) -> dict:
    return {
        "severity": _choice(severity, "severity", LEVELS),
        "message": _text(message, "message", 500),
        "order_id": order_id(order),
    }


def customer_email(to: str, subject: str, body: str) -> dict:
    address = to.strip().lower()
    if not EMAIL_PATTERN.fullmatch(address):
        raise InvalidInput("to must be a single @example.com address")
    subject = _text(subject, "subject", 150)
    if "\n" in subject or "\r" in subject:
        raise InvalidInput("subject must be a single line")
    return {"to": address, "subject": subject, "body": _text(body, "body", 2000)}
