"""Live updates: the background loop and the WebSocket that pushes dashboard data to browsers.

Real mode (default): one risk refresh from the real feeds at startup, then no simulated events.
Demo mode: after the refresh, repeating sessions of simulated events (app.demo.simulation),
kept in memory only. last_poll is the time of the last refresh attempt (S1-T9).
Browsers joining, failing or being slow can no longer break live updates (R09, R11, fixed in S1-T10).
S7-T2: each browser gets only its own organisation's dashboard. Before every push the browser's
session is checked again, so a logged-out or removed user stops receiving data at once.
"""
import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import accounts
from app.auth.orgs import role_of
from app.clock import utcnow
from app.config import DATA_MODE, LOGGER_NAME, WEBSOCKET_SEND_TIMEOUT_SECONDS
from app.db.models import Asset, UserSession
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


async def broadcast(payload, websockets=None):
    """Send to every browser (or the given ones) at the same time.

    Works on a copy of the list, so a browser joining or leaving mid-send is safe (R09). A browser
    that fails or is too slow is dropped without holding up the others.
    """
    targets = list(clients) if websockets is None else list(websockets)
    await asyncio.gather(*(send_or_drop(websocket, payload) for websocket in targets))


def session_org(session_hash):
    """The org a browser session may see now (None when logged out or no longer a member)."""
    with Session(engine) as db:
        row = db.get(UserSession, session_hash)
        if row is None or row.expires_at < accounts.now().isoformat():
            return None
        return row.org_id if role_of(db, row.user_id, row.org_id) else None


def socket_org(websocket):
    """The org of the user who opened this WebSocket, checked again now."""
    user = (getattr(websocket, "scope", None) or {}).get("state", {}).get("user")
    if not user:
        return None
    return session_org(user["session"]) if user.get("session") else user.get("org_id")


async def push_dashboard():
    """Each browser gets its own organisation's dashboard (S7-T2)."""
    # last_poll is only set after a real refresh attempt, not on every push (R10, fixed in S1-T9).
    live_state["sequence"] += 1
    groups = {}
    for websocket in list(clients):
        groups.setdefault(await asyncio.to_thread(socket_org, websocket), []).append(websocket)
    for org_id, websockets in groups.items():
        if org_id is None:
            await asyncio.gather(*(drop(websocket) for websocket in websockets))
        else:
            await broadcast(await asyncio.to_thread(dashboard_payload, org_id), websockets)


async def live_feed_loop():
    poll_status["state"] = "refreshing"
    try:
        # fix-8: only when the data is older than a day (e.g. the Mac slept through the night), in the background
        errors = await asyncio.to_thread(refresh_now, "startup", only_if_stale=True)   # recorded in the jobs table (S3-T2)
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
    org_id = await asyncio.to_thread(socket_org, websocket)
    if org_id is None:   # the login gate already refuses logged-out browsers; this also covers "no organisation"
        await websocket.close(code=4403)
        return
    await websocket.accept()
    clients.add(websocket)
    try:
        payload = await asyncio.to_thread(dashboard_payload, org_id)
        await asyncio.wait_for(websocket.send_json(payload), SEND_TIMEOUT_SECONDS)
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(websocket)   # however the connection ends, the browser leaves the list (R11)
