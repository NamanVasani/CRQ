"""S3-T4: the version matcher, checked on a table of known cases (Gate G3 needs at least 30).

Ranges come from the recorded real NVD answers (Log4Shell CVE-2021-44228, OpenSSL CVE-2022-0778),
plus a few hand-written rules for edge cases.
"""
import json
from pathlib import Path

import pytest

from app.intel.ranges import parse_nvd
from app.intel.versions import (AFFECTED, LABELS, NOT_AFFECTED, POSSIBLY, UNKNOWN, compare, match_cve,
                                match_range, parse)

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"


def nvd_rules(name, product):
    cve = json.loads((FIXTURES / name).read_text())["vulnerabilities"][0]["cve"]
    return [rule for rule in parse_nvd(cve) if rule["product"] == product]


LOG4SHELL = nvd_rules("nvd_log4shell.json", "cpe:2.3:a:apache:log4j")
OPENSSL = nvd_rules("nvd_openssl.json", "cpe:2.3:a:openssl:openssl")
RULES = {"log4shell": LOG4SHELL, "openssl-0778": OPENSSL,
         "up-to-3.1-incl": [{"version_end": "3.1", "end_including": True}],
         "from-4.0-excl": [{"version_start": "4.0", "start_including": False}],
         "every": [{"all_versions": True}],
         "on-windows": [{"version_end": "5.0", "condition": "only when used with: microsoft:windows"}],
         "bad-bound": [{"version_end": "next-release"}],
         "exchange-2019-cu8": [{"version_exact": "2019-cumulative_update_8"}],
         "none": []}

# (software, version, CVE / rule set, expected label)
CASES = [
    ("Log4j", "2.14.1", "log4shell", AFFECTED),              # the guide's own examples
    ("Log4j", "2.17.1", "log4shell", NOT_AFFECTED),
    ("Log4j", "2.12.2", "log4shell", NOT_AFFECTED),          # a fixed release inside the old range
    ("Log4j", None, "log4shell", UNKNOWN),                   # blank version: never "safe"
    ("Log4j", "", "log4shell", UNKNOWN),
    ("Log4j", "2.15.0", "log4shell", NOT_AFFECTED),          # end excluding: the fix itself
    ("Log4j", "2.14.99", "log4shell", AFFECTED),
    ("Log4j", "2.13.0", "log4shell", AFFECTED),              # start including
    ("Log4j", "2.12.1", "log4shell", AFFECTED),
    ("Log4j", "2.3.1", "log4shell", NOT_AFFECTED),           # the other fixed release
    ("Log4j", "2.3", "log4shell", AFFECTED),
    ("Log4j", "2.0-beta9", "log4shell", AFFECTED),           # listed exact version
    ("Log4j", "2.0-rc2", "log4shell", AFFECTED),
    ("Log4j", "2.0-beta8", "log4shell", NOT_AFFECTED),       # older beta, not listed
    ("Log4j", "1.2.17", "log4shell", NOT_AFFECTED),          # Log4j 1.x
    ("Log4j", "2.4", "log4shell", AFFECTED),                 # 2.4 = 2.4.0 (trailing zero)
    ("Log4j", "2", "log4shell", POSSIBLY),                   # rough: could be any 2.x
    ("Log4j", "3", "log4shell", NOT_AFFECTED),               # rough, but every 3.x is outside
    ("Log4j", "cloud", "log4shell", UNKNOWN),                # provider-patched service
    ("Log4j", "latest", "log4shell", UNKNOWN),
    ("Log4j", "Spring 2026", "log4shell", UNKNOWN),          # can't be read as a version
    ("OpenSSL", "1.1.1m", "openssl-0778", AFFECTED),         # letters after the number
    ("OpenSSL", "1.1.1n", "openssl-0778", NOT_AFFECTED),     # end excluding
    ("OpenSSL", "1.1.1f", "openssl-0778", AFFECTED),
    ("OpenSSL", "1.0.2zc", "openssl-0778", AFFECTED),        # two letters
    ("OpenSSL", "1.0.2zd", "openssl-0778", NOT_AFFECTED),
    ("OpenSSL", "3.0.1", "openssl-0778", AFFECTED),
    ("OpenSSL", "3.0.2", "openssl-0778", NOT_AFFECTED),
    ("OpenSSL", "3.0.10", "openssl-0778", NOT_AFFECTED),     # 10 > 2 as numbers ("10" < "2" as text)
    ("OpenSSL", "1.0.1u", "openssl-0778", NOT_AFFECTED),     # before every range
    ("Tool", "3.1", "up-to-3.1-incl", AFFECTED),             # end including
    ("Tool", "3.1.1", "up-to-3.1-incl", NOT_AFFECTED),
    ("Tool", "4.0", "from-4.0-excl", NOT_AFFECTED),          # start excluding
    ("Tool", "4.0.1", "from-4.0-excl", AFFECTED),
    ("Tool", "0.9", "every", AFFECTED),                      # the source says every version
    ("Tool", "4.2", "on-windows", POSSIBLY),                 # only with another product
    ("Tool", "6.0", "on-windows", NOT_AFFECTED),
    ("Tool", "1.0", "bad-bound", UNKNOWN),                   # range we can't read
    ("Tool", "1.0", "none", UNKNOWN),                        # no range data at all
    ("Exchange", "2019 CU8", "exchange-2019-cu8", POSSIBLY), # rough self-typed version
    ("Exchange", "2016 CU20", "exchange-2019-cu8", NOT_AFFECTED),
]


def test_version_table_has_at_least_30_cases():
    assert len(CASES) >= 30


@pytest.mark.parametrize("software, version, rules, expected", CASES, ids=[f"{c[0]}-{c[1]}-{c[2]}" for c in CASES])
def test_version_known_case(software, version, rules, expected):
    result = match_cve(version, RULES[rules])
    assert result.label == expected, result.reason
    assert result.reason


@pytest.mark.parametrize("smaller, bigger", [("2.9", "2.10"), ("2.0-beta9", "2.0"), ("2.0-rc1", "2.0"), ("2.0-beta9", "2.0-rc1"),
                                              ("1.1.1", "1.1.1a"), ("1.1.1z", "1.1.2"), ("9.9.9", "10.0"), ("2.0", "2.0.1")])
def test_version_order_is_by_parts_not_text(smaller, bigger):
    assert compare(parse(smaller), parse(bigger)) == -1
    assert compare(parse(bigger), parse(smaller)) == 1


def test_version_trailing_zeros_are_equal():
    assert compare(parse("2.4"), parse("2.4.0.0")) == 0


def test_version_self_reported_flag_makes_any_match_possibly():
    assert match_cve("2.14.1", LOG4SHELL, rough=True).label == POSSIBLY
    assert match_cve("2.17.1", LOG4SHELL, rough=True).label == NOT_AFFECTED


def test_version_nothing_unknown_is_labelled_safe():
    """Gate G3: missing, cloud or unreadable versions, and unreadable or missing ranges, are never not_affected."""
    for version in (None, "", "  ", "cloud", "managed", "unknown", "Spring 2026", "v?"):
        for rules in RULES.values():
            assert match_cve(version, rules).label in (UNKNOWN,), (version, rules)
    for version in ("1.0", "2.14.1", "5"):
        assert match_cve(version, []).label == UNKNOWN
        assert match_range(version, {"version_end": "garbage"}).label == UNKNOWN


def test_version_every_result_uses_one_of_the_four_labels():
    for _, version, rules, _ in CASES:
        assert match_cve(version, RULES[rules]).label in LABELS
