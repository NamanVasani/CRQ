"""Downloading public threat intelligence: FIRST EPSS, CISA KEV and NVD CVSS.

Since S3-T1 every download goes through app.intel.adapters: it is cached with its data date and
retried politely (back-off). A source that only answered from the cache counts as failed here, so
the stored values and their "last updated" time stay honest (R05); the cache date is shown instead.
"""
import logging

from app.config import LOGGER_NAME, NVD_URL
from app.intel import adapters

log = logging.getLogger(LOGGER_NAME)


def http_json(url, params=None):
    return adapters.request_json(url, params)


def fresh(result):
    """The data of a live download; a cached copy is reported as a failure with its date."""
    if result.from_cache:
        raise adapters.FeedError(f"{result.error} (using the copy saved at {result.fetched_at})")
    return result.data


def fetch_epss(cve_ids):
    return fresh(adapters.epss(cve_ids))


def fetch_kev():
    return fresh(adapters.kev())


# NVD metric lists, newest CVSS version first.
CVSS_METRIC_KEYS = (("cvssMetricV40", "4.0"), ("cvssMetricV31", "3.1"), ("cvssMetricV30", "3.0"), ("cvssMetricV2", "2.0"))


def parse_nvd_cvss(answer):
    """(base score, CVSS version) from an NVD API 2.0 answer, or (None, None) when there is no score.

    Uses the newest version present (4.0, then 3.1, 3.0, 2.0). Within a version, NVD's own
    ("Primary") score is preferred over other sources ("Secondary"). A missing score is unknown,
    never 0, which would read as "harmless" (R04, fixed in S1-T8).
    """
    vulnerabilities = answer.get("vulnerabilities") or []
    if not vulnerabilities:
        return None, None
    metrics = vulnerabilities[0].get("cve", {}).get("metrics") or {}
    for key, default_version in CVSS_METRIC_KEYS:
        entries = metrics.get(key) or []
        if entries:
            entry = next((e for e in entries if e.get("type") == "Primary"), entries[0])
            data = entry["cvssData"]
            return float(data["baseScore"]), str(data.get("version", default_version))
    return None, None


def fetch_cvss(cve_id):
    result = adapters.cached_fetch("nvd", f"cve-{cve_id}", lambda: http_json(NVD_URL, {"cveId": cve_id}), adapters._nvd_date)
    return parse_nvd_cvss(fresh(result))


def collect_live_intel(cve_ids):
    """Download all three sources. Returns (epss, kev, cvss, errors).

    epss: CVE -> score, or None when the EPSS download failed. kev: CVE -> date added, or None when
    the KEV download failed. cvss: CVE -> (score, version) for the CVEs NVD answered.
    errors: source ("epss", "kev", "nvd") -> list of error messages (empty lists when all worked).
    """
    errors = {"epss": [], "kev": [], "nvd": []}
    try:
        epss = fetch_epss(cve_ids)
    except Exception as exc:
        log.warning("EPSS fetch failed: %s", exc)
        epss = None
        errors["epss"].append(f"EPSS: {exc}")
    try:
        kev = fetch_kev()
    except Exception as exc:
        log.warning("KEV fetch failed: %s", exc)
        kev = None
        errors["kev"].append(f"KEV: {exc}")
    cvss = {}
    for cve in cve_ids:
        try:
            cvss[cve] = fetch_cvss(cve)
        except Exception as exc:
            log.warning("NVD fetch failed for %s: %s", cve, exc)
            errors["nvd"].append(f"NVD {cve}: {exc}")
    return epss, kev, cvss, errors
