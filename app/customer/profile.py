"""V2-P1: the business profile (yearly turnover band) and the Low / Medium / High risk level.

The risk level compares the expected loss per year with the size of the business:
- turnover band known:   expected loss below 1% of turnover = Low, 1% to below 3% = Medium, 3% or more = High;
- turnover not given:    below ₹5 lakh = Low, ₹5 lakh to below ₹25 lakh = Medium, ₹25 lakh or more = High.

Why these numbers (CRQ rules of thumb, documented in docs/v2_customer_rules.md): a loss of about 1% of
turnover is roughly what a small firm can absorb from normal profit without trouble; 3% or more
usually wipes out a large part of a year's profit for an Indian SME (typical net margins 3-10%).
The ₹ bands without turnover assume a typical small business (₹1-5 crore turnover). They are a guide,
not a measured figure, and the screen always says which rule was used.
Stored in risk_settings as "profile:turnover_band" (no new table).
"""
PREFIX = "profile:"

# band key -> (label, representative turnover in ₹ used for the ratio)
TURNOVER_BANDS = {
    "under_40l": ("Under ₹40 lakh a year", 25_00_000),
    "40l_1_5cr": ("₹40 lakh to ₹1.5 crore", 1_00_00_000),
    "1_5cr_5cr": ("₹1.5 crore to ₹5 crore", 3_00_00_000),
    "5cr_50cr": ("₹5 crore to ₹50 crore", 20_00_00_000),
    "over_50cr": ("More than ₹50 crore", 75_00_00_000),
}
LOW_SHARE, HIGH_SHARE = 0.01, 0.03
LOW_INR, HIGH_INR = 5_00_000, 25_00_000
LEVELS = ("Low", "Medium", "High")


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
    rule = ("You have not told CRQ your turnover, so a typical small business is assumed: below ₹5 lakh a year is Low, "
            "₹5 lakh to ₹25 lakh is Medium, ₹25 lakh or more is High. Add your turnover in My Business for a fairer level.")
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
