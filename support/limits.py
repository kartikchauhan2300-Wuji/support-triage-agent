"""Usage limits for the public demo, which shares one free-tier Gemini key."""

import os
import threading
from datetime import date

USES_PER_VISITOR = 2  # requests in which the agent ran tools
MESSAGES_PER_VISITOR = 6  # includes follow-ups where the agent only asks a question
DAILY_MESSAGES = int(os.getenv("DEMO_DAILY_MESSAGES", "40"))  # all visitors together
MAX_MESSAGE_LENGTH = 500


def visitor_can_send(uses: int, messages: int) -> bool:
    return uses < USES_PER_VISITOR and messages < MESSAGES_PER_VISITOR


class DailyLimit:
    """Kept in memory, so it resets when the app restarts."""

    def __init__(self, limit: int = DAILY_MESSAGES) -> None:
        self._limit = limit
        self._day = date.today()
        self._count = 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if date.today() != self._day:
                self._day, self._count = date.today(), 0
            if self._count >= self._limit:
                return False
            self._count += 1
            return True
