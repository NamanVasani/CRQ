"""V2-P1/P2: the Action Plan, a ranked to-do list built from what CRQ already knows.

Tasks come from two places, never typed in by the owner:
1. every program with counted weaknesses (affected / possibly affected / listed by you) on an asset:
   "Update <program> on <asset>" (fixes those CVEs on that asset);
2. every protection (control) answered "no": e.g. "Turn on 2-step login (MFA)".
Each task has a typical cost and time (CRQ rules of thumb for a small Indian business, documented in
docs/v2_customer_rules.md) and its ₹ saved per year, which is the budget planner's saving of that task
alone (app.risk.planner: same random years before and after, so the difference is the fix, not luck).

With a budget the planner's knapsack picks the best set within it ("in your budget"). "Mark done":
- a protection task sets that protection to "yes" (the risk numbers change at once);
- an update task is ticked off; the risk drops once the new version is entered in My Business and
  CRQ re-checks it (until then the weakness still counts: unknown is never treated as safe).
Stored in risk_settings as "actions:done" = {task key: date} (no new table).
"""
import hashlib
import json
from collections import OrderedDict

from sqlalchemy import select

from app import calibration
from app.clock import utcnow
from app.customer import habits
from app.db.models import COUNTED_LABELS, Asset, asset_cve_labels
from app.risk import controls as control_model
from app.risk import planner
from app.risk.settings import read_settings, write_setting
from app.risk.snapshot import collect_inputs

PREFIX = "actions:"
UPDATE_COST, UPDATE_HOURS = calibration.value("task.update_cost"), 2   # costs: app/calibration_sources.json (RISK-T5)
# control -> (task in plain words, typical one-time cost ₹, hours of work, time in words)
CONTROL_TASKS = {
    "mfa": ("Turn on 2-step login (MFA) for email and remote access", calibration.value("task.mfa_cost"), 8, "about 1 day"),
    "patching": ("Switch on automatic security updates on every computer", calibration.value("task.patching_cost"), 2, "about 2 hours"),
    "offline_backups": ("Keep an offline backup and test that it restores", calibration.value("task.offline_backups_cost"), 8, "about 1 day"),
    "training": ("Give staff a short security and fake-email (phishing) training", calibration.value("task.training_cost"), 4, "about half a day"),
    "edr": ("Install modern antivirus (EDR) on all computers and servers", calibration.value("task.edr_cost"), 16, "about 2 days"),
}
_cache = OrderedDict()
CACHE_SIZE = 32


def done_marks(db, org_id):
    return read_settings(db, org_id, PREFIX).get("done", {})


def update_tasks(db, org_id):
    """One task per (asset, program) with counted weaknesses."""
    tasks = []
    for asset in db.scalars(select(Asset).where(Asset.org_id == org_id).order_by(Asset.name)):
        counted = asset_cve_labels(asset)
        checked = {finding.software_id for finding in asset.findings}
        for software in asset.software:
            if software.id in checked:
                cves = sorted({f.cve_id for f in asset.findings if f.software_id == software.id and f.label in COUNTED_LABELS})
            else:
                cves = sorted(cve for cve in software.cve_list if cve in counted)
            if not cves:
                continue
            product = software.product + (f" {software.version}" if software.version else "")
            tasks.append({"key": f"update:{asset.id}:{software.id}", "kind": "update",
                          "task": f"Update {product} on {asset.name}", "cost_inr": UPDATE_COST, "hours": UPDATE_HOURS,
                          "time": "about 2 hours", "cves": cves, "asset_id": asset.id,
                          "fixes": [{"asset_id": asset.id, "cve_id": cve} for cve in cves], "controls": [],
                          "why": f"{len(cves)} known weakness(es) in this program can be used by attackers."})
    return tasks


def control_tasks(answers):
    tasks = []
    for key, (text, cost, hours, time) in CONTROL_TASKS.items():
        if answers.get(key):
            continue
        tasks.append({"key": f"control:{key}", "kind": "habit", "task": text, "cost_inr": cost, "hours": hours, "time": time,
                      "cves": [], "fixes": [], "controls": [key],
                      "why": control_model.CONTROLS[key]["effects"][0][3].capitalize() + "."})
    return tasks


def _planned(inputs, options, budget):
    key = hashlib.sha256(json.dumps([inputs, options, budget], sort_keys=True, default=str).encode()).hexdigest()
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    result = planner.plan(inputs, options, budget)
    _cache[key] = result
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return result


def action_plan(db, org_id, budget=None):
    """{"tasks": open tasks ranked by ₹ saved, "done": ticked-off tasks, "budget", "within_budget", "spent_inr", "saved_inr"}."""
    inputs = collect_inputs(db, org_id)
    marks = done_marks(db, org_id)
    answers = inputs["controls"].get("answers", {})
    updates = update_tasks(db, org_id)
    # R1-C: a habit task is done exactly when its Security Habits answer is "yes" (one source of truth);
    # the mark only remembers the date it was ticked.
    done = [{**task, "done_on": marks[task["key"]]} for task in updates if task["key"] in marks]
    done += [{"key": f"control:{key}", "kind": "habit", "task": CONTROL_TASKS[key][0], "done_on": marks.get(f"control:{key}", ""),
              "cves": []} for key in CONTROL_TASKS if answers.get(key)]
    open_tasks = [task for task in updates if task["key"] not in marks] + control_tasks(answers)
    names = set()
    for task in open_tasks:   # the planner needs unique names
        name, number = task["task"], 2
        while name.lower() in names:
            name, number = f"{task['task']} ({number})", number + 1
        names.add(name.lower())
        task["name"] = name
    result = {"tasks": [], "done": done, "budget": budget, "within_budget": None, "spent_inr": 0, "saved_inr": 0}
    if not open_tasks:
        return result
    options = [{"name": t["name"], "cost_inr": t["cost_inr"], "fixes": t["fixes"], "controls": t["controls"]} for t in open_tasks]
    total_cost = sum(t["cost_inr"] for t in open_tasks)
    planned = _planned(inputs, options, total_cost if budget is None else budget)
    saving = {option["name"]: option["reduction_alone"] for option in planned["options"]}
    chosen = {option["name"] for option in planned["chosen"]}
    for task in open_tasks:
        task["saved_inr"] = max(0.0, round(saving.get(task["name"], 0.0), 2))
        task["in_budget"] = task["name"] in chosen if budget is not None else None
        del task["fixes"], task["controls"]
    open_tasks.sort(key=lambda t: (-t["saved_inr"], t["cost_inr"], t["task"]))
    result["tasks"] = open_tasks
    if budget is not None:
        result.update(within_budget=sum(1 for t in open_tasks if t["in_budget"]), spent_inr=planned["spent_inr"],
                      saved_inr=max(0.0, planned["reduction"]))
    return result


def quickest_fix(plan):
    """The task with the least work that still saves money (ties: the bigger saving)."""
    useful = [task for task in plan["tasks"] if task["saved_inr"] > 0]
    return min(useful, key=lambda t: (t["hours"], t["cost_inr"], -t["saved_inr"])) if useful else None


def mark(db, org_id, key, done):
    """Tick a task off (done=True) or put it back. Returns an error text or None. Does not commit."""
    valid = {task["key"] for task in update_tasks(db, org_id)} | {f"control:{k}" for k in CONTROL_TASKS}
    if key not in valid:
        return "unknown task"
    marks = dict(done_marks(db, org_id))
    if done:
        marks[key] = utcnow()[:10]
    else:
        marks.pop(key, None)
    write_setting(db, org_id, PREFIX + "done", marks or None)
    if key.startswith("control:"):   # R1-C: the same answer the Security Habits page shows
        habits.save(db, org_id, {key.split(":", 1)[1]: bool(done)}, sync_actions=False)
    return None


def sync_from_habits(db, org_id, controls):
    """R1-C: Security Habits answered {control: yes/no}: tick the matching task off (with today's date) or put it back."""
    marks = dict(done_marks(db, org_id))
    for control, yes in controls.items():
        key = f"control:{control}"
        if yes:
            marks.setdefault(key, utcnow()[:10])
        else:
            marks.pop(key, None)
    if marks != done_marks(db, org_id):
        write_setting(db, org_id, PREFIX + "done", marks or None)
