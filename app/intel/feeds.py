"""Downloading public threat intelligence: FIRST EPSS, CISA KEV and NVD CVSS."""
import json
import logging
import urllib.parse
import urllib.request

from app.config import EPSS_URL, KEV_URL, LOGGER_NAME, NVD_URL

log = logging.getLogger(LOGGER_NAME)


def http_json(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params, safe=",")
    request = urllib.request.Request(url, headers={"User-Agent": "Evergreen-CRQ-Demo/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.load(response)


def fetch_epss(cve_ids):
    data = http_json(EPSS_URL, {"cve": ",".join(cve_ids)})["data"] if cve_ids else []
    return {row["cve"]: float(row["epss"]) for row in data}


def fetch_kev():
    return {
        row["cveID"]: row.get("dateAdded", "")
        for row in http_json(KEV_URL)["vulnerabilities"]
    }


def fetch_cvss(cve_id):
    # Known issue R04: CVSS v4-only records are read as 0.0 (fixed in S1-T8).
    vulnerabilities = http_json(NVD_URL, {"cveId": cve_id}).get("vulnerabilities", [])
    if not vulnerabilities:
        return 0.0
    metrics = vulnerabilities[0]["cve"].get("metrics", {})
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        if metrics.get(key):
            return float(metrics[key][0]["cvssData"]["baseScore"])
    return 0.0


def collect_live_intel(cve_ids):
    errors = []
    try:
        epss = fetch_epss(cve_ids)
    except Exception as exc:
        log.warning("EPSS fetch failed: %s", exc)
        epss, errors = {}, [f"EPSS: {exc}"]
    try:
        kev = fetch_kev()
    except Exception as exc:
        log.warning("KEV fetch failed: %s", exc)
        kev, errors = None, errors + [f"KEV: {exc}"]
    cvss = {}
    for cve in cve_ids:
        try:
            cvss[cve] = fetch_cvss(cve)
        except Exception as exc:
            log.warning("NVD fetch failed for %s: %s", cve, exc)
            errors.append(f"NVD {cve}: {exc}")
    return epss, kev, cvss, errors
