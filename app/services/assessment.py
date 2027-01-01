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
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np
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
from app.customer.business import is_default_loss, size_of
from app.intel import impact
from app.intel.feeds import collect_live_intel
from app.intel.findings import build_findings
from app.risk import shared as shared_model
from app.risk.engine import company_ale, company_summary, mc_error, portfolio_summary, quantify_risk, simulate_asset_parts
from app.risk.controls import PREFIX as CONTROLS_PREFIX, control_factors
from app.risk.scenarios import PREFIX as SCENARIO_PREFIX, counted, org_scale, scenario_results
from app.risk.settings import read_settings
from app.state import demo_overlay, live_state, poll_status

log = logging.getLogger(LOGGER_NAME)

# Values the demo simulation may replace on screen (never in the database).
SIMULATED_FIELDS = ("ale", "p50", "p95", "tef", "vulnerability", "lef", "exceedance_curve", "flags", "updated_at")


FEED_SOURCES = ("epss", "kev", "nvd")


def record_feed_status(db, errors, now, nvd_requests, missing=()):
    """Save, per source, when we tried, whether it worked, and (only on success) the new data date.
    fix-8: when some weaknesses still have no NVD score, NVD's error starts with how many are not loaded yet
    (shown as "partial — some weaknesses not loaded yet")."""
    for source in FEED_SOURCES:
        row = db.get(FeedStatus, source) or FeedStatus(source=source)
        problems = errors.get(source, [])
        row.attempted_at = now
        if not problems:
            row.status, row.last_success_at, row.error = "ok", now, None
        else:
            row.status = "partial" if source == "nvd" and len(problems) < nvd_requests else "failed"
            lead = [f"{len(missing)} weakness(es) not loaded yet"] if source == "nvd" and missing else []
            row.error = "; ".join(lead + problems)[:2000]
        db.add(row)


def refresh_risk():
    """Download threat data, store what arrived, recalculate every asset. Returns the error messages.

    A value is only replaced, and a CVE's updated_at only moves, when new data really arrived
    for it; failed sources keep their old values and their old success time (R05, fixed in S1-T9).
    """
    from app.intel import scores
    with Session(engine) as db:
        assets = db.scalars(select(Asset)).all()
        cve_ids = sorted({cve for asset in assets for cve in asset_cves(asset)})
        scores.apply_saved(db, cve_ids)   # C3: CVSS from the product lists just downloaded, not one NVD question per problem
        known = set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.cvss.is_not(None))))
        epss, kev, cvss, errors = collect_live_intel(cve_ids, known)
        now = utcnow()
        for cve in cve_ids:
            record = db.get(CVEIntel, cve) or CVEIntel(cve_id=cve, epss=0.0, kev=False, kev_date_added="", updated_at="")
            received = False
            if epss is not None:   # asked for every CVE: one FIRST has no score for is answered too
                record.epss_at = now
                if cve in epss:
                    record.epss, received = epss[cve], True
            if kev is not None:
                record.kev, record.kev_date_added, received = cve in kev, kev.get(cve, ""), True
            if cve in cvss:
                (record.cvss, record.cvss_version), received = cvss[cve], True
                record.dos_only = impact.dos_only(cve)   # deep test: DoS-only CVEs are downtime, not a break-in
            if received:
                record.updated_at = now
            db.add(record)
        db.flush()
        # fix-8: weaknesses still without an NVD score are said honestly: "partial — some weaknesses not loaded yet"
        missing = [cve for cve in cve_ids if (db.get(CVEIntel, cve) is None or db.get(CVEIntel, cve).cvss is None)
                   and cve not in cvss and errors.get("nvd")]
        record_feed_status(db, errors, now, len(cve_ids), missing)
        db.commit()
        recalculate_risk(db, now)
    return [message for source in FEED_SOURCES for message in errors.get(source, [])]


# merge-habits: the engine's random years no longer change with protections or the DoS share; stored figures made
# before that are recalculated once at start-up, so the Dashboard and the Action Plan lines agree from the first click
ENGINE_SEEDS = "4"   # 3: mark-done-confirm-version cleared unconfirmed fixes (0023); 4: trust-results (0024), all re-checked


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


def record_attacked_now(db, now, org_id=None):
    """Deep test: "Act today" alerts for every actively attacked system (app.services.alerts.attacked_now_alerts)."""
    from app.services import alerts, audit
    created = alerts.attacked_now_alerts(db, now, org_id)
    db.commit()
    for alert in created:
        audit.record(alerts.SYSTEM, "alert.create", alert.cve_id,
                     {"kind": alerts.KIND_KEV, "assets": [a["name"] for a in json.loads(alert.detail)["assets"]]}, org_id=alert.org_id)
    record_certin_alerts(db, org_id)


def record_certin_alerts(db, org_id=None):
    """CERT-In "Act today" alerts from the notes already stored (no download), so a system added after the nightly
    run is matched at once (app.intel.certin). A problem here never stops the recalculation."""
    from app.intel import certin
    from app.services import alerts, audit
    try:
        created = certin.create_alerts(db, org_ids=None if org_id is None else [org_id])
        db.commit()
    except Exception:   # noqa: BLE001  CERT-In is extra: the ₹ figures and other alerts must still work
        db.rollback()
        log.exception("CERT-In matching failed")
        return
    for alert in created:
        audit.record(alerts.SYSTEM, "alert.create", alert.cve_id,
                     {"kind": certin.KIND, "assets": [a["name"] for a in json.loads(alert.detail)["assets"]]}, org_id=alert.org_id)


_org_locks = defaultdict(threading.RLock)


def org_lock(org_id):
    """Held while one business is recalculated. Removing a system takes it too (app.inventory.removal)."""
    return _org_locks[org_id]


def recalculate_risk(db, now=None, org_id=None):
    """Recalculate from the threat data already stored (no download), then commit. org_id: only this business (C4: a
    save in one business never recalculates, or waits for, the others); None = every business, one after the other.

    Used after a refresh and after inventory changes (S2), so new or edited assets get numbers at once.
    Findings are brought up to date first (S3-T6), so an edited version changes its labels at once too.
    S7-T2: each asset uses the controls of its own organisation.
    C4: the matching and the simulation run while nothing is locked; each result is then written in one short transaction.
    """
    now = now or utcnow()
    db.commit()   # what the caller just saved is saved, and is not kept locked while we calculate
    from app.intel import lookup, scores   # R1-A: saved NVD copies for new products now; NVD itself in the background
    lookup.prepare(db, org_id)
    for number in [org_id] if org_id is not None else db.scalars(select(Asset.org_id).distinct().order_by(Asset.org_id)).all():
        with _org_locks[number]:
            _recalculate_org(db, number, now)
    record_attacked_now(db, now, org_id)
    scores.start(db)   # C3: attack scores for newly found problems, in the background


def _recalculate_org(db, org_id, now):
    build_findings(db, org_id)   # S3-T6: labels from the stored ranges first; the risk then counts affected/possibly
    mark_dos_only(db)
    db.commit()
    intel = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel)).all()})
    controls = load_controls(db, org_id).get("cve")
    cap = profile.loss_cap(profile.org_profile(db, org_id))   # RISK-T2: the turnover cap; R1-B exact turnover
    assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()
    results = [(asset, quantify_risk(asset, intel, controls=controls, loss_cap=cap)) for asset in assets]
    for asset, result in results:   # from here on only writing
        asset.ale, asset.p50, asset.p95 = result["ale"], result["p50"], result["p95"]
        asset.tef, asset.vulnerability, asset.lef = result["tef"], result["vulnerability"], result["lef"]
        asset.exceedance_curve = json.dumps(result["curve"])
        asset.flags, asset.updated_at = "[]", now
    db.commit()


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
    factors, cost, rolls = simulate_asset_parts(row, intel, simulated.get("risk_multiplier", 1.0), controls, loss_cap=loss_cap,
                                                explain=False)
    return factors["probability"], cost * simulated.get("scale", 1.0), rolls


def shared_groups(db, org_id, rows):
    """RISK-T4: the shared-incident groups of this org's assets, with the owner's strengths."""
    stored = read_settings(db, org_id, shared_model.PREFIX).get(shared_model.SETTING_KEY, {})
    return shared_model.build_groups([shared_model.asset_profile(row) for row in rows], stored), stored


class _WithFixed:
    """fix-8: an asset as it would be with more CVEs marked fixed (nothing is changed or saved)."""

    def __init__(self, row, fixed):
        self._row = row
        self.fixed_cves = json.dumps(sorted(row.fixed_list | set(fixed)))

    def __getattr__(self, name):
        return getattr(self._row, name)


def expected_loss_with(db, org_id, answers=None, fixed=None):
    """merge-habits: the Dashboard's "Expected loss this year" for this org, worked out exactly as the Dashboard does
    (stored asset figures = quantify_risk, scenarios, shared incidents, turnover cap), but with some protection
    answers changed ({control: True/False}) without saving them. The engine's random years follow its inputs, so
    this is the very figure the Dashboard shows after those answers are saved: an Action Plan line built from it
    can never contradict the Dashboard. fix-8: fixed = {asset id: CVEs} marked fixed as well ("Mark done")."""
    return expected_losses(db, org_id, [{"answers": answers or {}, "fixed": fixed or {}}])[0]


def expected_losses(db, org_id, variants):
    """expected_loss_with for many variants ({"answers": {...}, "fixed": {asset id: CVEs}}) at once: the systems that
    a variant does not touch are simulated only once (an Action Plan has one variant per task)."""
    return LossModel(db, org_id).losses(variants)


class LossModel:
    """The Dashboard's "Expected loss this year" for one organisation under many "what if" variants. One object can be
    asked several times while building one answer: what it has already simulated is not simulated again. It is never
    kept between requests."""

    def __init__(self, db, org_id, assets=None):
        self.rows = db.scalars(select(Asset).where(Asset.org_id == org_id)).all() if assets is None else assets
        if not self.rows:
            return
        self.stored = read_settings(db, org_id, CONTROLS_PREFIX)
        intel = {row.cve_id: row for row in db.scalars(select(CVEIntel)).all()}
        intel.update(demo_overlay["intel"])
        band = profile.org_profile(db, org_id)
        self.cap = profile.loss_cap(band)
        self.company_cap = profile.company_cap(band)
        self.intel = mlscore.for_lambda(intel)
        self.groups = shared_groups(db, org_id, self.rows)[0] if self.company_cap is not None else None
        self.scenario_inputs = (read_settings(db, org_id, SCENARIO_PREFIX), org_scale(db, org_id, self.rows), counted(db, org_id))
        self._by_controls = {}
        self._shared = None

    def _parts(self, row, controls):
        return asset_parts(row, self.intel, controls.get("cve"), self.cap)

    def _base(self, answers):
        """Every system and scenario with these protection answers."""
        key = json.dumps(answers, sort_keys=True)
        if key not in self._by_controls:
            controls = control_factors({**self.stored, "answers": {**self.stored.get("answers", {}), **answers}})
            parts = {row.id: self._parts(row, controls) for row in self.rows}
            scenarios = scenario_results(self.scenario_inputs[0], controls, keep_losses=True, loss_cap=self.cap,
                                         scale=self.scenario_inputs[1], include=self.scenario_inputs[2])
            extra = {}
            for item in scenarios["items"]:
                item.pop("losses")
                extra[shared_model.scenario_member(item["key"])] = item.pop("parts")
            if self.company_cap is None:
                own = {key: self._ale(part) for key, part in parts.items()}
            else:
                if self._shared is None:   # the years a shared incident decides, and its roll: the same for every variant
                    nobody = {key: np.full(len(part[2]), -1.0) for key, part in {**parts, **extra}.items()}
                    self._shared = shared_model.shared_uniforms(nobody, self.groups)
                own = {key: self._years(key, part) for key, part in {**parts, **extra}.items()}
            self._by_controls[key] = (controls, scenarios["total"]["ale"], own)
        return self._by_controls[key]

    @staticmethod
    def _ale(part):
        """One system's own average yearly loss (the "ale" of summarize_losses, without the percentiles)."""
        chance, cost, rolls = part
        return round(float(((rolls < chance) * cost).mean()), 2)

    def _years(self, key, part):
        """One system's (or scenario's) yearly losses with the shared incidents, as shared_model.combine gives them."""
        chance, cost, rolls = part
        shared = self._shared[key]
        return (np.where(shared < 0, rolls, shared) < chance) * cost

    def losses(self, variants):
        if not self.rows:   # an empty account shows ₹0 (as the Dashboard)
            return [0.0 for _ in variants]
        return [self._loss(variant) for variant in variants]

    def _loss(self, variant):
        controls, scenario_ale, own = self._base(variant.get("answers") or {})
        fixed = variant.get("fixed") or {}
        changed = {row.id: self._parts(_WithFixed(row, fixed[row.id]), controls) for row in self.rows if fixed.get(row.id)}
        if self.company_cap is None:   # as app.customer.summary: no cap = the sum of the two parts
            total = sum({**own, **{key: self._ale(part) for key, part in changed.items()}}.values())
            return round(round(total, 2) + scenario_ale, 2)
        years = {**own, **{key: self._years(key, part) for key, part in changed.items()}}
        return company_ale(list(years.values()), self.company_cap)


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
                                     loss_cap=cap, scale=org_scale(db, org_id, [row for row, _ in rows]),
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
                "loss_source": "default" if row.loss_likely_inr is None or is_default_loss(row, band) or is_default_loss(row)
                else "default" if size_of({"loss_likely_inr": row.loss_likely_inr, "loss_low_inr": row.loss_low_inr}, band) != "custom" else "own",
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
