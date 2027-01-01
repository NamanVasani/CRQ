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


def _plural(count, one, many):
    return one if count == 1 else many.format(count)


def group_key(kind, asset):
    """fix-8: ONE alert per system and kind ("kev": attacked now, "certin": CERT-In warning)."""
    return f"{kind}:{asset.get('id') or asset.get('name')}"


def member_key(alert_id, asset):
    """What Dismiss stores: one stored alert row on one system ("<row id>:<system id>")."""
    return f"{alert_id}:{asset.get('id') or asset.get('name')}"


def _since(row, asset):
    """When this system joined the alert (H7: it may have been added later than the alert itself)."""
    return asset.get("since") or row["created_at"]


def grouped(rows):
    """fix-8: the stored alerts (one per CVE / CERT-In note, each listing its systems) turned into ONE alert per system
    and kind. A new weakness on a system that already has an alert joins that alert (same id), so it updates rather
    than adding a second one. Returns [{"key", "kind", "asset", "rows": [(row, asset entry)]}] newest first."""
    groups = {}
    for row in rows:
        kind = "certin" if row.get("kind") == "certin" else "kev"
        for asset in row["assets"]:
            key = group_key(kind, asset)
            entry = groups.setdefault(key, {"key": key, "kind": kind, "asset": asset, "rows": []})
            entry["rows"].append((row, asset))
    return sorted(groups.values(), key=lambda g: max(_since(r, a) for r, a in g["rows"]), reverse=True)


def _certin_group(group):
    """CERT-In (Govt. of India) warnings for one system: "🇮🇳 CERT-In warning (SEVERITY): <system> — <title>. <fix>" for one
    note; "🇮🇳 CERT-In: N warnings for <system> — …" for several. Urgent while a note is from the last 30 days."""
    from app.intel.certin import is_recent
    rows = sorted((r for r, _ in group["rows"]), key=lambda r: r["created_at"], reverse=True)
    asset = group["asset"]
    programs = sorted({s for _, a in group["rows"] for s in a.get("software") or []})
    newest = rows[0]
    if len(rows) == 1:
        title = (f"🇮🇳 CERT-In warning ({newest.get('severity', '')}): {asset['name']} — {newest.get('note_title', '')}. "
                 f"{newest.get('fix', '')}").strip()
    else:
        title = (f"🇮🇳 CERT-In: {len(rows)} warnings for {', '.join(programs) or 'a program'} on {asset['name']} — "
                 f"newest: {newest.get('note_title', '')}. {newest.get('fix', '')}").strip()
    return {"id": group["key"], "kind": "certin", "asset_ids": [asset["id"]] if asset.get("id") else [],
            "date": newest["created_at"][:10], "text": title, "title": title, "what_to_do": newest.get("fix") or "",
            "programs": programs, "things": [asset["name"]], "cve_id": newest["cve_id"],
            "cve_ids": [r["cve_id"] for r in rows], "messages_sent": sum(r["messages_sent"] for r in rows),
            "severity": newest.get("severity", ""), "url": newest.get("url", ""), "note_title": newest.get("note_title", ""),
            "source": "CERT-In (Govt. of India) vulnerability note, matched against your systems by CRQ",
            "urgency": "Urgent" if any(is_recent({"date": r.get("date_added", "")}) for r in rows) else "Soon",
            "members": [member_key(r["id"], a) for r, a in group["rows"]]}


def _kev_group(group):
    """Attacked now (CISA KEV) for one system: "Update macOS 10.14 on Apple macOS: attackers are using 7 of its
    known problems". The CVE IDs are in "cve_ids" (Details). The title never cuts a version ("10.14" stays "10.14")."""
    asset = group["asset"]
    rows = sorted((r for r, _ in group["rows"]), key=lambda r: r["created_at"], reverse=True)
    programs = sorted({s for _, a in group["rows"] for s in a.get("software") or []})
    what = ", ".join(programs) or "a program you use"
    sure = {r["cve_id"] for r, a in group["rows"] if a.get("label") not in ("unknown", "full_version_needed")}
    unsure = not sure
    count = len(sure or {r["cve_id"] for r in rows})
    perhaps = len({r["cve_id"] for r in rows} - sure) if sure else 0   # H3: never counted as a fact
    also = f", and perhaps {perhaps} more: CRQ needs your full version to tell" if perhaps else ""
    using = _plural(count, "a known problem in it", "{} of its known problems")
    if unsure:
        title = f"Check which version of {what} is on {asset['name']}: attackers are using {_plural(count, 'a known problem', '{} known problems')} in some versions"
        todo = f"Check the full version of {what} (About screen) and give it to CRQ in your Action Plan. Update it today if it is not the newest."
    else:
        title = f"Update {what} on {asset['name']}: attackers are using {using}{also}"
        todo = f"Update {what} today. It is at the top of your Action Plan."
    text = (f"Attackers are using {_plural(count, 'a known problem', '{} known problems')} in some versions of {what} (on {asset['name']}). "
            "CRQ can't tell yet whether yours is one of them." if unsure else
            f"Attackers have started using a known problem in {what} (on {asset['name']}){also}." if count == 1 else
            f"Attackers have started using {count} known problems in {what} (on {asset['name']}){also}.")
    return {"id": group["key"], "kind": "kev", "asset_ids": [asset["id"]] if asset.get("id") else [], "date": max(_since(r, a) for r, a in group["rows"])[:10],
            "title": title, "text": text, "what_to_do": todo, "programs": programs, "things": [asset["name"]],
            "cve_id": rows[0]["cve_id"], "cve_ids": sorted({r["cve_id"] for r in rows}),
            "messages_sent": sum(r["messages_sent"] for r in rows), "source": rows[0]["source"],
            "urgency": "Urgent" if any(urgency(_since(r, a)) == "Urgent" for r, a in group["rows"]) else "Soon",
            "members": [member_key(r["id"], a) for r, a in group["rows"]]}


def plain_alert(group):
    return _certin_group(group) if group["kind"] == "certin" else _kev_group(group)


def plain_alerts(org_id, limit=50):
    """fix-8: ONE alert per system and kind (newest first), built from every stored alert of this organisation."""
    return [plain_alert(group) for group in grouped(org_alerts(org_id, 5000))][:limit]


def is_resolved(alert, dismissed):
    """A grouped alert is resolved when every (alert row, system) in it was dismissed. A new weakness on that system
    adds a member that was not dismissed, so the alert comes back, updated. Plain numbers are dismissals saved before
    fix-8 (a whole stored alert)."""
    return all(m in dismissed or int(m.split(":", 1)[0]) in dismissed for m in alert["members"])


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
            (watched if row["status"] in ("checked_ok", "partly_checked", "problems", "possible") or
             (row["status"] == "out_of_support" and row["problems"]) else not_watched).append(name)
    return {"programs": len(watched) + len(not_watched), "watched": len(watched),
            "names": sorted(set(watched))[:5], "not_watched": sorted(set(not_watched))[:5]}
