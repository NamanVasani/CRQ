"""Findings with evidence (S3-T6): asset -> software -> CVE -> label, and why.

build_findings(db) rebuilds the findings table from what is stored (no internet):
1. each software row's typed name is recognised by the name matcher (S3-T5) -> NVD product (CPE);
2. that product's affected ranges are read from vuln_ranges (S3-T3), grouped by CVE;
3. the version is checked against each CVE's ranges by the version matcher (S3-T4);
4. matching runs once per software row; every asset that runs it gets a finding with the evidence.

Per software link, the version status decides honesty:
- "I don't know" or missing version -> every CVE is "unknown" (never "not affected");
- self-reported -> treated as a rough version, so at most "possibly affected".

Software that can't be checked gets no findings and a plain status instead ("not recognised",
"cloud service", "no NVD name", "no range data yet"); its hand-typed CVEs keep driving the risk.
"""
import json

from sqlalchemy import delete, func, select

from app.clock import utcnow
from app.db.models import Asset, Finding, Software, VulnRange, asset_software
from app.intel.names import match as match_name
from app.intel.versions import AFFECTED, NOT_AFFECTED, POSSIBLY, UNKNOWN, Match, describe, match_cve

LABEL_ORDER = {AFFECTED: 0, POSSIBLY: 1, UNKNOWN: 2, NOT_AFFECTED: 3}
UNCONFIRMED = (POSSIBLY, UNKNOWN)


def check_status(found, has_ranges):
    """Why a software row can or can't be checked automatically."""
    if found is None:
        return "not recognised: CRQ doesn't know this product name, so it can't look up its CVEs"
    if found.cloud:
        return "cloud service: the provider patches it, so it isn't matched by version (unknown)"
    if not found.cpe:
        return "no NVD name for this product, so its CVEs can't be looked up"
    if not has_ranges:
        return "no affected-version data downloaded yet for this product"
    return "checked"


def ranges_by_cve(db, product):
    grouped = {}
    for row in db.scalars(select(VulnRange).where(VulnRange.product == product, VulnRange.source == "nvd")
                          .order_by(VulnRange.cve_id, VulnRange.id)):
        grouped.setdefault(row.cve_id, []).append(row)
    return grouped


def judge(version, version_status, source, rules):
    """The label for one software link and one CVE (rules = that CVE's ranges for the product)."""
    if version is None or version_status in ("owner_unknown", "missing"):
        why = "the owner chose \"I don't know my version\"" if version_status == "owner_unknown" else "no version was given"
        return Match(UNKNOWN, f"{why}, so CRQ can't tell; this is not the same as safe")
    return match_cve(version, rules, rough=source == "self-reported")


def build_findings(db):
    """Rebuild every finding from stored data. Returns {software_id: check status}. Commits."""
    db.execute(delete(Finding))
    now = utcnow()
    statuses, cache = {}, {}
    links = db.execute(select(asset_software.c.asset_id, asset_software.c.software_id, asset_software.c.source,
                              asset_software.c.version_status, Software.vendor, Software.product, Software.version)
                       .join(Software, Software.id == asset_software.c.software_id)).all()
    for asset_id, software_id, source, version_status, vendor, product, version in links:
        if software_id not in cache:
            found = match_name(vendor, product)
            grouped = ranges_by_cve(db, found.cpe) if found and found.cpe and not found.cloud else {}
            cache[software_id] = (found, grouped)
            statuses[software_id] = check_status(found, bool(grouped))
        found, grouped = cache[software_id]
        if statuses[software_id] != "checked":
            continue
        status = version_status or ("known" if version is not None else "missing")
        for cve_id, rules in grouped.items():
            result = judge(version, status, source, rules)
            db.add(Finding(asset_id=asset_id, software_id=software_id, cve_id=cve_id, label=result.label,
                           reason=result.reason, version=version, product=found.cpe,
                           name_match=f"\"{product}\" recognised as {found.vendor} {found.product} ({found.method})",
                           ranges=json.dumps([describe(rule) + (f"; {rule.condition}" if rule.condition else "")
                                              for rule in rules]),
                           source="NVD", data_date=max((rule.data_date or "" for rule in rules), default="") or None,
                           created_at=now))
    db.commit()
    return statuses


def finding_view(finding, asset_name=None, software=None):
    return {"id": finding.id, "asset_id": finding.asset_id, "asset_name": asset_name,
            "software_id": finding.software_id, "software": software, "cve_id": finding.cve_id,
            "label": finding.label, "evidence": {
                "reason": finding.reason, "version": finding.version, "product": finding.product,
                "name_match": finding.name_match, "ranges": json.loads(finding.ranges), "source": finding.source,
                "data_date": finding.data_date, "checked_at": finding.created_at}}


def list_findings(db, asset_id=None, include_not_affected=False):
    """Findings with their evidence, worst label first."""
    query = (select(Finding, Asset.name, Software.vendor, Software.product)
             .join(Asset, Asset.id == Finding.asset_id).join(Software, Software.id == Finding.software_id))
    if asset_id:
        query = query.where(Finding.asset_id == asset_id)
    if not include_not_affected:
        query = query.where(Finding.label != NOT_AFFECTED)
    rows = [finding_view(f, name, " ".join(part for part in (vendor, product) if part)) for f, name, vendor, product in db.execute(query)]
    rows.sort(key=lambda r: (LABEL_ORDER[r["label"]], r["asset_name"] or "", r["cve_id"]))
    return rows


def get_finding(db, finding_id):
    row = db.execute(select(Finding, Asset.name, Software.vendor, Software.product)
                     .join(Asset, Asset.id == Finding.asset_id).join(Software, Software.id == Finding.software_id)
                     .where(Finding.id == finding_id)).first()
    if row is None:
        return None
    finding, name, vendor, product = row
    return finding_view(finding, name, " ".join(part for part in (vendor, product) if part))


def label_counts(db):
    counts = dict(db.execute(select(Finding.label, func.count()).group_by(Finding.label)).all())
    return {label: counts.get(label, 0) for label in LABEL_ORDER}


def software_statuses(db):
    """Per software row: its check status (for the findings screen and the quality panel)."""
    rows = []
    for software in db.scalars(select(Software).order_by(Software.product)):
        found = match_name(software.vendor, software.product)
        has = bool(found and found.cpe and not found.cloud and db.scalar(
            select(VulnRange.id).where(VulnRange.product == found.cpe).limit(1)))
        rows.append({"software_id": software.id, "software": " ".join(p for p in (software.vendor, software.product) if p),
                     "version": software.version, "status": check_status(found, has)})
    return rows
