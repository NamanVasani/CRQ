"""S4-T5: convergence (more simulated years → the answer settles) and an honest ± on every ALE."""
import pytest
import math

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

import app.services.assessment as assessment
from app.risk import snapshot
from app.risk.convergence import LOG4SHELL_EXPECTED, PHISHING_EXPECTED, REFERENCE_CASES, format_inr, indian_digits, study
from app.risk.engine import mc_error, summarize_losses


pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


def run(case, years):
    return snapshot.run(REFERENCE_CASES[case]["inputs"], snapshot.DEFAULT_SEED, years)["total"]


def test_convergence_hand_checked_answers():
    # λ rule v3 (deep test): 3% (the per-system cap) × ₹10,05,208.33 = ₹30,156 (v2 was (1 - e^-3.6) × the same = ₹9,77,742)
    assert math.isclose(LOG4SHELL_EXPECTED, 0.03 * 10_05_208.333333, rel_tol=1e-9)
    assert math.isclose(LOG4SHELL_EXPECTED, 30_156.25, rel_tol=1e-6) and math.isclose(PHISHING_EXPECTED, 1_21_319.7, rel_tol=1e-6)   # R1-B: (1 - e^-0.5) × ₹3,08,333 (RISK-T3 λ 0.6: ₹1,39,116)


def test_convergence_reference_cases_match_the_hand_answer_within_the_error():
    for case in ("log4shell_portal", "phishing_only"):
        result = run(case, 100_000)
        expected = REFERENCE_CASES[case]["expected"]
        assert abs(result["ale"] - expected) <= 1.5 * result["ale_error"], (case, result, expected)   # ± is a 95% band


def test_convergence_10k_and_100k_agree_and_the_error_shrinks():
    for case in REFERENCE_CASES:
        small, big = run(case, 10_000), run(case, 100_000)
        assert abs(small["ale"] - big["ale"]) <= small["ale_error"] + big["ale_error"], case
        assert 2.5 < small["ale_error"] / big["ale_error"] < 4.0, case   # about √10 ≈ 3.2


def test_convergence_study_curves_flatten():
    curves = study(sizes=(1_000, 10_000, 100_000))
    for case, rows in curves.items():
        errors = [row["ale_error"] for row in rows]
        assert errors == sorted(errors, reverse=True), case


def test_convergence_format_shows_no_false_precision():
    assert format_inr(12_43_817, 20_000) == "₹12.4 lakh ± 0.2 lakh"
    assert format_inr(1_85_857, 1_776) == "₹1.86 lakh ± 0.02 lakh"
    assert format_inr(3.2e7, 4e5) == "₹3.20 crore ± 0.04 crore"
    assert format_inr(85_000, 3_123) == "₹85,000 ± 3,000"
    assert format_inr(0, 0) == "₹0" and format_inr(12_43_817) == "₹12.4 lakh"
    assert indian_digits(12_345_678) == "1,23,45,678"


def test_convergence_error_is_shown_on_the_dashboard(stored_db):
    data = assessment.dashboard_payload(1)
    assert data["aggregate_ale_error"] > 0 and data["iterations"] == 10_000
    assert all(asset["ale_error"] >= 0 for asset in data["assets"])
    assert data["scenarios"]["total"]["ale_error"] > 0


@given(st.lists(st.floats(0, 1e8), min_size=0, max_size=50))
def test_convergence_error_is_never_negative_or_nan(values):
    error = mc_error(np.array(values))
    assert math.isfinite(error) and error >= 0
    if values:
        assert summarize_losses(np.array(values))["ale_error"] >= 0


def test_convergence_notebook_is_saved_with_its_charts():
    import json
    from pathlib import Path
    notebook = json.loads((Path(__file__).parent.parent / "docs" / "evidence" / "S4" / "S4-T5-convergence.ipynb").read_text())
    assert notebook["nbformat"] == 4
    charts = [c for c in notebook["cells"] if c["cell_type"] == "code" and any("image/svg+xml" in o.get("data", {}) for o in c["outputs"])]
    assert len(charts) == len(REFERENCE_CASES)
    text = "".join("".join(c["source"]) for c in notebook["cells"])
    assert "10,000 vs 100,000" in text and "hand-checked" in text.lower()
