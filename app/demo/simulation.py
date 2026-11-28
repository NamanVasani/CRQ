"""Synthetic "live" demo events and drift (DATA_MODE=demo only).

Simulated values live only in memory (app.state.demo_overlay). This module reads the database
but never writes to it, so demo events can never change stored risk or threat intel (R07, fixed
in S1-T3). Drift scales an asset's whole loss distribution (numbers and curve together), so they
always agree (R06, fixed in S1-T7). Each overlay entry also records the risk multiplier and drift
scale, so the dashboard can rebuild the asset's simulated years for the company totals.
"""
import json
import logging
from types import SimpleNamespace

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import EVENT_MEAN_SECONDS, LOGGER_NAME
from app.db.models import Asset, CVEIntel
from app.db.session import engine
from app.risk.engine import quantify_risk
from app.services.assessment import load_controls
from app.state import demo_overlay, live_state

log = logging.getLogger(LOGGER_NAME)

EVENT_TEMPLATES = (
    {"asset_id": "EIS-MFT-01", "kind": "epss", "cve": "CVE-2023-34362"},
    {"asset_id": "EIS-WEB-01", "kind": "kev", "cve": "CVE-2021-44228"},
    {"asset_id": "EIS-VPN-01", "kind": "cve_probe", "cve": "CVE-2023-4966"},
    {"asset_id": "EIS-MAIL-01", "kind": "cve_probe", "cve": "CVE-2021-26855"},
    {"asset_id": "EIS-WIKI-01", "kind": "cve_probe", "cve": "CVE-2023-22515"},
    {"asset_id": "EIS-MFT-01", "kind": "transfer"},
    {"asset_id": "EIS-VPN-01", "kind": "auth"},
    {"asset_id": "EIS-MAIL-01", "kind": "admin_login"},
    {"asset_id": "EIS-DB-01", "kind": "database"},
    {"asset_id": "EIS-PAY-01", "kind": "payment"},
    {"asset_id": "EIS-END-01", "kind": "beacon"},
    {"asset_id": "EIS-S3-01", "kind": "storage"},
    {"asset_id": "EIS-CRM-01", "kind": "crm"},
    {"asset_id": "EIS-FILE-01", "kind": "encryption"},
)


def baseline_snapshot():
    fields = ("ale", "p50", "p95", "tef", "vulnerability", "lef", "exceedance_curve")
    with Session(engine) as db:
        return {
            "assets": {row.id: {field: getattr(row, field) for field in fields} for row in db.scalars(select(Asset))},
            "intel": {
                row.cve_id: (row.epss, row.cvss, row.cvss_version, row.kev, row.kev_date_added)
                for row in db.scalars(select(CVEIntel))
            },
        }


def reset_session(snapshot):
    """Start a demo session from the stored values: a fresh in-memory copy with no alerts."""
    now = utcnow()
    demo_overlay["assets"] = {
        asset_id: {**values, "flags": "[]", "updated_at": now, "risk_multiplier": 1.0, "scale": 1.0}
        for asset_id, values in snapshot["assets"].items()
    }
    demo_overlay["intel"] = {
        cve_id: SimpleNamespace(epss=epss, cvss=cvss, cvss_version=cvss_version, kev=kev, kev_date_added=kev_date_added)
        for cve_id, (epss, cvss, cvss_version, kev, kev_date_added) in snapshot["intel"].items()
    }


def build_session_plan(rng, asset_ids):
    duration = float(rng.uniform(210, 270))
    timeline = []
    at = 0.0
    while (at := at + float(rng.uniform(2, 3))) < duration:
        timeline.append({
            "kind": "drift", "at": at, "common": float(rng.normal()),
            "shocks": {asset_id: float(rng.normal()) for asset_id in asset_ids},
        })
    at = 0.0
    while (at := at + float(rng.exponential(EVENT_MEAN_SECONDS))) < duration:
        timeline.append({
            "kind": "event", "at": at,
            "template": int(rng.integers(len(EVENT_TEMPLATES))),
            "factor": float(rng.uniform(1.16, 1.29)),
            "detail": int(rng.integers(17, 997)),
        })
    return duration, sorted(timeline, key=lambda item: item["at"])


def apply_drift(item, anchors):
    with Session(engine) as db:
        impacts = {asset.id: asset.loss_likely_inr or 0.0 for asset in db.scalars(select(Asset))}
    max_impact = max(impacts.values(), default=0.0) or 1.0
    for asset_id, impact in impacts.items():
        if asset_id not in demo_overlay["assets"] or asset_id not in item["shocks"]:
            continue   # added to the inventory during this demo session; it joins the next session
        values = demo_overlay["assets"][asset_id]
        amplitude = impact * (0.00018 + 0.00012 * impact / max_impact)
        delta = amplitude * (0.72 * item["common"] + 0.28 * item["shocks"][asset_id])
        anchor = anchors[asset_id]
        previous = max(values["ale"], 1)
        values["ale"] = round(float(np.clip(values["ale"] + delta, anchor * 0.72, anchor * 1.38)), 2)
        ratio = values["ale"] / previous
        values["p50"], values["p95"] = round(values["p50"] * ratio, 2), round(values["p95"] * ratio, 2)
        values["exceedance_curve"] = json.dumps([
            {"loss_inr": round(point["loss_inr"] * ratio, 2), "probability": point["probability"]}
            for point in json.loads(values["exceedance_curve"])
        ])
        values["scale"] *= ratio
        values["updated_at"] = utcnow()


def event_description(template, intel, detail):
    kind, cve = template["kind"], template.get("cve")
    if kind == "epss":
        before = intel[cve].epss
        after = min(0.991, before + 0.061 + detail / 10_000)
        intel[cve].epss = after
        if after == before:
            return f"EPSS alert for {cve} remains critically elevated at {after:.1%} after new exploit telemetry"
        return f"EPSS for {cve} rose from {before:.1%} to {after:.1%} after new exploit telemetry"
    if kind == "kev":
        intel[cve].kev = True
        return f"CISA KEV exploitation activity confirmed for {cve}; remediation SLA reduced to 24h"
    if kind == "cve_probe":
        return f"{detail + 83} exploit probes matched {cve} across the internet-facing service"
    if kind == "transfer":
        return f"Anomalous outbound transfer: {detail / 7:.1f} GB sent to a newly observed ASN"
    if kind == "auth":
        return f"Repeated failed-auth spike: {detail + 241} attempts from 13 source networks in 6m"
    if kind == "admin_login":
        return f"Unusual off-hours admin login at 02:{detail % 60:02d} IST from an unmanaged device"
    if kind == "database":
        return f"Privileged query exported {detail * 173:,} shipment records outside the normal job window"
    if kind == "payment":
        return f"Card-token retry rate increased {1.7 + detail / 500:.2f}x from a new device fingerprint cluster"
    if kind == "beacon":
        return f"Low-volume beaconing detected on {detail % 31 + 7} endpoints to a newly registered domain"
    if kind == "storage":
        return f"Bucket policy drift exposed {detail * 29:,} customer documents to a cross-account principal"
    if kind == "crm":
        return f"Impossible-travel session downloaded {detail * 11:,} contact records using an admin token"
    return f"Rapid encryption pattern touched {detail * 37:,} finance files before endpoint isolation"


def apply_event(item, multipliers, anchors, event_number):
    template = EVENT_TEMPLATES[item["template"]]
    with Session(engine) as db:
        # Read-only: the asset's description (name, tier, impact, software). The session is closed
        # without a commit, and every simulated value below goes to demo_overlay.
        asset = db.get(Asset, template["asset_id"])
        # S4-T3: the same controls as the stored numbers (S7-T2: those of the asset's own org)
        controls = load_controls(db, asset.org_id).get("cve") if asset is not None else None
    if asset is None or asset.id not in demo_overlay["assets"]:
        return   # the asset was removed from the inventory; skip its event
    values = demo_overlay["assets"][asset.id]
    intel = demo_overlay["intel"]
    before = values["ale"]
    description = event_description(template, intel, item["detail"])
    multipliers[asset.id] *= item["factor"]
    result = quantify_risk(asset, intel, multipliers[asset.id], controls)
    if result["ale"] < before * 1.12:
        multipliers[asset.id] *= before * 1.12 / max(result["ale"], 1)
        result = quantify_risk(asset, intel, multipliers[asset.id], controls)
    now = utcnow()
    event = {
        "event_id": f"cycle-{live_state['cycle']}-event-{event_number}",
        "asset_id": asset.id, "asset_name": asset.name,
        "cve_id": template.get("cve"), "reason": description, "timestamp": now,
    }
    flags = json.loads(values["flags"])
    flags.append(event)
    values.update(
        ale=result["ale"], p50=result["p50"], p95=result["p95"],
        tef=result["tef"], vulnerability=result["vulnerability"], lef=result["lef"],
        exceedance_curve=json.dumps(result["curve"]), flags=json.dumps(flags), updated_at=now,
        risk_multiplier=multipliers[asset.id], scale=1.0,
    )
    anchors[asset.id] = values["ale"]
    log.info("LIVE EVENT +%.1fs %s — %s", item["at"], event["asset_name"], description)
