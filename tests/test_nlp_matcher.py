"""S8-T6 (optional): NLP name matching (character 3-gram TF-IDF) compared with the rule-based matcher on
a hand-labelled set grown to 230 rows. Decision, recorded: automatic NLP matching is NOT kept (it made
wrong matches the rules never make); it is kept only as a "did you mean …?" suggestion."""
import csv
import sys
from pathlib import Path

from app.api import findings as findings_api
from app.api import inventory as inventory_api
from app.config import ROOT
from app.intel import names, nlp_names
from tests.fake_request import OWNER

sys.path.insert(0, str(ROOT / "docs"))
import compare_name_matchers as compare  # noqa: E402

FULL = ROOT / "tests" / "fixtures" / "names_labelled_full.csv"
ORIGINAL = ROOT / "tests" / "fixtures" / "names_labelled.csv"


def test_nlp_matcher_labelled_set_grew_to_200_rows_and_keeps_the_original():
    full, original = compare.rows(), list(csv.DictReader(ORIGINAL.open()))
    assert len(full) >= 200
    assert full[:len(original)] == original
    assert len({(r["vendor"], r["product"]) for r in full}) == len(full)   # no duplicate rows


def test_nlp_matcher_comparison_is_reproduced_and_the_decision_follows():
    data = compare.rows()
    tune = [r for r in data if compare.part(r) == "tune"]
    test = [r for r in data if compare.part(r) == "test"]
    chosen, tuned = compare.tune(tune)
    assert chosen == {"high": nlp_names.HIGH, "margin": nlp_names.MARGIN, "low": nlp_names.LOW}   # the module uses them
    assert tuned["wrong"] == 0
    rule = compare.score(test, compare.rule)
    nlp = compare.score(test, lambda v, p: nlp_names.match_with_nlp(v, p, **chosen))
    assert (rule["correct"], rule["wrong"]) == (71, 0) and (nlp["correct"], nlp["wrong"]) == (97, 2)   # the recorded table
    # More accurate, but wrong matches appeared on held-out rows: NOT kept as an automatic matcher.
    assert nlp["accuracy"] > rule["accuracy"] and nlp["wrong"] > rule["wrong"]


def test_nlp_matcher_is_never_used_for_automatic_matching():
    used = sorted(str(path.relative_to(ROOT)) for path in (ROOT / "app").rglob("*.py") if "match_with_nlp" in path.read_text())
    assert used == ["app/intel/nlp_names.py"]
    assert names.match("", "Postgress") is None and names.match("", "Zoho Book") is None   # the rules are unchanged


def test_nlp_matcher_suggests_but_never_guesses_between_equals():
    assert nlp_names.suggest("", "Postgress").entry_id == "postgresql-postgresql"
    assert nlp_names.suggest("", "Zoho Book").product == "Zoho Books"
    assert nlp_names.suggest("", "PostgreSQL") is None              # the rules know it: no suggestion needed
    assert nlp_names.suggest("", "Payment Gateway") is None         # three products fit equally
    assert nlp_names.suggest("", "My custom app") is None           # nothing similar enough
    assert nlp_names.suggest("Oracle", "Microsoft Excel") is None   # the vendor doesn't fit


def test_nlp_matcher_suggestion_is_shown_for_unrecognised_software(stored_db):
    asset = {"name": "Accounts PC", "asset_type": "desktop", "criticality_tier": "medium", "internet_facing": False,
             "software": [{"vendor": "", "product": "Postgress", "version": "15.6"}]}
    assert inventory_api.add_asset(OWNER, asset).status_code == 201
    row = next(s for s in findings_api.findings(OWNER)["software"] if s["software"] == "Postgress")
    assert row["status"].startswith("not recognised") and row["suggestion"]["product"] == "PostgreSQL"
    assert 0.4 <= row["suggestion"]["confidence"] <= 1
