"""The ONE priority order for systems, used everywhere: My Business (every path, the list after a CSV import), the
Dashboard "Your systems", "Do this first", Top 3 fixes and the Action Plan.

Top to bottom:
1. systems WITH a problem first, systems with no problem (checked and up to date, or managed by the provider) last;
2. then importance: Critical and High together first, then Medium, then Low;
3. then how bad the problem is: Attacked now (CISA KEV, not denial-of-service only), a CERT-In (Govt. of India)
   CRITICAL / HIGH warning that matches the system (app.intel.certin), Out of support,
   Update available (more likely to be used first: EPSS, then CVSS; also when only the beginning of the version is known,
   so the problems are possible, not certain), Version needed, Can't check (or not completely checked);
4. ties: Critical above High, then the name.
So: High+Attacked now, High+Out of support, High+Update, Medium+Attacked now, …, Low+…, then High OK, Medium OK, Low OK.
"""
IMPORTANCE_GROUP = {"critical": 0, "high": 0, "medium": 1, "low": 2}
TIER_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
SEVERITY_WORDS = ("Attacked now", "Out of support", "Update available", "Version needed", "Can't check", "OK")


def severity(check):
    """0 Attacked now … 5 OK, from an asset_status() result (app.intel.software_status)."""
    check = check or {}
    status = check.get("status")
    if check.get("kev"):
        return 0
    if status == "out_of_support":
        return 1
    if status in ("problems", "possible"):
        return 2
    if status == "version_needed" or check.get("risky_unknown"):
        return 3
    if status in ("checked_ok", "managed"):
        return 5
    return 4   # can't check, partly checked, not checked yet, checking, no software


def epss_of(check):
    return max((row.get("epss_max") or 0.0 for row in (check or {}).get("software", [])), default=0.0)


def sort_key(tier, check, name="", cvss=0.0, certin=False):
    """certin: the system has a sure CERT-In CRITICAL / HIGH match: it ranks just after Attacked now, in its group."""
    level = severity(check)
    tier = (tier or "medium").lower()
    rank = 0.5 if certin and level > 0 else level
    return (1 if rank == 5 else 0, IMPORTANCE_GROUP.get(tier, 1), rank, -epss_of(check), -(cvss or 0.0),
            TIER_ORDER.get(tier, 2), (name or "").lower())


def max_cvss(db, asset):
    """The highest CVSS among the asset's counted weaknesses (0 when none)."""
    from sqlalchemy import select

    from app.db.models import CVEIntel
    from app.db.models import asset_cves
    cves = list(asset_cves(asset))
    if not cves:
        return 0.0
    return max((float(v) for v in db.scalars(select(CVEIntel.cvss).where(CVEIntel.cve_id.in_(cves))) if v is not None), default=0.0)


def ordered_ids(db, org_id, statuses=None, assets=None):
    """The org's asset ids in priority order. statuses: {asset id: asset_status()} and assets: when already there."""
    from sqlalchemy import select

    from app.db.models import Asset
    from app.intel import certin
    from app.intel.software_status import asset_status
    if assets is None:
        assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()
    warned = certin.priority_ids(db, org_id, assets)
    keyed = [(sort_key(a.criticality_tier, (statuses or {}).get(a.id) or asset_status(db, a), a.name, max_cvss(db, a), a.id in warned), a.id) for a in assets]
    return [asset_id for _, asset_id in sorted(keyed)]
