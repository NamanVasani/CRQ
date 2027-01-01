"""Daily KEV diff → alerts (S8-T1).

CISA's Known Exploited Vulnerabilities (KEV) list names the weaknesses attackers are using right now.
Once a day (a step of the refresh job, after the threat data is downloaded):
1. diff: today's KEV list minus the CVEs CRQ has already seen (table kev_catalog) = new entries;
2. match: each new CVE against every organisation's findings;
3. alert: ONE alert per organisation per new CVE (unique key in the database, so re-running the job,
   or a second job on the same day, can never create a second one).

What counts as a match (unknown is never treated as safe):
- "affected" / "possibly_affected" findings and hand-typed CVEs: the CVEs that drive the risk;
- "unknown" findings (the version isn't known): alerted too, saying the version must be checked;
- "not_affected" findings: no alert (the version is outside the affected ranges).

The very first run only remembers the list (a "baseline"): the ~1,400 entries that were already on
it are not "new", and the dashboard already marks them as KEV.
Each alert is also written to the organisation's audit log. Sending alerts out is S8-T2.
"""
import json
import logging
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import LOGGER_NAME
from app.db.models import Alert, AlertDelivery, Asset, KevEntry, asset_cve_labels, asset_software
from app.intel.adapters import read_cache
from app.intel.versions import UNKNOWN

log = logging.getLogger(LOGGER_NAME)

KIND_KEV = "kev"
SYSTEM = SimpleNamespace(user_id=None, email="CRQ (automatic daily check)", org_id=None)
LABEL_WORDS = {"affected": "affected", "possibly_affected": "possibly affected",
               "hand-typed": "listed by you", "unknown": "version unknown: please check",
               "full_version_needed": "only the beginning of the version is known: please check"}


def _engine():
    from app.services import assessment   # here: tests point assessment.engine at a temporary database
    return assessment.engine


def kev_from_cache():
    """The KEV list the refresh job saved last: ({CVE: date added}, downloaded at), or (None, None)."""
    cached = read_cache("kev", "catalog")
    if not cached:
        return None, None
    rows = (cached.get("data") or {}).get("vulnerabilities") or []
    return {row["cveID"]: row.get("dateAdded", "") for row in rows if row.get("cveID")}, cached.get("fetched_at")


def kev_diff(db, catalogue, now=None):
    """Store today's KEV entries that are new and return them, sorted. The first run is a baseline:
    everything is stored and nothing counts as new. Entries CISA removes are kept (history)."""
    now = now or utcnow()
    known = set(db.scalars(select(KevEntry.cve_id)))
    new = sorted(set(catalogue) - known)
    for cve in new:
        db.add(KevEntry(cve_id=cve, date_added=catalogue[cve] or "", first_seen_at=now))
    db.flush()
    return [] if not known else new


def matches(db, cve_ids, org_id=None):
    """{org_id: {cve: [{"id", "name", "software", "label"}]}} for the given CVEs, from each asset's
    findings and hand-typed CVEs. not_affected never matches; unknown does. H3: a problem that only possibly applies because
    the owner gave the beginning of a version ("6.8") is labelled "full_version_needed", never stated as a fact."""
    wanted = set(cve_ids)
    found = {}
    if not wanted:
        return found
    vague = set(db.execute(select(asset_software.c.asset_id, asset_software.c.software_id)
                           .where(asset_software.c.exactness == "branch")).all())
    query = select(Asset).order_by(Asset.org_id, Asset.id)
    for asset in db.scalars(query if org_id is None else query.where(Asset.org_id == org_id)):
        labels = {cve: label for cve, label in asset_cve_labels(asset).items() if cve in wanted}
        for finding in asset.findings:
            if finding.cve_id in wanted and finding.label == UNKNOWN:
                labels.setdefault(finding.cve_id, "unknown")
        names = {software.id: " ".join(p for p in (software.product, software.version) if p) for software in asset.software}
        for cve, label in sorted(labels.items()):
            hits = [f.software_id for f in asset.findings if f.cve_id == cve and f.label == label]
            if label == "possibly_affected" and hits and all((asset.id, number) in vague for number in hits):
                label = "full_version_needed"
            software = sorted({names.get(f.software_id, "") for f in asset.findings if f.cve_id == cve}
                              | {names[s.id] for s in asset.software if cve in s.cve_list})
            found.setdefault(asset.org_id, {}).setdefault(cve, []).append(
                {"id": asset.id, "name": asset.name, "software": [s for s in software if s], "label": label})
    return found


def title_for(cve, assets):
    count = len(assets)
    return f"{cve} is now on CISA's exploited list (KEV) and matches {count} of your assets" if count != 1 else \
        f"{cve} is now on CISA's exploited list (KEV) and matches one of your assets"


def add_systems(alert, assets, now):
    """Bring the systems of a stored alert up to date: new ones are added (with the day they joined), known ones get their
    current program and label. Systems that no longer match stay (they are resolved elsewhere)."""
    detail = json.loads(alert.detail)
    listed = {a["id"]: a for a in detail.get("assets", [])}
    merged = dict(listed)
    for asset in assets:
        old = listed.get(asset["id"])
        merged[asset["id"]] = {**asset, **({"since": old["since"]} if old and "since" in old else {} if old else {"since": now})}
    if merged != listed:
        detail["assets"] = list(merged.values())
        alert.detail, alert.title = json.dumps(detail, ensure_ascii=False), title_for(alert.cve_id, detail["assets"])


def create_alerts(db, found, catalogue, now=None):
    """One alert per org per CVE. H7: a system that matches later is added to the existing alert (it used to be left out, so a
    second firewall with the same problem never appeared); what was dismissed for another system stays dismissed.
    Returns the new Alerts."""
    now = now or utcnow()
    created = []
    for org_id, by_cve in sorted(found.items()):
        for cve, assets in sorted(by_cve.items()):
            existing = db.scalars(select(Alert).where(Alert.org_id == org_id, Alert.kind == KIND_KEV, Alert.cve_id == cve)).first()
            if existing:
                add_systems(existing, assets, now)
                continue
            alert = Alert(org_id=org_id, kind=KIND_KEV, cve_id=cve, title=title_for(cve, assets), created_at=now,
                          detail=json.dumps({"assets": assets, "date_added": catalogue.get(cve, "")}, ensure_ascii=False))
            try:
                with db.begin_nested():   # the unique key is the last word: a parallel run can't add a second one
                    db.add(alert)
            except IntegrityError:
                continue
            created.append(alert)
    return created


def attacked_now_alerts(db, now=None, org_id=None):
    """Deep test: an "Act today" alert for EVERY system with an actively attacked weakness (CISA KEV) that can lead to a
    break-in, not only for KEV entries that are new since yesterday. Runs after every import, add, edit and refresh
    (app.services.assessment.recalculate_risk). Denial-of-service-only CVEs and "version unknown" findings are left
    out (no break-in, or not known to apply). The unique key (org, kind, CVE) means an alert is never made twice,
    and the daily KEV diff later finds it already there. Does not commit; returns the new alerts."""
    from app.db.models import CVEIntel
    from app.intel import impact
    from app.intel.software_status import kev_ids
    catalogue = dict(kev_from_cache()[0] or {})
    for row in db.scalars(select(CVEIntel).where(CVEIntel.kev.is_(True))):
        catalogue.setdefault(row.cve_id, row.kev_date_added or "")
    dos = set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.dos_only.is_(True)))) | impact.KNOWN_DOS_ONLY
    wanted = (set(catalogue) | set(kev_ids())) - dos
    found = {org: {cve: [a for a in assets if a["label"] != "unknown"] for cve, assets in by_cve.items()}
             for org, by_cve in matches(db, wanted, org_id).items()}
    found = {org: {cve: assets for cve, assets in by_cve.items() if assets} for org, by_cve in found.items()}
    created = create_alerts(db, {org: by_cve for org, by_cve in found.items() if by_cve}, catalogue, now)
    return created


def run_kev_alerts(catalogue=None, now=None):
    """The daily step: diff, match, alert. Returns {"new_kev", "alerts", "baseline", "errors"}."""
    from app.services import audit
    fetched_at = None
    if catalogue is None:
        catalogue, fetched_at = kev_from_cache()
    if catalogue is None:
        return {"new_kev": [], "alerts": [], "baseline": False, "errors": ["no KEV list downloaded yet, so nothing to compare"]}
    now = now or utcnow()
    with Session(_engine()) as db:
        baseline = db.scalars(select(KevEntry.cve_id).limit(1)).first() is None
        new = kev_diff(db, catalogue, now)
        created = create_alerts(db, matches(db, new), catalogue, now)
        db.commit()
        summary = [(a.id, a.org_id, a.cve_id, json.loads(a.detail)["assets"]) for a in created]
    for _, org_id, cve, assets in summary:   # the audit log: one entry per alert, in that org's log
        audit.record(SYSTEM, "alert.create", cve, {"kind": KIND_KEV, "assets": [a["name"] for a in assets]}, org_id=org_id)
    log.info("KEV diff%s: %d new entr%s, %d alert(s)", f" (list downloaded {fetched_at})" if fetched_at else "",
             len(new), "y" if len(new) == 1 else "ies", len(created))
    return {"new_kev": new, "alerts": [alert_id for alert_id, *_ in summary], "baseline": baseline, "errors": []}


def alert_view(alert, sent=0):
    detail = json.loads(alert.detail)
    assets = [{**asset, "label_text": LABEL_WORDS.get(asset["label"], asset["label"])} for asset in detail.get("assets", [])]
    return {"id": alert.id, "kind": alert.kind, "cve_id": alert.cve_id, "title": alert.title, "created_at": alert.created_at,
            "date_added": detail.get("date_added", ""), "assets": assets, "messages_sent": sent,
            "source": "CISA Known Exploited Vulnerabilities list, matched against your findings by CRQ",
            **{key: detail[key] for key in ("severity", "url", "fix", "note_title") if key in detail}}


def org_alerts(org_id, limit=100):
    """One organisation's alerts, newest first (S7-T2: never another org's)."""
    with Session(_engine()) as db:
        rows = db.scalars(select(Alert).where(Alert.org_id == org_id).order_by(Alert.id.desc()).limit(limit)).all()
        sent = {}
        for alert_id in db.scalars(select(AlertDelivery.alert_id).where(AlertDelivery.alert_id.in_([a.id for a in rows]),
                                                                       AlertDelivery.status == "sent")):
            sent[alert_id] = sent.get(alert_id, 0) + 1   # S8-T2: how many messages went out
        return [alert_view(alert, sent.get(alert.id, 0)) for alert in rows]
