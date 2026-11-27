"""Assessments as frozen snapshots (S4-T4).

1. collect_inputs(db) gathers EVERY value a risk run uses into one plain JSON-able dict: assets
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
from app.clock import utcnow
from app.config import ITERATIONS
from app.db.models import Assessment, Asset, CVEIntel, FeedStatus, Finding, asset_cve_labels
from app.risk import controls as control_model
from app.risk import scenarios as scenario_model
from app.risk.engine import portfolio_summary, simulate_annual_losses, summarize_losses
from app.risk.lambda_rule import RULE_VERSION
from app.risk.settings import read_settings

ENGINE_VERSION = "crq-engine-v2"
MODEL_VERSION = f"{ENGINE_VERSION} ({RULE_VERSION}, {scenario_model.SCENARIO_VERSION}, {control_model.CONTROLS_VERSION})"
DEFAULT_SEED = 1
ALLOWED_ITERATIONS = (10_000, 100_000)


def collect_inputs(db):
    """Every input of a risk run as plain data (no database objects)."""
    assets, used = [], set()
    for asset in db.scalars(select(Asset).order_by(Asset.id)):
        labels = asset_cve_labels(asset)
        used |= set(labels)
        assets.append({
            "id": asset.id, "name": asset.name, "criticality_tier": asset.criticality_tier,
            "internet_facing": bool(asset.internet_facing),
            "loss_low_inr": asset.loss_low_inr, "loss_likely_inr": asset.loss_likely_inr, "loss_high_inr": asset.loss_high_inr,
            "lambda_override": asset.lambda_override, "lambda_override_reason": asset.lambda_override_reason,
            "cves": labels,
        })
    rows = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel).order_by(CVEIntel.cve_id))
                               if row.cve_id in used})
    intel = {cve: {"epss": row.epss, "cvss": row.cvss, "kev": bool(row.kev)} for cve, row in rows.items()}
    for cve, row in rows.items():   # S6-T7: recorded only when the optional λ input was on
        if getattr(row, "crq_model", None) is not None:
            intel[cve] |= {"raw_epss": row.raw_epss, "crq_model": row.crq_model}
    return {"assets": assets, "intel": intel,
            "scenarios": read_settings(db, scenario_model.PREFIX),
            "controls": read_settings(db, control_model.PREFIX)}


def data_dates(db):
    """How old the data behind a run is: each feed's last success, the newest CVE update and range data."""
    feeds = {row.source: row.last_success_at for row in db.scalars(select(FeedStatus))}
    return {"feeds": feeds, "cve_intel_updated": db.scalar(select(func.max(CVEIntel.updated_at))) or None,
            "findings_data_date": db.scalar(select(func.max(Finding.data_date))) or None}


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
    """All yearly losses of a run, from inputs alone: ({asset id: losses}, {asset id: λ explanation}, scenarios with losses)."""
    intel = {cve: SimpleNamespace(**values) for cve, values in inputs["intel"].items()}
    factors = control_model.control_factors(inputs["controls"])
    losses, lambdas = {}, {}
    for item in inputs["assets"]:
        info, annual = simulate_annual_losses(engine_asset(item), intel, controls=factors.get("cve"), seed=seed, iterations=iterations)
        losses[item["id"]], lambdas[item["id"]] = annual, info["lambda"]
    scenarios = scenario_model.scenario_results(inputs["scenarios"], factors, seed=seed, iterations=iterations, keep_losses=True)
    return losses, lambdas, scenarios


def run(inputs, seed=DEFAULT_SEED, iterations=ITERATIONS):
    """The results of a run: per asset, CVE total, scenarios, and everything together."""
    losses, lambdas, scenarios = simulate(inputs, seed, iterations)
    assets = []
    for item in inputs["assets"]:
        summary = summarize_losses(losses[item["id"]])
        assets.append({"id": item["id"], "name": item["name"], "ale": summary["ale"], "ale_error": summary["ale_error"], "p50": summary["p50"],
                       "p95": summary["p95"], "lambda": round(lambdas[item["id"]]["lef"], 6),
                       "lambda_text": lambdas[item["id"]]["text"]})
    cve = portfolio_summary(list(losses.values())) if losses else summarize_losses(np.zeros(iterations))
    cve["ale"] = round(sum(asset["ale"] for asset in assets), 2)
    scenario_losses = [item.pop("losses") for item in scenarios["items"]]
    everything = summarize_losses(np.sum(list(losses.values()) + scenario_losses, axis=0))
    return {"assets": assets, "cve": cve, "scenarios": scenarios,
            "total": {"ale": round(cve["ale"] + scenarios["total"]["ale"], 2), "ale_error": everything["ale_error"],
                      "p50": everything["p50"], "p95": everything["p95"]}}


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


def save_snapshot(db, seed=DEFAULT_SEED, iterations=ITERATIONS):
    """Run on the current inputs and store the result as a new, frozen assessment. Commits; returns it."""
    inputs = json.loads(json.dumps(collect_inputs(db)))   # exactly what is stored, so a re-run matches bit for bit
    results = run_full(inputs, seed, iterations)
    row = Assessment(created_at=utcnow(), input_hash=input_hash(inputs), seed=seed, iterations=iterations,
                     model_version=MODEL_VERSION, data_dates=json.dumps(data_dates(db)),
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


def list_snapshots(db, limit=50):
    return [snapshot_view(row) for row in db.scalars(select(Assessment).order_by(Assessment.id.desc()).limit(limit))]


def verify_snapshot(row):
    """Re-run a stored snapshot from its own inputs, seed and iterations; True when every number matches."""
    rerun = run_full(json.loads(row.inputs), row.seed, row.iterations)
    return json.loads(json.dumps(rerun)) == json.loads(row.results)
