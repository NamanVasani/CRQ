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
SANITY_HIGH_INR = 10_00_00_000     # ₹10 crore: without a turnover, a bigger high loss is flagged for a check


def org_band(db, org_id):
    """The organisation's turnover band key, or None when not given."""
    from app.risk.settings import read_settings
    band = read_settings(db, org_id, PREFIX).get("turnover_band")
    return band if band in TURNOVER_BANDS else None


def loss_cap(band):
    """The most one incident on one asset may cost (₹) for this turnover band, or None (no band: no cap)."""
    return TURNOVER_BANDS[band][1] * LOSS_CAP_SHARE if band in TURNOVER_BANDS else None


def company_cap(band):
    """The most the whole company may lose in one simulated year (₹) for this band, or None (no band: no cap)."""
    return TURNOVER_BANDS[band][1] * COMPANY_CAP_SHARE if band in TURNOVER_BANDS else None


def company_note(band, capped_share):
    """Plain words when the company-wide cap trims some simulated years (capped_share = share of years at the cap)."""
    if band not in TURNOVER_BANDS:
        return ("CRQ does not know your turnover, so it cannot check these figures against the size of your business. "
                "Add your turnover in Settings (or My Business) for realistic numbers.")
    if not capped_share:
        return None
    label, turnover = TURNOVER_BANDS[band]
    return (f"In {capped_share * 100:.1f}% of the simulated years the losses added up to more than your yearly turnover "
            f"({label}, counted as about {rupees(turnover)}). CRQ counts such a year as losing at most {rupees(company_cap(band))}: "
            "a business cannot lose more than a year's turnover in one year.")


def loss_note(loss_high, band):
    """A plain-words note for an asset's loss range, or None: "capped at X …" (band) or "please check" (no band)."""
    if loss_high is None:
        return None
    cap = loss_cap(band)
    if cap is not None:
        if loss_high > cap:
            return (f"Capped at {rupees(cap)} based on your turnover: CRQ counts one incident as costing at most half "
                    f"of your yearly turnover ({TURNOVER_BANDS[band][0]}). Your own figure ({rupees(loss_high)}) is kept unchanged.")
        return None
    if loss_high > SANITY_HIGH_INR:
        return (f"This looks very large — please check: one incident could cost up to {rupees(loss_high)}. "
                "Correct the amount, or add your turnover in My Business so CRQ can keep it realistic.")
    return None


def risk_level(expected_loss, band=None):
    """{"level", "rule"}: Low / Medium / High for this expected loss per year, and the rule used in plain words."""
    expected_loss = max(0.0, float(expected_loss or 0))
    if band in TURNOVER_BANDS:
        label, turnover = TURNOVER_BANDS[band]
        share = expected_loss / turnover
        level = LEVELS[0] if share < LOW_SHARE else LEVELS[1] if share < HIGH_SHARE else LEVELS[2]
        rule = (f"Compared with your turnover ({label}, counted as about {rupees(turnover)}): below 1% of turnover is Low, "
                f"1% to 3% is Medium, 3% or more is High. Yours is about {share * 100:.1f}%.")
        return {"level": level, "rule": rule, "share_of_turnover": round(share, 4), "turnover_band": band}
    level = LEVELS[0] if expected_loss < LOW_INR else LEVELS[1] if expected_loss < HIGH_INR else LEVELS[2]
    rule = (f"You have not told CRQ your turnover, so a typical small business is assumed: below {rupees(LOW_INR)} a year is Low, "
            f"{rupees(LOW_INR)} to {rupees(HIGH_INR)} is Medium, {rupees(HIGH_INR)} or more is High. "
            "Add your turnover in My Business for a fairer level.")
    return {"level": level, "rule": rule, "share_of_turnover": None, "turnover_band": None}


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
