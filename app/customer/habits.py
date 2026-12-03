"""V2-P2: Security Habits, the protections as plain yes/no questions with a score out of 100.

14 questions. The first 5 ARE the existing protections (controls, app.risk.controls): a "yes" changes the
risk numbers with the same labelled factors as before, and the screen shows the ₹ a year it saves (or would
save). The other 9 are good habits the ₹ model does not cover yet (shared passwords, leavers, logs, …):
they count for the score and for the compliance readiness bars (V2-P3), and the screen says so honestly.

Score = yes answers ÷ 14 × 100, rounded (every habit weighs the same: simple to explain).
₹ per habit: the expected loss with the habit minus without it, using the planner's fixed random years
(app.risk.planner.simulate with the same draws), so the difference comes from the habit, not from luck.
Stored: control answers in "controls:answers" (as before); the other habits in "habits:answers".
"""
import copy
import hashlib
import json
from collections import OrderedDict

from app.risk import controls as control_model
from app.risk import planner
from app.risk.settings import read_settings, write_setting
from app.risk.snapshot import collect_inputs

PREFIX = "habits:"
# key, question, kind ("control" = changes the ₹ model; "habit" = score and compliance only)
QUESTIONS = (
    ("mfa", "Do all staff use 2-step login (a code on the phone) for email and remote access?", "control"),
    ("offline_backups", "Do you keep a backup that is not connected to your network, and did you test restoring it in the last 6 months?", "control"),
    ("patching", "Are important security updates installed within 30 days?", "control"),
    ("edr", "Do all computers and servers have modern antivirus that watches for strange behaviour (EDR)?", "control"),
    ("training", "Do staff get security training at least once a year, including practice with fake emails?", "control"),
    ("own_accounts", "Does every person have their own login (no shared passwords)?", "habit"),
    ("leavers", "When someone leaves, is their access removed the same day?", "habit"),
    ("admin_rights", "Do staff use their computers without administrator rights?", "habit"),
    ("wifi", "Is the office Wi-Fi protected by a strong password, with a separate network for guests?", "habit"),
    ("incident_plan", "Do you have a written plan for who to call and what to do if you are hacked?", "habit"),
    ("customer_data", "Do you know where customers' personal data is kept and who can see it?", "habit"),
    ("privacy_notice", "Do you tell customers what personal data you collect and why, and ask for their consent?", "habit"),
    ("logs", "Are computer, server and firewall logs kept for at least 180 days?", "habit"),
    ("report_6h", "Do you know how to report a serious cyber incident to CERT-In within 6 hours?", "habit"),
)
KINDS = {key: kind for key, _, kind in QUESTIONS}
assert {k for k, kind in KINDS.items() if kind == "control"} == set(control_model.CONTROLS)
_cache = OrderedDict()


def answers_of(db, org_id):
    """{key: True/False} for all 14 questions (not answered = no)."""
    controls = read_settings(db, org_id, control_model.PREFIX).get("answers", {})
    habits = read_settings(db, org_id, PREFIX).get("answers", {})
    return {key: bool(controls.get(key) if kind == "control" else habits.get(key)) for key, kind in KINDS.items()}


def score(answers):
    return round(100 * sum(1 for key in KINDS if answers.get(key)) / len(KINDS))


def rupee_effects(inputs):
    """{control: ₹ a year} the difference each protection makes (with it minus without it), others unchanged."""
    key = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()
    if key in _cache:
        return _cache[key]
    draws = planner.Draws()
    effects = {}
    for control in control_model.CONTROLS:
        with_it, without = copy.deepcopy(inputs), copy.deepcopy(inputs)
        with_it["controls"] = {**inputs["controls"], "answers": {**inputs["controls"].get("answers", {}), control: True}}
        without["controls"] = {**inputs["controls"], "answers": {**inputs["controls"].get("answers", {}), control: False}}
        effects[control] = max(0.0, round(planner.simulate(without, draws)["total"] - planner.simulate(with_it, draws)["total"], 2))
    _cache[key] = effects
    while len(_cache) > 16:
        _cache.popitem(last=False)
    return effects


def habits_view(db, org_id):
    answers = answers_of(db, org_id)
    effects = rupee_effects(collect_inputs(db, org_id))
    rows = []
    for key, question, kind in QUESTIONS:
        row = {"key": key, "question": question, "kind": kind, "answer": answers[key], "saved_inr": None}
        if kind == "control":
            row["saved_inr"] = effects[key]
        rows.append(row)
    return {"questions": rows, "score": score(answers), "out_of": 100, "yes": sum(answers.values()), "total": len(QUESTIONS),
            "saved_by_yes_inr": round(sum(r["saved_inr"] for r in rows if r["answer"] and r["saved_inr"]), 2),
            "rule": "Score = your yes answers out of 14, as a number out of 100. Each habit counts the same."}


def check(data):
    """{"answers": {key: bool}} → (answers, errors)."""
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        return {}, ["send {\"answers\": {question: true or false}}"]
    answers, errors = {}, []
    for key, value in data["answers"].items():
        if key not in KINDS:
            errors.append(f"unknown question: {key}")
        elif not isinstance(value, bool):
            errors.append(f"{key}: answer must be true or false")
        else:
            answers[key] = value
    return answers, errors


def save(db, org_id, answers):
    """Merge answers into the stored ones. Returns True when a ₹-model protection changed. Does not commit."""
    controls = {k: v for k, v in answers.items() if KINDS[k] == "control"}
    habits = {k: v for k, v in answers.items() if KINDS[k] == "habit"}
    if controls:
        stored = read_settings(db, org_id, control_model.PREFIX).get("answers", {})
        write_setting(db, org_id, control_model.PREFIX + "answers", {**stored, **controls})
    if habits:
        stored = read_settings(db, org_id, PREFIX).get("answers", {})
        write_setting(db, org_id, PREFIX + "answers", {**stored, **habits})
    return bool(controls)
