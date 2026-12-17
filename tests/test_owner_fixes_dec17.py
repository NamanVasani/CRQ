"""Owner-approved fixes (17 Dec 2026): "no loss expected" instead of "₹0 – ₹0", and "See my systems" on the Dashboard."""
from pathlib import Path

from app.customer import summary

ROOT = Path(__file__).resolve().parent.parent


def test_most_years_says_no_loss_expected_when_the_low_end_is_zero():
    assert summary.range_words(0, 0, 0) == "Most years: no loss expected, average ≈ ₹0"
    assert summary.range_words(0, 40_000, 10_000).startswith("Most years: no loss expected")
    assert summary.range_words(0, 0, 50_000).startswith("Most years: no loss expected, average ≈ ")   # rare bad year
    assert "rare bad year" in summary.range_words(0, 0, 50_000)
    assert summary.range_words(10_000, 40_000, 20_000).startswith("Most years: ₹10,000 to ₹40,000")


def test_dashboard_js_uses_the_same_words():
    for name in ("dashboard.js", "simulation.js"):
        text = (ROOT / "app/web/static/js" / name).read_text(encoding="utf-8")
        assert "o loss expected" in text, name


def test_your_systems_card_link_says_see_my_systems():
    html = (ROOT / "app/web/index.html").read_text(encoding="utf-8")
    assert '<a class="link-strong" href="#business">See my systems</a>' in html
    assert "Edit list" not in html
