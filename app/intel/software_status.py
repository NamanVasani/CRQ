"""Truthful status per software row (R1-A): what CRQ really knows, never "up to date" by default.

Statuses (code -> words on My Business):
- checked_ok      "Checked – no known problems": the product was recognised, it has an NVD name, CRQ has
                  its affected-version data, a version was given, and no CVE matched it;
- problems        "N problems found": affected / possibly affected CVEs (or CVEs typed in by hand);
                  the ones in CISA KEV ("attackers are using it now") are counted separately;
- out_of_support  "Out of support": past its end-of-life date (app/intel/eol_rules.json);
- version_needed  "Version needed to check": product known, version missing;
- cant_check      "Can't check automatically": unknown or custom product, or no public vulnerability data;
- managed         "Managed by provider": a cloud service the provider patches (Microsoft 365, Gmail …);
- checking        "Checking…": the NVD lookup is queued or running (app.intel.lookup);
- not_checked     "Not checked yet": NVD could not be reached and there is no saved copy; retried daily.

Each status carries "advice": one plain step for the owner. An asset shows its worst status.
"""
from sqlalchemy import select

from app.db.models import CVEIntel, Finding, asset_software
from app.intel import eol, impact, lookup
from app.intel.names import match

COUNTED = ("affected", "possibly_affected")

WORDS = {"checked_ok": ("is-good", "Checked – no known problems"), "out_of_support": ("is-bad", "Out of support"),
         "version_needed": ("is-warn", "Version needed to check"), "cant_check": ("is-muted", "Can't check automatically"),
         "managed": ("is-info", "Managed by provider"), "checking": ("is-muted", "Checking…"),
         "not_checked": ("is-muted", "Not checked yet"), "problems": ("is-bad", "problems found")}
# worst first: the asset badge shows the first one present
ORDER = ("problems", "out_of_support", "version_needed", "not_checked", "checking", "cant_check", "managed", "checked_ok")

WHERE_VERSION = {
    "anydesk-anydesk": "Open AnyDesk → ☰ menu → About AnyDesk.",
    "fortinet-fortios": "Log in to the FortiGate → Dashboard → System Information → Firmware.",
    "wordpress-wordpress": "WordPress admin → Dashboard → Updates (or the bottom right of any admin page).",
    "oracle-java-jre": "Run \"java -version\" in Command Prompt, or Control Panel → Java → About.",
    "microsoft-windows": "Press Windows+R, type winver, press Enter.",
    "microsoft-office": "Open Word → File → Account → About Word.",
    "tally-solutions-tallyprime": "Open TallyPrime → Help (F1) → About.",
}
CANT_CHECK = {
    None: "CRQ doesn't know this product. Ask the vendor how they send security updates, and when it was last updated.",
    "tally-solutions-tallyprime": "No public vulnerability list exists for TallyPrime. Keep TSS active and install each new release (Help → TallyShop).",
    "busy-infotech-busy-accounting-software": "No public vulnerability list exists for Busy. Install the latest release from the vendor and keep your licence active.",
    "marg-erp-marg-erp-9": "No public vulnerability list exists for Marg. Ask Marg support for the latest release and install it.",
    "microsoft-windows": "Turn on Windows Update and install the newest feature update. Tell us the version (winver) so CRQ can check end of support.",
    "microsoft-windows-11": "Keep Windows Update on. Tell us the version (e.g. 24H2, from winver) so CRQ can check end of support.",
}
MANAGED = "The provider installs security fixes for you. Turn on 2-step login for every admin account."
CUSTOM_WORDS = ("custom", "in-house", "inhouse", "hms", "own software", "bespoke")


_kev_memo = {}


def kev_ids():
    """CVE IDs in the saved CISA KEV list (read once per saved copy)."""
    from app.intel import adapters
    from app.services.alerts import kev_from_cache
    path = adapters.cache_path("kev", "catalog")
    stamp = (str(path), path.stat().st_mtime) if path.is_file() else None
    if stamp is None:
        return set()
    if _kev_memo.get("stamp") != stamp:
        found, _ = kev_from_cache()
        _kev_memo.update(stamp=stamp, ids=frozenset(found or {}))
    return _kev_memo["ids"]


def link_status(db, asset_id, software, version_status, kev=None, on=None):
    """The status dict for one software row on one asset."""
    found = match(software.vendor, software.product)
    vendor, product = (software.vendor or "").strip(), (software.product or "").strip()
    name = product if not vendor or vendor.lower() in product.lower() else f"{vendor} {product}"   # never "Apache Apache …"
    result = {"software_id": software.id, "software": name, "version": software.version,
              "product": f"{found.vendor} {found.product}" if found else None, "eol": None, "problems": 0, "kev": 0}
    hand = software.cve_list
    if found is None and hand:
        return _finish(result, "problems", "Install the latest update for this program.", sorted(set(hand)), kev, db)
    if found is None:
        custom = any(word in name.lower() for word in CUSTOM_WORDS)
        advice = ("This looks like software made for you. Ask the vendor for their security-update policy, "
                  "when it was last updated, and who fixes problems.") if custom else CANT_CHECK[None]
        return _finish(result, "cant_check", advice, [], kev, db)
    if found.cloud:
        return _finish(result, "managed", MANAGED, [], kev, db)
    info = eol.lookup(found.entry_id, software.product, software.version, on)
    if info and info["state"] != "supported":
        result["eol"] = info
    findings = db.scalars(select(Finding.cve_id).where(Finding.asset_id == asset_id, Finding.software_id == software.id,
                                                       Finding.label.in_(COUNTED))).all()
    cves = sorted(set(findings) | set(hand))
    if info and info["state"] == "ended":
        return _finish(result, "out_of_support", (info.get("note") or "Its maker no longer sends security fixes.") +
                       " Plan an upgrade or replacement.", cves, kev, db)
    if cves:
        return _finish(result, "problems", "Install the latest update for this program.", cves, kev, db)
    no_version = software.version is None or version_status in ("owner_unknown", "missing")
    if not found.cpe:
        if no_version and found.entry_id in WHERE_VERSION and info is None:
            return _finish(result, "version_needed", "Find it here: " + WHERE_VERSION[found.entry_id], [], kev, db)
        return _finish(result, "cant_check", CANT_CHECK.get(found.entry_id, "There is no public vulnerability list for this "
                       "product. Keep automatic updates on and ask the vendor how they announce security fixes."), [], kev, db)
    if no_version:
        return _finish(result, "version_needed", "Find it here: " + WHERE_VERSION.get(
            found.entry_id, "the program's Help → About screen.") + " CRQ then checks it against known problems.", [], kev, db)
    ready = lookup.lookup_state(db, found.cpe)
    if ready == "checking":
        return _finish(result, "checking", "CRQ is downloading this product's known problems. Look again in a few minutes.", [], kev, db)
    if ready == "not_checked":
        return _finish(result, "not_checked", "CRQ couldn't reach the public vulnerability database yet; it tries again "
                       "in the daily refresh. Meanwhile, install the latest update.", [], kev, db)
    return _finish(result, "checked_ok", "Keep automatic updates on.", [], kev, db)


def _finish(result, status, advice, cves, kev, db):
    if cves:
        kev = kev_ids() if kev is None else kev
        stored = set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.cve_id.in_(cves), CVEIntel.kev.is_(True))).all())
        # Deep test: a denial-of-service-only CVE in KEV (e.g. HTTP/2 Rapid Reset) is not a break-in being used now
        dos = set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.cve_id.in_(cves), CVEIntel.dos_only.is_(True))).all())
        dos |= {c for c in cves if c in impact.KNOWN_DOS_ONLY}
        result["problems"], result["kev"] = len(cves), len([c for c in cves if (c in kev or c in stored) and c not in dos])
        result["dos_kev"] = len([c for c in cves if (c in kev or c in stored) and c in dos])
        result["cve_ids"] = cves
        # WF-1: the EPSS chance (next 30 days) of the most likely hole to be used, for the Threat check details
        scores = db.scalars(select(CVEIntel.epss).where(CVEIntel.cve_id.in_(cves))).all()
        result["epss_max"] = round(max((float(s) for s in scores if s is not None), default=0.0), 4) if scores else None
    kind, words = WORDS[status]
    if status == "problems":
        words = f"{len(cves)} problem{'' if len(cves) == 1 else 's'} found"
    if result["eol"] and result["eol"]["state"] == "ends_soon" and status in ("checked_ok", "cant_check", "version_needed"):
        advice += f" Note: support ends on {result['eol']['eol_date']}; plan the upgrade."
    return result | {"status": status, "kind": kind, "label": words, "advice": advice}


def asset_status(db, asset, kev=None, on=None):
    """{"status", "kind", "label", "advice", "software": [per row], "eol": [...]} for one asset."""
    links = dict(db.execute(select(asset_software.c.software_id, asset_software.c.version_status)
                            .where(asset_software.c.asset_id == asset.id)).all())
    rows = [link_status(db, asset.id, software, links.get(software.id), kev, on) for software in asset.software]
    if not rows:
        return {"status": "no_software", "kind": "is-warn", "label": "Add software", "kev": 0,
                "advice": "Tell CRQ which program runs on this system so it can be checked.", "software": [], "eol": []}
    worst = min(rows, key=lambda r: ORDER.index(r["status"]))
    total, kev_total = sum(r["problems"] for r in rows), sum(r["kev"] for r in rows)
    label = worst["label"]
    if worst["status"] == "problems" or (worst["status"] == "out_of_support" and total):
        problems = f"{total} problem{'' if total == 1 else 's'} found"
        label = problems if worst["status"] == "problems" else f"{label} · {problems}"
    if kev_total:
        label += f" · {kev_total} actively exploited"
    eol_list = [r["eol"] | {"software": r["software"], "version": r["version"]} for r in rows if r["eol"]]
    # deep test: an often-attacked internet app (WordPress, GitLab, …) with no version is a risk, not "nothing found"
    from app.risk.lambda_rule import version_needed
    risky = version_needed(asset)
    if risky and worst["status"] in ("version_needed", "checked_ok", "cant_check", "managed"):
        label = f"Version needed: {', '.join(risky)} is often attacked"
    return {"status": worst["status"], "kind": worst["kind"], "label": label, "advice": worst["advice"], "kev": kev_total,
            "software": rows, "eol": eol_list, "risky_unknown": risky}
