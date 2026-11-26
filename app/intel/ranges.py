"""Load affected version ranges from NVD and OSV.dev into vuln_ranges (S3-T3).

NVD describes affected products as CPE match rules, for example for Log4Shell (CVE-2021-44228):
  cpe:2.3:a:apache:log4j:*  from 2.0.1 (including) up to 2.3.1 (excluding)
  cpe:2.3:a:apache:log4j:*  from 2.4.0 (including) up to 2.12.2 (excluding)
  cpe:2.3:a:apache:log4j:*  from 2.13.0 (including) up to 2.15.0 (excluding)
  cpe:2.3:a:apache:log4j:2.0:beta9  (one listed version), and 2.0, 2.0-rc1, 2.0-rc2
So the fixed releases 2.3.1 and 2.12.2 fall in the gaps between ranges.

Rules:
- only rules marked vulnerable are stored (others describe the platform, e.g. "running on Windows");
- a rule inside an AND configuration is only affected together with something else, so its
  `condition` is filled in and the matcher can at most say "possibly affected";
- a "*" version without any bounds means every version (all_versions);
- NVD's "-" version ("no version") is skipped, as it can't be compared.

OSV gives events per package: introduced (start, including; "0" = from the very first) and fixed
(end, excluding) or last_affected (end, including), plus sometimes an explicit version list.
"""
from sqlalchemy import delete

from app.clock import utcnow
from app.db.models import VulnRange

RANGE_FIELDS = ("version_exact", "version_start", "start_including", "version_end", "end_including", "all_versions", "condition")


def cpe_prefix(criteria):
    """"cpe:2.3:a:apache:log4j:2.0:beta9:*..." -> "cpe:2.3:a:apache:log4j"."""
    return ":".join(criteria.split(":")[:5])


def _cpe_version(criteria):
    parts = criteria.split(":")
    version, update = parts[5], parts[6] if len(parts) > 6 else "*"
    if update not in ("*", "-", ""):
        return f"{version}-{update}"
    return version


def _condition(configuration, node):
    """Text naming the other products an AND configuration needs, or None."""
    if (configuration.get("operator") or "OR") != "AND":
        return None
    others = [match["criteria"] for other in configuration.get("nodes", []) if other is not node
              for match in other.get("cpeMatch", []) if not match.get("vulnerable")]
    names = sorted({":".join(c.split(":")[3:6]).rstrip(":*") for c in others})
    shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    return f"only when used with: {shown}" if names else "only together with other products"


def parse_nvd(cve):
    """The vuln_ranges rows (as dicts) for one NVD CVE object (vulnerabilities[i]["cve"])."""
    rows = []
    for configuration in cve.get("configurations") or []:
        for node in configuration.get("nodes") or []:
            if node.get("negate"):
                continue
            condition = _condition(configuration, node)
            for match in node.get("cpeMatch") or []:
                if not match.get("vulnerable"):
                    continue
                criteria = match["criteria"]
                version = _cpe_version(criteria)
                row = {"product": cpe_prefix(criteria), "version_exact": None, "version_start": None,
                       "start_including": True, "version_end": None, "end_including": False,
                       "all_versions": False, "condition": condition}
                bounds = {key: match[key] for key in ("versionStartIncluding", "versionStartExcluding",
                                                      "versionEndIncluding", "versionEndExcluding") if match.get(key)}
                if version.split("-")[0] not in ("*", "-", ""):
                    row["version_exact"] = version
                elif version.startswith("-"):
                    continue   # "no version": nothing to compare
                elif bounds:
                    row["version_start"] = bounds.get("versionStartIncluding") or bounds.get("versionStartExcluding")
                    row["start_including"] = "versionStartExcluding" not in bounds
                    row["version_end"] = bounds.get("versionEndIncluding") or bounds.get("versionEndExcluding")
                    row["end_including"] = "versionEndIncluding" in bounds
                else:
                    row["all_versions"] = True
                if row not in rows:
                    rows.append(row)
    return rows


def osv_cve_ids(record):
    ids = [alias for alias in [record.get("id", ""), *(record.get("aliases") or []), *(record.get("upstream") or [])]
           if alias.startswith("CVE-")]
    return sorted(set(ids)) or [record["id"]]


def parse_osv(record):
    """The vuln_ranges rows (as dicts) for one OSV record."""
    rows = []
    for affected in record.get("affected") or []:
        package = affected.get("package") or {}
        if not package.get("name") or not package.get("ecosystem"):
            continue
        product = f"osv:{package['ecosystem']}:{package['name']}"
        base = {"product": product, "version_exact": None, "version_start": None, "start_including": True,
                "version_end": None, "end_including": False, "all_versions": False, "condition": None}
        ranged = False
        for version_range in affected.get("ranges") or []:
            if version_range.get("type") not in ("ECOSYSTEM", "SEMVER"):
                continue   # GIT commit ranges can't be compared with a version number
            start = None
            for event in version_range.get("events") or []:
                if "introduced" in event:
                    start = None if event["introduced"] == "0" else event["introduced"]
                    rows.append({**base, "version_start": start})
                    ranged = True
                elif "fixed" in event and rows:
                    rows[-1].update(version_end=event["fixed"], end_including=False)
                elif "last_affected" in event and rows:
                    rows[-1].update(version_end=event["last_affected"], end_including=True)
        if not ranged:
            rows += [{**base, "version_exact": version} for version in affected.get("versions") or []]
    for row in rows:   # an introduced with no end and no start means "every version"
        if row["version_exact"] is None and row["version_start"] is None and row["version_end"] is None:
            row["all_versions"] = True
    return rows


def store(db, cve_id, source, record_id, rows, data_date, products=None):
    """Replace this record's rows for this CVE (all products, or only `products`)."""
    query = delete(VulnRange).where(VulnRange.cve_id == cve_id, VulnRange.source == source,
                                    VulnRange.record_id == record_id)
    if products is not None:
        query = query.where(VulnRange.product.in_(products))
    db.execute(query)
    now = utcnow()
    for row in rows:
        if products is None or row["product"] in products:
            db.add(VulnRange(cve_id=cve_id, source=source, record_id=record_id, data_date=data_date,
                             loaded_at=now, **row))


def load_nvd(db, answer):
    """Load every CVE in an NVD API 2.0 answer. Returns the number of CVEs loaded."""
    count = 0
    for item in answer.get("vulnerabilities") or []:
        cve = item.get("cve") or {}
        if not cve.get("id"):
            continue
        store(db, cve["id"], "nvd", cve["id"], parse_nvd(cve), cve.get("lastModified"))
        count += 1
    db.flush()
    return count


def load_osv(db, record):
    """Load one OSV record (stored under each CVE it names). Returns the number of rows."""
    rows = parse_osv(record)
    for cve_id in osv_cve_ids(record):
        store(db, cve_id, "osv", record["id"], rows, record.get("modified"))
    db.flush()
    return len(rows)


def describe(row):
    """A range in plain words, e.g. "from 2.13.0 (including) up to 2.15.0 (excluding)"."""
    if row.all_versions:
        text = "every version"
    elif row.version_exact:
        text = f"exactly version {row.version_exact}"
    else:
        parts = []
        if row.version_start:
            parts.append(f"from {row.version_start} ({'including' if row.start_including else 'excluding'})")
        if row.version_end:
            parts.append(f"up to {row.version_end} ({'including' if row.end_including else 'excluding'})")
        text = " ".join(parts)
    return text + (f"; {row.condition}" if row.condition else "")
