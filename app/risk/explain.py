"""'Explain this number' (S4-T7): for any ₹ figure on the dashboard, its inputs → formula → result,
plus data dates and assumptions. CRQ promise #3: every ₹ number can be explained.

explain(kind, ref, field) returns one explanation:
    {"title", "result", "result_text", "formula", "steps": [...], "inputs": [{"name", "value", "source"}],
     "data_dates": {...}, "assumptions": [...]}
Kinds: company (ale / p50 / p95), asset (ale / p95 / loss), scenario (ale / p95 / loss),
scenarios (ale / p95 = their total), snapshot (total / cve / other / tornado).
Live figures are read from the same dashboard data the page shows, so the panel and the page agree.
The AI never makes these numbers; this is plain Python reading the engine's own inputs.
"""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import ITERATIONS
from app.db.models import Assessment, Asset, CVEIntel, asset_cve_labels
from app.risk.convergence import format_inr, indian_digits
from app.risk.engine import SECONDARY_SHARE, pert_mean, severity_scale
from app import mlscore
from app.risk.lambda_rule import HEURISTIC_NOTE, asset_lambda
from app.risk.scenarios import DEFAULT_SOURCE as SCENARIO_SOURCE

FIELDS = {"company": ("ale", "p50", "p95"), "asset": ("ale", "p95", "loss"), "scenario": ("ale", "p95", "loss"),
          "scenarios": ("ale", "p95"), "snapshot": ("total", "cve", "other", "tornado")}
YEARS_TEXT = f"{ITERATIONS:,} simulated years"
PERCENTILE = {"p50": ("typical year (P50)", "half of the simulated years lose less than this"),
              "p95": ("bad year (P95)", "only 1 simulated year in 20 loses more than this")}
COMMON_ASSUMPTIONS = [
    "Figures are estimates for planning, not predictions.",
    "Shared incidents (RISK-T4): systems in the same group (same product, or reachable inside the network) are sometimes "
    "hit in the same year by one incident. Each system's own yearly chance and cost are unchanged; only company totals "
    "(P50, P95, the loss curve) feel it.",
]


class NotFound(Exception):
    pass


def money(value, error=None):
    return format_inr(value, error)


def rupees(value):
    """Whole rupees with Indian digit grouping: ₹2,10,038."""
    return f"₹{indian_digits(value)}"


def feed_dates(feeds):
    return {source: (feed.get("last_success_at") or "never downloaded") for source, feed in feeds.items()}


def explain(kind, ref, field, org_id):
    """S7-T2: only figures of this organisation; another org's asset or snapshot is "not found"."""
    if kind not in FIELDS or field not in FIELDS[kind]:
        raise NotFound(f"nothing to explain for {kind} / {field}")
    if kind == "snapshot":
        return explain_snapshot(ref, field, org_id)
    from app.services.assessment import dashboard_payload, engine, load_controls   # here: assessment imports the engine
    data = dashboard_payload(org_id)
    if kind == "company":
        return explain_company(data, field)
    if kind in ("scenario", "scenarios"):
        return explain_scenario(data, "total" if kind == "scenarios" else ref, field)
    asset = next((a for a in data["assets"] if a["id"] == ref), None)
    if asset is None:
        raise NotFound("asset not found")
    with Session(engine) as db:
        row = db.get(Asset, ref)
        intel = mlscore.for_lambda({r.cve_id: r for r in db.scalars(select(CVEIntel))})
        rate = asset_lambda(row, asset_cve_labels(row), intel, controls=load_controls(db, org_id).get("cve"))
        cve_dates = {cve: intel[cve].updated_at or "never" for cve in asset_cve_labels(row) if cve in intel}
    return explain_asset(data, asset, rate, cve_dates, field)


def explain_company(data, field):
    assets = sorted(data["assets"], key=lambda a: a["ale"], reverse=True)
    inputs = [{"name": a["name"], "value": money(a["ale"], a.get("ale_error")), "source": "this asset's expected loss per year (click it in the table to see how)"}
              for a in assets]
    dates = {"threat data (last successful download)": feed_dates(data["feeds"])}
    if field == "ale":
        return {
            "title": "Expected loss per year (whole company, software weaknesses)",
            "result": data["aggregate_ale"], "result_text": money(data["aggregate_ale"], data.get("aggregate_ale_error")),
            "formula": "Company expected loss = the sum of every asset's expected loss per year (averages add up).",
            "steps": [" + ".join(rupees(a["ale"]) for a in assets) + f" = {rupees(data['aggregate_ale'])}",
                      f"± {rupees(data.get('aggregate_ale_error') or 0)}: how much the average could wobble from randomness alone "
                      f"(95%, from {YEARS_TEXT}; 1.96 × standard deviation / √years)."],
            "inputs": inputs, "data_dates": dates,
            "assumptions": COMMON_ASSUMPTIONS + ["Only risk from software weaknesses (CVEs) is in this figure; phishing, ransomware and "
                                                 "the other non-CVE risks are shown separately."],
        }
    name, meaning = PERCENTILE[field]
    value = data[f"aggregate_{field}"]
    return {
        "title": f"Company {name}", "result": value, "result_text": rupees(value),
        "formula": f"Add up every asset's loss INSIDE each of the {YEARS_TEXT}, then read the "
                   f"{'50th' if field == 'p50' else '95th'} percentile of those company totals: {meaning}.",
        "steps": [f"{len(assets)} assets × {YEARS_TEXT} → {ITERATIONS:,} company yearly totals → percentile = {rupees(value)}",
                  "Percentiles can't simply be added across assets (a bad year for each asset rarely happens in the same year), "
                  "so CRQ adds the years first."] + (data.get("shared") or {}).get("text", []),
        "inputs": inputs, "data_dates": dates, "assumptions": COMMON_ASSUMPTIONS,
    }


def explain_asset(data, asset, rate, cve_dates, field):
    low, likely, high = asset["loss_low_inr"], asset["loss_likely_inr"], asset["loss_high_inr"]
    source = {"imported": "your CSV import", "manual": "typed in on the inventory screen",
              "self-reported": "your questionnaire answers (a best guess)"}.get(asset["source"], asset["source"])
    loss_inputs = [{"name": "Loss if hit (low · likely · high)",
                    "value": "no estimate yet" if likely is None else f"{rupees(low)} · {rupees(likely)} · {rupees(high)}",
                    "source": f"your estimate ({source})"}]
    cap = asset.get("loss_cap")
    if asset.get("loss_note"):
        loss_inputs.append({"name": "Note on the loss", "value": asset["loss_note"],
                            "source": "CRQ rule RISK-T2 (docs/v2_customer_rules.md section 2)"})
    dates = {"threat data (last successful download)": feed_dates(data["feeds"]), "CVE data last changed": cve_dates}
    if field == "loss":
        return {"title": f"{asset['name']}: loss if hit", "result": likely or 0,
                "result_text": loss_inputs[0]["value"],
                "formula": "Your own estimate, not calculated by CRQ: the cost of one serious incident on this asset (low, most likely, high).",
                "steps": ["CRQ uses it as the range for the cost of each successful attack (a PERT distribution: most results near "
                          "'likely', sometimes up to 'high').",
                          "Edit the asset in the inventory to change it."],
                "inputs": loss_inputs, "data_dates": {}, "assumptions": ["Leave all three empty if you don't know yet; the asset then counts ₹0 and is listed as missing data."]}
    cvss = [c["cvss"] for c in asset["cves"] if c["cvss"] is not None]
    scale = severity_scale(cvss)
    cve_inputs = [{"name": f"{c['cve_id']} ({next((x['label'] for x in rate['cves'] if x['cve_id'] == c['cve_id']), 'no data yet').replace('_', ' ')})",
                   "value": f"EPSS {c['epss'] if c['epss'] is not None else '?'} · CVSS {c['cvss'] if c['cvss'] is not None else 'unknown'} · {'in KEV' if c['kev'] else 'not in KEV'}",
                   "source": "FIRST EPSS, CISA KEV, NVD CVSS"} for c in asset["cves"]]
    rate_inputs = [{"name": f"λ step: {step['name']}", "value": f"× {step['value']:g}", "source": step["source"]} for step in rate["steps"]]
    inputs = loss_inputs + cve_inputs + rate_inputs + [
        {"name": "Severity scale", "value": f"{scale:g}", "source": "0.75 + highest CVSS / 20 (no CVSS known → 1.0); CRQ default"},
        {"name": "Secondary loss share (low · likely · high)", "value": " · ".join(f"{s:.0%}" for s in SECONDARY_SHARE),
         "source": "of the severity-scaled likely loss (fines, lost customers, clean-up); CRQ default"}]
    assumptions = COMMON_ASSUMPTIONS + [HEURISTIC_NOTE, f"λ rule version {rate['version']} (docs/lambda_rule.md)."]
    formula = ("Each simulated year: the asset is broken into at most once, with chance 1 - e^(-λ) (λ rule v2); a break-in costs "
               "primary (PERT of your loss range × severity scale) "
               f"+ secondary (PERT of {' / '.join(f'{s:.0%}' for s in SECONDARY_SHARE)} of the scaled likely loss)"
               + (f", cut at {rupees(cap)} (the turnover cap)." if cap is not None else "."))
    if likely is None:
        steps = ["No loss estimate yet, so every simulated year loses ₹0 (the data-quality panel lists it as missing)."]
    else:
        primary = pert_mean(low * scale, likely * scale, high * scale)
        secondary = pert_mean(*(likely * scale * s for s in SECONDARY_SHARE))
        average = primary + secondary if cap is None else min(primary + secondary, cap)
        chance = rate.get("probability", 0.0)
        steps = [rate["text"],
                 f"severity scale = 0.75 + {max(cvss, default=5.0):g} / 20 = {scale:g}",
                 f"average cost per break-in = primary {rupees(primary)} + secondary {rupees(secondary)} = {rupees(primary + secondary)}"
                 + (f", cut at the turnover cap {rupees(cap)}" if cap is not None and primary + secondary > cap else ""),
                 f"hand check: chance a year × average cost = {chance:.4g} × {rupees(average)} ≈ {rupees(chance * average)}"
                 + (" (roughly: the cap cuts single big incidents)" if cap is not None else "")]
    if field == "ale":
        steps.append(f"simulation (average of {YEARS_TEXT}) = {money(asset['ale'], asset.get('ale_error'))}; "
                     "it differs from the hand check only by random wobble (the ±)")
        return {"title": f"{asset['name']}: expected loss per year", "result": asset["ale"],
                "result_text": money(asset["ale"], asset.get("ale_error")),
                "formula": formula + f" Expected loss (ALE) = the average yearly loss over {YEARS_TEXT}.",
                "steps": steps, "inputs": inputs, "data_dates": dates, "assumptions": assumptions}
    steps.append(f"95th percentile of this asset's {YEARS_TEXT} = {rupees(asset['p95'])}")
    return {"title": f"{asset['name']}: bad year (P95)", "result": asset["p95"], "result_text": rupees(asset["p95"]),
            "formula": formula + " Bad year (P95) = only 1 simulated year in 20 loses more than this.",
            "steps": steps, "inputs": inputs, "data_dates": dates, "assumptions": assumptions}


def explain_scenario(data, key, field):
    scenarios = data["scenarios"]
    if key == "total":
        items = scenarios["items"]
        value = scenarios["total"][field]
        is_ale = field == "ale"
        return {"title": f"Risks that are not software bugs: {'expected loss per year' if is_ale else 'bad year (P95)'}",
                "result": value, "result_text": money(value, scenarios["total"].get("ale_error")) if is_ale else rupees(value),
                "formula": ("Sum of the five scenarios' expected losses." if is_ale else
                            f"Add the five scenarios' losses inside each of the {YEARS_TEXT}, then take the 95th percentile."),
                "steps": [" + ".join(rupees(i["ale"]) for i in items) + f" = {rupees(scenarios['total']['ale'])}"] if is_ale else
                         [f"95th percentile of {ITERATIONS:,} yearly totals = {rupees(value)}"],
                "inputs": [{"name": i["name"], "value": money(i["ale"], i.get("ale_error")), "source": "click it in the scenarios table"} for i in items],
                "data_dates": {}, "assumptions": COMMON_ASSUMPTIONS + ["Scenarios are independent of each other and of the CVE risk."]}
    item = next((i for i in scenarios["items"] if i["key"] == key), None)
    if item is None:
        raise NotFound("scenario not found")
    used_low, used_likely, used_high = item["loss_used"]
    inputs = [{"name": f"{name}", "value": f"{item['inputs'][f]['value']:g}" if f == "lambda" else rupees(item["inputs"][f]["value"]),
               "source": item["inputs"][f]["source"]}
              for f, name in (("lambda", "Times per year (λ) before controls"), ("loss_low", "Loss per incident: low"),
                              ("loss_likely", "Loss per incident: likely"), ("loss_high", "Loss per incident: high"))]
    inputs += [{"name": f"Control: {c['control'].replace('_', ' ')}", "value": f"× {c['factor']:g} on {'how often' if c['kind'] == 'lambda' else 'cost'}",
                "source": c["source"]} for c in item["controls"]]
    average = pert_mean(used_low, used_likely, used_high)
    steps = [f"λ used = {item['lambda']:g} per year" + (" (after controls)" if item["controls"] else ""),
             f"loss per incident used = {rupees(used_low)} · {rupees(used_likely)} · {rupees(used_high)}; "
             f"average = (low + 4 × likely + high) / 6 = {rupees(average)}",
             f"chance of at least one such incident this year = 1 − e^(−λ) = {item['probability'] * 100:.1f}% (at most once a year)",
             f"hand check: chance a year × average = {item['probability']:.4g} × {rupees(average)} ≈ {rupees(item['probability'] * average)}"
             + (" (before the turnover cap)" if scenarios.get("loss_cap") is not None else "")]
    common = {"inputs": inputs, "data_dates": {},
              "assumptions": COMMON_ASSUMPTIONS + [f"Default source: {SCENARIO_SOURCE}", item["why"].capitalize() + "."]}
    formula = ("Each simulated year: at most one incident, with chance 1 − e^(−λ); it costs PERT(low, likely, high)"
               + (f", cut at {rupees(scenarios['loss_cap'])} (half your yearly turnover)." if scenarios.get("loss_cap") is not None else "."))
    if field == "loss":
        return {"title": f"{item['name']}: loss per incident", "result": used_likely,
                "result_text": f"{rupees(used_low)} · {rupees(used_likely)} · {rupees(used_high)}",
                "formula": "Your value or the labelled default, times any control that lowers the cost per incident.",
                "steps": steps[1:2], **common}
    if field == "ale":
        return {"title": f"{item['name']}: expected loss per year", "result": item["ale"], "result_text": money(item["ale"], item.get("ale_error")),
                "formula": formula + f" Expected loss = average over {YEARS_TEXT}.",
                "steps": steps + [f"simulation = {money(item['ale'], item.get('ale_error'))} (differs from the hand check only by random wobble)"], **common}
    return {"title": f"{item['name']}: bad year (P95)", "result": item["p95"], "result_text": rupees(item["p95"]),
            "formula": formula + " Bad year (P95) = only 1 simulated year in 20 loses more.",
            "steps": steps + [f"95th percentile of {YEARS_TEXT} = {rupees(item['p95'])}"], **common}


def explain_snapshot(ref, field, org_id):
    from app.services.assessment import engine
    try:
        snapshot_id = int(ref)
    except ValueError as problem:
        raise NotFound("assessment not found") from problem
    with Session(engine) as db:
        row = db.get(Assessment, snapshot_id)
        if row is None or row.org_id != org_id:
            raise NotFound("assessment not found")
        results, dates = json.loads(row.results), json.loads(row.data_dates)
        about = [{"name": "Input fingerprint (SHA-256)", "value": row.input_hash, "source": "all inputs of this run"},
                 {"name": "Random seed · simulated years", "value": f"{row.seed} · {row.iterations:,}", "source": "chosen when saved"},
                 {"name": "Model version", "value": row.model_version, "source": "the rules that made it"},
                 {"name": "Saved", "value": row.created_at, "source": "frozen since then; never changed"}]
        title = f"Snapshot #{row.id}"
    assumptions = COMMON_ASSUMPTIONS + ["A snapshot never changes; re-check it with the Re-check button (same inputs + same seed = same numbers)."]
    total, cve, other = results["total"], results["cve"], results["scenarios"]["total"]
    if field == "tornado":
        analysis = results["sensitivity"]
        top = analysis["bars"][0]
        return {"title": f"{title}: which guess matters most", "result": analysis["base"], "result_text": rupees(analysis["base"]),
                "formula": f"{analysis['nudge']}; re-run the total each time with the same seed; sort by how far it moves.",
                "steps": [f"{bar['name']}: {rupees(bar['low'])} ({bar['low_label']}) to {rupees(bar['high'])} ({bar['high_label']})"
                          for bar in analysis["bars"][:5]] + [f"Top: {top['name']}. Better data there changes the answer most."],
                "inputs": about, "data_dates": dates, "assumptions": assumptions}
    if field == "cve":
        return {"title": f"{title}: CVE risk", "result": cve["ale"], "result_text": money(cve["ale"], cve.get("ale_error")),
                "formula": "Sum of every asset's expected loss in this snapshot.",
                "steps": [f"{a['name']}: {rupees(a['ale'])} ({a['lambda_text']})" for a in results["assets"] if a["ale"]][:12]
                         + [f"total = {rupees(cve['ale'])}"],
                "inputs": about, "data_dates": dates, "assumptions": assumptions}
    if field == "other":
        return {"title": f"{title}: risks that are not software bugs", "result": other["ale"], "result_text": money(other["ale"], other.get("ale_error")),
                "formula": "Sum of the five scenarios' expected losses in this snapshot.",
                "steps": [f"{i['name']}: λ {i['lambda']:g} × incidents → {rupees(i['ale'])}" for i in results["scenarios"]["items"]]
                         + [f"total = {rupees(other['ale'])}"],
                "inputs": about, "data_dates": dates, "assumptions": assumptions}
    return {"title": f"{title}: total expected loss per year", "result": total["ale"], "result_text": money(total["ale"], total.get("ale_error")),
            "formula": "Total = CVE risk + risks that are not software bugs.",
            "steps": [f"{rupees(cve['ale'])} + {rupees(other['ale'])} = {rupees(total['ale'])}",
                      f"± {rupees(total.get('ale_error') or 0)} from randomness (95%)"],
            "inputs": about, "data_dates": dates, "assumptions": assumptions}
