"""Shared fixtures. Tests use a temporary data folder and their own server port."""

import os
import sys
import threading
import time
from pathlib import Path

# Must be set before support.config is imported.
os.environ["MCP_PORT"] = "8765"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
import uvicorn

from support import config

SECRET = "test-only-secret-that-is-long-enough-0123456789"


@pytest.fixture(autouse=True)
def temporary_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "TICKETS_FILE", tmp_path / "tickets.xlsx")
    monkeypatch.setattr(config, "OUTBOX_FILE", tmp_path / "outbox.json")


@pytest.fixture(scope="session")
def mcp_server():
    """Run the real MCP server over HTTP with a test secret."""
    from server import build_server
    from support import auth

    original = auth.load_secret
    auth.load_secret = lambda: SECRET
    try:
        app = build_server().streamable_http_app(host=config.MCP_HOST)
    finally:
        auth.load_secret = original

    server = uvicorn.Server(uvicorn.Config(app, host=config.MCP_HOST, port=config.MCP_PORT, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "test server did not start"
    yield
    server.should_exit = True
    thread.join(timeout=10)
