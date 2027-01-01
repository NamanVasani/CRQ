"""V2-P3: the 1-page owner summary (GET /summary): print it or "Save as PDF" in the browser (₹0, no PDF library).

Plain words only: risk level and expected loss, biggest risk, the top 5 tasks, the habits score, progress
over time and the compliance readiness bars (with their disclaimer). Every value is HTML-escaped; the page
uses the same static report.css / report.js as the expert report (strict CSP: no inline script or style).
"""
import json
from html import escape

from sqlalchemy import select

from app.clock import utcnow
from app.customer import actions, compliance, habits, summary
from app.customer.profile import rupees
from app.db.models import Assessment
from app.wording import count_of, plain_day

TOP_TASKS = 5


def progress(db, org_id, limit=24):
    """Saved checks (snapshots), oldest first: date, expected loss, change from the one before."""
    rows = db.scalars(select(Assessment).where(Assessment.org_id == org_id).order_by(Assessment.id.desc()).limit(limit)).all()
    points, previous = [], None
    for row in reversed(rows):
        total = json.loads(row.results)["total"]["ale"]
        points.append({"id": row.id, "date": row.created_at[:10], "expected_loss": round(total, 2),
                       "change": None if previous is None else round(total - previous, 2)})
        previous = total
    return points


def owner_data(db, org_id, prepared_by=""):
    view = summary.summary(db, org_id)
    plan = actions.action_plan(db, org_id)
    habit_view = habits.habits_view(db, org_id)
    answers = {q["key"]: q["answer"] for q in habit_view["questions"]}
    return {"company": view["company"], "data_mode": view["data_mode"], "generated_at": utcnow(), "prepared_by": prepared_by,
            "summary": view, "tasks": plan["tasks"][:TOP_TASKS], "open_tasks": len(plan["tasks"]),
            "habits": {"score": habit_view["score"], "yes": habit_view["yes"], "total": habit_view["total"]},
            "progress": progress(db, org_id), "compliance": compliance.readiness(answers), "certin": certin_line(db)}


def certin_line(db):
    """"Checked against CERT-In (Govt. of India) vulnerability notes — last updated <date>" (or "not updated since")."""
    from app.intel import certin
    return certin.status_line(certin.status(db))


def e(value):
    return escape(str(value if value is not None else ""))


AUDIENCE = {   # R1-C: the same facts, headed for who reads them
    "owner": ("Cyber risk summary for the owner", "Cyber risk summary"),
    "insurer": ("Cyber risk summary for your insurer or bank", "Cyber risk summary for insurer / bank"),
}


def render(data, audience="owner"):
    eyebrow, title = AUDIENCE.get(audience, AUDIENCE["owner"])
    s = data["summary"]
    figure = s.get("figure") or {"state": "ready", "partial": False, "notes": []}
    tasks = "".join(f"<tr><td>{e(t['task'])}</td><td class=\"num\">{e(rupees(t['cost_inr']) if t['cost_inr'] else 'Free')}</td>"
                    f"<td>{e(t['time'])}</td><td class=\"num\">{e(rupees(t['saved_inr']) if t['saved_inr'] > 0 else 'working it out' if t.get('saving_pending') else '—')}</td></tr>" for t in data["tasks"])
    tasks = tasks or "<tr><td colspan=\"4\">Nothing to do right now.</td></tr>"
    bars = "".join(f"<tr><td>{e(f['name'])}</td><td><meter min=\"0\" max=\"100\" low=\"50\" high=\"80\" optimum=\"100\" "
                   f"value=\"{int(f['percent'])}\">{int(f['percent'])}%</meter> {int(f['percent'])}%</td><td>{e(f['words'])}</td></tr>"
                   for f in data["compliance"]["frameworks"])
    points = data["progress"][-6:]
    if points:
        progress_html = ("<table><thead><tr><th>Check saved</th><th class=\"num\">Expected loss a year</th><th class=\"num\">Change</th></tr></thead><tbody>"
                         + "".join(f"<tr><td>{e(plain_day(p['date']))}</td><td class=\"num\">{e(rupees(p['expected_loss']))}</td>"
                                   f"<td class=\"num\">{e('–' if p['change'] is None else ('+' if p['change'] > 0 else '−' if p['change'] < 0 else '±') + rupees(abs(p['change'])))}</td></tr>"
                                   for p in points) + "</tbody></table>")
    else:
        progress_html = ""   # nothing saved yet: the section is left out (never a pointer to a button that is not there)
    recent = "".join(f"<li>{e(item['text'])}</li>" for item in s["recent"])
    demo = "<p class=\"warning\">DEMO DATA: simulated, not a real company.</p>" if data["data_mode"] == "demo" else ""
    none = s.get("no_biggest") or "not known yet"
    biggest = s["biggest_risk"]["text"] if s["biggest_risk"] else none[0].upper() + none[1:] + "."
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)} · {e(data['company'])}</title>
  <link rel="icon" href="data:,">
  <link rel="stylesheet" href="/static/css/report.css">
  <script src="/static/js/report.js" defer></script>
</head>
<body>
<div class="toolbar no-print"><button type="button" id="print">Print / Save as PDF</button> <a href="/#reports">Back to CRQ</a></div>
<main class="report owner-summary">
<header>
  <p class="eyebrow">{e(eyebrow)}</p>
  <h1>{e(data['company'])}</h1>
  <p class="meta">{e(plain_day(data['generated_at']))}{(' · prepared by ' + e(data['prepared_by'])) if data['prepared_by'] else ''} · CRQ</p>
  {demo}
</header>
<section>
  <h2>Am I safe?</h2>
  <p class="headline">{e(s['expected_loss_words'] if figure['partial'] and s['level'] != 'High' else s['level'] + ' risk · ' + s['expected_loss_words'])}</p>
  {''.join(f'<p class="warning">{e(note)}</p>' for note in figure['notes'])}
  {f'<p id="range-words">{e(words)}</p>' if figure['state'] != 'working' and (words := (s.get("likely_range") or {}).get("words")) else ''}
  {f'<p class="small">{e(s["rule"])}</p>' if s['level'] in ('Low', 'Medium', 'High') else ''}
  <p><strong>Largest ₹ share:</strong> {e(biggest)}</p>
  {f'<p><strong>Do this first:</strong> {e(data["tasks"][0]["task"])}</p>' if data["tasks"] else ''}
  <p><strong>Good habits in place:</strong> {int(data['habits']['yes'])} of {int(data['habits']['total'])} (score {int(data['habits']['score'])} / 100; tick them in your Action Plan)</p>
  <p><strong>What changed recently:</strong></p><ul class="small">{recent}</ul>
</section>
<section>
  <h2>Do these first ({count_of(int(data['open_tasks']), 'step')} in your Action Plan)</h2>
  <table><thead><tr><th>Task</th><th class="num">Cost</th><th>Time</th><th class="num">Saves a year</th></tr></thead><tbody>{tasks}</tbody></table>
</section>
{f"<section><h2>Progress over time</h2>{progress_html}</section>" if progress_html else ""}
<section>
  <h2>Compliance readiness</h2>
  <table><thead><tr><th>Framework</th><th>Readiness</th><th></th></tr></thead><tbody>{bars}</tbody></table>
  <p class="small">{e(data['compliance']['disclaimer'])}</p>
</section>
<p class="small" id="certin-line">{e(data.get("certin", ""))}</p>
<footer class="small">Figures are estimates in Indian rupees from CRQ's risk model (10,000 simulated years), not predictions or guarantees.</footer>
</main>
</body>
</html>"""
