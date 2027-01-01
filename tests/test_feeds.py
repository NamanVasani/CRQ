"""S3-T1: feed adapters (NVD, OSV, EPSS, KEV) with a cache, back-off and data dates.

Every answer is a recorded real response from tests/fixtures/feeds (recorded 27 Nov 2026), served
by a fake `urlopen`. No test touches the internet (conftest blocks it).
"""
import io
import json
import urllib.error
from pathlib import Path

import pytest

import app.intel.adapters as adapters
import app.intel.feeds as feeds

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"


def recorded(name):
    return (FIXTURES / name).read_text()


class FakeInternet:
    """Answers requests from a list of (status, body or headers) in order and remembers the requests."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        status, body = self.answers.pop(0)
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "busy", body or {}, None)
        return io.BytesIO(body.encode())


@pytest.fixture
def internet(monkeypatch):
    def install(*answers):
        fake = FakeInternet(*answers)
        monkeypatch.setattr(adapters, "urlopen", fake)
        return fake
    return install


def test_feeds_kev_reads_recorded_catalogue_with_its_release_date(internet):
    internet((200, recorded("kev.json")))
    result = adapters.kev()
    assert result.data["CVE-2021-44228"] == "2021-12-10"
    assert result.source_date.startswith("2026-11-25") and not result.from_cache


def test_feeds_epss_scores_and_score_date(internet):
    fake = internet((200, recorded("epss.json")))
    result = adapters.epss(["CVE-2021-44228", "CVE-2023-4966"])
    assert result.data["CVE-2021-44228"] == pytest.approx(0.99999)
    assert result.source_date == "2026-11-26"
    assert "cve=CVE-2021-44228,CVE-2023-4966" in fake.requests[0].full_url


def test_feeds_nvd_cve_and_last_modified_date(internet):
    internet((200, recorded("nvd_log4shell.json")))
    result = adapters.nvd_cve("CVE-2021-44228")
    assert result.data["vulnerabilities"][0]["cve"]["id"] == "CVE-2021-44228"
    assert result.source_date.startswith("2026-")


def test_feeds_nvd_api_key_comes_from_the_environment_only(internet, monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "test-key")
    fake = internet((200, recorded("nvd_log4shell.json")))
    adapters.nvd_cve("CVE-2021-44228")
    assert fake.requests[0].get_header("Apikey") == "test-key"
    monkeypatch.delenv("NVD_API_KEY")
    fake = internet((200, recorded("nvd_log4shell.json")))
    adapters.nvd_cve("CVE-2021-44228")
    assert fake.requests[0].get_header("Apikey") is None


def test_feeds_nvd_product_reads_every_page_politely(internet, monkeypatch):
    page = json.loads(recorded("nvd_log4shell.json"))
    first = {**page, "resultsPerPage": 1, "totalResults": 2}
    second = {**page, "resultsPerPage": 1, "startIndex": 1, "totalResults": 2}
    waits = []
    monkeypatch.setattr(adapters, "sleep", waits.append)
    fake = internet((200, json.dumps(first)), (200, json.dumps(second)))
    result = adapters.nvd_product("cpe:2.3:a:apache:log4j")
    assert len(result.data["vulnerabilities"]) == 2 and len(fake.requests) == 2
    assert waits == [pytest.approx(6.0, abs=0.5)]   # no API key: NVD asks for 6 s between requests (counted from the last one)
    assert "virtualMatchString=cpe:2.3:a:apache:log4j" in fake.requests[0].full_url


def test_feeds_osv_vuln_and_query(internet):
    internet((200, recorded("osv_log4shell.json")), (200, json.dumps({"vulns": [json.loads(recorded("osv_ubuntu_openssl.json"))]})))
    assert adapters.osv_vuln("GHSA-jfh8-c2jp-5v3q").data["aliases"] == ["CVE-2021-44228"]
    result = adapters.osv_query("Ubuntu:20.04:LTS", "openssl")
    assert result.data["vulns"][0]["id"] == "UBUNTU-CVE-2022-0778" and result.source_date


def test_feeds_back_off_on_too_many_requests(internet, monkeypatch):
    waits = []
    monkeypatch.setattr(adapters, "sleep", waits.append)
    fake = internet((429, {"Retry-After": "5"}), (503, {}), (200, recorded("kev.json")))
    assert "CVE-2021-44228" in adapters.kev().data
    assert len(fake.requests) == 3
    assert waits == [5.0, 4.0]          # the service's Retry-After first, then 2 s doubled


def test_feeds_give_up_after_max_tries_without_cache(internet):
    internet(*[(503, {})] * adapters.MAX_TRIES)
    with pytest.raises(adapters.FeedError, match="no saved copy"):
        adapters.kev()


def test_feeds_offline_uses_the_cache_and_shows_its_date(internet, monkeypatch):
    internet((200, recorded("kev.json")))
    online = adapters.kev()
    # The internet is off again (conftest): the saved copy is used, with its dates and the error.
    def offline(*args, **kwargs):
        raise urllib.error.URLError("offline")
    monkeypatch.setattr(adapters, "urlopen", offline)
    offline = adapters.kev()
    assert offline.from_cache and "offline" in offline.error
    assert offline.data == online.data
    assert (offline.fetched_at, offline.source_date) == (online.fetched_at, online.source_date)
    assert adapters.cache_dates()["kev"] == {"fetched_at": online.fetched_at, "source_date": online.source_date}


def test_feeds_cached_copy_is_not_reported_as_fresh(internet):
    """The risk refresh treats a cached-only answer as a failure, so "last updated" stays honest (R05)."""
    internet((200, recorded("kev.json")))
    feeds.fetch_kev()
    internet(*[(503, {})] * adapters.MAX_TRIES)
    with pytest.raises(adapters.FeedError, match="using the copy saved at"):
            feeds.fetch_kev()


def test_feeds_dates_appear_in_dashboard_feed_status(stored_db, internet):
    import app.services.assessment as assessment
    internet((200, recorded("kev.json")))
    adapters.kev()
    payload = assessment.dashboard_payload(1)
    assert payload["feeds"]["kev"]["cache"]["source_date"].startswith("2026-11-25")
    assert payload["feeds"]["epss"]["cache"] is None
