"""Guided questionnaire (S2-T4) for owners who don't know product names or versions.

Each question has fixed answers in plain words. An answer other than "no" creates one asset with
its software, labelled "self-reported": the customer's own description, less certain than an
imported list (later stages use the label). "I don't know" for a version is fine: the software is
saved with an unknown version and a warning. A version is saved only when the owner chose one; CRQ
never assumes one (S2-T6: Tally.ERP 9 used to be saved as "6.6"). No loss estimate is asked here; the data-quality
panel (S2-T5) shows what is still missing.

Answers are checked by the same rules as the CSV import and the inventory screens, and saved all
or nothing.
"""
from app.inventory import editing

UNKNOWN = "unknown"

# Each answer: (value, label, software as (vendor, product, version) or None when there is none).
QUESTIONS = (
    {
        "id": "tally", "question": "Do you use Tally for accounts? Which version?",
        "asset": {"name": "Accounts computer (Tally)", "asset_type": "desktop", "criticality_tier": "critical", "internet_facing": False},
        "answers": (
            ("no", "No, we don't use Tally", None),
            ("prime5", "TallyPrime 5.x", ("Tally Solutions", "TallyPrime", "5")),
            ("prime4", "TallyPrime 4.x", ("Tally Solutions", "TallyPrime", "4")),
            ("erp9", "Tally.ERP 9 (older)", ("Tally Solutions", "Tally.ERP 9", None)),
            (UNKNOWN, "Yes, but I don't know the version", ("Tally Solutions", "TallyPrime", None)),
        ),
    },
    {
        "id": "website", "question": "Is your website built on WordPress?",
        "asset": {"name": "Company website", "asset_type": "website", "criticality_tier": "high", "internet_facing": True},
        "answers": (
            ("no", "No / we have no website", None),
            ("wordpress6", "Yes, WordPress 6.x (updated in the last year)", ("WordPress", "WordPress", "6")),
            ("wordpress_old", "Yes, an older WordPress (5.x or below)", ("WordPress", "WordPress", "5")),
            (UNKNOWN, "Yes, but I don't know the version", ("WordPress", "WordPress", None)),
            ("other", "It's a website, but not WordPress / I'm not sure", ("", "Website (platform unknown)", None)),
        ),
    },
    {
        "id": "windows", "question": "Which Windows do staff computers use?",
        "asset": {"name": "Staff computers", "asset_type": "desktops and laptops", "criticality_tier": "high", "internet_facing": False},
        "answers": (
            ("no", "We don't use Windows", None),
            ("win11", "Windows 11", ("Microsoft", "Windows", "11")),
            ("win10", "Windows 10", ("Microsoft", "Windows", "10")),
            ("win7", "Windows 7 or older", ("Microsoft", "Windows", "7")),
            (UNKNOWN, "Windows, but I don't know which", ("Microsoft", "Windows", None)),
        ),
    },
    {
        "id": "email", "question": "Where is your company email?",
        "asset": {"name": "Company email", "asset_type": "email", "criticality_tier": "high", "internet_facing": True},
        "answers": (
            ("no", "We only use personal Gmail / no company email", None),
            ("google", "Google Workspace (Gmail with our own domain)", ("Google", "Workspace", "cloud")),
            ("microsoft", "Microsoft 365 / Outlook", ("Microsoft", "365", "cloud")),
            ("own_server", "Our own mail server", ("", "Mail server (product unknown)", None)),
            (UNKNOWN, "I don't know", ("", "Email service (unknown)", None)),
        ),
    },
    {
        "id": "remote", "question": "Do staff connect to office computers from outside (from home or while travelling)?",
        "asset": {"name": "Remote access", "asset_type": "remote access", "criticality_tier": "critical", "internet_facing": True},
        "answers": (
            ("no", "No", None),
            ("anydesk", "Yes, with AnyDesk", ("AnyDesk", "AnyDesk", None)),
            ("teamviewer", "Yes, with TeamViewer", ("TeamViewer", "TeamViewer", None)),
            ("rdp", "Yes, with Windows Remote Desktop", ("Microsoft", "Remote Desktop Services", None)),
            ("vpn", "Yes, through a VPN", ("", "VPN (product unknown)", None)),
        ),
    },
    {
        "id": "payments", "question": "Do customers pay you online (on your website or by payment link)?",
        "asset": {"name": "Online payments", "asset_type": "payment gateway", "criticality_tier": "critical", "internet_facing": True},
        "answers": (
            ("no", "No", None),
            ("razorpay", "Yes, with Razorpay", ("Razorpay", "Payment Gateway", "cloud")),
            ("payu", "Yes, with PayU", ("PayU", "Payment Gateway", "cloud")),
            ("other", "Yes, with another provider", ("", "Payment gateway (provider unknown)", None)),
        ),
    },
    {
        "id": "database", "question": "Do you keep customer or business data in a database server?",
        "asset": {"name": "Business database", "asset_type": "database", "criticality_tier": "critical", "internet_facing": False},
        "answers": (
            ("no", "No / I don't think so", None),
            ("mysql", "Yes, MySQL or MariaDB", ("Oracle", "MySQL", None)),
            ("mssql", "Yes, Microsoft SQL Server", ("Microsoft", "SQL Server", None)),
            ("postgres", "Yes, PostgreSQL", ("PostgreSQL", "PostgreSQL", None)),
            (UNKNOWN, "Yes, but I don't know which", ("", "Database (product unknown)", None)),
        ),
    },
)
BY_ID = {question["id"]: question for question in QUESTIONS}


def public_questions():
    """The questions and answer choices, for the browser."""
    return [{"id": q["id"], "question": q["question"], "creates": q["asset"]["name"],
             "answers": [{"value": value, "label": label} for value, label, _ in q["answers"]]}
            for q in QUESTIONS]


def answer_question(db, org_id, answers):
    """Turn answers {question id: answer value} into self-reported assets. All or nothing.

    Returns {"ok", "created": [asset names], "errors", "warnings"}.
    """
    errors, warnings, planned = [], [], []
    if not isinstance(answers, dict):
        return {"ok": False, "created": [], "errors": ["send the answers as {question: answer}"], "warnings": []}
    for question_id, value in answers.items():
        question = BY_ID.get(question_id)
        if question is None:
            errors.append(f"unknown question {question_id!r}")
            continue
        choices = {choice: software for choice, _, software in question["answers"]}
        if value not in choices:
            errors.append(f"{question['question']} unknown answer {value!r}")
            continue
        software = choices[value]
        if software is None:
            continue   # "no": nothing to add
        vendor, product, version = software
        data = {**question["asset"], "software": [{"vendor": vendor, "product": product, "version": version or ""}]}
        details, clean_software, problems, notes = editing.check(db, org_id, data)
        if problems:
            errors += [f"{question['asset']['name']}: {problem}" for problem in problems]
            continue
        planned.append((data, {(vendor.lower(), product.lower())} if value == UNKNOWN else set()))
        warnings += [f"{question['asset']['name']}: {note}" for note in notes]
    if not errors and not planned:
        return {"ok": True, "created": [], "errors": [], "warnings": ["nothing to add: every answer was \"no\""]}
    if errors:
        return {"ok": False, "created": [], "errors": errors, "warnings": warnings}
    created = []
    for data, owner_unknown in planned:
        asset, problems, _ = editing.save_asset(db, org_id, data, source="self-reported", owner_unknown=owner_unknown)
        created.append(asset["name"])
    return {"ok": True, "created": created, "errors": [], "warnings": warnings}
