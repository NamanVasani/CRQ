"""V2-P1: the business profile (yearly turnover band) and the Low / Medium / High risk level.

The risk level compares the expected loss per year with the size of the business:
- turnover band known:   expected loss below 1% of turnover = Low, 1% to below 3% = Medium, 3% or more = High;
- turnover not given:    below ₹3 lakh = Low, ₹3 lakh to below ₹10 lakh = Medium, ₹10 lakh or more = High
                        (RISK-T5: 1% and 3% of a typical ₹3 crore turnover; was ₹5 lakh / ₹25 lakh).
Values come from app/calibration_sources.json (each labelled with its source or "estimate").

Why these numbers (CRQ rules of thumb, documented in docs/v2_customer_rules.md): a loss of about 1% of
turnover is roughly what a small firm can absorb from normal profit without trouble; 3% or more
usually wipes out a large part of a year's profit for an Indian SME (typical net margins 3-10%).
The ₹ bands without turnover assume a typical small business (₹1-5 crore turnover). They are a guide,
not a measured figure, and the screen always says which rule was used.
Stored in risk_settings as "profile:turnover_band" (no new table).

R1-B: the owner can also give the yearly turnover as an exact ₹ figure ("profile:turnover_inr"), the kind of business
("profile:sector"), the number of people ("profile:employees") and how many customer / patient records are kept
("profile:records_band"). The exact figure always wins over the band; the band's middle is used only when no figure was
given (older profiles keep working unchanged, nothing is migrated in the database).

RISK-T2: the turnover also keeps loss figures realistic (docs/v2_customer_rules.md, section 2):
- band known:   one incident on one asset is counted as costing at most LOSS_CAP_SHARE (50%) of the
                band's turnover. The cap is applied while calculating; the owner's typed amounts are never
                changed in the database, and the asset shows "capped at X based on your turnover".
- band unknown: no cap, but an asset whose high loss is above SANITY_HIGH_INR (₹10 crore) is flagged
                "This looks very large — please check".

RISK-T3: a company-wide cap on top of that:
- band known:   the TOTAL simulated loss of one year (every asset + every scenario such as phishing or ransomware)
                is counted as at most COMPANY_CAP_SHARE (100%) of the band's turnover: a business cannot lose more
                than a whole year's turnover in one year (beyond that it has closed). The expected loss is the
                average over 10,000 simulated years, so it stays well below the cap; the cap only trims the worst years.
- band unknown: no cap; the please-check flags stay and the Dashboard asks the owner to add the turnover.
"""
from app import calibration

PREFIX = "profile:"

# band key -> (label, representative turnover in ₹ used for the ratio)
TURNOVER_BANDS = {
    "under_40l": ("Under ₹40 lakh a year", 25_00_000),
    "40l_1_5cr": ("₹40 lakh to ₹1.5 crore", 1_00_00_000),
    "1_5cr_5cr": ("₹1.5 crore to ₹5 crore", 3_00_00_000),
    "5cr_50cr": ("₹5 crore to ₹50 crore", 20_00_00_000),
    "over_50cr": ("More than ₹50 crore", 75_00_00_000),
}
LOW_SHARE, HIGH_SHARE = calibration.value("level.low_share"), calibration.value("level.high_share")
LOW_INR, HIGH_INR = calibration.value("level.low_inr"), calibration.value("level.high_inr")
LEVELS = ("Low", "Medium", "High")
LOSS_CAP_SHARE = calibration.value("cap.incident_share")              # one incident costs at most half a year's turnover (RISK-T2)
COMPANY_CAP_SHARE = calibration.value("cap.company_share")          # all losses of one simulated year: at most one year's turnover (RISK-T3)
DEFAULT_TURNOVER_INR = calibration.value("cap.default_turnover_inr")   # deep test: safe default cap without a turnover
SANITY_HIGH_INR = 10_00_00_000     # ₹10 crore: without a turnover, a bigger high loss is flagged for a check

# R1-B: what the owner tells CRQ at sign-up / in Settings (all optional; stored as profile:<key> in risk_settings)
SECTORS = {
    "ca": "CA / accounting / tax practice",
    "clinic": "Clinic / hospital / diagnostic lab",
    "manufacturing": "Manufacturing",
    "retail": "Retail / trading / distribution",
    "it": "IT services / software",
    "school": "School / college / coaching",
    "other": "Other",
}
RECORDS = {
    "under_1k": "Fewer than 1,000",
    "1k_10k": "1,000 to 10,000",
    "10k_1l": "10,000 to 1 lakh",
    "over_1l": "More than 1 lakh",
}
MAX_TURNOVER_INR = 1_00_000_00_00_000   # ₹1 lakh crore: anything bigger is a typing mistake
MAX_EMPLOYEES = 1_00_000


def org_band(db, org_id):
    """The organisation's turnover band key, or None when not given."""
    from app.risk.settings import read_settings
    band = read_settings(db, org_id, PREFIX).get("turnover_band")
    return band if band in TURNOVER_BANDS else None


def org_profile(db, org_id):
    """R1-B: everything the owner told CRQ about the business (None where not given):
    turnover_band, turnover_inr (exact ₹ figure), sector, employees and records_band."""
    from app.risk.settings import read_settings
    stored = read_settings(db, org_id, PREFIX)
    return {"turnover_band": stored.get("turnover_band") if stored.get("turnover_band") in TURNOVER_BANDS else None,
            "turnover_inr": stored.get("turnover_inr") if valid_turnover(stored.get("turnover_inr")) else None,
            "sector": stored.get("sector") if stored.get("sector") in SECTORS else None,
            "employees": stored.get("employees") if valid_employees(stored.get("employees")) else None,
            "records_band": stored.get("records_band") if stored.get("records_band") in RECORDS else None}


def valid_turnover(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= MAX_TURNOVER_INR


def valid_employees(value):
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_EMPLOYEES


def turnover_of(basis):
    """The yearly turnover (₹) to compare with, or None. basis: a profile dict (exact figure first, else the band's
    middle), a band key, or a ₹ number. R1-B: an exact figure always wins over the band."""
    if isinstance(basis, dict):
        if valid_turnover(basis.get("turnover_inr")):
            return float(basis["turnover_inr"])
        basis = basis.get("turnover_band")
    if valid_turnover(basis):
        return float(basis)
    return float(TURNOVER_BANDS[basis][1]) if isinstance(basis, str) and basis in TURNOVER_BANDS else None


def turnover_words(basis):
    """How the turnover is described: "₹1.5 crore to ₹5 crore, counted as about ₹3 crore" or "about ₹8 crore, your figure"."""
    turnover = turnover_of(basis)
    band = basis.get("turnover_band") if isinstance(basis, dict) else basis
    exact = isinstance(basis, dict) and valid_turnover(basis.get("turnover_inr")) or valid_turnover(basis)
    if turnover is None:
        return None
    if exact:
        return f"about {rupees(turnover)}, your figure"
    return f"{TURNOVER_BANDS[band][0]}, counted as about {rupees(turnover)}"


def loss_cap(band):
    """The most one incident on one asset may cost (₹) for this turnover (band, figure or profile).
    Deep test: without a turnover the typical small business (DEFAULT_TURNOVER_INR) is used, never "no cap"."""
    turnover = turnover_of(band) or DEFAULT_TURNOVER_INR
    return turnover * LOSS_CAP_SHARE


def company_cap(band):
    """The most the whole company may lose in one simulated year (₹), or None (no turnover: the per-incident default
    cap of loss_cap already keeps each incident to a typical small business)."""
    turnover = turnover_of(band)
    return turnover * COMPANY_CAP_SHARE if turnover is not None else None


def company_note(band, capped_share):
    """Plain words when the company-wide cap trims some simulated years (capped_share = share of years at the cap)."""
    if turnover_of(band) is None:
        return ("CRQ does not know your turnover, so it cannot check these figures against the size of your business. "
                "Add your turnover in Settings (or My Business) for realistic numbers.")
    if not capped_share:
        return None
    return (f"In {capped_share * 100:.1f}% of the simulated years the losses added up to more than your yearly turnover "
            f"({turnover_words(band)}). CRQ counts such a year as losing at most {rupees(company_cap(band))}: "
            "a business cannot lose more than a year's turnover in one year.")


def loss_note(loss_high, band):
    """A plain-words note for an asset's loss range, or None: "capped at X …" (turnover known) or "please check" (not)."""
    if loss_high is None:
        return None
    cap = loss_cap(band) if turnover_of(band) is not None else None
    if cap is not None:
        if loss_high > cap:
            return (f"Capped at {rupees(cap)} based on your turnover: CRQ counts one incident as costing at most half "
                    f"of your yearly turnover ({turnover_words(band)}). Your own figure ({rupees(loss_high)}) is kept unchanged.")
        return None
    if loss_high > SANITY_HIGH_INR:
        return (f"This looks very large — please check: one incident could cost up to {rupees(loss_high)}. "
                "Correct the amount, or add your turnover in My Business so CRQ can keep it realistic.")
    return None


def risk_level(expected_loss, band=None):
    """{"level", "rule"}: Low / Medium / High for this expected loss per year, and the rule used in plain words.

    band: a band key, a ₹ turnover or a profile dict (R1-B: the exact turnover is used when the owner gave it)."""
    expected_loss = max(0.0, float(expected_loss or 0))
    turnover = turnover_of(band)
    if turnover is not None:
        share = expected_loss / turnover
        level = LEVELS[0] if share < LOW_SHARE else LEVELS[1] if share < HIGH_SHARE else LEVELS[2]
        rule = (f"Compared with your turnover ({turnover_words(band)}): below 1% of turnover is Low, "
                f"1% to 3% is Medium, 3% or more is High. Yours is about {share * 100:.1f}%.")
        key = band.get("turnover_band") if isinstance(band, dict) else band if isinstance(band, str) else None
        return {"level": level, "rule": rule, "share_of_turnover": round(share, 4), "turnover_band": key,
                "turnover_inr": round(turnover)}
    level = LEVELS[0] if expected_loss < LOW_INR else LEVELS[1] if expected_loss < HIGH_INR else LEVELS[2]
    rule = (f"You have not told CRQ your turnover, so a typical small business is assumed: below {rupees(LOW_INR)} a year is Low, "
            f"{rupees(LOW_INR)} to {rupees(HIGH_INR)} is Medium, {rupees(HIGH_INR)} or more is High. "
            "Add your turnover in Settings for a fairer level.")
    return {"level": level, "rule": rule, "share_of_turnover": None, "turnover_band": None, "turnover_inr": None}


def rupees(value):
    """Short Indian amounts for owners: ₹75,000 · ₹4.2 lakh · ₹1.3 crore."""
    from app.risk.explain import rupees as exact
    value = float(value or 0)
    if abs(value) >= 1_00_00_000:
        return f"₹{value / 1_00_00_000:.1f} crore".replace(".0 ", " ")
    if abs(value) >= 1_00_000:
        return f"₹{value / 1_00_000:.1f} lakh".replace(".0 ", " ")
    return exact(round(value, -2) if abs(value) >= 1000 else value)


def bands():
    return [{"key": key, "label": label} for key, (label, _) in TURNOVER_BANDS.items()]


def choices():
    """The pick-lists for the profile form (sign-up, Settings, My Business)."""
    return {"bands": bands(), "sectors": [{"key": k, "label": v} for k, v in SECTORS.items()],
            "records": [{"key": k, "label": v} for k, v in RECORDS.items()]}


def check_profile(data):
    """Validate a profile change {"turnover_band", "turnover_inr", "sector", "employees", "records_band"} (any subset;
    null clears a field). Returns (clean dict of the fields given, errors). Turnover may be typed as "2,00,00,000"."""
    from app.inventory.validation import parse_amount
    if not isinstance(data, dict):
        return {}, ["send a JSON object"]
    clean, errors = {}, []
    if "turnover_band" in data:
        band = data["turnover_band"]
        if band is not None and band not in TURNOVER_BANDS:
            errors.append("choose one of the turnover bands")
        else:
            clean["turnover_band"] = band
    if "turnover_inr" in data:
        value = data["turnover_inr"]
        if value in (None, ""):
            clean["turnover_inr"] = None
        else:
            amount = parse_amount("turnover", value, []) if isinstance(value, str) else (
                None if isinstance(value, bool) or not isinstance(value, (int, float)) else float(value))
            if amount is None or not valid_turnover(amount):
                errors.append("yearly turnover must be a ₹ amount above ₹0, for example 2,00,00,000 for ₹2 crore, "
                              "or leave it empty (prefer not to say)")
            else:
                clean["turnover_inr"] = round(amount)
    if "sector" in data:
        if data["sector"] is not None and data["sector"] not in SECTORS:
            errors.append("choose one of the kinds of business")
        else:
            clean["sector"] = data["sector"]
    if "employees" in data:
        value = data["employees"]
        if isinstance(value, str) and value.strip().isdigit():
            value = int(value.strip())
        if value in (None, ""):
            clean["employees"] = None
        elif not valid_employees(value):
            errors.append(f"number of people must be a whole number from 1 to {MAX_EMPLOYEES:,}")
        else:
            clean["employees"] = value
    if "records_band" in data:
        if data["records_band"] is not None and data["records_band"] not in RECORDS:
            errors.append("choose one of the record counts")
        else:
            clean["records_band"] = data["records_band"]
    return clean, errors
