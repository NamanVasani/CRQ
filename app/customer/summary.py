"""V2-P1: the Dashboard, "Am I safe?", in plain words.

- risk level Low / Medium / High (rule in app.customer.profile, always shown with it);
- one ₹ line: expected loss this year = software-weakness risk + the other risks (phishing, ransomware, …),
  the same two numbers the expert view shows (dashboard total + scenarios total);
- three cards: the biggest risk, the quickest fix (from the Action Plan) and what changed recently
  (newest attack alert, the last two saved checks compared, the newest change to the business list).
P50 / P95 / λ are not shown here; they stay in the Advanced view.

RISK-T3: the ₹ line is the average of the simulated years' COMPANY totals (assets + scenarios), each year capped at
the company-wide cap (100% of turnover) when the band is known. It also gives a likely range (P25-P75: half of the
simulated years land in it) and a bad year (P95: about 1 year in 20 is worse). Without a band: no cap, and
"set_turnover" asks the owner to add it.
"""
import json
import re

from sqlalchemy import select

from app.customer import actions, habits, priority, profile
from app.customer.profile import rupees
from app.db.models import Assessment, AuditEntry
from app.services.alerts import org_alerts
from app.services.assessment import dashboard_payload

CHANGE_WORDS = {
    "asset.add": "You added {target} to your business list",
    "asset.edit": "You changed {target}",
    "asset.delete": "You removed {target}",
    "inventory.import": "You uploaded a list ({target})",
    "inventory.questionnaire": "You added {target} with the simple questions",
    "business.wizard": "You added {target} with the My Business questions",
    "software.add": "You added software ({target})",
    "software.edit": "You changed software ({target})",
    "software.delete": "You removed software ({target})",
    "controls.change": "Your security habits changed",
    "habits.change": "Your security habits changed",
    "action.done": "You marked a task done: {target}",
}


INTERNAL_ID = re.compile(r"\s*\((?:A-[0-9a-f]+|#\d+)\)")


def plain_target(action, target):
    """R1-C: what changed, in plain words: "Backup drive (A-02d9894c)" → "Backup drive"; "control:mfa" → the task."""
    if action in ("action.done", "action.undone") and target.startswith(("control:", "habit:")):
        task = {**actions.CONTROL_TASKS, **actions.HABIT_TASKS}.get(target.split(":", 1)[1])
        return task[0] if task else "a security habit"
    if action in ("action.done", "action.undone") and ":" in target:
        return "a task for one of your systems"
    return INTERNAL_ID.sub("", target)


def biggest_risk(payload):
    candidates = [(a["ale"], a["name"], "asset") for a in payload["assets"]]
    candidates += [(s["ale"], s["name"], "scenario") for s in payload["scenarios"]["items"]]
    candidates = [c for c in candidates if c[0] > 0]
    if not candidates:
        return None
    # deep test: rounded to ₹100 with the name as tie-break, so the card does not flip between near-equal systems
    ale, name, kind = max(candidates, key=lambda c: (round(c[0], -2), c[2] == "asset", c[1]))
    text = (f"Attacks on {name}" if kind == "asset" else name)
    if kind == "scenario":
        what = next((s.get("what") for s in payload["scenarios"]["items"] if s["name"] == name), "")
        text = f"{name} ({what})" if what else name
    return {"name": name, "kind": kind, "expected_loss": round(ale, 2),
            "text": f"{text}: about {rupees(ale)} a year on average."}


def where_rows(payload, limit=6):
    """FIX-M2: "Where the risk is": systems and the named other risks (phishing, ransomware, …) in ONE ranked list,
    so the Biggest risk card is always the first bar. The rest is summed in "Everything else"."""
    rows = [{"id": a["id"], "name": a["name"], "kind": "system", "expected_loss": round(a["ale"], 2)} for a in payload["assets"]]
    rows += [{"id": s["key"], "name": s["name"], "kind": "other", "expected_loss": round(s["ale"], 2)}
             for s in payload["scenarios"]["items"]]
    rows = sorted((r for r in rows if r["expected_loss"] > 0), key=lambda r: -r["expected_loss"])
    top, rest = rows[:limit], rows[limit:]
    if rest:
        top.append({"id": "rest", "name": f"Everything else ({len(rest)} more)", "kind": "rest",
                    "expected_loss": round(sum(r["expected_loss"] for r in rest), 2)})
    return top


def recent_changes(db, org_id):
    items = []
    alerts = org_alerts(org_id, 1)
    if alerts:
        alert = alerts[0]
        where = ", ".join(sorted({s for a in alert["assets"] for s in (a.get("software") or [a["name"]])})) or "your software"
        items.append({"kind": "alert", "date": alert["created_at"][:10],
                      "text": f"Attackers have started using a weakness in {where}. See Alerts."})
    rows = db.scalars(select(Assessment).where(Assessment.org_id == org_id).order_by(Assessment.id.desc()).limit(2)).all()
    if len(rows) == 2:
        new, old = (json.loads(r.results)["total"]["ale"] for r in rows)
        change = new - old
        word = "went up" if change > 0 else "went down" if change < 0 else "did not change"
        tail = f" by about {rupees(abs(change))}" if change else ""
        items.append({"kind": "check", "date": rows[0].created_at[:10],
                      "text": f"Since your check on {rows[1].created_at[:10]}, expected loss {word}{tail}."})
    entry = db.scalar(select(AuditEntry).where(AuditEntry.org_id == org_id, AuditEntry.action.in_(CHANGE_WORDS))
                      .order_by(AuditEntry.id.desc()).limit(1))
    if entry is not None:
        items.append({"kind": "change", "date": entry.created_at[:10],
                      "text": CHANGE_WORDS[entry.action].format(target=plain_target(entry.action, entry.target)[:80]) + "."})
    if not items:
        items.append({"kind": "none", "date": "", "text": "Nothing new yet. CRQ checks every day for new attacks on your software."})
    return items


def range_words(low, high, expected=None):
    """R1-B: the "most years" line in plain words; it never contradicts the average.

    Half of the simulated years land between low (P25) and high (P75). When the average lies outside that range
    (a few very costly years pull it up, or most years cost nothing), the words say so instead of showing a range
    that seems to exclude the expected loss."""
    average = "" if expected is None else f", average ≈ {rupees(expected)}"
    nothing = rupees(low) == rupees(0)   # owner: "₹0 – ₹0" (or "₹0 to …") reads as broken: most years cost nothing
    if expected is not None and expected > high:
        lead = "no loss expected" if nothing else f"{rupees(low)} to {rupees(high)}"
        return f"Most years: {lead}{average} a year, because a rare bad year costs much more"
    if nothing:
        return f"Most years: no loss expected{average}"
    if rupees(low) == rupees(high):
        return f"Most years: about {rupees(high)}{average}"
    return f"Most years: {rupees(low)} to {rupees(high)}{average}"


def summary(db, org_id):
    payload = dashboard_payload(org_id)
    software_risk = payload["aggregate_ale"]
    other_risk = payload["scenarios"]["total"]["ale"]
    company = payload["company_total"]
    band = payload["profile"]   # R1-B: the exact turnover when given, else the band's middle
    # no cap: exactly the sum of the two parts (as before); cap: the average of the capped yearly totals
    expected = round(software_risk + other_risk, 2) if company["company_cap"] is None else company["ale"]
    if not payload["assets"]:   # deep test: an empty account shows ₹0 everywhere (no systems, nothing to price)
        expected = software_risk = other_risk = 0.0
    level = profile.risk_level(expected, band)
    plan = actions.action_plan(db, org_id)
    order = priority.ordered_ids(db, org_id)   # the ONE system order (My Business, Dashboard, Action Plan)
    quick = actions.first_step(plan)   # FIX-M2: "Do this first" = the Action Plan's first task
    top = plan["tasks"][:plan["today"]]   # deep test: "Top 3 fixes" = the Action Plan's "Today" (one server-side list)
    return {
        "company": payload["company"], "data_mode": payload["data_mode"],
        **level,
        "expected_loss": expected, "expected_loss_words": f"Expected loss this year ≈ {rupees(expected)}",
        "parts": {"software_weaknesses": software_risk, "other_risks": other_risk},
        "likely_range": {"low": company["p25"], "high": company["p75"],
                         "contains_expected": company["p25"] <= expected <= company["p75"],
                         "words": range_words(company["p25"], company["p75"], expected)},
        "bad_year": {"amount": company["p95"] if payload["assets"] else 0.0, "words": (f"A bad year (1 in 20): {rupees(company['p95'])} (the most CRQ counts for one year)"
                               if company["company_cap"] is not None and company["p95"] >= company["company_cap"]
                               else f"A bad year (1 in 20): {rupees(company['p95'])} or more")},
        "company_cap": company["company_cap"], "capped_share": company["capped_share"], "cap_note": company["note"],
        "set_turnover": profile.turnover_of(band) is None,
        "profile": band,
        "has_assets": bool(payload["assets"]),
        "biggest_risk": biggest_risk(payload),
        "quickest_fix": None if quick is None else {
            "key": quick["key"], "task": quick["task"], "time": quick["time"], "cost_inr": quick["cost_inr"],
            "saved_inr": quick["saved_inr"], "urgent": quick["urgent"],
            "text": f"{quick['task']}: {quick['time']}, costs {rupees(quick['cost_inr']) if quick['cost_inr'] else 'nothing'}, "
                    f"saves about {rupees(quick['saved_inr'])} a year."},
        "top_fixes": [{key: task[key] for key in ("key", "task", "time", "cost_inr", "saved_inr", "urgent")} for task in top],
        "top_after": round(max(0.0, expected - plan["top"]["saved"]), 2),
        "recent": recent_changes(db, org_id),
        # UI-W1: "Where the risk is" bars, the habits score and when the threat data was last checked
        "where": where_rows(payload),
        "systems": sorted(({"id": a["id"], "name": a["name"], "expected_loss": round(a["ale"], 2)} for a in payload["assets"]),
                          key=lambda row: order.index(row["id"]) if row["id"] in order else len(order)),
        "other_risks_total": other_risk,
        "habits_score": habits.score(habits.answers_of(db, org_id)),
        "last_checked": max((f["last_success_at"] for f in payload["feeds"].values() if f["last_success_at"]), default=None),
        "open_tasks": len(plan["tasks"]),
    }
