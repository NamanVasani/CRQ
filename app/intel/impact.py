"""Deep test: which CVEs only cause denial of service (downtime), never a break-in.

A CVE is "DoS only" when its CVSS vector says no confidentiality and no integrity impact but some availability
impact (v3: C:N/I:N/A:H or A:L; v4: VC:N/VI:N/VA:H or VA:L; v2: C:N/I:N/A:P or A:C). The vector is read from the
saved NVD answer (app.intel.adapters cache). Without a saved answer, a short list of well-known DoS-only CVEs is used.
"""
import re

from app.intel import adapters

# Well-known denial-of-service-only CVEs (NVD vectors C:N/I:N/A:H), used when no NVD answer is saved.
KNOWN_DOS_ONLY = frozenset({
    "CVE-2023-44487",   # HTTP/2 Rapid Reset
    "CVE-2024-27316",   # Apache httpd HTTP/2 CONTINUATION flood
    "CVE-2019-9511", "CVE-2019-9513", "CVE-2019-9516",   # HTTP/2 data dribble / resource loop / 0-length headers (nginx)
    "CVE-2011-3192",    # Apache httpd byterange "Apache Killer"
})


def dos_only_from_vector(vector):
    """True / False from a CVSS vector string, None when it cannot tell."""
    if not vector:
        return None
    fields = dict(part.split(":", 1) for part in vector.split("/") if ":" in part)
    for c, i, a, none, impact in (("VC", "VI", "VA", "N", ("H", "L")), ("C", "I", "A", "N", ("H", "L", "P", "C"))):
        if c in fields and i in fields and a in fields:
            return fields[c] == none and fields[i] == none and fields[a] in impact
    return None


def dos_only_from_nvd(answer):
    """True / False from an NVD API 2.0 answer (newest CVSS version first), None when it has no vector."""
    vulnerabilities = (answer or {}).get("vulnerabilities") or []
    if not vulnerabilities:
        return None
    metrics = vulnerabilities[0].get("cve", {}).get("metrics") or {}
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        entries = metrics.get(key) or []
        if entries:
            entry = next((e for e in entries if e.get("type") == "Primary"), entries[0])
            found = dos_only_from_vector(entry.get("cvssData", {}).get("vectorString"))
            if found is not None:
                return found
    return None


CVE_ID = re.compile(r"^CVE-\d{4}-\d{4,}$")


def dos_only(cve_id):
    """True when this CVE is denial of service only (saved NVD vector first, then the known list)."""
    if not CVE_ID.match(cve_id or ""):
        return False
    try:
        cached = adapters.read_cache("nvd", f"cve-{cve_id}")
    except (OSError, ValueError):
        cached = None
    found = dos_only_from_nvd(cached["data"]) if cached else None
    return found if found is not None else cve_id in KNOWN_DOS_ONLY
