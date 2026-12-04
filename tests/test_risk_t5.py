"""RISK-T5: calibrated loss figures, each with a source or an honest "estimate" label."""
import datetime
import re
from pathlib import Path

from app import calibration
from app.api import calibration as calibration_api
from app.customer import actions, business, profile
from app.risk import scenarios
from tests.fake_request import VIEWER

BOOK = calibration.data()
APP = Path(__file__).resolve().parent.parent / "app"


def test_every_constant_has_a_basis_and_known_sources():
    for key, entry in BOOK["constants"].items():
        assert entry["basis"] in calibration.BASES, key
        assert entry["why"].strip(), key
        assert all(source in BOOK["sources"] for source in entry["sources"]), key
        if entry["basis"] != "estimate":   # sourced / adjusted must name the report they come from
            assert entry["sources"], key


def test_every_source_says_where_and_whether_it_fits_indian_smes():
    for key, source in BOOK["sources"].items():
        assert source["name"] and source["short"] and source["url"].startswith("https://"), key
        assert isinstance(source["year"], int) and source["applies_to_indian_smes"], key
        assert all(f["what"] and f["value"] and f["where"] for f in source["figures"]), key


def test_every_value_the_code_reads_is_in_the_file_and_every_file_value_is_used():
    used = set()
    for path in APP.rglob("*.py"):
        used |= set(re.findall(r'calibration\.value\(f?"([^"]+)"\)', path.read_text(encoding="utf-8")))
    expanded = set()
    for key in used:   # f-strings over the three sizes
        expanded |= {key.replace("{key}", size) for size in business.SIZES} if "{key}" in key else {key}
    assert expanded <= set(BOOK["constants"])
    assert set(BOOK["constants"]) - expanded == set()   # R1-B: typical_turnover_inr is now read by the scenario scaling too


def test_presets_come_from_the_sources_file():
    typical = calibration.value("typical_turnover_inr")
    for size in business.SIZES:
        assert business.PRESETS[size] == calibration.value(f"preset.{size}") == round(typical * business.TURNOVER_SHARES[size])
        assert business.TURNOVER_SHARES[size] == calibration.value(f"size_share.{size}")
    assert business.presets() == {"small": 1_50_000, "medium": 6_00_000, "large": 15_00_000}


def test_levels_caps_scenarios_and_tasks_come_from_the_sources_file():
    assert (profile.LOW_SHARE, profile.HIGH_SHARE) == (calibration.value("level.low_share"), calibration.value("level.high_share"))
    assert (profile.LOW_INR, profile.HIGH_INR) == (3_00_000, 10_00_000)
    typical = calibration.value("typical_turnover_inr")   # 1% and 3% of a typical ₹3 crore turnover (₹9 lakh rounded to ₹10 lakh)
    assert profile.LOW_INR == typical * profile.LOW_SHARE and abs(profile.HIGH_INR - typical * profile.HIGH_SHARE) <= 1_00_000
    assert profile.LOSS_CAP_SHARE == calibration.value("cap.incident_share")
    assert profile.COMPANY_CAP_SHARE == calibration.value("cap.company_share")
    for key, scenario in scenarios.SCENARIOS.items():
        assert scenario["lambda"] == calibration.value(f"scenario.{key}.lambda")
        assert scenario["loss"] == calibration.value(f"scenario.{key}.loss")
        low, likely, high = scenario["loss"]
        assert 0 < low <= likely <= high
    assert actions.UPDATE_COST == calibration.value("task.update_cost")
    for key, task in actions.CONTROL_TASKS.items():
        assert task[1] == calibration.value(f"task.{key}_cost")


def test_ransomware_frequency_follows_the_written_derivation():
    # IRIS 2025: 9.3% a year x 0.60-0.67 (small revenue tiers) = 5.6-6.2% a significant incident;
    # DBIR 2025: ransomware in 88% of SMB breaches → 4.9-5.5% a year; λ = -ln(1 - p) = 0.050-0.056 → 0.06
    import math
    low, high = (-math.log(1 - 0.093 * tier * 0.88) for tier in (0.60, 0.67))
    assert round(low, 3) == 0.05 and round(high, 3) == 0.056
    assert calibration.value("scenario.ransomware.lambda") == round(high, 2) == 0.06


def test_review_date_is_about_a_year_after_the_check():
    checked = datetime.date.fromisoformat(BOOK["checked_on"])
    review = datetime.date.fromisoformat(BOOK["review_by"])
    assert datetime.timedelta(days=300) <= review - checked <= datetime.timedelta(days=400)


def test_older_fixed_sizes_are_still_recognised():
    assert business.size_of({"loss_likely_inr": 25_00_000, "loss_low_inr": 6_25_000}) == "large"
    assert business.size_of({"loss_likely_inr": 15_00_000, "loss_low_inr": 3_75_000}) == "large"


def test_api_lists_sources_and_a_based_on_line():
    result = calibration_api.calibration_sources(VIEWER)
    assert "Cyentia IRIS 2025" in result["based_on"] and "Verizon DBIR 2025" in result["based_on"]
    assert {s["id"] for s in result["sources"]} == set(BOOK["sources"])
    assert {c["key"] for c in result["constants"]} == set(BOOK["constants"])
    assert result["review_by"] == BOOK["review_by"]


def test_wizard_and_scenarios_say_what_they_are_based_on():
    questions = business.public_questions()
    assert "Based on: Cyentia IRIS 2025" in questions["sizes_rule"] and questions["based_on"] == "Cyentia IRIS 2025"
    assert "Verizon DBIR 2025" in scenarios.DEFAULT_SOURCE and "Change it" in scenarios.DEFAULT_SOURCE
