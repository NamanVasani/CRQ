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


def certin_alert(alert):
    """CERT-In (Govt. of India) warning: "🇮🇳 CERT-In warning (SEVERITY): <system> — <title>. <fix>". Urgent while the
    note is from the last 30 days (only those make alerts)."""
    from app.intel.certin import is_recent
    things = sorted({a["name"] for a in alert["assets"]})
    programs = sorted({s for a in alert["assets"] for s in a.get("software") or []})
    return {"id": alert["id"], "kind": "certin", "asset_ids": sorted({a["id"] for a in alert["assets"] if a.get("id")}),
            "date": alert["created_at"][:10], "text": alert["title"], "what_to_do": alert.get("fix") or "",
            "programs": programs, "things": things, "cve_id": alert["cve_id"], "messages_sent": alert["messages_sent"],
            "severity": alert.get("severity", ""), "url": alert.get("url", ""), "note_title": alert.get("note_title", ""),
            "source": "CERT-In (Govt. of India) vulnerability note, matched against your systems by CRQ",
            "urgency": "Urgent" if is_recent({"date": alert.get("date_added", "")}) else "Soon"}


def plain_alert(alert):
    if alert.get("kind") == "certin":
        return certin_alert(alert)
    programs = sorted({s for a in alert["assets"] for s in a.get("software") or []})
    things = sorted({a["name"] for a in alert["assets"]})
    unsure = any(a.get("label") == "unknown" for a in alert["assets"])
    what = ", ".join(programs) or "a program you use"
    text = f"Attackers have started using a known weakness in {what} (on {', '.join(things)})."
    todo = (f"Check which version of {what} you have and update it today; then tell CRQ the version in My Business."
            if unsure else f"Update {what} today. It is at the top of your Action Plan.")
    return {"id": alert["id"], "asset_ids": sorted({a["id"] for a in alert["assets"] if a.get("id")}), "date": alert["created_at"][:10], "text": text, "what_to_do": todo,
            "programs": programs, "things": things, "cve_id": alert["cve_id"], "messages_sent": alert["messages_sent"],
            "source": alert["source"], "urgency": urgency(alert["created_at"])}


def plain_alerts(org_id, limit=50):
    return [plain_alert(alert) for alert in org_alerts(org_id, limit)]


def watching(db, org_id):
    """FIX-M3: what CRQ watches for new attacks, so "No alerts" can say honestly what it covers.
    {"programs": all programs listed, "watched": ones CRQ can match against known problems, "names": a few watched names,
    "not_watched": a few names it can't check automatically}."""
    from sqlalchemy import select
    from app.db.models import Asset
    from app.intel.software_status import asset_status
    watched, not_watched = [], []
    for asset in db.scalars(select(Asset).where(Asset.org_id == org_id)).all():
        for row in asset_status(db, asset)["software"]:
            words = (row["product"] or row["software"]).split()
            name = " ".join(w for i, w in enumerate(words) if i == 0 or w.lower() != words[i - 1].lower())
            (watched if row["status"] in ("checked_ok", "problems", "out_of_support") else not_watched).append(name)
    return {"programs": len(watched) + len(not_watched), "watched": len(watched),
            "names": sorted(set(watched))[:5], "not_watched": sorted(set(not_watched))[:5]}
