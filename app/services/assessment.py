"""Running a risk refresh and building the dashboard data.

Behaviour is unchanged from the original demo. Known issue R08 (portfolio P95 is a
sum of asset P95s) is fixed in S1-T7.
"""
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import NEW_FLAG_SECONDS
from app.db.models import Asset, CVEIntel, asset_cves
from app.db.session import engine
from app.intel.feeds import collect_live_intel
from app.risk.engine import quantify_risk
from app.state import live_state, poll_status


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
