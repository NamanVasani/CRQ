import asyncio
import hashlib
import json
import logging
import os
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from sqlalchemy import Boolean, Float, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

ROOT = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///evergreen.db")
# EPSS model v4/v5 still uses FIRST's API v1 path.
EPSS_URL = "https://api.first.org/data/v1/epss"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
ITERATIONS = 10_000
LIVE_SEED = 42
EVENT_MEAN_SECONDS = 22.5
NEW_FLAG_SECONDS = 7
live_rng = np.random.default_rng(seed=LIVE_SEED)
live_rng_start = live_rng.bit_generator.state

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

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("evergreen-risk")


class Base(DeclarativeBase):
    pass


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    asset_type: Mapped[str] = mapped_column(String)
    criticality_tier: Mapped[str] = mapped_column(String)
    business_impact_usd: Mapped[float] = mapped_column(Float)
    internet_facing: Mapped[bool] = mapped_column(Boolean)
    software_stack: Mapped[str] = mapped_column(Text)
    ale: Mapped[float] = mapped_column(Float, default=0)
    p50: Mapped[float] = mapped_column(Float, default=0)
    p95: Mapped[float] = mapped_column(Float, default=0)
    tef: Mapped[float] = mapped_column(Float, default=0)
    vulnerability: Mapped[float] = mapped_column(Float, default=0)
    lef: Mapped[float] = mapped_column(Float, default=0)
    exceedance_curve: Mapped[str] = mapped_column(Text, default="[]")
    flags: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[str] = mapped_column(String, default="")


class CVEIntel(Base):
    __tablename__ = "cve_intel"

    cve_id: Mapped[str] = mapped_column(String, primary_key=True)
    epss: Mapped[float] = mapped_column(Float, default=0)
    cvss: Mapped[float] = mapped_column(Float, default=0)
    kev: Mapped[bool] = mapped_column(Boolean, default=False)
    kev_date_added: Mapped[str] = mapped_column(String, default="")
    updated_at: Mapped[str] = mapped_column(String, default="")


engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
clients = set()
poll_status = {"state": "starting", "last_poll": None, "errors": []}
live_state = {"sequence": 0, "cycle": 0}


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def seed_assets():
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        if db.scalar(select(Asset.id).limit(1)):
            return
        for item in json.loads((ROOT / "assets.json").read_text()):
            stack = item.pop("software_stack")
            db.add(Asset(**item, software_stack=json.dumps(stack)))
        db.commit()
        log.info("Seeded Evergreen Infotech Solutions asset registry")


def asset_cves(asset):
    return [cve for software in json.loads(asset.software_stack) for cve in software["cve_ids"]]


def http_json(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params, safe=",")
    request = urllib.request.Request(url, headers={"User-Agent": "Evergreen-CRQ-Demo/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.load(response)


def fetch_epss(cve_ids):
    data = http_json(EPSS_URL, {"cve": ",".join(cve_ids)})["data"] if cve_ids else []
    return {row["cve"]: float(row["epss"]) for row in data}


def fetch_kev():
    return {
        row["cveID"]: row.get("dateAdded", "")
        for row in http_json(KEV_URL)["vulnerabilities"]
    }


def fetch_cvss(cve_id):
    vulnerabilities = http_json(NVD_URL, {"cveId": cve_id}).get("vulnerabilities", [])
    if not vulnerabilities:
        return 0.0
    metrics = vulnerabilities[0]["cve"].get("metrics", {})
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        if metrics.get(key):
            return float(metrics[key][0]["cvssData"]["baseScore"])
    return 0.0


def pert(rng, low, likely, high, size):
    span = high - low
    alpha = 1 + 4 * (likely - low) / span
    beta = 1 + 4 * (high - likely) / span
    return low + rng.beta(alpha, beta, size) * span


def quantify_risk(asset, intel, risk_multiplier=1.0):
    cves = asset_cves(asset)
    scores = [intel[cve].epss for cve in cves if cve in intel]
    vulnerability = float(np.clip(1 - np.prod([1 - score for score in scores]), 0.01, 0.95))
    kev = any(intel[cve].kev for cve in cves if cve in intel)
    tef = {"critical": 1.2, "high": 0.6, "medium": 0.2}[asset.criticality_tier]
    tef *= 1.5 if asset.internet_facing else 1.0
    tef *= 2.5 if kev else 1.0
    tef *= risk_multiplier
    lef = tef * vulnerability

    cvss_scores = [intel[cve].cvss for cve in cves if cve in intel and intel[cve].cvss]
    severity_scale = 0.75 + (max(cvss_scores, default=5.0) / 20)
    impact = asset.business_impact_usd * severity_scale
    fingerprint = json.dumps(
        (risk_multiplier, [(cve, intel[cve].epss, intel[cve].cvss, intel[cve].kev) for cve in cves if cve in intel])
    )
    seed = int(hashlib.sha256((asset.id + fingerprint).encode()).hexdigest()[:16], 16)
    rng = np.random.default_rng(seed)
    primary = pert(rng, impact * 0.25, impact, impact * 2.5, ITERATIONS)
    secondary = pert(rng, impact * 0.1, impact * 0.4, impact * 1.2, ITERATIONS)
    annual_loss = rng.poisson(lef, ITERATIONS) * (primary + secondary)
    percentiles = np.percentile(annual_loss, np.arange(0, 101, 10))
    curve = [
        {"loss_usd": round(float(loss), 2), "probability": round(float(np.mean(annual_loss > loss)), 4)}
        for loss in percentiles
    ]
    return {
        "ale": round(float(annual_loss.mean()), 2),
        "p50": round(float(np.percentile(annual_loss, 50)), 2),
        "p95": round(float(np.percentile(annual_loss, 95)), 2),
        "tef": round(tef, 4),
        "vulnerability": round(vulnerability, 4),
        "lef": round(lef, 4),
        "curve": curve,
    }


def collect_live_intel(cve_ids):
    errors = []
    try:
        epss = fetch_epss(cve_ids)
    except Exception as exc:
        log.warning("EPSS fetch failed: %s", exc)
        epss, errors = {}, [f"EPSS: {exc}"]
    try:
        kev = fetch_kev()
    except Exception as exc:
        log.warning("KEV fetch failed: %s", exc)
        kev, errors = None, errors + [f"KEV: {exc}"]
    cvss = {}
    for cve in cve_ids:
        try:
            cvss[cve] = fetch_cvss(cve)
        except Exception as exc:
            log.warning("NVD fetch failed for %s: %s", cve, exc)
            errors.append(f"NVD {cve}: {exc}")
    return epss, kev, cvss, errors


def refresh_risk():
    with Session(engine) as db:
        assets = db.scalars(select(Asset)).all()
        cve_ids = sorted({cve for asset in assets for cve in asset_cves(asset)})
        epss, kev, cvss, errors = collect_live_intel(cve_ids)
        now = utcnow()
        for cve in cve_ids:
            record = db.get(CVEIntel, cve) or CVEIntel(cve_id=cve)
            kev_values = (record.kev, record.kev_date_added) if kev is None else (cve in kev, kev.get(cve, ""))
            values = (epss.get(cve, record.epss), cvss.get(cve, record.cvss), *kev_values)
            record.epss, record.cvss, record.kev, record.kev_date_added = values
            record.updated_at = now
            db.add(record)
        db.commit()
        intel = {row.cve_id: row for row in db.scalars(select(CVEIntel)).all()}

        for asset in assets:
            result = quantify_risk(asset, intel)
            asset.ale, asset.p50, asset.p95 = result["ale"], result["p50"], result["p95"]
            asset.tef, asset.vulnerability, asset.lef = result["tef"], result["vulnerability"], result["lef"]
            asset.exceedance_curve = json.dumps(result["curve"])
            asset.flags, asset.updated_at = "[]", now
        db.commit()
    return errors


def baseline_snapshot():
    fields = ("ale", "p50", "p95", "tef", "vulnerability", "lef", "exceedance_curve")
    with Session(engine) as db:
        return {
            "assets": {row.id: {field: getattr(row, field) for field in fields} for row in db.scalars(select(Asset))},
            "intel": {
                row.cve_id: (row.epss, row.cvss, row.kev, row.kev_date_added)
                for row in db.scalars(select(CVEIntel))
            },
        }


def reset_session(snapshot):
    with Session(engine) as db:
        for asset_id, values in snapshot["assets"].items():
            row = db.get(Asset, asset_id)
            for field, value in values.items():
                setattr(row, field, value)
            row.flags, row.updated_at = "[]", utcnow()
        for cve_id, values in snapshot["intel"].items():
            row = db.get(CVEIntel, cve_id)
            row.epss, row.cvss, row.kev, row.kev_date_added = values
        db.commit()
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
        assets = db.scalars(select(Asset)).all()
        max_impact = max(asset.business_impact_usd for asset in assets)
        for asset in assets:
            amplitude = asset.business_impact_usd * (0.00018 + 0.00012 * asset.business_impact_usd / max_impact)
            delta = amplitude * (0.72 * item["common"] + 0.28 * item["shocks"][asset.id])
            anchor = anchors[asset.id]
            previous = max(asset.ale, 1)
            asset.ale = round(float(np.clip(asset.ale + delta, anchor * 0.72, anchor * 1.38)), 2)
            ratio = asset.ale / previous
            asset.p50, asset.p95 = round(asset.p50 * ratio, 2), round(asset.p95 * ratio, 2)
            asset.updated_at = utcnow()
        db.commit()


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
        asset = db.get(Asset, template["asset_id"])
        intel = {row.cve_id: row for row in db.scalars(select(CVEIntel)).all()}
        before = asset.ale
        description = event_description(template, intel, item["detail"])
        multipliers[asset.id] *= item["factor"]
        result = quantify_risk(asset, intel, multipliers[asset.id])
        if result["ale"] < before * 1.12:
            multipliers[asset.id] *= before * 1.12 / max(result["ale"], 1)
            result = quantify_risk(asset, intel, multipliers[asset.id])
        now = utcnow()
        event = {
            "event_id": f"cycle-{live_state['cycle']}-event-{event_number}",
            "asset_id": asset.id, "asset_name": asset.name,
            "cve_id": template.get("cve"), "reason": description, "timestamp": now,
        }
        flags = json.loads(asset.flags)
        flags.append(event)
        asset.ale, asset.p50, asset.p95 = result["ale"], result["p50"], result["p95"]
        asset.tef, asset.vulnerability, asset.lef = result["tef"], result["vulnerability"], result["lef"]
        asset.exceedance_curve, asset.flags, asset.updated_at = json.dumps(result["curve"]), json.dumps(flags), now
        anchors[asset.id] = asset.ale
        db.commit()
    log.info("LIVE EVENT +%.1fs %s — %s", item["at"], event["asset_name"], description)


def dashboard_payload():
    fresh_after = datetime.now(timezone.utc) - timedelta(seconds=NEW_FLAG_SECONDS)
    with Session(engine) as db:
        intel = {row.cve_id: row for row in db.scalars(select(CVEIntel)).all()}
        assets = []
        threats = []
        for row in db.scalars(select(Asset).order_by(Asset.ale.desc())).all():
            stack = json.loads(row.software_stack)
            flags = [flag for flag in json.loads(row.flags) if "event_id" in flag]
            for flag in flags:
                flag["newly_flagged"] = datetime.fromisoformat(flag["timestamp"]) >= fresh_after
            cves = [
                {
                    "cve_id": cve,
                    "epss": intel[cve].epss if cve in intel else None,
                    "cvss": intel[cve].cvss if cve in intel else None,
                    "kev": intel[cve].kev if cve in intel else False,
                }
                for software in stack for cve in software["cve_ids"]
            ]
            assets.append({
                "id": row.id, "name": row.name, "asset_type": row.asset_type,
                "criticality_tier": row.criticality_tier, "business_impact_usd": row.business_impact_usd,
                "internet_facing": row.internet_facing, "software_stack": stack, "cves": cves,
                "ale": row.ale, "p50": row.p50, "p95": row.p95, "tef": row.tef,
                "vulnerability": row.vulnerability, "lef": row.lef,
                "loss_exceedance_curve": json.loads(row.exceedance_curve), "flags": flags,
                "updated_at": row.updated_at, "newly_flagged": any(flag["newly_flagged"] for flag in flags),
            })
            threats.extend({"asset_id": row.id, "asset_name": row.name, **flag} for flag in flags)
    threats.sort(key=lambda threat: threat["timestamp"], reverse=True)
    return {
        "company": "Evergreen Infotech Solutions",
        "aggregate_ale": round(sum(asset["ale"] for asset in assets), 2),
        "aggregate_p95": round(sum(asset["p95"] for asset in assets), 2),
        "assets": assets,
        "threats": threats,
        "poll_status": poll_status,
        "sequence": live_state["sequence"],
        "generated_at": utcnow(),
    }


async def broadcast(payload):
    dead = []
    for websocket in clients:
        try:
            await websocket.send_json(payload)
        except Exception:
            dead.append(websocket)
    clients.difference_update(dead)


async def push_dashboard():
    live_state["sequence"] += 1
    poll_status["last_poll"] = utcnow()
    await broadcast(dashboard_payload())


async def live_feed_loop():
    poll_status["state"] = "refreshing"
    try:
        errors = await asyncio.to_thread(refresh_risk)
    except Exception as exc:
        log.exception("Risk refresh failed")
        errors = [str(exc)]
    poll_status.update(state="live" if not errors else "degraded", errors=errors)
    snapshot = baseline_snapshot()
    await push_dashboard()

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


@asynccontextmanager
async def lifespan(app):
    seed_assets()
    task = asyncio.create_task(live_feed_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Evergreen Cyber Risk Quantification", lifespan=lifespan)


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "index.html")


@app.get("/api/dashboard")
def dashboard_api():
    return dashboard_payload()


@app.get("/health")
def health():
    return {"ok": True, **poll_status}


@app.websocket("/ws")
async def websocket_updates(websocket: WebSocket):
    await websocket.accept()
    clients.add(websocket)
    await websocket.send_json(dashboard_payload())
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        clients.discard(websocket)
