"""V2-P3: alerts in plain words. Only this organisation's alerts, which CRQ already matches to the
organisation's own software (app.services.alerts: a new entry on CISA's list of weaknesses attackers are
using now, matched against its findings). The CVE ID stays available for "Details".

UI-W2: each alert also says how soon to act: "Urgent" for alerts from the last URGENT_DAYS days (attackers
started using the weakness just now: update today), "Soon" for older ones still listed."""
from datetime import datetime, timedelta, timezone

from app.services.alerts import org_alerts

URGENT_DAYS = 7


def urgency(created_at, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        when = datetime.fromisoformat(created_at)
    except (TypeError, ValueError):
        return "Urgent"
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return "Urgent" if now - when <= timedelta(days=URGENT_DAYS) else "Soon"


def plain_alert(alert):
    programs = sorted({s for a in alert["assets"] for s in a.get("software") or []})
    things = sorted({a["name"] for a in alert["assets"]})
    unsure = any(a.get("label") == "unknown" for a in alert["assets"])
    what = ", ".join(programs) or "a program you use"
    text = f"Attackers have started using a known weakness in {what} (on {', '.join(things)})."
    todo = (f"Check which version of {what} you have and update it today; then tell CRQ the version in My Business."
            if unsure else f"Update {what} today. It is at the top of your Action Plan.")
    return {"id": alert["id"], "date": alert["created_at"][:10], "text": text, "what_to_do": todo,
            "programs": programs, "things": things, "cve_id": alert["cve_id"], "messages_sent": alert["messages_sent"],
            "source": alert["source"], "urgency": urgency(alert["created_at"])}


def plain_alerts(org_id, limit=50):
    return [plain_alert(alert) for alert in org_alerts(org_id, limit)]
