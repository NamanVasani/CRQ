"""S3-T5: the name matcher is correct on a 50-row hand-labelled set, and never guesses.

tests/fixtures/names_labelled.csv: vendor, product as a customer might type them, and the
catalogue/alias entry a person chose by hand (blank = there must be NO match).
"""
import csv
import json
import re
from pathlib import Path

from app.intel.names import clean, entries, match, strip_version

LABELLED = Path(__file__).parent / "fixtures" / "names_labelled.csv"


def labelled_rows():
    with LABELLED.open() as handle:
        return list(csv.DictReader(handle))


def test_names_labelled_set_has_at_least_50_rows():
    assert len(labelled_rows()) >= 50


def test_names_hand_labelled_set_is_all_correct():
    wrong = []
    for row in labelled_rows():
        found = match(row["vendor"], row["product"])
        got = found.entry_id if found else ""
        if got != row["expected"]:
            wrong.append((row["vendor"], row["product"], row["expected"], got))
    assert wrong == []


def test_names_clean_removes_case_punctuation_and_filler():
    assert clean("Microsoft® Excel (64-bit) Edition") == "microsoft excel"
    assert clean("Tally.ERP 9") == "tally erp 9"
    assert clean("Notepad++") == "notepad++"
    assert strip_version("log4j 2.14.1") == "log4j" and strip_version("excel 2019") == "excel"


def test_names_ambiguous_or_contradicting_names_are_not_matched():
    assert match("", "Payment Gateway") is None            # Razorpay, PayU and Paytm: don't pick one
    assert match("PayU", "Payment Gateway").entry_id == "payu-payment-gateway"
    assert match("Oracle", "Microsoft Excel") is None       # the vendor contradicts the name
    assert match("Adobe", "Excel") is None


def test_names_no_fuzzy_guessing():
    for typo in ("Exel", "Postgress", "Wordpres", "Log4"):
        assert match("", typo) is None


def test_names_match_gives_the_nvd_name_and_cloud_flag():
    log4j = match("", "Apache Log4j")
    assert log4j.cpe == "cpe:2.3:a:apache:log4j" and not log4j.cloud
    assert match("", "Amazon S3").cloud and match("", "Office 365").cloud
    assert match("", "TallyPrime").cpe is None             # not in NVD: never guessed


def test_names_every_cpe_has_the_right_shape():
    for entry in entries():
        assert entry.get("cpe") is None or re.fullmatch(r"cpe:2\.3:[aho]:[^:]+:[^:]+", entry["cpe"]), entry["id"]
    ids = [entry["id"] for entry in entries()]
    assert len(ids) == len(set(ids))
    extra = json.loads((Path(__file__).parents[1] / "app" / "intel" / "aliases.json").read_text())
    assert set(extra["catalogue_aliases"]) <= set(ids) and set(extra["cloud_catalogue_ids"]) <= set(ids)
