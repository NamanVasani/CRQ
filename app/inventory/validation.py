"""Checking inventory input (S2-T2). One set of rules shared by the CSV import and the inventory
screens (S2-T3), so both always agree.

An ERROR means the input is wrong and must not be saved (missing name, impossible amounts).
A WARNING means it is incomplete but usable (missing version, no loss estimate yet).
"""
import math
import re

TIERS = ("critical", "high", "medium", "low")   # CSV-1: "low" added (smaller default loss and attack rate)
MAX_TEXT = 200
MAX_AMOUNT = 1e13          # ₹10 lakh crore: anything above is a typing mistake
TRUE_WORDS = {"yes", "y", "true", "1"}
FALSE_WORDS = {"no", "n", "false", "0"}
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def text(value):
    return "" if value is None else str(value).strip()


def check_text(label, value, required, errors):
    value = text(value)
    if required and not value:
        errors.append(f"{label} is missing")
    elif len(value) > MAX_TEXT:
        errors.append(f"{label} is longer than {MAX_TEXT} characters")
    elif CONTROL_CHARACTERS.search(value):
        errors.append(f"{label} contains invisible control characters")
    return value


def parse_amount(label, value, errors):
    """A ₹ amount such as 500000, 5,00,000 or ₹5,00,000. Empty gives None."""
    if isinstance(value, bool):
        errors.append(f"{label} must be a number")
        return None
    if isinstance(value, (int, float)):
        amount = float(value)
    else:
        raw = text(value).replace("₹", "").replace(",", "").replace(" ", "")
        if raw.lower().startswith("rs."):
            raw = raw[3:]
        if not raw:
            return None
        try:
            amount = float(raw)
        except ValueError:
            errors.append(f"{label} ({text(value)}) is not a number")
            return None
    if not math.isfinite(amount) or amount < 0:
        errors.append(f"{label} ({text(value)}) must be 0 or more")
        return None
    if amount > MAX_AMOUNT:
        errors.append(f"{label} ({text(value)}) is unrealistically large")
        return None
    return amount


def parse_yes_no(label, value, errors):
    if isinstance(value, bool):
        return value
    word = text(value).lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    errors.append(f"{label} must be yes or no" + (f", got {text(value)!r}" if word else " (it is missing)"))
    return None


def rupees(amount):
    """Indian grouping for messages: 500000 -> 5,00,000."""
    whole = f"{int(round(amount))}"
    if len(whole) <= 3:
        return whole
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])


def validate_asset(data):
    """Check one asset's details. Returns (clean, errors, warnings)."""
    errors, warnings = [], []
    clean = {
        "name": check_text("name", data.get("name"), True, errors),
        "asset_type": check_text("type", data.get("asset_type"), True, errors),
        "owner": check_text("owner", data.get("owner"), False, errors) or None,
    }
    tier = text(data.get("criticality_tier")).lower()
    if tier not in TIERS:
        errors.append(f"criticality must be one of {', '.join(TIERS)}" + (f", got {text(data.get('criticality_tier'))!r}" if tier else " (it is missing)"))
    clean["criticality_tier"] = tier
    clean["internet_facing"] = parse_yes_no("internet_facing", data.get("internet_facing"), errors)

    amounts = [parse_amount(f"loss_{part}", data.get(f"loss_{part}_inr"), errors) for part in ("low", "likely", "high")]
    low, likely, high = amounts
    filled = [a is not None for a in amounts]
    unreadable = any(e.startswith("loss_") for e in errors)
    if all(filled):
        if low > high:
            errors.append(f"loss_low ({rupees(low)}) is bigger than loss_high ({rupees(high)})")
        elif not low <= likely <= high:
            errors.append(f"loss_likely ({rupees(likely)}) must be between loss_low and loss_high")
    elif unreadable:
        pass   # already reported
    elif any(filled):
        errors.append("give all three loss amounts (low, likely, high) or none")
    else:
        warnings.append("no loss estimate yet (its risk counts as ₹0 until you add one)")
    clean.update(loss_low_inr=low, loss_likely_inr=likely, loss_high_inr=high)
    return clean, errors, warnings


def validate_software(data):
    """Check one software entry. Returns (clean or None when the row has no software, errors, warnings)."""
    errors, warnings = [], []
    vendor = check_text("vendor", data.get("vendor"), False, errors)
    product = check_text("product", data.get("product"), False, errors)
    version = check_text("version", data.get("version"), False, errors)
    if not product:
        if vendor or version:
            errors.append("product is missing (vendor or version given without a product)")
        return None, errors, warnings
    if not version:
        warnings.append(f"version of {product} is missing (saved; add it later so CRQ can check it for known security holes)")
    return {"vendor": vendor, "product": product, "version": version or None}, errors, warnings


def software_key(software):
    return (software["vendor"].lower(), software["product"].lower(), (software["version"] or "").lower())
