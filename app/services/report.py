"""The print-ready report (S7-T4): one page to print or save as PDF from the browser.

report_data(org_id, budget) gathers, for ONE organisation:
- summary: total expected loss per year (software weaknesses + other risks), bad year, the split;
- top risks: assets, findings and non-CVE scenarios with the biggest expected loss;
- fix plan: the budget planner's best set (S7-T3), when fix options and a budget are given;
- NOT ASSESSED: everything CRQ could not check or that is missing (honesty beats a pretty report);
- assumptions: every default and rule of thumb behind the numbers, labelled with its source;
- data dates: how old the threat data is, and the latest frozen snapshot.
Every ₹ comes from the same dashboard data the screen shows (each one has "Explain this number").
render_html() turns it into plain HTML (every value escaped), styled for A4 by static/css/report.css.
"""
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import mlscore
from app.clock import utcnow
from app.config import ITERATIONS
from app.db.models import Assessment, Asset
from app.customer.summary import figure_state
from app.intel.findings import list_findings
from app.inventory.quality import inventory_quality
from app.risk import controls as control_model
from app.risk import planner
from app.risk.engine import SECONDARY_SHARE
from app.risk.explain import money, rupees
from app.risk.lambda_rule import HEURISTIC_NOTE, RULE_VERSION
from app.risk.scenarios import DEFAULT_SOURCE as SCENARIO_SOURCE
from app.risk.settings import read_settings
from app.risk.snapshot import collect_inputs

TOP = 5
# Risks CRQ does not model at all (written down so a reader never assumes they were checked).
NOT_MODELLED = [
    "Insider threats (a staff member misusing access on purpose).",
    "Physical events: theft of devices, fire, flood, power cuts.",
    "Outages of cloud providers or internet links that are not caused by an attack.",
    "Weaknesses with no CVE number yet (zero-days) and custom software CRQ can't recognise.",
    "Fines and legal costs beyond the 'secondary loss' share included in each estimate.",
]


def report_data(org_id, budget=None, prepared_by=None, language="en"):
    from app.services.assessment import dashboard_payload, engine   # here: assessment imports the engine
    data = dashboard_payload(org_id)
    with Session(engine) as db:
        quality = inventory_quality(db, org_id)
        findings = list_findings(db, org_id, include_not_affected=False)
        stored_controls = read_settings(db, org_id, control_model.PREFIX)
        options = read_settings(db, org_id, "planner:").get("options", [])
        inputs = collect_inputs(db, org_id)
        figure = figure_state(db, org_id, data)
        not_checked = _not_checked(db, org_id)
        latest = db.scalars(select(Assessment).where(Assessment.org_id == org_id).order_by(Assessment.id.desc()).limit(1)).first()
        latest = {"id": latest.id, "created_at": latest.created_at, "input_hash": latest.input_hash} if latest else None

    scenarios = data["scenarios"]
    total = round(data["aggregate_ale"] + scenarios["total"]["ale"], 2)
    summary = {"total_ale": total, "cve_ale": data["aggregate_ale"], "cve_ale_error": data.get("aggregate_ale_error"),
               "cve_p95": data["aggregate_p95"], "other_ale": scenarios["total"]["ale"], "other_p95": scenarios["total"]["p95"],
               "assets": len(data["assets"]), "iterations": ITERATIONS,
               "cves_counted": len({c["cve_id"] for a in data["assets"] for c in a["cves"]})}

    top_assets = [{"name": a["name"], "ale": a["ale"], "ale_error": a.get("ale_error"), "p95": a["p95"],
                   "cves": [c["cve_id"] for c in sorted(a["cves"], key=lambda c: (not c["kev"], -(c["epss"] or 0), c["cve_id"]))], "kev": any(c["kev"] for c in a["cves"])}
                  for a in sorted(data["assets"], key=lambda a: a["ale"], reverse=True)[:TOP] if a["ale"] > 0]
    counted = [f for f in findings if f["label"] in ("affected", "possibly_affected")]
    top_findings = [{"asset": f["asset_name"], "software": f["software"], "cve_id": f["cve_id"], "label": f["label"],
                     "lambda_text": f["evidence"].get("lambda", {}).get("text", "")} for f in counted[:TOP]]
    top_scenarios = sorted(({"name": i["name"], "ale": i["ale"], "uses_defaults": i["uses_defaults"]} for i in scenarios["items"]),
                           key=lambda s: s["ale"], reverse=True)

    plan = None
    if options and budget is not None:
        clean, _ = planner.check_options([{**o, "fixes": [f for f in o["fixes"] if any(
            a["id"] == f["asset_id"] and f["cve_id"] in a["cves"] for a in inputs["assets"])]} for o in options], inputs)
        if clean:
            plan = planner.plan(inputs, clean, budget)

    unknown = [f for f in findings if f["label"] == "unknown"]
    answers = stored_controls.get("answers", {})
    not_assessed = {
        "unknown_findings": [{"asset": f["asset_name"], "software": f["software"], "cve_id": f["cve_id"],
                              "reason": f["evidence"]["reason"]} for f in unknown],
        "software_not_checked": not_checked,
        "assets_without_loss_estimate": quality["assets_without_loss_estimate"],
        "assets_without_software": quality["assets_without_software"],
        "software_without_version": quality["software_without_version"],
        "self_reported_assets": quality["self_reported_assets"],
        "todo": quality["todo"], "todo_total": quality["todo_total"],
        "controls_answered_no": [spec["question"] for key, spec in control_model.CONTROLS.items() if not answers.get(key)],
        "stale_feeds": [source for source, feed in data["feeds"].items() if feed["status"] != "ok"],
        "not_modelled": NOT_MODELLED,
    }
    assumptions = [
        f"Figures are estimates for planning, not predictions: averages over {ITERATIONS:,} simulated years (Monte Carlo).",
        f"How often an asset is successfully attacked (λ) follows the written λ rule {RULE_VERSION}. {HEURISTIC_NOTE}",
        "Loss if hit (low · likely · high) is your own estimate per asset; CRQ adds a secondary loss of "
        + " / ".join(f"{s:.0%}" for s in SECONDARY_SHARE) + " (fines, lost customers, clean-up; CRQ default).",
        f"Risks that are not software bugs use labelled defaults unless you changed them: {SCENARIO_SOURCE}",
        f"Control reduction factors: {control_model.DEFAULT_SOURCE}",
        "Assets and risks are treated as independent: one bad year doesn't make another more likely.",
        "\"Unknown\" is never counted as safe; it is listed under \"Not assessed\".",
        "The CRQ machine-learning score is shown next to EPSS for information only"
        + (" and is switched ON as a λ input (CRQ_ML_MODEL=lambda)." if mlscore.lambda_used() else "; it does not change any ₹ figure."),
    ]
    # S8-T3: the top weaknesses in plain words (saved local-AI text, else the template; never waits for the AI)
    from app.ai import explainer
    plain = []
    for asset in sorted(data["assets"], key=lambda a: a["ale"], reverse=True):
        for cve in asset["cves"]:
            if len(plain) < TOP and asset["ale"] > 0:
                said = explainer.explain(org_id, asset["id"], cve["cve_id"], language, generate=False, data=data)
                plain.append({"asset": asset["name"], "cve_id": cve["cve_id"], "text": said["text"], "by": said["source_text"]})
    dates = {"generated_at": utcnow(), "feeds": {s: (f["last_success_at"] or "never downloaded") for s, f in data["feeds"].items()},
             "last_refresh": (data["last_refresh"] or {}).get("finished_at"), "latest_snapshot": latest,
             "certin": _certin_line()}
    return {"org": data["company"], "figure": figure, "prepared_by": prepared_by, "data_mode": data["data_mode"], "summary": summary,
            "top_assets": top_assets, "top_findings": top_findings, "plain_words": plain, "top_scenarios": top_scenarios,
            "fix_options": len(options), "budget": budget, "plan": plan, "not_assessed": not_assessed,
            "assumptions": assumptions, "data_dates": dates}


CLEAR = ("checked_ok", "problems", "out_of_support")


def _not_checked(db, org_id):
    """Every program that was not completely checked, with the same words as My Business."""
    from app.intel.software_status import asset_status
    return [{"software": row["software"], "version": row["version"], "why": f"{row['label']} (on {asset.name}). {row['advice']}"}
            for asset in db.scalars(select(Asset).where(Asset.org_id == org_id).order_by(Asset.name))
            for row in asset_status(db, asset)["software"] if row["status"] not in CLEAR]


def short_list(cves, limit=5):
    """M12: a few numbers and how many more, never a wall of a thousand (the full list is in My Business)."""
    return ", ".join(cves[:limit]) + (f" and {len(cves) - limit:,} more" if len(cves) > limit else "")


def _certin_line():
    from sqlalchemy.orm import Session

    from app.customer.owner_report import certin_line
    from app.services import assessment
    with Session(assessment.engine) as db:
        return certin_line(db)


# ---------- HTML ----------
def e(value):
    return escape(str(value if value is not None else ""))


def bad_year(p95, ale):
    """R1-C: a 1-in-20 figure of ₹0 next to a positive average means the loss is rare, not that it is ₹0."""
    if p95 or not ale:
        return rupees(p95)
    return "rare: ₹0 in 19 of 20 years"


def software_label(s):
    """R1-C: say honestly when no known weakness (CVE) was found: the figure is then an estimate, not CVE risk."""
    if s["cves_counted"]:
        return f"Software weaknesses ({s['cves_counted']} known CVE{'s' if s['cves_counted'] != 1 else ''} found)"
    return "Software risk (estimated; 0 known CVEs found, see section 4)"


def rows(items, cells):
    return "".join("<tr>" + "".join(f"<td{' class=\"num\"' if num else ''}>{e(fn(item))}</td>" for fn, num in cells) + "</tr>"
                   for item in items)


def render_html(report):
    s, na = report["summary"], report["not_assessed"]
    plan, working = report["plan"], report["figure"]["state"] == "working"
    if plan:
        plan_html = (f"<p class=\"headline\">{e(plan['headline'])}</p>"
                     f"<p>Expected loss per year: {e(rupees(plan['before']['ale']))} now → {e(rupees(plan['after']['ale']))} after the plan "
                     f"(budget {e(rupees(plan['budget_inr']))}).</p>"
                     "<table><thead><tr><th>Chosen fix</th><th class=\"num\">Cost</th><th class=\"num\">Saves alone / year</th></tr></thead><tbody>"
                     + rows(plan["chosen"], [(lambda o: o["name"], False), (lambda o: rupees(o["cost_inr"]), True),
                                             (lambda o: rupees(o["reduction_alone"]), True)])
                     + "</tbody></table><ul class=\"small\">" + "".join(f"<li>{e(a)}</li>" for a in plan["assumptions"]) + "</ul>")
    elif report["fix_options"]:
        plan_html = "<p>Fix options exist but no budget was given. Open the report with a budget (Budget planner card) to include the plan.</p>"
    else:
        plan_html = ("<p>No budget plan in this report. The Action Plan page lists the fixes in order, with cost, time and the ₹ "
                     "each saves a year; the owner summary (/summary) shows the top five.</p>")
    unknown = na["unknown_findings"]
    not_checked = na["software_not_checked"]
    snapshot = report["data_dates"]["latest_snapshot"]
    demo = "<p class=\"warning\">DEMO DATA: simulated, not a real company.</p>" if report["data_mode"] == "demo" else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CRQ report · {e(report['org'])}</title>
  <link rel="icon" href="data:,">
  <link rel="stylesheet" href="/static/css/report.css">
  <script src="/static/js/report.js" defer></script>
</head>
<body>
<div class="toolbar no-print"><button type="button" id="print">Print / Save as PDF</button> <a href="/#reports">Back to CRQ</a></div>
<main class="report">
<header>
  <p class="eyebrow">Cyber risk report</p>
  <h1>{e(report['org'])}</h1>
  <p class="meta">Generated {e(report['data_dates']['generated_at'][:16].replace('T', ' '))} UTC{(' · prepared by ' + e(report['prepared_by'])) if report['prepared_by'] else ''} · CRQ</p>
  {demo}
</header>

<section>
  <h2>1. Summary</h2>
  <div class="kpis">
    <div><span>{e('Expected loss per year (incomplete)' if report['figure']['partial'] else 'Expected loss per year (all risks)')}</span><strong>{e('still working this out' if working else ('at least ' if report['figure']['partial'] else '') + rupees(s['total_ale']))}</strong></div>
    <div><span>{e(software_label(s))}</span><strong>{e(money(s['cve_ale'], s['cve_ale_error']))}</strong><em>bad year (1 in 20, P95) {e(bad_year(s['cve_p95'], s['cve_ale']))}</em></div>
    <div><span>Other risks (phishing, ransomware…)</span><strong>{e(rupees(s['other_ale']))}</strong><em>bad year (1 in 20, P95) {e(bad_year(s['other_p95'], s['other_ale']))}</em></div>
  </div>
  {''.join(f'<p class="warning">{e(note)}</p>' for note in report['figure']['notes'])}
  <p>{e(s['assets'])} assets assessed. Expected loss = the average yearly loss over {e(f"{s['iterations']:,}")} simulated years. A "bad year" is the loss
  that only 1 year in 20 is worse than (P95); "rare" means a loss happens in fewer than 1 year in 20, so the average is above ₹0
  while a bad year shows ₹0. Where each figure comes from: Dashboard → "How we calculate this".</p>
</section>

<section>
  <h2>2. Top risks</h2>
  <table><thead><tr><th>Asset</th><th>CVEs counted</th><th class="num">Expected / year</th><th class="num">Bad year (1 in 20, P95)</th></tr></thead><tbody>
  {rows(report['top_assets'], [(lambda a: a['name'] + (' (known exploited, KEV)' if a['kev'] else ''), False), (lambda a: short_list(a['cves']) or 'none found', False),
                               (lambda a: money(a['ale'], a['ale_error']), True), (lambda a: bad_year(a['p95'], a['ale']), True)])}
  </tbody></table>
  <table><thead><tr><th>Risk that is not a software bug</th><th class="num">Expected / year</th><th>Values</th></tr></thead><tbody>
  {rows(report['top_scenarios'], [(lambda x: x['name'], False), (lambda x: rupees(x['ale']), True),
                                  (lambda x: 'labelled default' if x['uses_defaults'] else 'your values', False)])}
  </tbody></table>
  {('<table><thead><tr><th>Finding</th><th>Label</th><th>Why (λ)</th></tr></thead><tbody>' + rows(report['top_findings'], [
      (lambda f: f"{f['cve_id']} · {f['software']} on {f['asset']}", False), (lambda f: f['label'].replace('_', ' '), False),
      (lambda f: f['lambda_text'], False)]) + '</tbody></table>') if report['top_findings'] else ''}
</section>

{('<section><h2>In plain words</h2><p class="small">The biggest weaknesses explained in everyday language. '
    'Every number comes from CRQ\'s own data (see the tables above).</p>'
    + ''.join(f'<p><strong>{e(p["cve_id"])} on {e(p["asset"])}.</strong> {e(p["text"])} <em class="small">({e(p["by"])})</em></p>'
              for p in report['plain_words']) + '</section>') if report.get('plain_words') else ''}

<section>
  <h2>3. Fix plan</h2>
  {plan_html}
</section>

<section class="not-assessed">
  <h2>4. Not assessed (what this report does NOT cover)</h2>
  <p>Honest limits. Nothing below is counted as safe.</p>
  <ul>
    <li><strong>{e(len(unknown))}</strong> possible problems CRQ can't confirm (label "unknown"), usually because a version is missing.</li>
    <li><strong>{e(len(not_checked))}</strong> programs not completely checked (version needed, cloud service, not recognised, or the list is not complete).</li>
    <li><strong>{e(na['assets_without_loss_estimate'])}</strong> systems without a loss estimate (they count ₹0 until you add one).</li>
    <li><strong>{e(na['software_without_version'])}</strong> programs without a version · <strong>{e(na['assets_without_software'])}</strong> systems with no software listed ·
        <strong>{e(na['self_reported_assets'])}</strong> systems entered with the simple questions (the owner's best guess).</li>
    <li>Threat data not fresh: {e(', '.join(na['stale_feeds']) or 'none (all sources up to date)')}.</li>
    <li>Protections answered "no" or not answered (their effect is not counted): {e('; '.join(na['controls_answered_no']) or 'none')}</li>
  </ul>
  {('<table class="small"><thead><tr><th>Unknown finding</th><th>Why</th></tr></thead><tbody>' + rows(unknown[:15], [
      (lambda f: f"{f['cve_id']} · {f['software']} on {f['asset']}", False), (lambda f: f['reason'], False)]) + '</tbody></table>') if unknown else ''}
  {('<table class="small"><thead><tr><th>Software not checked</th><th>Why</th></tr></thead><tbody>' + rows(not_checked[:15], [
      (lambda x: f"{x['software']} {x['version'] or ''}", False), (lambda x: x['why'], False)]) + '</tbody></table>') if not_checked else ''}
  <p>Not modelled by CRQ at all:</p>
  <ul class="small">{''.join(f'<li>{e(item)}</li>' for item in na['not_modelled'])}</ul>
</section>

<section>
  <h2>5. Assumptions</h2>
  <ul class="small">{''.join(f'<li>{e(item)}</li>' for item in report['assumptions'])}</ul>
</section>

<section>
  <h2>6. Data dates</h2>
  <ul class="small">
    {''.join(f'<li>{e(source.upper())} threat data: last successful download {e(date)}</li>' for source, date in report['data_dates']['feeds'].items())}
    <li>{e(report['data_dates'].get('certin', ''))}</li>
    <li>Last threat-data refresh: {e(report['data_dates']['last_refresh'] or 'not yet')}</li>
    <li>Latest frozen snapshot: {e(f"#{snapshot['id']} saved {snapshot['created_at']} (fingerprint {snapshot['input_hash'][:12]})" if snapshot else 'none saved yet')}</li>
  </ul>
</section>
<footer>CRQ · figures in Indian rupees (₹) · estimates for planning, not predictions.</footer>
</main>
</body>
</html>"""
