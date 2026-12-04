"""Controls questionnaire (S4-T3): simple yes/no questions; each "yes" lowers the related risks by a
documented reduction factor, shown wherever it is used.

A factor of 0.3 means "the risk is multiplied by 0.3" (70% lower). Factors act on how OFTEN a loss
happens (λ) or on how BIG it is (loss), never on anything hidden. Every default factor is a CRQ
rule of thumb, labelled as such; the user can replace any factor (0 to 1) with their own.

Stored in risk_settings: "controls:answers" = {control: true/false}, "controls:factors" =
{"<control>.<target>": factor}. Nothing stored = every answer "no" = no reduction.
"""
import math

CONTROLS_VERSION = "controls-v1"
PREFIX = "controls:"
TARGET_NAMES = {"cve": "software weaknesses (CVE risk)", "phishing": "phishing", "ransomware": "ransomware",
                "stolen_credentials": "stolen password", "misconfiguration": "misconfiguration",
                "supplier_breach": "supplier breach", "payment_fraud": "payment fraud"}
DEFAULT_SOURCE = "CRQ default (rule of thumb, not a measured figure). Change it if you know better."

# control -> question, and its effects: (target, "lambda" or "loss", default factor, why)
CONTROLS = {
    "mfa": {
        "question": "Do all staff use MFA (a code or app on the phone) for email and remote access?",
        "effects": [("stolen_credentials", "lambda", 0.3, "a stolen password alone is no longer enough to log in"),
                    ("phishing", "lambda", 0.8, "phished passwords are less useful to the attacker")],
    },
    "offline_backups": {
        "question": "Do you keep offline (or immutable) backups, and did you test a restore in the last 6 months?",
        "effects": [("ransomware", "loss", 0.5, "you can restore instead of paying or rebuilding, so each incident costs less")],
    },
    "edr": {
        "question": "Is EDR (modern antivirus that watches behaviour) on all computers and servers?",
        "effects": [("ransomware", "lambda", 0.6, "many ransomware attacks are stopped before files are locked"),
                    ("cve", "lambda", 0.8, "some exploits of software weaknesses are detected and blocked")],
    },
    "patching": {
        "question": "Are critical security updates installed within 30 days?",
        "effects": [("cve", "lambda", 0.5, "the window in which a known weakness can be used is much shorter")],
    },
    "training": {
        "question": "Do staff get security training at least once a year (including practice phishing emails)?",
        "effects": [("phishing", "lambda", 0.7, "trained staff report more fake emails instead of clicking"),
                    ("payment_fraud", "lambda", 0.7, "trained staff confirm a bank-detail change by phone before paying")],
    },
}
NO_CONTROL = {"misconfiguration": "no control in this list lowers it yet",
              "supplier_breach": "no control in this list lowers it: you can only choose and watch suppliers"}


def effect_key(control, target):
    return f"{control}.{target}"


def check_update(data):
    """Validate {"answers": {control: bool}, "factors": {"control.target": 0..1 or null}}. Returns (answers, factors, errors)."""
    if not isinstance(data, dict):
        return {}, {}, ["send a JSON object"]
    answers, factors, errors = {}, {}, []
    for control, answer in (data.get("answers") or {}).items():
        if control not in CONTROLS:
            errors.append(f"unknown control: {control}")
        elif not isinstance(answer, bool):
            errors.append(f"{control}: answer must be true or false")
        else:
            answers[control] = answer
    valid = {effect_key(c, e[0]) for c, spec in CONTROLS.items() for e in spec["effects"]}
    for key, value in (data.get("factors") or {}).items():
        if key not in valid:
            errors.append(f"unknown factor: {key}")
        elif value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                    or not math.isfinite(value) or not 0 <= value <= 1):
            errors.append(f"{key}: factor must be a number from 0 to 1 (1 = no reduction)")
        else:
            factors[key] = None if value is None else float(value)
    return answers, factors, errors


def controls_view(stored):
    """Every control with its question, answer and effects (default and used factor, each with its source)."""
    answers, mine = stored.get("answers", {}), stored.get("factors", {})
    rows = []
    for control, spec in CONTROLS.items():
        effects = []
        for target, kind, default, why in spec["effects"]:
            key = effect_key(control, target)
            used = mine.get(key, default)
            effects.append({"key": key, "target": target, "target_name": TARGET_NAMES[target], "kind": kind,
                            "default": default, "factor": used, "why": why, "is_default": key not in mine,
                            "source": DEFAULT_SOURCE if key not in mine else "your value"})
        rows.append({"key": control, "question": spec["question"], "answer": bool(answers.get(control, False)),
                     "effects": effects})
    return {"version": CONTROLS_VERSION, "controls": rows, "not_covered": NO_CONTROL}


def control_factors(stored):
    """{target: {"lambda": x, "loss": y, "applied": [...]}} from the "yes" answers. Every applied factor has its text."""
    result = {}
    for row in controls_view(stored)["controls"]:
        if not row["answer"]:
            continue
        for effect in row["effects"]:
            target = result.setdefault(effect["target"], {"lambda": 1.0, "loss": 1.0, "applied": []})
            target[effect["kind"]] *= effect["factor"]
            what = "how often" if effect["kind"] == "lambda" else "cost per incident"
            target["applied"].append({
                "control": row["key"], "factor": effect["factor"], "kind": effect["kind"], "source": effect["source"],
                "text": f"{row['key'].replace('_', ' ')}: {what} × {effect['factor']:g} ({effect['why']})"})
    return result
