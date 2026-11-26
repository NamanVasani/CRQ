"""Live updates: the background loop and the WebSocket that pushes dashboard data to browsers.

Real mode (default): one risk refresh from the real feeds at startup, then no simulated events.
Demo mode: after the refresh, repeating sessions of simulated events (app.demo.simulation),
kept in memory only. last_poll is the time of the last refresh attempt (S1-T9).
Browsers joining, failing or being slow can no longer break live updates (R09, R11, fixed in S1-T10).
"""
import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import DATA_MODE, LOGGER_NAME, WEBSOCKET_SEND_TIMEOUT_SECONDS
from app.db.models import Asset
from app.db.session import engine
from app.demo.simulation import apply_drift, apply_event, baseline_snapshot, build_session_plan, reset_session
from app.services.assessment import dashboard_payload
from app.services.refresh import refresh_now
from app.state import clients, live_rng, live_rng_start, live_state, poll_status

log = logging.getLogger(LOGGER_NAME)
router = APIRouter()
SEND_TIMEOUT_SECONDS = WEBSOCKET_SEND_TIMEOUT_SECONDS


async def drop(websocket):
    """Forget a browser and close its connection; the page reconnects by itself."""
    clients.discard(websocket)
    try:
        await asyncio.wait_for(websocket.close(code=1011), 1)
    except Exception:
        pass


async def send_or_drop(websocket, payload):
    try:
        await asyncio.wait_for(websocket.send_json(payload), SEND_TIMEOUT_SECONDS)
    except Exception:   # failed, closed, or slower than SEND_TIMEOUT_SECONDS
        await drop(websocket)


async def broadcast(payload):
    """Send to every browser at the same time.

    Works on a copy of the list, so a browser joining or leaving mid-send is safe (R09). A browser
    that fails or is too slow is dropped without holding up the others.
    """
    await asyncio.gather(*(send_or_drop(websocket, payload) for websocket in list(clients)))


async def push_dashboard():
    # last_poll is only set after a real refresh attempt, not on every push (R10, fixed in S1-T9).
    live_state["sequence"] += 1
    await broadcast(dashboard_payload())


async def live_feed_loop():
    poll_status["state"] = "refreshing"
    try:
        errors = await asyncio.to_thread(refresh_now, "startup")   # recorded in the jobs table (S3-T2)
    except Exception as exc:
        log.exception("Risk refresh failed")
        errors = [str(exc)]
    poll_status.update(state="live" if not errors else "degraded", errors=errors, last_poll=utcnow())
    if DATA_MODE != "demo":
        await push_dashboard()
        return
    log.info("DATA_MODE=demo: simulated events run in memory only; stored data is never changed")
    snapshot = baseline_snapshot()
    await push_dashboard()
    await demo_sessions(snapshot)


async def demo_sessions(snapshot):
    while True:
        live_state["cycle"] += 1
        reset_session(snapshot)
        with Session(engine) as db:
            assets = db.scalars(select(Asset).order_by(Asset.id)).all()
            asset_ids = [asset.id for asset in assets]
            anchors = {asset.id: asset.ale for asset in assets}
        live_rng.bit_generator.state = live_rng_start
        duration, timeline = build_session_plan(live_rng, asset_ids)
        multipliers = {asset_id: 1.0 for asset_id in asset_ids}
        event_number = 0
        started = asyncio.get_running_loop().time()
        await push_dashboard()
        for item in timeline:
            await asyncio.sleep(max(0, started + item["at"] - asyncio.get_running_loop().time()))
            if item["kind"] == "drift":
                apply_drift(item, anchors)
            else:
                event_number += 1
                apply_event(item, multipliers, anchors, event_number)
            await push_dashboard()
        await asyncio.sleep(max(0, started + duration - asyncio.get_running_loop().time()))


@router.websocket("/ws")
async def websocket_updates(websocket: WebSocket):
    await websocket.accept()
    clients.add(websocket)
    try:
        await asyncio.wait_for(websocket.send_json(dashboard_payload()), SEND_TIMEOUT_SECONDS)
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(websocket)   # however the connection ends, the browser leaves the list (R11)
