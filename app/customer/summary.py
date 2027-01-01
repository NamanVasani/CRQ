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
from app.wording import plain_day

CHANGE_WORDS = {
    "asset.add": "You added {target} to your business list",
    "asset.edit": "You changed {target}",
    "asset.delete": "You removed {target}",
    "asset.restore": "You put back {target}",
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
    text = name   # fix-8: shown as "Largest ₹ share", never as a second "what to do first"
    if kind == "scenario":
        what = next((s.get("what") for s in payload["scenarios"]["items"] if s["name"] == name), "")
        text = f"{name} ({what})" if what else name
    return {"name": name, "kind": kind, "expected_loss": round(ale, 2),
            "text": f"{text}: about {rupees(ale)} a year on average (its share of your expected loss)."}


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


def systems_rows(payload, order, plan):
    """"Your systems" in the ONE shared priority order (app.customer.priority, as My Business and the Action Plan, whose
    tasks follow it, so its #1 task is on the first system that still has an open task). fix-8: main_fix = the
    system's first open task in the Action Plan's own words ("Update Apache HTTP Server 2.4.49 on Web server to
    2.4.62 or newer"); a system whose fixes were all marked done says so."""
    first_task = {}
    for task in plan["tasks"]:
        if task.get("asset_id"):
            first_task.setdefault(task["asset_id"], task["task"])
    done = {task.get("asset_id") for task in plan.get("done", []) if task.get("asset_id")}
    rows = [{"id": a["id"], "name": a["name"], "expected_loss": round(a["ale"], 2),
             "has_task": a["id"] in first_task, "main_fix": first_task.get(a["id"]) or ("You marked its steps done. Nothing left to do here for now." if a["id"] in done else None)}
            for a in payload["assets"]]
    return sorted(rows, key=lambda row: order.index(row["id"]) if row["id"] in order else len(order))


def recent_changes(db, org_id):
    items = []
    alerts = org_alerts(org_id, 1)
    if alerts:
        alert = alerts[0]
        where = ", ".join(sorted({s for a in alert["assets"] for s in (a.get("software") or [a["name"]])})) or "your software"
        items.append({"kind": "alert", "date": alert["created_at"][:10],
                      "text": f"Attackers have started using a known problem in {where} (seen worldwide, not at your business). See Alerts."})
    rows = db.scalars(select(Assessment).where(Assessment.org_id == org_id).order_by(Assessment.id.desc()).limit(2)).all()
    if len(rows) == 2:
        new, old = (json.loads(r.results)["total"]["ale"] for r in rows)
        change = new - old
        word = "went up" if change > 0 else "went down" if change < 0 else "did not change"
        tail = f" by about {rupees(abs(change))}" if change else ""
        items.append({"kind": "check", "date": rows[0].created_at[:10],
                      "text": f"Since your check on {plain_day(rows[1].created_at)}, expected loss {word}{tail}."})
    entry = db.scalar(select(AuditEntry).where(AuditEntry.org_id == org_id, AuditEntry.action.in_(CHANGE_WORDS))
                      .order_by(AuditEntry.id.desc()).limit(1))
    if entry is not None:
        items.append({"kind": "change", "date": entry.created_at[:10],
                      "text": CHANGE_WORDS[entry.action].format(target=plain_target(entry.action, entry.target)[:80]) + "."})
    if not items:
        items.append({"kind": "none", "date": "", "text": "Nothing new yet. CRQ checks every day for new attacks on your software."})
    return items


def range_words(chance, when_hit, expected):
    """fix-8: what the simulated years say, in plain words that never contradict the average:
    "In most years nothing happens, but about 1 year in 8 an attack costs around ₹62 lakh. Averaged over the years,
    that is ≈ ₹7.8 lakh a year." chance = share of simulated years with any loss, when_hit = the average loss in those
    years (so chance × when_hit = the average). Empty when there is nothing to say (no systems, no loss)."""
    if not expected or expected <= 0 or not chance or chance <= 0:
        return ""
    average = f"Averaged over the years, that is ≈ {rupees(expected)} a year."
    if chance >= 0.5:
        share = min(10, max(5, round(chance * 10)))
        return (f"Most years bring some loss: about {share} years in 10, around {rupees(when_hit)} in such a year. {average}"
                if share < 10 else f"Almost every year brings some loss, around {rupees(when_hit)}. {average}")
    every = max(2, round(1 / chance))
    return f"In most years nothing happens, but about 1 year in {every:,} an attack costs around {rupees(when_hit)}. {average}"


LEFT_OUT = "Phishing, ransomware and payment fraud are NOT in this figure, because CRQ knows nothing about your business yet."


def figure_state(db, org_id, payload):
    """How complete the ₹ figure is: {"state": "ready" / "working" / "partial" (app.intel.scores.figure), "partial": True when
    something is left out, "left_out": the business questions are missing (H5), "notes": [sentences for beside the figure]}."""
    from app.intel import scores
    figure = scores.figure(db, org_id)
    left_out = bool(payload["assets"]) and not payload["scenarios"].get("counted", True)
    figure["left_out"] = left_out
    figure["notes"] = ([LEFT_OUT] if left_out else []) + ([figure["words"]] if figure["words"] else [])
    figure["partial"] = left_out or figure["state"] != "ready"
    figure["link"] = "/#settings-profile"
    return figure


def no_biggest(figure, has_assets):
    """What the Dashboard and the PDF say when there is no largest share: never a reassuring "nothing found" before the check is done."""
    if not has_assets:
        return "no systems yet: add your business in My Business"
    if figure["state"] == "working":
        return "still working this out"
    return "not known, because not everything could be checked yet" if figure["state"] != "ready" else "nothing found in the programs CRQ could check"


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
    figure = figure_state(db, org_id, payload)
    if figure["partial"] and level["level"] != "High":   # H5/C3: never a reassuring level for half a figure
        level |= {"level": "Not complete", "rule": " ".join(figure["notes"])}
    plan = actions.action_plan(db, org_id)
    order = priority.ordered_ids(db, org_id)   # the ONE system order (My Business, Dashboard, Action Plan)
    quick = actions.first_step(plan)   # FIX-M2: "Do this first" = the Action Plan's first task
    top = plan["tasks"][:plan["today"]]   # deep test: "Top 3 fixes" = the Action Plan's "Today" (one server-side list)
    return {
        "company": payload["company"], "data_mode": payload["data_mode"],
        **level,
        "expected_loss": expected, "expected_loss_words": ("Expected loss this year: still working this out" if figure["state"] == "working" else
                                                           f"Expected loss this year: at least {rupees(expected)}" if figure["partial"] else
                                                           f"Expected loss this year ≈ {rupees(expected)}"),
        "figure": figure,
        "parts": {"software_weaknesses": software_risk, "other_risks": other_risk},
        "likely_range": {"low": company["p25"], "high": company["p75"],
                         "contains_expected": company["p25"] <= expected <= company["p75"],
                         "chance_any": company.get("chance_any", 0.0), "loss_when_hit": company.get("loss_when_hit", 0.0),
                         "words": range_words(company.get("chance_any", 0.0), company.get("loss_when_hit", 0.0), expected)},
        "bad_year": {"amount": company["p95"] if payload["assets"] else 0.0, "words": (f"A bad year (1 in 20): {rupees(company['p95'])} (the most CRQ counts for one year)"
                               if company["company_cap"] is not None and company["p95"] >= company["company_cap"]
                               else f"A bad year (1 in 20): {rupees(company['p95'])} or more")},
        "company_cap": company["company_cap"], "capped_share": company["capped_share"], "cap_note": company["note"],
        "set_turnover": profile.turnover_of(band) is None,
        "profile": band,
        "has_assets": bool(payload["assets"]),
        "biggest_risk": None if figure["state"] == "working" else biggest_risk(payload),
        "no_biggest": no_biggest(figure, bool(payload["assets"])),
        "quickest_fix": None if quick is None else {
            "key": quick["key"], "task": quick["task"], "time": quick["time"], "cost_inr": quick["cost_inr"],
            "saved_inr": quick["saved_inr"], "urgent": quick["urgent"], "asset_id": quick.get("asset_id"),
            "asset_name": quick.get("asset_name"), "saving_note": quick.get("saving_note"), "why": quick.get("why"),
            "text": f"{quick['task']}: {quick['time']}, costs {rupees(quick['cost_inr']) if quick['cost_inr'] else 'nothing'}, "
                    + (f"saves about {rupees(quick['saved_inr'])} a year." if quick["saved_inr"] > 0
                       else (quick.get("saving_note") or "no ₹ change by itself."))},
        "top_fixes": [{key: task.get(key) for key in ("key", "task", "time", "cost_inr", "saved_inr", "urgent", "saving_note", "asset_id")}
                      for task in top],
        "top_after": round(max(0.0, expected - plan["top"]["saved"]), 2),
        "top_saved": None if plan["top"]["pending"] else plan["top"]["saved"],   # M4: nothing drops → nothing is promised
        "recent": recent_changes(db, org_id),
        # UI-W1: "Where the risk is" bars, the habits score and when the threat data was last checked
        "where": where_rows(payload),
        "systems": systems_rows(payload, order, plan),
        "other_risks_total": other_risk,
        "habits_score": habits.score(habits.answers_of(db, org_id)),
        "last_checked": max((f["last_success_at"] for f in payload["feeds"].values() if f["last_success_at"]), default=None),
        "open_tasks": len(plan["tasks"]),
    }
