"""Alerts API.

S8-T1: GET /api/alerts — the organisation's alerts, newest first. Any role may read them.
S8-T2: each user chooses where they get this org's alerts (any role; it's their own phone / inbox):
  GET    /api/alerts/channels                       their channels + which ones CRQ can send now
  PUT    /api/alerts/channels/email                 alerts to their log-in e-mail address
  POST   /api/alerts/channels/telegram/link         a one-time code to send to the bot
  POST   /api/alerts/channels/telegram/link/check   finds "/start <code>" and saves that chat
  POST   /api/alerts/channels/{channel}/test        a test message (at most 5 per 15 minutes)
  DELETE /api/alerts/channels/{channel}             stop
Every change is written to the audit log. Tokens and keys never appear in any answer.
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from app.auth.ratelimit import alert_tests
from app.auth.scope import need
from app.db.models import ALERT_CHANNELS
from app.services import audit, delivery
from app.services.alerts import org_alerts

router = APIRouter()


@router.get("/api/alerts")
def alerts(request: Request, limit: int = 100):
    scope = need(request)
    return {"alerts": org_alerts(scope.org_id, max(1, min(limit, 500)))}


@router.get("/api/alerts/channels")
def channels(request: Request):
    scope = need(request)
    return {"channels": delivery.channels_of(scope.user_id, scope.org_id), "ready": delivery.configured(), "email": scope.email}


@router.put("/api/alerts/channels/email")
def use_email(request: Request):
    scope = need(request)
    delivery.set_channel(scope.user_id, scope.org_id, "email", scope.email)
    audit.record(scope, "alert.channel_set", "email", {"to": scope.email})
    return {"ok": True, "channels": delivery.channels_of(scope.user_id, scope.org_id)}


@router.post("/api/alerts/channels/telegram/link")
def telegram_link(request: Request):
    scope = need(request)
    try:
        bot = delivery.bot_username()
    except delivery.DeliveryError as problem:
        return JSONResponse({"error": str(problem)}, status_code=409)
    code = delivery.new_link_code(scope.user_id, scope.org_id)
    return {"code": code, "bot": bot, "message": f"/start {code}"}


@router.post("/api/alerts/channels/telegram/link/check")
def telegram_link_check(request: Request, data: dict = Body(...)):
    scope = need(request)
    try:
        linked = delivery.finish_link(scope.user_id, scope.org_id, str(data.get("code", "")).strip())
    except delivery.DeliveryError as problem:
        return JSONResponse({"error": str(problem)}, status_code=409)
    if linked:
        audit.record(scope, "alert.channel_set", "telegram", {})
    return {"linked": linked, "channels": delivery.channels_of(scope.user_id, scope.org_id)}


def _known(channel):
    return channel in ALERT_CHANNELS


@router.post("/api/alerts/channels/{channel}/test")
def test_message(request: Request, channel: str):
    scope = need(request)
    mine = delivery.channels_of(scope.user_id, scope.org_id)
    if not _known(channel) or channel not in mine:
        return JSONResponse({"error": f"set up {channel} first"}, status_code=404)
    wait = alert_tests.wait_seconds(scope.user_id)
    if wait:
        return JSONResponse({"error": f"too many test messages; try again in {wait} seconds"}, status_code=429)
    alert_tests.add(scope.user_id)
    subject, text = delivery.test_message(scope.org_id)
    try:
        delivery.send(channel, mine[channel]["destination"], subject, text)
    except delivery.DeliveryError as problem:
        audit.record(scope, "alert.channel_test", channel, {"ok": False, "error": str(problem)})
        return JSONResponse({"error": str(problem)}, status_code=502)
    audit.record(scope, "alert.channel_test", channel, {"ok": True})
    return {"ok": True}


@router.delete("/api/alerts/channels/{channel}")
def remove(request: Request, channel: str):
    scope = need(request)
    if not _known(channel) or not delivery.remove_channel(scope.user_id, scope.org_id, channel):
        return JSONResponse({"error": "not set up"}, status_code=404)
    audit.record(scope, "alert.channel_remove", channel, {})
    return {"ok": True}
