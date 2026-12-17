"""Sending alerts by Telegram and e-mail (S8-T2). Both are free: a Telegram bot, and Brevo's free plan.

Each user chooses, per organisation, where they want its alerts: Telegram (a chat linked with a
one-time code) and/or e-mail (their log-in address). The keys live ONLY in .env (or the environment),
are read when needed, and are never stored, logged or shown:
    CRQ_TELEGRAM_BOT_TOKEN   the bot's token from Telegram's @BotFather
    CRQ_BREVO_API_KEY        a Brevo API key (free plan: 300 e-mails a day)
    CRQ_BREVO_SENDER         the sender address you verified in Brevo
    CRQ_PUBLIC_URL           the link put in messages (default http://127.0.0.1:8002)

No duplicates: before sending, a row is written to alert_deliveries; its unique key (alert, channel)
means the same alert can't go to the same place twice, however often the job runs. A failed send
(e.g. no internet) is retried by later runs, at most MAX_ATTEMPTS times. If CRQ stops in the middle of
a send, that one stays "sending" and is NOT retried: a missed message is better than a duplicate.
Only alerts created after a channel was set up are sent to it (no flood of old alerts).

Messages carry the minimum (golden rule 3): the CVE, the asset names and a link. Never ₹ figures,
software versions or reports. Run by hand:  .venv/bin/python -m app.services.delivery send
"""
import json
import logging
import secrets
import sys
import threading
import time
from urllib.request import Request, urlopen

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.secretbox import env_setting
from app.clock import utcnow
from app.config import LOGGER_NAME
from app.db.models import Alert, AlertChannel, AlertDelivery, Membership, Org

log = logging.getLogger(LOGGER_NAME)

TELEGRAM_API = "https://api.telegram.org"
BREVO_URL = "https://api.brevo.com/v3/smtp/email"
TIMEOUT_SECONDS = 20
MAX_ATTEMPTS = 3
LINK_CODE_SECONDS = 15 * 60
DEFAULT_PUBLIC_URL = "http://127.0.0.1:8002"


class DeliveryError(Exception):
    """A message could not be sent. The text never contains a token or key."""


def _engine():
    from app.services import assessment   # tests point assessment.engine at a temporary database
    return assessment.engine


def public_url():
    return (env_setting("CRQ_PUBLIC_URL") or DEFAULT_PUBLIC_URL).rstrip("/")


def configured():
    """Which channels can send right now (their keys are in .env). Never returns the keys."""
    return {"telegram": bool(env_setting("CRQ_TELEGRAM_BOT_TOKEN")),
            "email": bool(env_setting("CRQ_BREVO_API_KEY") and env_setting("CRQ_BREVO_SENDER"))}


def _hide(text, *values):
    for value in values:
        if value:
            text = text.replace(value, "***")
    return text


def post_json(url, payload, headers=None):
    """POST JSON, return the JSON answer. Errors never include the URL (it holds the bot token)."""
    body = json.dumps(payload).encode()
    request = Request(url, data=body, method="POST",
                      headers={"Content-Type": "application/json", "Accept": "application/json", **(headers or {})})
    with urlopen(request, timeout=TIMEOUT_SECONDS) as answer:
        return json.loads(answer.read() or b"{}")


def _call(url, payload, headers, secret):
    try:
        return post_json(url, payload, headers)
    except Exception as exc:   # network down, 4xx/5xx …: say why, without the secret
        raise DeliveryError(_hide(f"{type(exc).__name__}: {exc}", secret)[:300]) from None


def telegram(method, payload):
    token = env_setting("CRQ_TELEGRAM_BOT_TOKEN")
    if not token:
        raise DeliveryError("Telegram is not set up: put CRQ_TELEGRAM_BOT_TOKEN in .env")
    answer = _call(f"{TELEGRAM_API}/bot{token}/{method}", payload, None, token)
    if not answer.get("ok"):
        raise DeliveryError(_hide(f"Telegram said: {answer.get('description', 'not ok')}", token)[:300])
    return answer.get("result")


def send_telegram(chat_id, text):
    telegram("sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True})


def send_email(to, subject, text):
    key, sender = env_setting("CRQ_BREVO_API_KEY"), env_setting("CRQ_BREVO_SENDER")
    if not (key and sender):
        raise DeliveryError("E-mail is not set up: put CRQ_BREVO_API_KEY and CRQ_BREVO_SENDER in .env")
    _call(BREVO_URL, {"sender": {"email": sender, "name": "CRQ alerts"}, "to": [{"email": to}],
                      "subject": subject, "textContent": text}, {"api-key": key}, key)


def send(channel, destination, subject, text):
    if channel == "telegram":
        send_telegram(destination, text)
    elif channel == "email":
        send_email(destination, subject, text)
    else:
        raise DeliveryError(f"unknown channel {channel}")


def alert_message(alert):
    """(subject, text) with the minimum: CVE, asset names, link. No ₹, versions or reports."""
    names = [asset["name"] for asset in json.loads(alert.detail).get("assets", [])]
    if alert.kind == "certin":   # CERT-In (Govt. of India) warning: the note ID, systems, link (no ₹ or versions)
        detail = json.loads(alert.detail)
        return (f"CRQ alert: CERT-In warning ({detail.get('severity', '')}) {alert.cve_id}",
                f"{alert.title}\nOfficial note: {detail.get('url', '')}\nDetails and what to do: {public_url()}/#alerts")
    subject = f"CRQ alert: {alert.cve_id} is being exploited"
    text = (f"CRQ alert: {alert.cve_id} has just been added to CISA's list of weaknesses attackers are using now.\n"
            f"It matches: {', '.join(names)}.\n"
            f"Details and what to do: {public_url()}/#kev-alerts")
    return subject, text


def _is_member(db, user_id, org_id):
    return db.scalars(select(Membership.id).where(Membership.user_id == user_id, Membership.org_id == org_id)).first() is not None


def _claim(db, alert, channel, now):
    """Write the delivery row before sending. Returns it, or None when it was already sent / sending /
    out of tries (so nothing is sent twice)."""
    row = db.scalars(select(AlertDelivery).where(AlertDelivery.alert_id == alert.id, AlertDelivery.channel_id == channel.id)).first()
    if row is None:
        row = AlertDelivery(alert_id=alert.id, channel_id=channel.id, status="sending", attempts=1, last_try_at=now)
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:   # another run claimed it a moment ago
            return None
    elif row.status == "failed" and row.attempts < MAX_ATTEMPTS:
        claimed = db.execute(AlertDelivery.__table__.update()
                             .where(AlertDelivery.id == row.id, AlertDelivery.status == "failed")
                             .values(status="sending", attempts=AlertDelivery.attempts + 1, last_try_at=now)).rowcount
        if not claimed:
            return None
        db.refresh(row)
    else:
        return None
    db.commit()
    return row


def deliver_pending(now=None):
    """Send every alert that is due. Returns {"sent", "failed", "not_set_up"} counts and "errors"."""
    now = now or utcnow()
    ready = configured()
    result = {"sent": 0, "failed": 0, "not_set_up": 0, "errors": []}
    with Session(_engine()) as db:
        for channel in db.scalars(select(AlertChannel).order_by(AlertChannel.id)).all():
            if not _is_member(db, channel.user_id, channel.org_id):
                continue   # removed from the org: its alerts are no longer theirs
            due = db.scalars(select(Alert).where(Alert.org_id == channel.org_id, Alert.created_at >= channel.created_at)
                             .order_by(Alert.id)).all()
            for alert in due:
                if not ready.get(channel.channel):
                    result["not_set_up"] += 1
                    continue
                row = _claim(db, alert, channel, now)
                if row is None:
                    continue
                subject, text = alert_message(alert)
                try:
                    send(channel.channel, channel.destination, subject, text)
                except DeliveryError as exc:
                    row.status, row.error = "failed", str(exc)
                    result["failed"] += 1
                    result["errors"].append(f"{channel.channel} for alert {alert.id}: {exc}")
                else:
                    row.status, row.sent_at, row.error = "sent", utcnow(), None
                    result["sent"] += 1
                db.commit()
    if result["not_set_up"]:
        result["errors"].append(f"{result['not_set_up']} alert message(s) waiting: their channel's key is not in .env yet")
    log.info("Alert delivery: %(sent)d sent, %(failed)d failed, %(not_set_up)d waiting for set-up", result)
    return result


# ---- per-user channel settings ---------------------------------------------------------------

def channels_of(user_id, org_id):
    with Session(_engine()) as db:
        rows = db.scalars(select(AlertChannel).where(AlertChannel.user_id == user_id, AlertChannel.org_id == org_id)).all()
        return {row.channel: {"destination": row.destination, "since": row.created_at} for row in rows}


def set_channel(user_id, org_id, channel, destination):
    """Create or change one channel. A changed destination starts fresh from now (no old alerts)."""
    with Session(_engine()) as db:
        row = db.scalars(select(AlertChannel).where(AlertChannel.user_id == user_id, AlertChannel.org_id == org_id,
                                                    AlertChannel.channel == channel)).first()
        if row is None:
            db.add(AlertChannel(user_id=user_id, org_id=org_id, channel=channel, destination=destination, created_at=utcnow()))
        elif row.destination != destination:
            row.destination, row.created_at = destination, utcnow()
        db.commit()


def remove_channel(user_id, org_id, channel):
    with Session(_engine()) as db:
        row = db.scalars(select(AlertChannel).where(AlertChannel.user_id == user_id, AlertChannel.org_id == org_id,
                                                    AlertChannel.channel == channel)).first()
        if row is None:
            return False
        db.delete(row)
        db.commit()
        return True


def test_message(org_id):
    with Session(_engine()) as db:
        org = db.get(Org, org_id)
    return ("CRQ test message",
            f"CRQ test message: alerts for {org.name if org else 'your organisation'} will arrive here. "
            f"Open CRQ: {public_url()}")


# ---- linking a Telegram chat with a one-time code ---------------------------------------------
# The user sends "/start <code>" to the bot; CRQ then finds that message and saves the chat id.
# This proves the chat really belongs to the user. Codes are kept in memory for 15 minutes.

_codes = {}
_codes_lock = threading.Lock()


def new_link_code(user_id, org_id, clock=time.monotonic):
    code = secrets.token_hex(4)
    with _codes_lock:
        for old, (_, _, expires) in list(_codes.items()):
            if expires < clock():
                _codes.pop(old)
        _codes[code] = (user_id, org_id, clock() + LINK_CODE_SECONDS)
    return code


def bot_username():
    me = telegram("getMe", {})
    return (me or {}).get("username", "")


def finish_link(user_id, org_id, code, clock=time.monotonic):
    """Look for "/start <code>" sent to the bot; save that chat. Returns True when linked."""
    with _codes_lock:
        found = _codes.get(code)
    if not found or found[:2] != (user_id, org_id) or found[2] < clock():
        raise DeliveryError("this code has expired; ask for a new one")
    for update in telegram("getUpdates", {"allowed_updates": ["message"]}) or []:
        message = update.get("message") or {}
        if (message.get("text") or "").strip() in (f"/start {code}", code):
            set_channel(user_id, org_id, "telegram", str(message["chat"]["id"]))
            with _codes_lock:
                _codes.pop(code, None)
            return True
    return False


def main(argv):
    if argv[:1] == ["send"]:
        result = deliver_pending()
        print(f"sent {result['sent']}, failed {result['failed']}, waiting for set-up {result['not_set_up']}")
        for error in result["errors"]:
            print(" -", error)
        return 0
    print("usage: python -m app.services.delivery send   (sends every alert that is due; re-running sends nothing new)")
    return 2


if __name__ == "__main__":
    from app.db.migrate import run_migrations
    run_migrations()
    sys.exit(main(sys.argv[1:]))
