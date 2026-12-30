"""Settings shared by the server, the agent and the interface.

Secrets are split between two files on purpose:
  .env         what the agent holds: Gemini key and its MCP token
  .env.server  the signing secret, read only by the server and issue_token.py
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
SERVER_ENV_FILE = ROOT / ".env.server"

load_dotenv(ENV_FILE)

DATA_DIR = ROOT / "data"
TICKETS_FILE = DATA_DIR / "tickets.xlsx"
OUTBOX_FILE = DATA_DIR / "outbox.json"

MCP_HOST = "127.0.0.1"
MCP_PORT = int(os.getenv("MCP_PORT", "8000"))
MCP_URL = f"http://{MCP_HOST}:{MCP_PORT}/mcp"

TOKEN_ISSUER = f"http://{MCP_HOST}:{MCP_PORT}"
TOKEN_AUDIENCE = MCP_URL

SMTP_HOST = os.getenv("SMTP_HOST", "127.0.0.1")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite")
