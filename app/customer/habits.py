"""V2-P2: the security habits (Action Plan habit tasks since merge-habits), the protections as plain yes/no questions with a score out of 100.

16 questions (FIX-M2 added 2 payment-safety questions). The first 5 ARE the existing protections (controls, app.risk.controls): a "yes" changes the
risk numbers with the same labelled factors as before, and the screen shows the ₹ a year it saves (or would
save). The other 9 are good habits the ₹ model does not cover yet (shared passwords, leavers, logs, …):
they count for the score and for the compliance readiness bars (V2-P3), and the screen says so honestly.

Score = yes answers ÷ number of questions × 100, rounded (every habit weighs the same: simple to explain).
₹ per habit: the expected loss with the habit minus without it, using the planner's fixed random years
(app.risk.planner.simulate with the same draws), so the difference comes from the habit, not from luck.
Stored: control answers in "controls:answers" (as before); the other habits in "habits:answers".
UI-W2: a third answer, "Not sure" ("unsure"): stored as no (it does not count for the score or the ₹ model,
because CRQ cannot assume a protection it is not sure of) and remembered in "habits:unsure", so the screen shows
"Not sure" and the owner can come back to it.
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
    ("mfa", "Does everyone use 2-step login (a code on the phone) for email and remote access?", "control"),
    ("offline_backups", "Do you keep a backup copy that is not connected to your computers, and have you tried restoring it in the last 6 months?", "control"),
    ("patching", "Are updates installed on computers within 30 days (Windows Update switched on)?", "control"),
    ("edr", "Do all computers have good antivirus that watches for attacks (for example Microsoft Defender switched on, or a paid business antivirus)?", "control"),
    ("training", "Do staff get a short security lesson at least once a year, including how to spot fake emails?", "control"),
    # FIX-M2: payment safety (fake "our bank details changed" emails, UPI / QR tricks)
    ("pay_verify", "When a supplier or client says their bank details changed, do you phone them on a number you already know before paying?", "habit"),
    ("pay_dual", "Does a second person check and approve payments above a set amount before they are sent?", "habit"),
    ("own_accounts", "Does every person have their own login (no shared passwords)?", "habit"),
    ("leavers", "When someone leaves, is their access removed the same day?", "habit"),
    ("admin_rights", "Do staff use their computers without administrator rights?", "habit"),
    ("wifi", "Is the office Wi-Fi protected by a strong password, with a separate network for guests?", "habit"),
    ("incident_plan", "Do you have a written plan for who to call and what to do if you are hacked?", "habit"),
    ("customer_data", "Do you know where customers' personal data is kept and who can see it?", "habit"),
    ("privacy_notice", "Do you tell customers what personal data you collect and why, and ask for their consent?", "habit"),
    ("logs", "Do your computers and firewall keep their activity records (logs) for at least 6 months?", "habit"),
    ("report_6h", "Do you know how to report a serious cyber attack to the government's CERT-In team within 6 hours?", "habit"),
)
KINDS = {key: kind for key, _, kind in QUESTIONS}
assert {k for k, kind in KINDS.items() if kind == "control"} == set(control_model.CONTROLS)
_cache = OrderedDict()


def answers_of(db, org_id):
    """{key: True/False} for every question (not answered = no)."""
    controls = read_settings(db, org_id, control_model.PREFIX).get("answers", {})
    habits = read_settings(db, org_id, PREFIX).get("answers", {})
    return {key: bool(controls.get(key) if kind == "control" else habits.get(key)) for key, kind in KINDS.items()}


def answered_of(db, org_id):
    """FIX-M2: the questions the owner has answered at least once (yes, no or not sure); the rest show "not answered"."""
    controls = read_settings(db, org_id, control_model.PREFIX).get("answers", {})
    habits = read_settings(db, org_id, PREFIX)
    return set(controls) | set(habits.get("answers", {})) | set(habits.get("unsure", []))


def unsure_of(db, org_id):
    return set(read_settings(db, org_id, PREFIX).get("unsure", []))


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
    unsure = unsure_of(db, org_id)
    answered = answered_of(db, org_id)
    effects = rupee_effects(collect_inputs(db, org_id))
    rows = []
    for key, question, kind in QUESTIONS:
        state = ("yes" if answers[key] else "unsure" if key in unsure else "no" if key in answered else "unanswered")
        row = {"key": key, "question": question, "kind": kind, "answer": answers[key], "state": state, "saved_inr": None}
        if kind == "control":
            row["saved_inr"] = effects[key]
        rows.append(row)
    return {"questions": rows, "score": score(answers), "out_of": 100, "yes": sum(answers.values()), "total": len(QUESTIONS),
            "saved_by_yes_inr": round(sum(r["saved_inr"] for r in rows if r["answer"] and r["saved_inr"]), 2),
            "unsure": sum(1 for r in rows if r["state"] == "unsure"),
            "unanswered": sum(1 for r in rows if r["state"] == "unanswered"),
            "rule": f"Score = your yes answers out of {len(QUESTIONS)}, as a number out of 100. Each habit counts the same. "
                    "\"Not sure\" and unanswered questions count as no until you check."}


def check(data):
    """{"answers": {key: true, false or "unsure"}} → (answers, errors)."""
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        return {}, ["send {\"answers\": {question: true, false or \"unsure\"}}"]
    answers, errors = {}, []
    for key, value in data["answers"].items():
        if key not in KINDS:
            errors.append(f"unknown question: {key}")
        elif not isinstance(value, bool) and value != "unsure":
            errors.append(f"{key}: answer must be true, false or \"unsure\"")
        else:
            answers[key] = value
    return answers, errors


def save(db, org_id, answers, sync_actions=True):
    """Merge answers into the stored ones. Returns True when a ₹-model protection changed. Does not commit.
    "unsure" is stored as no, and the key is remembered as not sure; yes or no forgets it."""
    stored_unsure = read_settings(db, org_id, PREFIX).get("unsure", [])
    unsure = set(stored_unsure)
    for key, value in answers.items():
        if value == "unsure":
            unsure.add(key)
        else:
            unsure.discard(key)
    if sorted(unsure) != sorted(stored_unsure):
        write_setting(db, org_id, PREFIX + "unsure", sorted(unsure) or None)
    answers = {k: (v is True) for k, v in answers.items()}
    controls = {k: v for k, v in answers.items() if KINDS[k] == "control"}
    habits = {k: v for k, v in answers.items() if KINDS[k] == "habit"}
    if controls:
        stored = read_settings(db, org_id, control_model.PREFIX).get("answers", {})
        write_setting(db, org_id, control_model.PREFIX + "answers", {**stored, **controls})
    if sync_actions:   # R1-C: the Action Plan shows the same answer (its task is done or open again)
        from app.customer import actions
        actions.sync_from_habits(db, org_id, answers)
    if habits:
        stored = read_settings(db, org_id, PREFIX).get("answers", {})
        write_setting(db, org_id, PREFIX + "answers", {**stored, **habits})
    return bool(controls)
