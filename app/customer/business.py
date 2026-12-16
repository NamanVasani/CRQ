"""V2-P1: "My Business", a guided wizard in plain questions that fills the inventory by itself.

Each question has a pick-list of products Indian small businesses use (Tally, WordPress, Gmail,
Microsoft 365, …). A choice other than "no" creates one asset with that software, labelled
"self-reported" (the owner's own description). CRQ never guesses a version: a product is saved with
"version unknown" unless the choice names it (S2-T6 rule); the owner can add the version later.

Loss question per asset: "If this stopped or leaked, what would it cost you?"
  Small  = about ₹1.5 lakh  (range ₹37,500 to ₹4.5 lakh)
  Medium = about ₹6 lakh    (range ₹1.5 lakh to ₹18 lakh)
  Large  = about ₹15 lakh   (range ₹3.75 lakh to ₹45 lakh)
RISK-T5: these are 0.5% / 2% / 5% of a typical ₹3 crore turnover (was ₹1 lakh / ₹5 lakh / ₹25 lakh, still
recognised as sizes); every value comes from app/calibration_sources.json with its source or "estimate".
  Custom = the owner's own ₹ figure X as the likely cost, range X/4 to 3X (the same shape as the presets)
  Not sure = no estimate yet (the data-quality list asks for it later).
RISK-T2: when the turnover band is known (My Business asks it first), the sizes follow the business:
  Small = 0.5%, Medium = 2%, Large = 5% of the band's turnover, same range X/4 to 3X (so at most 15% of
  turnover; the engine also caps any incident at 50% of turnover). Without a band the fixed ₹ sizes above stay.
CRQ rules of thumb for Indian SMEs (see docs/v2_customer_rules.md): Small ≈ a few days of lost
sales or a small clean-up; Medium ≈ weeks of disruption, an IT firm's recovery work, unhappy customers;
Large ≈ a serious data leak or ransomware with long downtime, legal and customer costs.

R1-B: the size pre-ticked for each system follows its kind and the sector (size_default.* in
app/calibration_sources.json: the accounts or patient system Large, a brochure website Small, …); sizes use the exact
turnover when the owner gave it. New questions: clinic / hospital software, WhatsApp Business, firewall / VPN and NAS
boxes. A product the owner cannot name (or custom-built software) is never asked for a version.

Saved with the same checks as the inventory screens; all or nothing. An asset name that already
exists is skipped with a note (answering the wizard twice never makes duplicates).
"""
import math

from sqlalchemy import func, select

from app import calibration
from app.db.models import Asset
from app.inventory import editing
from app.inventory.validation import parse_amount

LOW_SHARE, HIGH_MULTIPLE = 0.25, 3
SIZES = ("small", "medium", "large")
PRESETS = {key: calibration.value(f"preset.{key}") for key in SIZES}               # RISK-T5: no turnover given
TURNOVER_SHARES = {key: calibration.value(f"size_share.{key}") for key in SIZES}   # RISK-T2: share of the band's turnover
LEGACY_PRESETS = {"small": 1_00_000, "medium": 5_00_000, "large": 25_00_000}       # before RISK-T5: still read as sizes
SIZE_WORDS = {"small": "Small", "medium": "Medium", "large": "Large"}
MAX_CUSTOM = 1_000_00_00_000   # ₹1,000 crore: anything bigger is a typing mistake
DEFAULT_SIZES = calibration.value("size_default.by_question")    # R1-B: pre-ticked size per kind of system
SECTOR_SIZES = calibration.value("size_default.by_sector")       # R1-B: … changed by the sector

# id, question, asset template, choices: (value, label, (vendor, product, version or None) or None for "no")
QUESTIONS = (
    {"id": "website", "question": "Do you have a website? What is it built with?",
     "asset": {"name": "Company website", "asset_type": "website", "criticality_tier": "high", "internet_facing": True},
     "choices": (("no", "We have no website", None),
                 ("wordpress", "WordPress", ("WordPress", "WordPress", None)),
                 ("shopify", "Shopify (online shop)", ("Shopify", "Shopify", "cloud")),
                 ("wix", "Wix", ("Wix", "Wix", "cloud")),
                 ("other", "Something else / I don't know", ("", "Website (platform unknown)", None)))},
    {"id": "accounting", "question": "Which accounting software do you use?",
     "asset": {"name": "Accounts computer", "asset_type": "desktop", "criticality_tier": "critical", "internet_facing": False},
     "choices": (("no", "None / we use Excel or a CA does it", None),
                 ("tallyprime", "TallyPrime", ("Tally Solutions", "TallyPrime", None)),
                 ("tallyerp9", "Tally.ERP 9 (older Tally)", ("Tally Solutions", "Tally.ERP 9", None)),
                 ("busy", "Busy", ("Busy Infotech", "Busy", None)),
                 ("marg", "Marg ERP", ("Marg ERP", "Marg ERP 9+", None)),
                 ("zoho_books", "Zoho Books (online)", ("Zoho", "Zoho Books", "cloud")),
                 ("quickbooks", "QuickBooks", ("Intuit", "QuickBooks", None)))},
    {"id": "email", "question": "Who provides your company email?",
     "asset": {"name": "Company email", "asset_type": "email", "criticality_tier": "high", "internet_facing": True},
     "choices": (("no", "We only use personal email IDs", None),
                 ("gmail", "Gmail / Google Workspace", ("Google", "Workspace", "cloud")),
                 ("m365", "Microsoft 365 / Outlook", ("Microsoft", "365", "cloud")),
                 ("zoho_mail", "Zoho Mail", ("Zoho", "Zoho Mail", "cloud")),
                 ("rediff", "Rediffmail Pro", ("Rediff", "Rediffmail Pro", "cloud")),
                 ("own_server", "Our own mail server", ("", "Mail server (product unknown)", None)))},
    {"id": "computers", "question": "Which Windows do staff computers use?",
     "asset": {"name": "Staff computers", "asset_type": "desktops and laptops", "criticality_tier": "high", "internet_facing": False},
     "choices": (("no", "We don't use Windows computers", None),
                 ("win11", "Windows 11", ("Microsoft", "Windows", "11")),
                 ("win10", "Windows 10", ("Microsoft", "Windows", "10")),
                 ("win7", "Windows 7 or older", ("Microsoft", "Windows", "7")),
                 ("unknown", "Windows, but I don't know which", ("Microsoft", "Windows", None)))},
    {"id": "remote", "question": "Do staff connect to office computers from outside (home, travel)?",
     "asset": {"name": "Remote access", "asset_type": "remote access", "criticality_tier": "critical", "internet_facing": True},
     "choices": (("no", "No", None),
                 ("anydesk", "Yes, with AnyDesk", ("AnyDesk", "AnyDesk", None)),
                 ("teamviewer", "Yes, with TeamViewer", ("TeamViewer", "TeamViewer", None)),
                 ("rdp", "Yes, with Windows Remote Desktop", ("Microsoft", "Remote Desktop Services", None)),
                 ("vpn", "Yes, through a VPN", ("", "VPN (product unknown)", None)))},
    {"id": "payments", "question": "Do customers pay you online?",
     "asset": {"name": "Online payments", "asset_type": "payment gateway", "criticality_tier": "critical", "internet_facing": True},
     "choices": (("no", "No", None),
                 ("razorpay", "Yes, with Razorpay", ("Razorpay", "Payment Gateway", "cloud")),
                 ("payu", "Yes, with PayU", ("PayU", "Payment Gateway", "cloud")),
                 ("cashfree", "Yes, with Cashfree", ("Cashfree", "Payment Gateway", "cloud")),
                 ("paytm", "Yes, with Paytm for Business", ("Paytm", "Payment Gateway", "cloud")),
                 ("other", "Yes, with another provider", ("", "Payment gateway (provider unknown)", None)))},
    {"id": "files", "question": "Where do you keep shared office files?",
     "asset": {"name": "Shared files", "asset_type": "file storage", "criticality_tier": "high", "internet_facing": True},
     "choices": (("no", "Only on each person's computer", None),
                 ("gdrive", "Google Drive", ("Google", "Drive", "cloud")),
                 ("onedrive", "OneDrive / SharePoint", ("Microsoft", "OneDrive", "cloud")),
                 ("dropbox", "Dropbox", ("Dropbox", "Dropbox", "cloud")),
                 ("nas", "A file server in the office", ("", "File server (product unknown)", None)))},
    {"id": "database", "question": "Do you keep customer or business data in a database server?",
     "asset": {"name": "Business database", "asset_type": "database", "criticality_tier": "critical", "internet_facing": False},
     "choices": (("no", "No / I don't think so", None),
                 ("mysql", "MySQL or MariaDB", ("Oracle", "MySQL", None)),
                 ("mssql", "Microsoft SQL Server", ("Microsoft", "SQL Server", None)),
                 ("postgres", "PostgreSQL", ("PostgreSQL", "PostgreSQL", None)),
                 ("unknown", "Yes, but I don't know which", ("", "Database (product unknown)", None)))},
    # R1-B: systems the audit personas (a CA office, a clinic) use that the questions above missed
    {"id": "clinic_software", "question": "Do you use clinic or hospital software (patients, appointments, billing, lab)?",
     "asset": {"name": "Patient system", "asset_type": "clinic software", "criticality_tier": "critical", "internet_facing": False},
     "choices": (("no", "No / not a clinic", None),
                 ("practo", "Practo Ray / Practo Insta", ("Practo", "Practo Ray", "cloud")),
                 ("ehospital", "eHospital (NIC)", ("NIC", "eHospital", "cloud")),
                 ("custom", "Custom software made for us", ("", "Clinic software (custom-built)", None)),
                 ("other", "Another product / I don't know", ("", "Clinic software (product unknown)", None)))},
    {"id": "whatsapp", "question": "Do you use WhatsApp Business to talk to customers or take orders?",
     "asset": {"name": "WhatsApp Business", "asset_type": "messaging", "criticality_tier": "high", "internet_facing": True},
     "choices": (("no", "No", None),
                 ("business_app", "Yes, the WhatsApp Business app", ("Meta", "WhatsApp Business", "cloud")),
                 ("api", "Yes, through a provider (WhatsApp Business API)", ("Meta", "WhatsApp Business API", "cloud")))},
    {"id": "firewall", "question": "Do you have a firewall or VPN box in the office?",
     "asset": {"name": "Office firewall / VPN", "asset_type": "firewall", "criticality_tier": "critical", "internet_facing": True},
     "choices": (("no", "No / I don't know", None),
                 ("fortigate", "FortiGate (Fortinet)", ("Fortinet", "FortiOS", None)),
                 ("sophos", "Sophos", ("Sophos", "Sophos Firewall", None)),
                 ("sonicwall", "SonicWall", ("SonicWall", "SonicOS", None)),
                 ("cisco", "Cisco", ("Cisco", "ASA", None)),
                 ("other", "Another make", ("", "Firewall / VPN (product unknown)", None)))},
    {"id": "nas", "question": "Do you keep files or backups on a NAS box (network storage) in the office?",
     "hint": "In 2026 the government's I4C warned CA and consulting firms that attackers lock files on NAS boxes that "
             "can be reached from the internet.",
     "asset": {"name": "Network storage (NAS)", "asset_type": "nas", "criticality_tier": "critical", "internet_facing": False},
     "choices": (("no", "No / I don't know", None),
                 ("synology", "Synology", ("Synology", "DiskStation Manager", None)),
                 ("qnap", "QNAP", ("QNAP", "QTS", None)),
                 ("wd", "WD My Cloud", ("Western Digital", "My Cloud", None)),
                 ("other", "Another make", ("", "NAS (product unknown)", None)))},
)
BY_ID = {question["id"]: question for question in QUESTIONS}
LOSS_QUESTION = "If this stopped working or its data leaked, what would it cost you?"


def loss_range(likely):
    return {"loss_low_inr": round(likely * LOW_SHARE, 2), "loss_likely_inr": float(likely),
            "loss_high_inr": round(likely * HIGH_MULTIPLE, 2)}


def default_range(tier, band=None):
    """The ₹ range CRQ fills in for a system of this importance when the owner gives none (CSV / quick add)."""
    sizes = presets(band)
    if tier not in ("critical", "high", "medium", "low"):
        return None
    likely = sizes["small"] * 0.5 if tier == "low" else sizes[{"critical": "large", "high": "medium", "medium": "small"}[tier]]
    return loss_range(likely)


def is_default_loss(asset, band=None):
    """Deep test: True when the asset's ₹ range is exactly CRQ's default for its importance (the owner typed nothing)."""
    found = default_range(asset.criticality_tier, band)
    return bool(found) and all(math.isclose(getattr(asset, key) or 0.0, value, rel_tol=1e-9, abs_tol=0.01)
                               for key, value in found.items())


def rescale_defaults(db, org_id, old_band, new_band):
    """Deep test: when the turnover changes, systems still on CRQ's default ₹ range move to the new default
    (the owner's own figures are never touched). Returns how many changed. Does not commit."""
    changed = 0
    for asset in db.scalars(select(Asset).where(Asset.org_id == org_id)):
        if is_default_loss(asset, old_band):
            for key, value in default_range(asset.criticality_tier, new_band).items():
                setattr(asset, key, value)
            changed += 1
    return changed


def presets(band=None):
    """{size: likely ₹}: shares of the turnover when known (RISK-T2; R1-B: the exact figure first), else the fixed ₹ sizes."""
    from app.customer.profile import turnover_of
    turnover = turnover_of(band)
    if turnover is not None:
        return {key: round(turnover * share) for key, share in TURNOVER_SHARES.items()}
    return dict(PRESETS)


def default_size(question_id, sector=None):
    """R1-B: the size pre-ticked for this kind of system in this sector ("medium" when no rule)."""
    return SECTOR_SIZES.get(sector or "", {}).get(question_id) or DEFAULT_SIZES.get(question_id, "medium")


def asks_version(software):
    """R1-B: only a named product with no fixed version (e.g. cloud) is asked for its version."""
    return software is not None and bool(software[0]) and software[2] is None


def size_of(asset, band=None):
    """"small" / "medium" / "large" when the asset's loss matches a preset (fixed, or of this band), "custom", or None."""
    likely = asset.get("loss_likely_inr")
    if likely is None:
        return None
    for table in (presets(band), PRESETS, LEGACY_PRESETS):
        for key, value in table.items():
            if abs(likely - value) < 1 and loss_range(value)["loss_low_inr"] == asset.get("loss_low_inr"):
                return key
    return "custom"


def size_choices(band=None):
    from app.customer.profile import rupees
    return [{"key": key, "label": SIZE_WORDS[key], "likely_inr": value,
             "words": f"about {rupees(value)} (between {rupees(value * LOW_SHARE)} and {rupees(value * HIGH_MULTIPLE)})"}
            for key, value in presets(band).items()]


def public_questions(band=None):
    from app.customer.profile import RECORDS, TURNOVER_BANDS, turnover_of
    sector = band.get("sector") if isinstance(band, dict) else None
    return {"questions": [{"id": q["id"], "question": q["question"], "creates": q["asset"]["name"], "hint": q.get("hint", ""),
                           "default_size": default_size(q["id"], sector),
                           "choices": [{"value": value, "label": label, "asks_version": asks_version(software)}
                                       for value, label, software in q["choices"]]}
                          for q in QUESTIONS],
            # R1-B: asked in the wizard and saved in the business profile (not a system)
            "records_question": {"question": "About how many customer or patient records do you keep?",
                                 "choices": [{"value": key, "label": label} for key, label in RECORDS.items()]},
            "loss_question": LOSS_QUESTION,
            "sizes": size_choices(band),
            # RISK-T2: the wizard asks the turnover first; the size words follow the answer ("" = not given)
            "sizes_by_band": {key: size_choices(key) for key in ("", *TURNOVER_BANDS)},
            "sizes_rule": ("Sizes follow your turnover: Small 0.5%, Medium 2%, Large 5% of it." if turnover_of(band) is not None
                           else "Fixed sizes for a typical small business. Add your turnover for sizes that fit your business.")
                          + " Based on: " + calibration.based_on([f"size_share.{key}" for key in SIZES]) + ", adjusted for Indian SMEs.",
            "based_on": calibration.based_on([f"size_share.{key}" for key in SIZES])}


def check_loss(loss, errors, band=None):
    """None (not sure) or the ₹ range for a size key / {"custom": amount}. Sizes follow the turnover band when known."""
    if loss in (None, "", "unsure"):
        return None
    if isinstance(loss, str) and loss in PRESETS:
        return loss_range(presets(band)[loss])
    if isinstance(loss, dict) and "custom" in loss:
        amount = parse_amount("cost", loss["custom"], errors)
        if amount is None:
            if not errors:
                errors.append("type a ₹ amount")
            return None
        if not 0 < amount <= MAX_CUSTOM:
            errors.append("the cost must be more than ₹0 and at most ₹1,000 crore")
            return None
        return loss_range(amount)
    errors.append("choose Small, Medium, Large, your own ₹ amount or Not sure")
    return None


def apply_wizard(db, org_id, data):
    """{"answers": {question id: choice}, "losses": {question id: size}} → self-reported assets. All or nothing.

    Returns {"ok", "created": [names], "skipped": [names], "errors", "warnings"}."""
    if not isinstance(data, dict) or not isinstance(data.get("answers", {}), dict) or not isinstance(data.get("losses", {}), dict):
        return {"ok": False, "created": [], "skipped": [], "errors": ["send {answers: {...}, losses: {...}}"], "warnings": []}
    answers, losses = data.get("answers") or {}, data.get("losses") or {}
    from app.customer.profile import org_profile
    band = org_profile(db, org_id)   # R1-B: exact turnover and sector
    errors, warnings, planned, skipped = [], [], [], []
    for question_id, value in answers.items():
        question = BY_ID.get(question_id)
        if question is None:
            errors.append(f"unknown question {question_id!r}")
            continue
        choices = {choice: software for choice, _, software in question["choices"]}
        if value not in choices:
            errors.append(f"{question['question']} unknown answer {value!r}")
            continue
        software = choices[value]
        if software is None:
            continue
        name = question["asset"]["name"]
        if db.scalar(select(Asset.id).where(Asset.org_id == org_id, func.lower(Asset.name) == name.lower())):
            skipped.append(name)
            continue
        loss_errors = []
        # R1-B: no answer = the size pre-ticked for this kind of system and sector
        loss = check_loss(losses.get(question_id, default_size(question_id, band.get("sector"))), loss_errors, band)
        errors += [f"{name}: {e}" for e in loss_errors]
        vendor, product, version = software
        asset = {**question["asset"], **(loss or {}),
                 "software": [{"vendor": vendor, "product": product, "version": version or ""}]}
        _, _, problems, notes = editing.check(db, org_id, asset)
        errors += [f"{name}: {problem}" for problem in problems]
        warnings += [f"{name}: {note}" for note in notes]
        planned.append((asset, {(vendor.lower(), product.lower())} if asks_version(software) else set()))
    if errors:
        return {"ok": False, "created": [], "skipped": skipped, "errors": errors, "warnings": warnings}
    created = []
    for asset, owner_unknown in planned:
        saved, problems, _ = editing.save_asset(db, org_id, asset, source="self-reported", owner_unknown=owner_unknown)
        created.append(saved["name"])
    if skipped:
        warnings.append("already in your list, so not added again: " + ", ".join(skipped))
    if not created and not skipped:
        warnings.append("nothing to add: every answer was \"no\"")
    return {"ok": True, "created": created, "skipped": skipped, "errors": [], "warnings": warnings}
