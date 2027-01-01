"""Feed adapters with a cache and back-off (S3-T1): NVD, OSV.dev, FIRST EPSS and CISA KEV.

Each adapter asks one free public source and turns the answer into plain Python data. Every
successful download is saved in the cache (FEED_CACHE_DIR, default data/feeds, never in Git) with:
- fetched_at:  when CRQ downloaded it,
- source_date: how new the data itself is (EPSS's score date, KEV's release date, NVD/OSV "last modified").

If a download fails (no internet, service down), the adapter returns the last cached copy with
from_cache=True and the error, so CRQ keeps working offline and shows how old the data is.
With no cache either, it raises FeedError.

Politeness: when a service says "too many requests" (429) or is busy (5xx), we wait and retry,
waiting longer each time (back-off) and honouring its Retry-After header. NVD is also asked
slowly between pages: 6 s without an API key, 0.6 s with one. The optional free NVD key is read
from the NVD_API_KEY environment variable (e.g. from .env) and is never stored in Git.

Tests never use the internet: they pass recorded answers (tests/fixtures/feeds) through `opener`.
"""
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from app.clock import utcnow
from app.config import EPSS_URL, KEV_URL, LOGGER_NAME, NVD_URL, ROOT

log = logging.getLogger(LOGGER_NAME)

CACHE_DIR = Path(os.getenv("FEED_CACHE_DIR", ROOT / "data" / "feeds"))
OSV_URL = "https://api.osv.dev/v1"
USER_AGENT = "CRQ/1.0 (cyber risk quantification)"
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_TRIES = 4
FIRST_WAIT_SECONDS = 2.0
MAX_WAIT_SECONDS = 60.0
NVD_PAGE_SIZE = 2000
SOURCES = ("nvd", "osv", "epss", "kev")

urlopen = urllib.request.urlopen   # replaced in tests so nothing can reach the internet
sleep = time.sleep


class FeedError(Exception):
    """A download failed and there is no cached copy to fall back on."""


@dataclass
class FeedResult:
    data: object
    source: str
    fetched_at: str
    source_date: str | None
    from_cache: bool = False
    error: str | None = None
    extra: dict = field(default_factory=dict)


NVD_PAUSE_WITH_KEY, NVD_PAUSE_WITHOUT_KEY = 0.6, 6.0   # NVD allows 50 requests / 30 s with a key, 5 without


def nvd_api_key():
    """The free NVD key from the environment or .env (fix-8), or None. Never logged, never stored in Git."""
    from app.auth.secretbox import env_setting
    return env_setting("NVD_API_KEY") or None


def nvd_pause():
    """Seconds between NVD requests: the faster allowed rate with a key, the polite one without."""
    return NVD_PAUSE_WITH_KEY if nvd_api_key() else NVD_PAUSE_WITHOUT_KEY


def retry_wait(error, attempt):
    """Seconds to wait before the next try: the service's Retry-After, else 2, 4, 8 … (max 60). NVD sends "Retry-After: 0"
    while it still refuses; four tries in the same second only make that worse, so 0 counts as not given."""
    retry_after = getattr(error, "headers", None) and error.headers.get("Retry-After")
    if retry_after and str(retry_after).isdigit() and int(retry_after):
        return min(float(retry_after), MAX_WAIT_SECONDS)
    return min(FIRST_WAIT_SECONDS * 2 ** attempt, MAX_WAIT_SECONDS)


def request_json(url, params=None, body=None, headers=None):
    """GET (or POST when body is given) JSON, with back-off on 429 / 5xx and network errors."""
    if params:
        url += "?" + urllib.parse.urlencode(params, safe=",:")
    data = json.dumps(body).encode() if body is not None else None
    all_headers = {"User-Agent": USER_AGENT, **({"Content-Type": "application/json"} if data else {}), **(headers or {})}
    for attempt in range(MAX_TRIES):
        request = urllib.request.Request(url, data=data, headers=all_headers)
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUSES or attempt == MAX_TRIES - 1:
                raise
            wait = retry_wait(exc, attempt)
            log.info("%s answered %s; waiting %.0f s before trying again", urllib.parse.urlsplit(url).netloc, exc.code, wait)
        except urllib.error.URLError as exc:
            if attempt == MAX_TRIES - 1:
                raise
            wait = retry_wait(exc, attempt)
        sleep(wait)
    raise FeedError("unreachable")  # pragma: no cover


# ---- cache -------------------------------------------------------------------------------------

def cache_path(source, key):
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", key)[:150]
    return CACHE_DIR / source / f"{safe}.json"


def write_cache(result, key):
    path = cache_path(result.source, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source": result.source, "key": key, "fetched_at": result.fetched_at,
                                "source_date": result.source_date, "data": result.data}))


def read_cache(source, key):
    path = cache_path(source, key)
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def cached_fetch(source, key, download, source_date):
    """Download fresh data and cache it; if that fails, return the cached copy (marked from_cache)."""
    try:
        data = download()
    except Exception as exc:
        cached = read_cache(source, key)
        if cached is None:
            raise FeedError(f"{source.upper()}: {exc} (and no saved copy yet)") from exc
        log.warning("%s download failed (%s); using the copy saved at %s", source, exc, cached["fetched_at"])
        return FeedResult(cached["data"], source, cached["fetched_at"], cached["source_date"], True, str(exc))
    result = FeedResult(data, source, utcnow(), source_date(data))
    write_cache(result, key)
    return result


_dates_memo = {}   # file path -> (its change time and size, when it was downloaded, the date of its data)


_HEAD = re.compile(r'^\{"source": "[^"\\]*", "key": "(?:[^"\\]|\\.)*", "fetched_at": ("[^"\\]*"|null), "source_date": ("[^"\\]*"|null), ')


def _read_dates(path):
    """write_cache() puts both dates at the start: thousands of saved copies, some over 50 MB, need not be read whole (M16)."""
    with path.open(encoding="utf-8") as file:
        found = _HEAD.match(file.read(1000))
    if found:
        return json.loads(found.group(1)), json.loads(found.group(2))
    meta = json.loads(path.read_text())
    return meta["fetched_at"], meta["source_date"]


def _saved_dates(path):
    """(fetched_at, source_date) of one saved copy; a file that did not change is not read again."""
    info = path.stat()
    stamp = (info.st_mtime_ns, info.st_size)
    known = _dates_memo.get(str(path))
    if known is None or known[0] != stamp:
        known = _dates_memo[str(path)] = (stamp, *_read_dates(path))
    return known[1], known[2]


def cache_dates():
    """Per source: the newest cached download and the date of its data, e.g. for offline display."""
    dates = {}
    for source in SOURCES:
        newest = None
        for path in (CACHE_DIR / source).glob("*.json") if (CACHE_DIR / source).is_dir() else []:
            try:
                found = _saved_dates(path)
            except (OSError, ValueError):
                continue
            if newest is None or found[0] > newest[0]:
                newest = found
        dates[source] = None if newest is None else {"fetched_at": newest[0], "source_date": newest[1]}
    return dates


# ---- the four adapters ---------------------------------------------------------------------------

def _nvd_date(data):
    dates = [v["cve"].get("lastModified") for v in data.get("vulnerabilities") or [] if v.get("cve")]
    dates = [d for d in dates if d]
    return max(dates) if dates else data.get("timestamp")


_nvd_lock = threading.Lock()
_nvd_last = [0.0]   # when the last question to NVD was sent


def _nvd_turn():
    """One question at a time, nvd_pause() apart, for all of CRQ together: the nightly refresh and a new customer's
    downloads used to ask at the same moment, and NVD then refused both (429)."""
    with _nvd_lock:
        wait = _nvd_last[0] + nvd_pause() - time.monotonic()
        if wait > 0:
            sleep(wait)
        _nvd_last[0] = time.monotonic()


def _nvd_get(params):
    _nvd_turn()
    key = nvd_api_key()
    return request_json(NVD_URL, params, headers={"apiKey": key} if key else None)


def nvd_cve(cve_id):
    """One CVE from NVD API 2.0 (CVSS scores, affected product ranges)."""
    return cached_fetch("nvd", f"cve-{cve_id}", lambda: _nvd_get({"cveId": cve_id}), _nvd_date)


_half = {}   # NVD name -> (when it began, how many problems NVD said there are, those that arrived, where to go on)


def nvd_product(cpe_prefix):
    """Every CVE NVD lists for a product, e.g. cpe_prefix "cpe:2.3:a:apache:log4j". Reads all pages,
    pausing between pages as NVD asks (6 s without an API key, 0.6 s with one)."""
    def download():
        # pages that arrived before NVD stopped answering are not asked again when this is tried once more within the hour
        began, total, pages, start = _half.pop(cpe_prefix, None) or (time.monotonic(), None, [], 0)
        if time.monotonic() - began > 3600:
            began, total, pages, start = time.monotonic(), None, [], 0
        while True:
            if start:
                _half[cpe_prefix] = (began, total, pages, start)
            page = _nvd_get({"virtualMatchString": cpe_prefix, "startIndex": start, "resultsPerPage": NVD_PAGE_SIZE})
            _half.pop(cpe_prefix, None)
            if total is not None and page.get("totalResults") != total:   # NVD's list changed in between: all pages again
                began, total, pages, start = time.monotonic(), None, [], 0
                continue
            pages.extend(page.get("vulnerabilities") or [])
            start += page.get("resultsPerPage") or NVD_PAGE_SIZE
            total = page.get("totalResults") or 0
            if start < total and not page.get("vulnerabilities"):   # C2: half a list must never pass for the full list
                raise FeedError(f"NVD sent only {len(pages)} of {total} known problems for {cpe_prefix}")
            if start >= total:
                return {"vulnerabilities": pages, "totalResults": len(pages), "timestamp": page.get("timestamp")}

    return cached_fetch("nvd", f"product-{cpe_prefix}", download, _nvd_date)


def osv_vuln(vuln_id):
    """One OSV.dev record (exact version ranges per package ecosystem)."""
    return cached_fetch("osv", f"vuln-{vuln_id}", lambda: request_json(f"{OSV_URL}/vulns/{vuln_id}"),
                        lambda data: data.get("modified"))


def osv_query(ecosystem, package, version=None):
    """OSV records for a package (and optionally one version), e.g. ("Ubuntu:20.04:LTS", "openssl")."""
    body = {"package": {"ecosystem": ecosystem, "name": package}, **({"version": version} if version else {})}
    return cached_fetch("osv", f"query-{ecosystem}-{package}-{version or 'all'}",
                        lambda: request_json(f"{OSV_URL}/query", body=body),
                        lambda data: max((v.get("modified", "") for v in data.get("vulns") or []), default=None) or None)


def epss(cve_ids):
    """FIRST EPSS scores. Returns FeedResult whose data is {CVE: score}; source_date is the score date."""
    ids = sorted(set(cve_ids))
    if not ids:
        return FeedResult({}, "epss", utcnow(), None)

    def download():
        rows = []
        for start in range(0, len(ids), 100):   # EPSS takes at most 100 CVEs per question
            rows += request_json(EPSS_URL, {"cve": ",".join(ids[start:start + 100])})["data"]
        return rows

    result = cached_fetch("epss", "scores-" + "_".join(ids)[:120] + f"-{len(ids)}", download,
                          lambda rows: max((row.get("date", "") for row in rows), default=None) or None)
    result.data = {row["cve"]: float(row["epss"]) for row in result.data}
    return result


def kev():
    """CISA's Known Exploited Vulnerabilities list. data is {CVE: date added}; source_date is the
    catalogue's release date."""
    result = cached_fetch("kev", "catalog", lambda: request_json(KEV_URL), lambda data: data.get("dateReleased"))
    result.data = {row["cveID"]: row.get("dateAdded", "") for row in result.data["vulnerabilities"]}
    return result
