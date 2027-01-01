"""My Business → "I don't use this": take a system out completely, with a short Undo.

What goes with the system, in one database transaction (all or nothing), so no orphan rows stay behind:
- the system, its links to its programs (all of them: a system is removed as a whole) and its findings;
- its saved plain-words explanations;
- its Action Plan ticks and "fixed" lines, its dismissed alerts, and its lines in the budget planner's options;
- its place in alerts. An alert that names other systems too stays for those; an alert about only this system is deleted
  together with its delivery records.
Kept on purpose: the shared software dictionary (app.db.models.Software has one row per program + version for everybody, and
another business may be linking to it this very second), saved checks (frozen history) and the audit log.

The ₹ figure is recalculated by the caller. The same name in a later upload is simply a new system: new id, nothing ticked
off, and it gets its alerts again.

Undo: everything deleted is kept in memory for UNDO_SECONDS (one CRQ process, as the upload jobs) under a secret token that
only works for the same business. A restart of CRQ forgets it; the owner can then add the system again.
"""
import json
import secrets
import threading
import time

from sqlalchemy import delete, func, insert, select

from app.db.models import Alert, AlertChannel, AlertDelivery, Asset, Explanation, Finding, asset_software
from app.risk.settings import read_settings, write_setting

UNDO_SECONDS = 600
MAX_KEPT = 200
NOT_FOUND = "asset not found"
TOO_LATE = "It is too late to undo this. Add the system again in My Business."

DONE, FIXED, DISMISSED, AUTO, OPTIONS = "actions:done", "actions:fixed", "alerts:resolved", "alerts:auto_resolved", "planner:options"

_kept = {}
_lock = threading.Lock()


def _rows(db, table, where):
    return [dict(row) for row in db.execute(select(table).where(where)).mappings()]


def _setting(db, org_id, key, empty):
    return read_settings(db, org_id, key).get("", None) or empty


def _task_of(key, asset_id):
    """"update:<system>:<program>" belongs to this system."""
    return key.split(":")[1:2] == [asset_id]


def _member_of(member, asset_id):
    """A dismissed alert line: "<alert row>:<system>" (a plain number is a whole alert, dismissed long ago)."""
    return isinstance(member, str) and member.partition(":")[2] == asset_id


def _alert_title(alert, detail):
    from app.intel import certin
    from app.services.alerts import KIND_KEV, title_for
    if alert.kind == KIND_KEV:
        return title_for(alert.cve_id, detail["assets"])
    if alert.kind == certin.KIND:
        names = ", ".join(a["name"] for a in detail["assets"])
        return f"🇮🇳 CERT-In warning ({detail.get('severity', '')}): {names} — {detail.get('note_title', '')}. {detail.get('fix', '')}"
    return alert.title


def _take_settings(db, org_id, asset_id, dead_alerts):
    """Take the system's lines out of this business's settings. Returns what was taken."""
    done, fixed = _setting(db, org_id, DONE, {}), _setting(db, org_id, FIXED, {})
    dismissed, auto = _setting(db, org_id, DISMISSED, []), _setting(db, org_id, AUTO, {})
    options = _setting(db, org_id, OPTIONS, [])

    def gone(member):   # also every line of an alert that is deleted: its number may be given to a new alert later
        return _member_of(member, asset_id) or int(str(member).split(":", 1)[0]) in dead_alerts
    taken = {"done": {k: v for k, v in done.items() if _task_of(k, asset_id)},
             "fixed": {k: v for k, v in fixed.items() if v.get("asset_id") == asset_id},
             "dismissed": [m for m in dismissed if gone(m)], "auto": {k: v for k, v in auto.items() if gone(k)}, "options": None}
    for key, now, out in ((DONE, done, taken["done"]), (FIXED, fixed, taken["fixed"]), (AUTO, auto, taken["auto"])):
        if out:
            write_setting(db, org_id, key, {k: v for k, v in now.items() if k not in out} or None)
    if taken["dismissed"]:
        write_setting(db, org_id, DISMISSED, [m for m in dismissed if not gone(m)] or None)
    if any(fix["asset_id"] == asset_id for option in options for fix in option["fixes"]):
        taken["options"] = options
        left = [{**o, "fixes": [f for f in o["fixes"] if f["asset_id"] != asset_id]} for o in options]
        write_setting(db, org_id, OPTIONS, [o for o in left if o["fixes"] or o["controls"]] or None)
    return taken


def _take_alerts(db, org_id, asset_id):
    """Take the system out of every alert. Returns {"gone": [alert + its deliveries], "entries": {alert id: its line}}."""
    gone, entries = [], {}
    for alert in db.scalars(select(Alert).where(Alert.org_id == org_id)).all():
        detail = json.loads(alert.detail)
        mine = [a for a in detail.get("assets", []) if a.get("id") == asset_id]
        if not mine:
            continue
        others = [a for a in detail["assets"] if a.get("id") != asset_id]
        if others:
            entries[alert.id] = mine[0]
            detail["assets"] = others
            alert.detail, alert.title = json.dumps(detail, ensure_ascii=False), _alert_title(alert, detail)
        else:
            gone.append({"alert": _rows(db, Alert.__table__, Alert.id == alert.id)[0], "entry": mine[0],
                         "deliveries": _rows(db, AlertDelivery.__table__, AlertDelivery.alert_id == alert.id)})
    ids = [item["alert"]["id"] for item in gone]
    if ids:
        db.execute(delete(AlertDelivery).where(AlertDelivery.alert_id.in_(ids)))
        db.execute(delete(Alert).where(Alert.id.in_(ids)))
    return {"gone": gone, "entries": entries}


def remove(db, org_id, asset_id):
    """Remove the system. Returns {"name", "programs", "undo": token, "left": systems left}, or None when this business has
    no such system (never existed, another business's, or already removed in another tab). Commits."""
    from app.services.assessment import org_lock
    asset_id = str(asset_id)
    with org_lock(org_id):   # a recalculation of this business that is running finishes first: it still writes to the system
        db.rollback()        # read the newest data, not what this session saw before it waited
        asset = _rows(db, Asset.__table__, (Asset.id == asset_id) & (Asset.org_id == org_id))
        if not asset:
            return None
        links = _rows(db, asset_software, asset_software.c.asset_id == asset_id)
        kept = {"asset": asset[0], "links": links, "findings": _rows(db, Finding.__table__, Finding.asset_id == asset_id),
                "explanations": _rows(db, Explanation.__table__, (Explanation.asset_id == asset_id) & (Explanation.org_id == org_id)),
                "alerts": _take_alerts(db, org_id, asset_id)}
        kept["settings"] = _take_settings(db, org_id, asset_id, {item["alert"]["id"] for item in kept["alerts"]["gone"]})
        db.flush()
        db.execute(delete(Finding).where(Finding.asset_id == asset_id).execution_options(synchronize_session=False))
        db.execute(delete(Explanation).where(Explanation.asset_id == asset_id, Explanation.org_id == org_id)
                   .execution_options(synchronize_session=False))
        db.execute(delete(asset_software).where(asset_software.c.asset_id == asset_id))
        if db.execute(delete(Asset).where(Asset.id == asset_id, Asset.org_id == org_id)
                      .execution_options(synchronize_session=False)).rowcount != 1:
            db.rollback()
            return None
        db.commit()
        db.expire_all()
        left = db.scalar(select(func.count()).select_from(Asset).where(Asset.org_id == org_id))
    return {"name": asset[0]["name"], "programs": len(links), "undo": _keep(org_id, kept), "left": left}


def _keep(org_id, kept):
    token, now = secrets.token_urlsafe(24), time.time()
    with _lock:
        for old in [t for t, item in _kept.items() if now > item["until"]]:
            del _kept[old]
        while len(_kept) >= MAX_KEPT:
            del _kept[min(_kept, key=lambda t: _kept[t]["until"])]
        _kept[token] = {"org_id": org_id, "until": now + UNDO_SECONDS, "data": kept, "restored": False}
    return token


def _merge(now, back):
    return {**back, **now}   # something saved since then wins


def _put_back_alerts(db, org_id, alerts):
    """Returns {old alert id: the id it has now} (an alert can have got another number meanwhile)."""
    numbers = {}
    channels = set(db.scalars(select(AlertChannel.id).where(AlertChannel.org_id == org_id)))
    for alert_id, entry in alerts["entries"].items():
        alert = db.scalar(select(Alert).where(Alert.id == alert_id, Alert.org_id == org_id))
        if alert:
            _join(alert, entry)
            numbers[alert_id] = alert_id
    for item in alerts["gone"]:
        old = item["alert"]
        now = db.scalar(select(Alert).where(Alert.org_id == org_id, Alert.kind == old["kind"], Alert.cve_id == old["cve_id"]))
        if now:   # the same problem came up on another system meanwhile
            _join(now, item["entry"])
            numbers[old["id"]] = now.id
            continue
        values = old if db.get(Alert, old["id"]) is None else {k: v for k, v in old.items() if k != "id"}
        number = numbers[old["id"]] = db.execute(insert(Alert).values(**values)).inserted_primary_key[0]
        for sent in item["deliveries"]:   # so a message that went out is not sent a second time
            if sent["channel_id"] in channels:
                db.execute(insert(AlertDelivery).values(**{k: v for k, v in sent.items() if k != "id"} | {"alert_id": number}))
    return numbers


def _join(alert, entry):
    detail = json.loads(alert.detail)
    if all(a.get("id") != entry["id"] for a in detail["assets"]):
        detail["assets"].append(entry)
        alert.detail = json.dumps(detail, ensure_ascii=False)
        alert.title = _alert_title(alert, detail)


def _put_back_settings(db, org_id, taken, numbers):
    def member(text):
        number, colon, system = str(text).partition(":")
        new = numbers.get(int(number), int(number))
        return f"{new}:{system}" if colon else new
    for key, back in ((DONE, taken["done"]), (FIXED, taken["fixed"]), (AUTO, {member(k): v for k, v in taken["auto"].items()})):
        if back:
            write_setting(db, org_id, key, _merge(_setting(db, org_id, key, {}), back))
    if taken["dismissed"]:
        write_setting(db, org_id, DISMISSED, sorted({*_setting(db, org_id, DISMISSED, []), *map(member, taken["dismissed"])}, key=str))
    if taken["options"]:
        now = _setting(db, org_id, OPTIONS, [])
        names = {o["name"] for o in taken["options"]}
        write_setting(db, org_id, OPTIONS, taken["options"] + [o for o in now if o["name"] not in names])


def undo(db, org_id, token):
    """Put a removed system back exactly as it was. Returns (http status, answer). Commits. Pressing Undo twice is fine."""
    from app.services.assessment import org_lock
    with _lock:
        item = _kept.get(token) if isinstance(token, str) else None
        if item is None or item["org_id"] != org_id or time.time() > item["until"]:
            return 404, {"ok": False, "errors": [TOO_LATE]}
    asset = item["data"]["asset"]
    with org_lock(org_id):
        if item["restored"]:
            return 200, {"ok": True, "name": asset["name"], "asset_id": asset["id"], "again": True}
        db.rollback()
        if db.scalar(select(Asset.id).where(Asset.org_id == org_id, func.lower(Asset.name) == func.lower(asset["name"]))):
            return 409, {"ok": False, "errors": [f"You already have a system called {asset['name']} again, so there is nothing to undo."]}
        data = item["data"]
        db.execute(insert(Asset).values(**asset))
        for table, rows in ((asset_software, data["links"]), (Explanation.__table__, data["explanations"]),
                            (Finding.__table__, [{k: v for k, v in row.items() if k != "id"} for row in data["findings"]])):
            if rows:
                db.execute(insert(table), rows)
        _put_back_settings(db, org_id, data["settings"], _put_back_alerts(db, org_id, data["alerts"]))
        db.commit()
        db.expire_all()
        item["restored"], item["data"] = True, {"asset": {"id": asset["id"], "name": asset["name"]}}
    return 200, {"ok": True, "name": asset["name"], "asset_id": asset["id"], "again": False}
