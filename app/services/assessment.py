"""Running a risk refresh and building the dashboard data.

In demo mode the dashboard shows the in-memory demo values (app.state.demo_overlay) on top of
the stored ones; stored data is never changed by the simulation.

Company-wide P50, P95 and curve come from adding every asset's loss inside each simulated year
(R08, fixed in S1-T7). Each asset's years are re-simulated from its inputs; fixed seeds make them
exactly the years its stored summary came from. The company ALE is the sum of asset ALEs (averages
add up), so it always equals the total of the numbers shown per asset.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import mlscore
from app.clock import utcnow
from app.customer import profile
from app.config import DATA_MODE, ITERATIONS, NEW_FLAG_SECONDS
from app.db.models import Asset, CVEIntel, FeedStatus, Org, asset_cves, software_view
from app.db.session import engine
from app.config import LOGGER_NAME
from app.intel.adapters import cache_dates
from app.customer.business import is_default_loss
from app.intel import impact
from app.intel.feeds import collect_live_intel
from app.intel.findings import build_findings
from app.risk import shared as shared_model
from app.risk.engine import company_summary, mc_error, portfolio_summary, quantify_risk, simulate_asset_parts, summarize_losses
from app.risk.controls import PREFIX as CONTROLS_PREFIX, control_factors
from app.risk.scenarios import PREFIX as SCENARIO_PREFIX, counted, org_scale, scenario_results
from app.risk.settings import read_settings
from app.state import demo_overlay, live_state, poll_status

log = logging.getLogger(LOGGER_NAME)

# Values the demo simulation may replace on screen (never in the database).
SIMULATED_FIELDS = ("ale", "p50", "p95", "tef", "vulnerability", "lef", "exceedance_curve", "flags", "updated_at")


FEED_SOURCES = ("epss", "kev", "nvd")


def record_feed_status(db, errors, now, nvd_requests):
    """Save, per source, when we tried, whether it worked, and (only on success) the new data date."""
    for source in FEED_SOURCES:
        row = db.get(FeedStatus, source) or FeedStatus(source=source)
        problems = errors.get(source, [])
        row.attempted_at = now
        if not problems:
            row.status, row.last_success_at, row.error = "ok", now, None
        else:
            row.status = "partial" if source == "nvd" and len(problems) < nvd_requests else "failed"
            row.error = "; ".join(problems)[:2000]
        db.add(row)


def refresh_risk():
    """Download threat data, store what arrived, recalculate every asset. Returns the error messages.

    A value is only replaced, and a CVE's updated_at only moves, when new data really arrived
    for it; failed sources keep their old values and their old success time (R05, fixed in S1-T9).
    """
    with Session(engine) as db:
        assets = db.scalars(select(Asset)).all()
        cve_ids = sorted({cve for asset in assets for cve in asset_cves(asset)})
        epss, kev, cvss, errors = collect_live_intel(cve_ids)
        now = utcnow()
        for cve in cve_ids:
            record = db.get(CVEIntel, cve) or CVEIntel(cve_id=cve, epss=0.0, kev=False, kev_date_added="", updated_at="")
            received = False
            if epss is not None and cve in epss:
                record.epss, received = epss[cve], True
            if kev is not None:
                record.kev, record.kev_date_added, received = cve in kev, kev.get(cve, ""), True
            if cve in cvss:
                (record.cvss, record.cvss_version), received = cvss[cve], True
                record.dos_only = impact.dos_only(cve)   # deep test: DoS-only CVEs are downtime, not a break-in
            if received:
                record.updated_at = now
            db.add(record)
        record_feed_status(db, errors, now, len(cve_ids))
        db.commit()
        recalculate_risk(db, now)
    return [message for source in FEED_SOURCES for message in errors.get(source, [])]


# merge-habits: the engine's random years no longer change with protections or the DoS share; stored figures made
# before that are recalculated once at start-up, so the Dashboard and the Action Plan lines agree from the first click
ENGINE_SEEDS = "2"


def recalculate_if_engine_changed():
    from app.risk.settings import write_setting
    with Session(engine) as db:
        if read_settings(db, 0, "engine:").get("seeds") == ENGINE_SEEDS:
            return False
        if db.scalar(select(Asset.id).limit(1)):
            recalculate_risk(db)
        write_setting(db, 0, "engine:seeds", ENGINE_SEEDS)
        db.commit()
        return True


def load_controls(db, org_id):
    """{target: factors} from one org's controls questionnaire (S4-T3); "cve" applies to every asset's λ."""
    return control_factors(read_settings(db, org_id, CONTROLS_PREFIX))


def mark_dos_only(db):
    """Deep test: fill cve_intel.dos_only for CVEs not checked yet (saved NVD vector, else the known list)."""
    for record in db.scalars(select(CVEIntel).where(CVEIntel.dos_only.is_(None))):
        record.dos_only = impact.dos_only(record.cve_id)
    db.flush()


def record_attacked_now(db, now):
    """Deep test: "Act today" alerts for every actively attacked system (app.services.alerts.attacked_now_alerts)."""
    from app.services import alerts, audit
    created = alerts.attacked_now_alerts(db, now)
    db.commit()
    for alert in created:
        audit.record(alerts.SYSTEM, "alert.create", alert.cve_id,
                     {"kind": alerts.KIND_KEV, "assets": [a["name"] for a in json.loads(alert.detail)["assets"]]}, org_id=alert.org_id)
    record_certin_alerts(db)


def record_certin_alerts(db):
    """CERT-In "Act today" alerts from the notes already stored (no download), so a system added after the nightly
    run is matched at once (app.intel.certin). A problem here never stops the recalculation."""
    from app.intel import certin
    from app.services import alerts, audit
    try:
        created = certin.create_alerts(db)
        db.commit()
    except Exception:   # noqa: BLE001  CERT-In is extra: the ₹ figures and other alerts must still work
        db.rollback()
        log.exception("CERT-In matching failed")
        return
    for alert in created:
        audit.record(alerts.SYSTEM, "alert.create", alert.cve_id,
                     {"kind": certin.KIND, "assets": [a["name"] for a in json.loads(alert.detail)["assets"]]}, org_id=alert.org_id)


def recalculate_risk(db, now=None):
    """Recalculate every asset from the threat data already stored (no download), then commit.

    Used after a refresh and after inventory changes (S2), so new or edited assets get numbers at once.
    Findings are rebuilt first (S3-T6), so an edited version changes its labels at once too.
    S7-T2: each asset uses the controls of its own organisation.
    """
    now = now or utcnow()
    from app.intel import lookup   # R1-A: saved NVD copies for new products now; NVD itself in the background
    lookup.prepare(db)
    build_findings(db)   # S3-T6: labels from the stored ranges first; the risk then counts affected/possibly
    mark_dos_only(db)
    intel = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel)).all()})
    controls_by_org, cap_by_org = {}, {}
    for asset in db.scalars(select(Asset)).all():
        if asset.org_id not in controls_by_org:
            controls_by_org[asset.org_id] = load_controls(db, asset.org_id).get("cve")
            cap_by_org[asset.org_id] = profile.loss_cap(profile.org_profile(db, asset.org_id))   # RISK-T2; R1-B exact turnover
        result = quantify_risk(asset, intel, controls=controls_by_org[asset.org_id], loss_cap=cap_by_org[asset.org_id])
        asset.ale, asset.p50, asset.p95 = result["ale"], result["p50"], result["p95"]
        asset.tef, asset.vulnerability, asset.lef = result["tef"], result["vulnerability"], result["lef"]
        asset.exceedance_curve = json.dumps(result["curve"])
        asset.flags, asset.updated_at = "[]", now
    db.commit()
    record_attacked_now(db, now)


def feed_freshness(db):
    """Per source: status, last try, last success (the real age of the data), the last error and
    the saved (cached) copy: when it was downloaded and the date of its data (S3-T1)."""
    rows = {row.source: row for row in db.scalars(select(FeedStatus))}
    saved = cache_dates()
    return {
        source: {
            "status": rows[source].status if source in rows else "never",
            "attempted_at": rows[source].attempted_at if source in rows else None,
            "last_success_at": rows[source].last_success_at if source in rows else None,
            "error": rows[source].error if source in rows else None,
            "cache": saved.get(source),
        }
        for source in FEED_SOURCES
    }


def asset_view(row):
    """An asset's risk values for the dashboard: stored values, or simulated ones during a demo session."""
    simulated = demo_overlay["assets"].get(row.id)
    return dict(simulated) if simulated else {field: getattr(row, field) for field in SIMULATED_FIELDS}


def asset_parts(row, intel, controls=None, loss_cap=None):
    """(yearly chance, cost per hit, own rolls) of an asset, demo drift and events included (RISK-T4 shared incidents)."""
    simulated = demo_overlay["assets"].get(row.id) or {}
    factors, cost, rolls = simulate_asset_parts(row, intel, simulated.get("risk_multiplier", 1.0), controls, loss_cap=loss_cap)
    return factors["probability"], cost * simulated.get("scale", 1.0), rolls


def shared_groups(db, org_id, rows):
    """RISK-T4: the shared-incident groups of this org's assets, with the owner's strengths."""
    stored = read_settings(db, org_id, shared_model.PREFIX).get(shared_model.SETTING_KEY, {})
    return shared_model.build_groups([shared_model.asset_profile(row) for row in rows], stored), stored


def expected_loss_with(db, org_id, answers=None):
    """merge-habits: the Dashboard's "Expected loss this year" for this org, worked out exactly as the Dashboard does
    (stored asset figures = quantify_risk, scenarios, shared incidents, turnover cap), but with some protection
    answers changed ({control: True/False}) without saving them. The engine's random years follow its inputs, so
    this is the very figure the Dashboard shows after those answers are saved: an Action Plan line built from it
    can never contradict the Dashboard."""
    stored = read_settings(db, org_id, CONTROLS_PREFIX)
    controls = control_factors({**stored, "answers": {**stored.get("answers", {}), **(answers or {})}})
    rows = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()
    if not rows:   # an empty account shows ₹0 (as the Dashboard)
        return 0.0
    intel = {row.cve_id: row for row in db.scalars(select(CVEIntel)).all()}
    intel.update(demo_overlay["intel"])
    band = profile.org_profile(db, org_id)
    cap = profile.loss_cap(band)
    lambda_intel = mlscore.for_lambda(intel)
    parts = {row.id: asset_parts(row, lambda_intel, controls.get("cve"), cap) for row in rows}
    own = sum(summarize_losses((rolls < chance) * cost)["ale"] for chance, cost, rolls in parts.values())
    scenarios = scenario_results(read_settings(db, org_id, SCENARIO_PREFIX), controls, keep_losses=True, loss_cap=cap,
                                 scale=org_scale(db, org_id), include=counted(db, org_id))
    for item in scenarios["items"]:
        item.pop("losses")
        parts[shared_model.scenario_member(item["key"])] = item.pop("parts")
    company_cap = profile.company_cap(band)
    if company_cap is None:   # as app.customer.summary: no cap = the sum of the two parts
        return round(round(own, 2) + scenarios["total"]["ale"], 2)
    groups, _ = shared_groups(db, org_id, rows)
    together = shared_model.combine(parts, groups)
    return company_summary(list(together.values()), company_cap)["ale"]


def dashboard_payload(org_id):
    """Everything the dashboard shows, for ONE organisation (S7-T2): only its assets, settings and name."""
    fresh_after = datetime.now(timezone.utc) - timedelta(seconds=NEW_FLAG_SECONDS)
    with Session(engine) as db:
        org = db.get(Org, org_id)
        intel = {row.cve_id: row for row in db.scalars(select(CVEIntel)).all()}
        intel.update(demo_overlay["intel"])
        rows = [(row, asset_view(row)) for row in db.scalars(select(Asset).where(Asset.org_id == org_id)).all()]
        rows.sort(key=lambda pair: pair[1]["ale"], reverse=True)
        controls = load_controls(db, org_id)
        band = profile.org_profile(db, org_id)   # R1-B: exact turnover first, else the band's middle
        cap = profile.loss_cap(band)   # RISK-T2: the turnover cap, applied while calculating only
        lambda_intel = mlscore.for_lambda(intel)   # S6-T7: the same dict unless the optional λ input is on
        parts = {row.id: asset_parts(row, lambda_intel, controls.get("cve"), cap) for row, _ in rows}
        yearly = {key: (rolls < chance) * cost for key, (chance, cost, rolls) in parts.items()}   # each asset on its own
        feeds = feed_freshness(db)
        scenarios = scenario_results(read_settings(db, org_id, SCENARIO_PREFIX), controls, keep_losses=True,
                                     loss_cap=cap, scale=org_scale(db, org_id),
                                     include=counted(db, org_id))   # S4-T2; S4-T3 controls; RISK-T3 cap; R1-B scale
        for item in scenarios["items"]:
            item.pop("losses")
            parts[shared_model.scenario_member(item["key"])] = item.pop("parts")
        # RISK-T4: shared incidents line up the years across systems (each one's own chance and cost unchanged)
        groups, strength = shared_groups(db, org_id, [row for row, _ in rows])
        together = shared_model.combine(parts, groups)
        portfolio = portfolio_summary([together[row.id] for row, _ in rows])
        scenario_losses = [together[shared_model.scenario_member(item["key"])] for item in scenarios["items"]]
        # RISK-T3: everything together per simulated year, capped at the company-wide turnover cap
        company = company_summary([together[row.id] for row, _ in rows] + scenario_losses, profile.company_cap(band))
        company["note"] = profile.company_note(band, company["capped_share"])
        from app.services.refresh import last_refresh   # imported here: refresh imports this module
        latest_job = last_refresh(db)
        assets = []
        threats = []
        for row, view in rows:
            flags = [flag for flag in json.loads(view["flags"]) if "event_id" in flag]
            for flag in flags:
                flag["newly_flagged"] = datetime.fromisoformat(flag["timestamp"]) >= fresh_after
            cves = [
                {
                    "cve_id": cve,
                    "epss": intel[cve].epss if cve in intel else None,
                    "cvss": intel[cve].cvss if cve in intel else None,
                    "cvss_version": intel[cve].cvss_version if cve in intel else None,
                    "kev": intel[cve].kev if cve in intel else False,
                    "crq_model": mlscore.score(cve),
                }
                for cve in asset_cves(row)
            ]
            assets.append({
                "id": row.id, "name": row.name, "asset_type": row.asset_type,
                "criticality_tier": row.criticality_tier, "internet_facing": row.internet_facing,
                "owner": row.owner, "source": row.source, "loss_low_inr": row.loss_low_inr,
                "loss_likely_inr": row.loss_likely_inr, "loss_high_inr": row.loss_high_inr,
                "loss_cap": cap, "loss_note": profile.loss_note(row.loss_high_inr, band),
                "loss_source": "default" if row.loss_likely_inr is None or is_default_loss(row, band) or is_default_loss(row) else "own",
                "software": [software_view(software) for software in row.software], "cves": cves,
                "ale": view["ale"], "ale_error": round(mc_error(yearly[row.id]), 2), "p50": view["p50"], "p95": view["p95"], "tef": view["tef"],
                "vulnerability": view["vulnerability"], "lef": view["lef"],
                "loss_exceedance_curve": json.loads(view["exceedance_curve"]), "flags": flags,
                "updated_at": view["updated_at"], "newly_flagged": any(flag["newly_flagged"] for flag in flags),
            })
            threats.extend({"asset_id": row.id, "asset_name": row.name, **flag} for flag in flags)
    threats.sort(key=lambda threat: threat["timestamp"], reverse=True)
    return {
        "company": org.name if org else "",
        "org_id": org_id,
        "data_mode": DATA_MODE,
        "turnover_band": band["turnover_band"], "profile": band, "loss_cap": cap,
        "aggregate_ale": round(sum(asset["ale"] for asset in assets), 2),
        "aggregate_ale_error": portfolio["ale_error"],   # S4-T5: ± from randomness (95%)
        "iterations": ITERATIONS,
        "aggregate_p50": portfolio["p50"],
        "aggregate_p95": portfolio["p95"],
        "portfolio_curve": portfolio["curve"],
        "scenarios": scenarios,
        "company_total": company,
        "shared": {"version": shared_model.SHARED_VERSION, "groups": groups,
                   "strength": shared_model.strengths(strength), "text": shared_model.describe(groups)},   # RISK-T4
        "crq_model": {"mode": mlscore.mode(), "used_in_lambda": mlscore.lambda_used()},
        "assets": assets,
        "threats": threats,
        "poll_status": poll_status,
        "feeds": feeds,
        "last_refresh": latest_job,
        "sequence": live_state["sequence"],
        "generated_at": utcnow(),
    }
