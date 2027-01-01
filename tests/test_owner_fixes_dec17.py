"""Owner-approved fixes (17 Dec 2026): "no loss expected" instead of "₹0 – ₹0", and "See my systems" on the Dashboard."""
from pathlib import Path

from app.customer import summary

ROOT = Path(__file__).resolve().parent.parent


def test_range_words_say_how_often_and_how_much_never_a_contradiction():
    """fix-8: replaced "Most years: no loss expected" next to "Expected ≈ ₹7.8 lakh" (it read as a contradiction)."""
    assert summary.range_words(0, 0, 0) == ""   # an empty account: no text
    low = summary.range_words(0.125, 62_40_000, 7_80_000)
    assert low == ("In most years nothing happens, but about 1 year in 8 an attack costs around ₹62.4 lakh. "
                   "Averaged over the years, that is ≈ ₹7.8 lakh a year.")
    high = summary.range_words(0.9, 2_00_000, 1_80_000)
    assert high.startswith("Most years bring some loss: about 9 years in 10") and "≈ ₹1.8 lakh a year" in high
    assert summary.range_words(1.0, 50_000, 50_000).startswith("Almost every year brings some loss")


def test_dashboard_js_shows_the_servers_words():
    text = (ROOT / "app/web/static/js/dashboard.js").read_text(encoding="utf-8")
    assert "likely_range.words" in text and "no loss expected" not in text


def test_your_systems_card_link_says_see_my_systems():
    html = (ROOT / "app/web/index.html").read_text(encoding="utf-8")
    assert '<a class="link-strong" href="#business?list" id="dash-see-systems">See my systems</a>' in html
    assert "Edit list" not in html
