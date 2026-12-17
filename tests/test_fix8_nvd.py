"""fix-8 finding 7: the free NVD API key (header + faster rate), polite rate without it, 429s retried, resume next run,
the key never logged."""
import io
import json
import logging
import urllib.error

import pytest

from app.intel import adapters, feeds

KEY = "test-key-1234-never-log-me"
ANSWER = {"vulnerabilities": [{"cve": {"metrics": {"cvssMetricV31": [{"type": "Primary", "cvssData": {
    "baseScore": 9.8, "version": "3.1"}}]}, "lastModified": "2026-12-01"}}]}


class FakeNvd:
    def __init__(self, fail_429=0):
        self.headers, self.fail_429, self.calls = [], fail_429, 0

    def __call__(self, request, timeout=30):
        if "nvd.nist.gov" not in request.full_url:   # EPSS / KEV: offline here
            raise urllib.error.URLError("offline")
        self.calls += 1
        self.headers.append(dict(request.header_items()))
        if self.fail_429:
            self.fail_429 -= 1
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {"Retry-After": "1"}, io.BytesIO(b""))
        return io.BytesIO(json.dumps(ANSWER).encode())


@pytest.fixture
def waits(monkeypatch):
    seen = []
    monkeypatch.setattr(adapters, "sleep", seen.append)
    return seen


def test_case8_with_the_key_the_header_is_sent_and_the_faster_rate_used(monkeypatch, waits, caplog):
    monkeypatch.setenv("NVD_API_KEY", KEY)
    fake = FakeNvd()
    monkeypatch.setattr(adapters, "urlopen", fake)
    caplog.set_level(logging.DEBUG)
    _, _, cvss, errors = feeds.collect_live_intel(["CVE-2024-0001", "CVE-2024-0002", "CVE-2024-0003"])
    assert cvss["CVE-2024-0001"] == (9.8, "3.1") and not errors["nvd"]
    assert all(h.get("Apikey") == KEY for h in fake.headers)
    assert waits.count(0.6) == 2 and 6.0 not in waits
    assert KEY not in caplog.text


def test_case8_without_the_key_the_old_polite_rate_and_no_header(monkeypatch, waits):
    monkeypatch.delenv("NVD_API_KEY", raising=False)
    fake = FakeNvd()
    monkeypatch.setattr(adapters, "urlopen", fake)
    feeds.collect_live_intel(["CVE-2024-0001", "CVE-2024-0002"])
    assert all("Apikey" not in h for h in fake.headers)
    assert waits.count(6.0) == 1 and 0.6 not in waits


def test_case8_a_429_is_retried_with_back_off_and_never_crashes(monkeypatch, waits, caplog):
    monkeypatch.setenv("NVD_API_KEY", KEY)
    fake = FakeNvd(fail_429=2)
    monkeypatch.setattr(adapters, "urlopen", fake)
    caplog.set_level(logging.DEBUG)
    _, _, cvss, errors = feeds.collect_live_intel(["CVE-2024-0001"])
    assert cvss["CVE-2024-0001"] == (9.8, "3.1") and fake.calls == 3 and not errors["nvd"]
    assert 1.0 in waits   # NVD's Retry-After
    assert KEY not in caplog.text


def test_case8_nvd_still_limiting_stops_and_the_next_run_resumes_the_missing(monkeypatch, waits, caplog):
    monkeypatch.setenv("NVD_API_KEY", KEY)
    monkeypatch.setattr(adapters, "urlopen", FakeNvd(fail_429=adapters.MAX_TRIES))
    caplog.set_level(logging.DEBUG)
    cves = ["CVE-2024-0001", "CVE-2024-0002", "CVE-2024-0003"]
    _, _, cvss, errors = feeds.collect_live_intel(cves)
    assert cvss == {} and "not loaded yet" in errors["nvd"][-1] and len(errors["nvd"]) == 2   # stopped, no hammering
    assert KEY not in caplog.text and all(KEY not in e for e in errors["nvd"])
    # next run: the missing ones first; one already scored and saved this week is not asked again
    fake = FakeNvd()
    monkeypatch.setattr(adapters, "urlopen", fake)
    feeds.collect_live_intel(["CVE-2024-0002"])
    assert feeds.nvd_wanted(cves, known={"CVE-2024-0002"}) == ["CVE-2024-0001", "CVE-2024-0003"]
    assert feeds.nvd_wanted(["CVE-2024-0009", "CVE-2024-0001"], known={"CVE-2024-0001"}) == ["CVE-2024-0009", "CVE-2024-0001"]


def test_partial_nvd_is_shown_honestly(stored_db, monkeypatch):
    from sqlalchemy.orm import Session

    from app.db.models import CVEIntel, FeedStatus
    from app.services import assessment
    with Session(stored_db) as db:
        db.get(CVEIntel, "CVE-2021-44228").cvss = None
        db.commit()

    def limited(cve_ids, known=()):
        return ({c: 0.2 for c in cve_ids}, {}, {}, {"epss": [], "kev": [], "nvd": ["NVD CVE-2021-44228: HTTP Error 429",
                                                                                      "NVD: rate limit reached; 3 weakness(es) not loaded yet"]})
    monkeypatch.setattr(assessment, "collect_live_intel", limited)
    assessment.refresh_risk()
    with Session(stored_db) as db:
        row = db.get(FeedStatus, "nvd")
        assert row.status == "partial" and row.error.startswith("1 weakness(es) not loaded yet")
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app/web/static/js/howcalc.js").read_text()
    assert "partial — some weaknesses not loaded yet" in js
