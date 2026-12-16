"""Assessments as frozen snapshots (S4-T4).

1. collect_inputs(db, org_id) gathers EVERY value a risk run uses into one plain JSON-able dict: assets
   (tier, exposure, ₹ loss range, λ override, counted CVEs with their labels), the threat data of
   those CVEs, the scenario choices and the control answers and factors.
2. input_hash = SHA-256 of that dict (sorted keys): same inputs → same fingerprint.
3. run(inputs, seed, iterations) computes the results from the inputs ALONE (never from the live
   database), so a stored snapshot can be re-run later and must give exactly the same numbers.
4. save_snapshot stores inputs, hash, seed, iterations, model version, data dates and results as a
   new row. Rows are never changed or deleted (app guard + database triggers, migration 0011).
"""
import hashlib
import json
from types import SimpleNamespace

import numpy as np
from sqlalchemy import func, select

from app import mlscore
from app.customer import profile
from app.clock import utcnow
from app.config import ITERATIONS
from app.db.models import Assessment, Asset, CVEIntel, FeedStatus, Finding, asset_cve_labels
from app.risk import controls as control_model
from app.risk import scenarios as scenario_model
from app.risk import shared as shared_model
from app.risk.engine import company_summary, portfolio_summary, simulate_asset_parts, summarize_losses
from app.risk.lambda_rule import RULE_VERSION, is_dos_only, version_needed
from app.risk.settings import read_settings

ENGINE_VERSION = "crq-engine-v5"   # v3 (RISK-T2): at most once a year, turnover cap; v4 (RISK-T4): shared incidents
MODEL_VERSION = (f"{ENGINE_VERSION} ({RULE_VERSION}, {scenario_model.SCENARIO_VERSION}, {control_model.CONTROLS_VERSION}, "
                 f"{shared_model.SHARED_VERSION})")
DEFAULT_SEED = 1
ALLOWED_ITERATIONS = (10_000, 100_000)


def collect_inputs(db, org_id):
    """Every input of one organisation's risk run as plain data (no database objects)."""
    assets, used, profiles = [], set(), []
    for asset in db.scalars(select(Asset).where(Asset.org_id == org_id).order_by(Asset.id)):
        profiles.append(shared_model.asset_profile(asset))
        labels = asset_cve_labels(asset)
        used |= set(labels)
        assets.append({
            "id": asset.id, "name": asset.name, "criticality_tier": asset.criticality_tier,
            "internet_facing": bool(asset.internet_facing),
            "loss_low_inr": asset.loss_low_inr, "loss_likely_inr": asset.loss_likely_inr, "loss_high_inr": asset.loss_high_inr,
            "lambda_override": asset.lambda_override, "lambda_override_reason": asset.lambda_override_reason,
            "cves": labels,
        } | ({"version_needed": needed} if (needed := version_needed(asset)) else {}))
    rows = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel).order_by(CVEIntel.cve_id))
                               if row.cve_id in used})
    intel = {cve: {"epss": row.epss, "cvss": row.cvss, "kev": bool(row.kev)} | ({"dos_only": True} if is_dos_only(row) else {})
             for cve, row in rows.items()}
    for cve, row in rows.items():   # S6-T7: recorded only when the optional λ input was on
        if getattr(row, "crq_model", None) is not None:
            intel[cve] |= {"raw_epss": row.raw_epss, "crq_model": row.crq_model}
    return {"assets": assets, "intel": intel,
            "scenarios": read_settings(db, org_id, scenario_model.PREFIX),
            "controls": read_settings(db, org_id, control_model.PREFIX),
            "profile": profile.org_profile(db, org_id),   # RISK-T2: the turnover cap; R1-B: exact turnover, sector, people
            "scenario_scale": scenario_model.org_scale(db, org_id),
            "scenarios_counted": scenario_model.counted(db, org_id),   # real data only: no assumed business values   # R1-B: the scenarios scaled to this business
            "shared": shared_inputs(db, org_id, profiles)}   # RISK-T4: shared-incident groups


def shared_inputs(db, org_id, profiles):
    """RISK-T4: the owner's group strengths and the shared groups built from them (stored with the run)."""
    stored = read_settings(db, org_id, shared_model.PREFIX).get(shared_model.SETTING_KEY, {})
    return {"version": shared_model.SHARED_VERSION, "strength": stored, "groups": shared_model.build_groups(profiles, stored)}


def inputs_groups(inputs):
    """The shared groups of a run (none for runs saved before RISK-T4: their assets were independent)."""
    return (inputs.get("shared") or {}).get("groups", [])


def inputs_loss_cap(inputs):
    """The turnover cap of a run's inputs (None for runs saved before RISK-T2, which had no profile)."""
    return profile.loss_cap(inputs.get("profile") or {})


def inputs_company_cap(inputs):
    """RISK-T3: the company-wide cap of a run's inputs (None without a turnover band)."""
    return profile.company_cap(inputs.get("profile") or {})


def data_dates(db, org_id):
    """How old the data behind a run is: each feed's last success, the newest CVE update and range data."""
    feeds = {row.source: row.last_success_at for row in db.scalars(select(FeedStatus))}
    newest_finding = select(func.max(Finding.data_date)).join(Asset, Asset.id == Finding.asset_id).where(Asset.org_id == org_id)
    return {"feeds": feeds, "cve_intel_updated": db.scalar(select(func.max(CVEIntel.updated_at))) or None,
            "findings_data_date": db.scalar(newest_finding) or None}


def input_hash(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def engine_asset(item):
    """An asset object the engine understands, rebuilt from snapshot inputs (labels kept exactly)."""
    counted = [SimpleNamespace(software_id=0, cve_id=cve, label=label)
               for cve, label in item["cves"].items() if label != "hand-typed"]
    typed = [cve for cve, label in item["cves"].items() if label == "hand-typed"]
    return SimpleNamespace(**{k: v for k, v in item.items() if k != "cves"},
                           findings=counted, software=[SimpleNamespace(id=1, cve_list=typed)])


def simulate(inputs, seed=DEFAULT_SEED, iterations=ITERATIONS):
    """All yearly losses of a run, from inputs alone: ({asset id: losses}, {asset id: λ explanation}, scenarios with
    losses, {member: yearly losses with shared incidents}). The first are each asset on its own (its own numbers);
    the last line the years up across the company (RISK-T4) and feed only the company totals."""
    intel = {cve: SimpleNamespace(**values) for cve, values in inputs["intel"].items()}
    factors = control_model.control_factors(inputs["controls"])
    losses, lambdas, parts = {}, {}, {}
    cap = inputs_loss_cap(inputs)
    for item in inputs["assets"]:
        info, cost, rolls = simulate_asset_parts(engine_asset(item), intel, controls=factors.get("cve"), seed=seed,
                                                 iterations=iterations, loss_cap=cap)
        losses[item["id"]], lambdas[item["id"]] = (rolls < info["probability"]) * cost, info["lambda"]
        parts[item["id"]] = (info["probability"], cost, rolls)
    scenarios = scenario_model.scenario_results(inputs["scenarios"], factors, seed=seed, iterations=iterations, keep_losses=True,
                                                loss_cap=cap, scale=scenario_model.scale_of(inputs),
                                                include=bool(scenario_model.counted_keys(inputs)))
    for item in scenarios["items"]:
        parts[shared_model.scenario_member(item["key"])] = item.pop("parts")
    together = shared_model.combine(parts, inputs_groups(inputs), seed, iterations)
    return losses, lambdas, scenarios, together


def run(inputs, seed=DEFAULT_SEED, iterations=ITERATIONS):
    """The results of a run: per asset, CVE total, scenarios, and everything together."""
    losses, lambdas, scenarios, together = simulate(inputs, seed, iterations)
    assets = []
    for item in inputs["assets"]:
        summary = summarize_losses(losses[item["id"]])
        assets.append({"id": item["id"], "name": item["name"], "ale": summary["ale"], "ale_error": summary["ale_error"], "p50": summary["p50"],
                       "p95": summary["p95"], "lambda": round(lambdas[item["id"]]["lef"], 6),
                       "lambda_text": lambdas[item["id"]]["text"]})
    asset_years = [together[item["id"]] for item in inputs["assets"]]   # RISK-T4: shared incidents line up the years
    cve = portfolio_summary(asset_years) if asset_years else summarize_losses(np.zeros(iterations))
    cve["ale"] = round(sum(asset["ale"] for asset in assets), 2)
    for item in scenarios["items"]:
        item.pop("losses")
    scenario_losses = [together[shared_model.scenario_member(item["key"])] for item in scenarios["items"]]
    company_cap = inputs_company_cap(inputs)
    everything = company_summary(asset_years + scenario_losses, company_cap)
    total = {"ale": round(cve["ale"] + scenarios["total"]["ale"], 2) if company_cap is None else everything["ale"],
             "ale_error": everything["ale_error"], "p50": everything["p50"], "p95": everything["p95"]}
    if company_cap is not None:   # RISK-T3: the company-wide cap (only in runs with a turnover band)
        total |= {"company_cap": company_cap, "capped_share": everything["capped_share"], "uncapped_ale": everything["uncapped_ale"]}
    return {"assets": assets, "cve": cve, "scenarios": scenarios, "total": total}


def run_full(inputs, seed=DEFAULT_SEED, iterations=ITERATIONS):
    """run() plus the tornado chart (S4-T6), so every snapshot has its sensitivity analysis."""
    from app.risk.sensitivity import tornado   # here: sensitivity imports this module
    return {**run(inputs, seed, iterations), "sensitivity": tornado(inputs, seed, iterations)}


def check_options(seed, iterations):
    errors = []
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**31:
        errors.append("seed must be a whole number from 0 to 2147483647")
    if iterations not in ALLOWED_ITERATIONS:
        errors.append(f"iterations must be one of {', '.join(f'{n:,}' for n in ALLOWED_ITERATIONS)}")
    return errors


def save_snapshot(db, org_id, seed=DEFAULT_SEED, iterations=ITERATIONS):
    """Run on one org's current inputs and store the result as a new, frozen assessment of that org. Commits; returns it."""
    inputs = json.loads(json.dumps(collect_inputs(db, org_id)))   # exactly what is stored, so a re-run matches bit for bit
    results = run_full(inputs, seed, iterations)
    row = Assessment(org_id=org_id, created_at=utcnow(), input_hash=input_hash(inputs), seed=seed, iterations=iterations,
                     model_version=MODEL_VERSION, data_dates=json.dumps(data_dates(db, org_id)),
                     inputs=json.dumps(inputs, sort_keys=True), results=json.dumps(results))
    db.add(row)
    db.commit()
    return snapshot_view(row, full=True)


def snapshot_view(row, full=False):
    results = json.loads(row.results)
    view = {"id": row.id, "created_at": row.created_at, "input_hash": row.input_hash, "seed": row.seed,
            "iterations": row.iterations, "model_version": row.model_version, "data_dates": json.loads(row.data_dates),
            "total": results["total"], "cve": {k: results["cve"][k] for k in ("ale", "p50", "p95")},
            "scenarios_total": results["scenarios"]["total"], "sensitivity": results.get("sensitivity")}
    if full:
        view["results"] = results
        view["inputs"] = json.loads(row.inputs)
    return view


def list_snapshots(db, org_id, limit=50):
    query = select(Assessment).where(Assessment.org_id == org_id).order_by(Assessment.id.desc()).limit(limit)
    return [snapshot_view(row) for row in db.scalars(query)]


def get_snapshot(db, org_id, assessment_id):
    """One snapshot of this org, or None (another org's snapshot is "not found", never shown)."""
    return db.scalar(select(Assessment).where(Assessment.id == assessment_id, Assessment.org_id == org_id))


def verify_snapshot(row):
    """Re-run a stored snapshot from its own inputs, seed and iterations; True when every number matches."""
    rerun = run_full(json.loads(row.inputs), row.seed, row.iterations)
    return json.loads(json.dumps(rerun)) == json.loads(row.results)
