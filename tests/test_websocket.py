"""S1-T10: live updates survive browsers joining, failing and being slow (bugs R09, R11).

Browsers are stand-in objects with the same methods as a real WebSocket (no network).
"""
import asyncio

import pytest
from fastapi import WebSocketDisconnect

import app.api.live as live

PAYLOAD = {"sequence": 1}


class FakeBrowser:
    def __init__(self, send_delay=0.0, fail_send=False, on_send=None, receive_error=WebSocketDisconnect()):
        self.received, self.send_delay, self.fail_send = [], send_delay, fail_send
        self.on_send, self.receive_error = on_send, receive_error
        # S7-T2: the login gate leaves the user (and their org) here; a test user of organisation 1.
        self.scope = {"state": {"user": {"id": 1, "email": "owner@example.in", "org_id": 1, "role": "owner"}}}

    async def accept(self):
        pass

    async def send_json(self, data):
        if self.on_send:
            self.on_send()
        await asyncio.sleep(self.send_delay)
        if self.fail_send:
            raise RuntimeError("browser went away")
        self.received.append(data)

    async def receive_text(self):
        raise self.receive_error


@pytest.fixture
def clients(monkeypatch):
    browsers = set()
    monkeypatch.setattr(live, "clients", browsers)
    monkeypatch.setattr(live, "dashboard_payload", lambda org_id: PAYLOAD)
    return browsers


def run(coroutine, timeout=2):
    return asyncio.run(asyncio.wait_for(coroutine, timeout))


def test_websocket_connect_during_broadcast_is_safe(clients):
    newcomer = FakeBrowser()
    sender = FakeBrowser(on_send=lambda: clients.add(newcomer))   # a browser joins mid-send
    clients.add(sender)
    run(live.broadcast(PAYLOAD))   # R09: used to crash with "Set changed size during iteration"
    assert sender.received == [PAYLOAD]
    assert newcomer in clients


def test_websocket_failed_first_send_is_removed(clients):
    browser = FakeBrowser(fail_send=True)
    try:
        run(live.websocket_updates(browser))
    except Exception:
        pass   # the error itself may be passed on; what matters is the clean-up
    assert browser not in clients   # R11: used to stay in the list forever


def test_websocket_unexpected_error_while_connected_is_removed(clients):
    browser = FakeBrowser(receive_error=RuntimeError("connection reset"))
    try:
        run(live.websocket_updates(browser))
    except Exception:
        pass
    assert browser not in clients


def test_websocket_disconnect_is_removed(clients):
    browser = FakeBrowser()
    run(live.websocket_updates(browser))
    assert browser.received == [PAYLOAD]
    assert browser not in clients


def test_websocket_slow_browser_does_not_block_the_others(clients, monkeypatch):
    monkeypatch.setattr(live, "SEND_TIMEOUT_SECONDS", 0.05, raising=False)
    slow, fast = FakeBrowser(send_delay=30), FakeBrowser()
    clients.update({slow, fast})
    run(live.broadcast(PAYLOAD), timeout=1)   # without a send timeout this waits 30 s
    assert fast.received == [PAYLOAD]
    assert slow not in clients and fast in clients


def test_websocket_failed_send_during_broadcast_is_removed(clients):
    broken, healthy = FakeBrowser(fail_send=True), FakeBrowser()
    clients.update({broken, healthy})
    run(live.broadcast(PAYLOAD))
    assert clients == {healthy}
