"""R1-B in a hidden browser: a real first run is empty, and sign-up asks about the business.

The app runs on a temporary EMPTY database (empty_db: no demo company) and a free port chosen by the computer
(port 0, allowed for isolated tests; the real app always uses 8002). No internet is used.
BLANK-5: its two browser tests drove the old sign-up wizard / My Business screens and were removed with that UI;
the fixtures stay because other browser tests use them.
"""
import socket
import threading
import time
import urllib.request

import pytest
import uvicorn

import app.api.live as live

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect


@pytest.fixture
def server(empty_db, monkeypatch):
    monkeypatch.setattr(live, "engine", empty_db)
    from app.main import app
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    for _ in range(200):
        try:
            urllib.request.urlopen(base + "/health/live", timeout=1)
            break
        except OSError:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(timeout=10)
    sock.close()


@pytest.fixture
def browser_page():
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser.new_page()
        browser.close()




