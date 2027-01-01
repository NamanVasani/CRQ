"""FIX-M3: the "For insurer / bank" report (GET /summary?for=insurer), a page of its own.

Built from what Indian cyber insurers' proposal forms ask most (Zurich Kotak, Raheja QBE, Tata AIG, Bajaj, IFFCO Tokio;
see CRQ-research/insurer_questions.md): the business profile, a yes/no table of security controls, the software status,
past incidents and a dated "prepared by" line. Every answer comes from what the owner told CRQ (Settings, the Action Plan habits,
the questions on the Reports page). Nothing is guessed: a question nobody answered says "Not answered" with a link.

Three questions the habits do not cover are stored as "insurer:<key>" in risk_settings (no new table):
remote_access (outside IT people and remote access), payment_checks (bank-detail changes confirmed by phone) and
incidents (a cyber incident in the last 3 years, plus an optional short note).
"""
from collections import Counter
from html import escape

from sqlalchemy import select

from app.clock import utcnow
from app.customer import habits, profile
from app.db.models import Asset, Org
from app.risk import controls as control_model
from app.risk.settings import read_settings, write_setting
from app.wording import count_of, plain_day

PREFIX = "insurer:"
QUESTIONS = {   # key: (question, what a "yes" means for the insurer)
    "remote_access": "Is remote access (AnyDesk, TeamViewer, VPN) and every outside IT person's access limited to what "
                     "they need and protected with 2-step login?",
    "payment_checks": "Before paying a new bank account, or one whose details changed, do you confirm it by phone with a "
                      "number you already know?",
    "incidents": "In the last 3 years, did your business have a cyber incident (hacking, ransomware, money lost to online "
                 "fraud, or a data leak)?",
}
MAX_NOTE = 500
QUESTIONS_LINK, PROFILE_LINK = "/#reports-insurer", "/#settings-profile"   # where "Answer now" opens

# The controls table: (row label, where the answer lives: ("habit", key) or ("insurer", key))
CONTROLS = (
    ("Backups: a copy kept offline (not connected to the network), restore tested in the last 6 months", ("habit", "offline_backups")),
    ("2-step login (MFA) for e-mail and remote access", ("habit", "mfa")),
    ("Security updates (patches) installed within 30 days", ("habit", "patching")),
    ("Antivirus that watches for strange behaviour (EDR) on all computers", ("habit", "edr")),
    ("Staff security training at least once a year, with fake-e-mail practice", ("habit", "training")),
    ("Written plan for what to do if hacked (incident response plan)", ("habit", "incident_plan")),
    ("Remote access and outside IT vendors limited and protected", ("insurer", "remote_access")),
    ("Payments to new or changed bank details confirmed by phone", ("insurer", "payment_checks")),
    ("Every person has their own login (no shared passwords)", ("habit", "own_accounts")),
    ("Access removed the same day someone leaves", ("habit", "leavers")),
    ("Computer and firewall logs kept for 180 days", ("habit", "logs")),
)
# H8: app.intel.software_status codes → the insurer's groups. Only a completely checked program counts as "no known
# problems" (the owner signs this page); every other state is listed on its own line, never added to it.
STATUS_WORDS = {
    "out_of_support": "out", "problems": "problems", "checked_ok": "checked", "managed": "managed",
    "partly_checked": "partly", "possible": "version", "version_needed": "version",
}
NOT_CLEAR = (("managed", "Cloud services kept up to date by their provider; CRQ does not check them"),
             ("partly", "No known problems found, but not everything could be checked"),
             ("version", "Exact version not known yet, so not checked completely"),
             ("not_checked", "CRQ could not check these"))


def answers_of(db, org_id):
    """{"remote_access": True/False/None, "payment_checks": …, "incidents": …, "incidents_note": str}."""
    stored = read_settings(db, org_id, PREFIX)
    result = {key: stored.get(key) if isinstance(stored.get(key), bool) else None for key in QUESTIONS}
    result["incidents_note"] = stored.get("incidents_note") or ""
    return result


def check(data):
    """{"remote_access": bool|null, "payment_checks": …, "incidents": …, "incidents_note": str} (any subset)."""
    if not isinstance(data, dict):
        return {}, ["send a JSON object"]
    clean, errors = {}, []
    for key in QUESTIONS:
        if key in data:
            if data[key] is not None and not isinstance(data[key], bool):
                errors.append(f"{key}: answer yes, no or leave it empty")
            else:
                clean[key] = data[key]
    if "incidents_note" in data:
        note = data["incidents_note"]
        if note is not None and not isinstance(note, str):
            errors.append("incidents_note must be text")
        else:
            note = (note or "").strip()
            if len(note) > MAX_NOTE:
                errors.append(f"the note can be at most {MAX_NOTE} characters")
            else:
                clean["incidents_note"] = note or None
    return clean, errors


def save(db, org_id, clean):
    for key, value in clean.items():
        write_setting(db, org_id, PREFIX + key, value)


def habit_states(db, org_id):
    """{habit key: "yes" / "no" / "unsure" / None (never answered)} from the stored habit answers."""
    controls = read_settings(db, org_id, control_model.PREFIX).get("answers", {})
    stored = read_settings(db, org_id, habits.PREFIX)
    others, unsure = stored.get("answers", {}), set(stored.get("unsure", []))
    states = {}
    for key, kind in habits.KINDS.items():
        source = controls if kind == "control" else others
        if key in unsure:
            states[key] = "unsure"
        elif key in source:
            states[key] = "yes" if source[key] else "no"
        else:
            states[key] = None
    return states


def software_summary(db, org_id):
    """How many programs CRQ checked, how many are out of support, how many have known problems, and the rest."""
    from app.intel.software_status import asset_status
    counts, problems, out, others = Counter(), [], [], {key: [] for key, _ in NOT_CLEAR}
    assets = db.scalars(select(Asset).where(Asset.org_id == org_id).order_by(Asset.name)).all()
    for asset in assets:
        for row in asset_status(db, asset)["software"]:
            group = STATUS_WORDS.get(row["status"], "not_checked")
            counts[group] += 1
            name = " ".join(p for p in (row["software"], row["version"] or "") if p)
            if group == "out":
                out.append(f"{name} (on {asset.name})")
            elif group == "problems":
                problems.append(f"{name} (on {asset.name}): {count_of(row['problems'], 'known problem')}")
            elif group != "checked":
                others[group].append(f"{name} (on {asset.name})")
    return {"systems": len(assets), "programs": sum(counts.values()), "checked": counts["checked"], "out": counts["out"],
            "problems": counts["problems"], "not_checked": counts["not_checked"], "managed": counts["managed"],
            "partly": counts["partly"], "version": counts["version"], "other_lists": others, "out_list": out, "problem_list": problems}


def insurer_data(db, org_id, prepared_by=""):
    org = db.get(Org, org_id)
    prof = profile.org_profile(db, org_id)
    states = habit_states(db, org_id)
    extra = answers_of(db, org_id)
    rows = []
    for label, (where, key) in CONTROLS:
        if where == "habit":
            state = states.get(key)
        else:
            state = None if extra[key] is None else ("yes" if extra[key] else "no")
        rows.append({"label": label, "answer": state, "link": "/#actions" if where == "habit" else QUESTIONS_LINK})
    return {"company": org.name if org else "", "generated_at": utcnow(), "prepared_by": prepared_by,
            "profile": {"sector": profile.SECTORS.get(prof["sector"]) if prof["sector"] else None,
                        "employees": prof["employees"],
                        "turnover": profile.turnover_words(prof) if profile.turnover_of(prof) is not None else None,
                        "records": profile.RECORDS.get(prof["records_band"]) if prof["records_band"] else None},
            "controls": rows, "software": software_summary(db, org_id),
            "incidents": extra["incidents"], "incidents_note": extra["incidents_note"]}


def e(value):
    return escape(str(value if value is not None else ""))


def _short(names, limit=10):
    return "; ".join(names[:limit]) + (f"; and {len(names) - limit} more" if len(names) > limit else "")


def not_answered(link):
    return f'<span class="missing">Not answered</span> <a class="no-print" href="{e(link)}">Answer now</a>'


ANSWER_WORDS = {"yes": "Yes", "no": "No", "unsure": "Not sure"}


def render(data):
    prof = data["profile"]
    profile_rows = (("Kind of business", prof["sector"], PROFILE_LINK), ("Number of people", prof["employees"], PROFILE_LINK),
                    ("Yearly turnover", prof["turnover"], PROFILE_LINK),
                    ("Customer / patient records kept", prof["records"], QUESTIONS_LINK))
    profile_html = "".join(f"<tr><th scope=\"row\">{e(label)}</th><td>{e(value) if value else not_answered(link)}</td></tr>"
                           for label, value, link in profile_rows)
    control_html = "".join(
        f"<tr><td>{e(row['label'])}</td><td class=\"answer is-{e(row['answer'] or 'missing')}\">"
        f"{e(ANSWER_WORDS[row['answer']]) if row['answer'] else not_answered(row['link'])}</td></tr>" for row in data["controls"])
    sw = data["software"]
    if sw["programs"]:
        software_html = (f"<p>{count_of(int(sw['programs']), 'program')} on {count_of(int(sw['systems']), 'system')}: "
                         f"<strong>{int(sw['checked'])}</strong> fully checked with no known problems, "
                         f"<strong>{int(sw['out'])}</strong> out of support, <strong>{int(sw['problems'])}</strong> with known problems.</p>")
        rest = [(words, int(sw[key]), sw["other_lists"][key]) for key, words in NOT_CLEAR if sw[key]]
        if rest:
            software_html += ("<p><strong>Not counted as clear:</strong></p><ul class=\"small\">" + "".join(
                f"<li><strong>{number}</strong> · {e(words)}: {e(_short(names))}</li>" for words, number, names in rest) + "</ul>")
        if sw["out_list"]:
            software_html += "<p class=\"small\"><strong>Out of support:</strong> " + e(_short(sw["out_list"])) + "</p>"
        if sw["problem_list"]:
            software_html += "<p class=\"small\"><strong>Known problems:</strong> " + e(_short(sw["problem_list"])) + "</p>"
    else:
        software_html = ('<p><span class="missing">No software listed yet.</span> '
                         '<a class="no-print" href="/#business">Add it in My Business</a></p>')
    if data["incidents"] is None:
        incident_html = f"<p>{not_answered(QUESTIONS_LINK)}</p>"
    elif data["incidents"]:
        incident_html = "<p><strong>Yes</strong>, declared by the business." + (
            f" Details: {e(data['incidents_note'])}" if data["incidents_note"] else "") + "</p>"
    else:
        incident_html = "<p><strong>No</strong> cyber incident in the last 3 years, as declared by the business.</p>"
    missing = sum(1 for row in data["controls"] if not row["answer"]) + sum(1 for _, v, _ in profile_rows if not v) + (
        data["incidents"] is None)
    missing_html = (f"<p class=\"warning no-print\">{count_of(missing, 'answer')} missing. Use the \"Answer now\" links, then open this "
                    "page again.</p>") if missing else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Security report for insurer / bank · {e(data['company'])}</title>
  <link rel="icon" href="data:,">
  <link rel="stylesheet" href="/static/css/report.css">
  <script src="/static/js/report.js" defer></script>
</head>
<body>
<div class="toolbar no-print"><button type="button" id="print">Print / Save as PDF</button> <a href="/#reports">Back to CRQ</a></div>
<main class="report insurer-report">
<header>
  <p class="eyebrow">Security report for your insurer or bank</p>
  <h1>{e(data['company'])}</h1>
  <p class="meta">Date: {e(plain_day(data['generated_at']))}</p>
  {missing_html}
</header>
<section>
  <h2>1. Business profile</h2>
  <table class="profile"><tbody>{profile_html}</tbody></table>
</section>
<section>
  <h2>2. Security controls</h2>
  <table><thead><tr><th>Control</th><th>In place?</th></tr></thead><tbody>{control_html}</tbody></table>
</section>
<section>
  <h2>3. Software status</h2>
  {software_html}
</section>
<section>
  <h2>4. Past cyber incidents (last 3 years)</h2>
  {incident_html}
</section>
<section class="signoff">
  <p>Prepared by: {e(data['prepared_by']) or '______________________'} &nbsp;·&nbsp; Date: {e(plain_day(data['generated_at']))}</p>
  <p>Signature: ______________________</p>
</section>
<footer class="small">Answers are the business's own declarations in CRQ, not an audit or certificate.
Software status comes from public lists of known problems and end-of-support dates.</footer>
</main>
</body>
</html>"""
