"""Truthful status per software row (R1-A): what CRQ really knows, never "up to date" by default.

The one rule (user test, Jan 2027): CRQ NEVER says a program is safe unless it was fully checked. "checked_ok" needs ALL of:
a recognised product with an NVD name; the product's own FULL list loaded for every name NVD uses (app.intel.lookup);
a version CRQ can read and compare; a list that is still kept up (lookup.quiet_since); and not one listed problem left
undecided ("unknown" or "unconfirmed").

Statuses (code -> words on My Business):
- checked_ok      "Checked – no known problems": all of the above, and no problem matched;
- partly_checked  "No known problems found, but N could not be checked": some listed problems can't be compared, or
                  a very old entry can't be confirmed (H2, app.intel.unbounded);
- possible        "Full version needed – N possible problems": only the beginning of a version was given ("6.8"), so the
                  problems may or may not apply (H3, app.intel.exactness);
- problems        "N problems found": affected / possibly affected CVEs (or CVEs typed in by hand);
                  the ones in CISA KEV ("attackers are using it now") are counted separately;
- out_of_support  "Out of support": past its end-of-life date (app/intel/eol_rules.json);
- version_needed  "Version needed to check": product known, version missing or not readable ("latest", "new");
- cant_check      "Can't check automatically": unknown or custom product, or CRQ doesn't check this product yet;
- managed         "Managed by provider": a cloud service the provider patches (Microsoft 365, Gmail …);
- checking        "Checking…": the NVD lookup is queued or running (app.intel.lookup);
- not_checked     "Not checked yet": NVD could not be reached and there is no saved copy; retried daily.

Each status carries "advice": one plain step for the owner. An asset shows its worst status.
"""
from datetime import datetime

from sqlalchemy import select

from app.clock import utcnow
from app.db.models import CVEIntel, Finding, asset_software
from app.intel import editions, eol, impact, lookup
from app.intel.exactness import readable
from app.intel.names import match

COUNTED = ("affected", "possibly_affected")

WORDS = {"checked_ok": ("is-good", "Checked – no known problems"), "out_of_support": ("is-bad", "Out of support"),
         "version_needed": ("is-warn", "Version needed to check"), "cant_check": ("is-muted", "Can't check automatically"),
         "managed": ("is-info", "Managed by provider"), "checking": ("is-muted", "Checking…"),
         "not_checked": ("is-muted", "Not checked yet"), "problems": ("is-bad", "problems found"),
         "possible": ("is-warn", "Full version needed"), "partly_checked": ("is-muted", "Partly checked")}
# worst first: the asset badge shows the first one present
ORDER = ("problems", "out_of_support", "possible", "version_needed", "not_checked", "checking", "partly_checked", "cant_check",
         "managed", "checked_ok")
# a Linux distribution is thousands of packages, and NVD lists their problems under the packages' own names
LINUX = ("canonical-ubuntu", "debian-debian", "red-hat-red-hat-enterprise-linux", "almalinux-almalinux", "linux-mint-linux-mint",
         "rocky-enterprise-software-foundation-rocky-linux", "centos-centos")
LINUX_ADVICE = ("CRQ checks when support for this Linux ends, but not the thousands of packages inside it. Install its updates every week "
                "(for example \"apt upgrade\" or \"dnf upgrade\") and add the important programs on it (web server, database) here.")
NOT_YET = ("CRQ doesn't check this product for known problems yet. That does not mean it has none: keep automatic updates on and ask "
           "the maker how they announce security fixes.")

WHERE_VERSION = {
    "anydesk-anydesk": "Open AnyDesk → ☰ menu → About AnyDesk.",
    "fortinet-fortios": "Log in to the FortiGate → Dashboard → System Information → Firmware.",
    "wordpress-wordpress": "WordPress admin → Dashboard → Updates (or the bottom right of any admin page).",
    "oracle-java-jre": "Run \"java -version\" in Command Prompt, or Control Panel → Java → About.",
    "microsoft-windows": "Press Windows+R, type winver, press Enter.",
    "microsoft-windows-11": "Press Windows+R, type winver, press Enter: give the \"OS Build\" number, for example 26100.4946.",
    **{f"microsoft-windows-server{year}": "Press Windows+R, type winver, press Enter: give the \"OS Build\" number, for example 17763.6532."
       for year in ("", "-2016", "-2019", "-2022")},
    "microsoft-sql-server": "In SQL Server Management Studio, right-click the server → Properties → Version (for example 15.0.4430.1).",
    "adobe-acrobat-reader": "Open Reader → Help → About Adobe Acrobat Reader (for example 2023.001.20093).",
    "google-chrome": "Open Chrome → ⋮ → Help → About Google Chrome (for example 143.0.7499.41).",
    "microsoft-office": "Open Word → File → Account → About Word.",
    "tally-solutions-tallyprime": "Open TallyPrime → Help (F1) → About.",
}
CANT_CHECK = {
    None: "CRQ doesn't know this product. Ask the vendor how they send security updates, and when it was last updated.",
    "tally-solutions-tallyprime": "CRQ found no public list of known problems for TallyPrime, so it can't check it. Keep TSS active and install each new release (Help → TallyShop).",
    "busy-infotech-busy-accounting-software": "CRQ found no public list of known problems for Busy, so it can't check it. Install the latest release from the vendor and keep your licence active.",
    "marg-erp-marg-erp-9": "CRQ found no public list of known problems for Marg, so it can't check it. Ask Marg support for the latest release and install it.",
    "microsoft-windows": "Turn on Windows Update and install the newest feature update. Tell us the version (winver) so CRQ can check end of support.",
    "microsoft-windows-11": "Keep Windows Update on. Tell us the version (e.g. 24H2, from winver) so CRQ can check end of support.",
}
MANAGED = "The provider installs security fixes for you. Turn on 2-step login for every admin account."
CUSTOM_WORDS = ("custom", "in-house", "inhouse", "hms", "own software", "bespoke")


_kev_memo = {}
KEV_DAYS = 30   # CISA adds to its list every week: an older copy can't prove that a problem is NOT attacked


def kev_ids():
    """CVE IDs in the saved CISA KEV list (read once per saved copy)."""
    from app.intel import adapters
    from app.services.alerts import kev_from_cache
    path = adapters.cache_path("kev", "catalog")
    stamp = (str(path), path.stat().st_mtime) if path.is_file() else None
    if stamp is None:
        return set()
    if _kev_memo.get("stamp") != stamp:
        found, fetched_at = kev_from_cache()
        _kev_memo.update(stamp=stamp, ids=frozenset(found or {}), fetched_at=fetched_at)
    return _kev_memo["ids"]


def attacked_cves(db):
    """Every problem attackers are known to use (CISA's saved list and the ones stored before), or None when CRQ can't know:
    no list, an empty or unreadable one, or one older than KEV_DAYS. None must never be read as "not attacked"."""
    ids = kev_ids()
    try:
        age = datetime.fromisoformat(utcnow()) - datetime.fromisoformat(_kev_memo.get("fetched_at"))
    except (TypeError, ValueError):
        return None
    if not ids or not -1 <= age.days <= KEV_DAYS:
        return None
    return set(ids) | set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.kev.is_(True))))


def _more(unknown, ready):
    """What is still open next to the problems already found, in one sentence ("" when everything was checked)."""
    if ready == "checking":
        return " CRQ is still downloading this product's full list, so there may be more."
    if ready == "not_checked":
        return " CRQ couldn't download this product's full list yet, so there may be more."
    return f" CRQ could not check {unknown} more for your version." if unknown else ""


def link_status(db, asset_id, software, version_status, kev=None, on=None, exactness=None):
    """The status dict for one software row on one asset. exactness: asset_software.exactness of this link."""
    found = match(software.vendor, software.product)
    vendor, product = (software.vendor or "").strip(), (software.product or "").strip()
    name = product if not vendor or vendor.lower() in product.lower() else f"{vendor} {product}"   # never "Apache Apache …"
    result = {"software_id": software.id, "software": name, "version": software.version,
              "product": f"{found.vendor} {found.product}" if found else None, "eol": None, "problems": 0, "kev": 0,
              "unknown": 0, "old_entries": [], "kev_possible": 0}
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
    labels = {}
    for cve, label in db.execute(select(Finding.cve_id, Finding.label).where(
            Finding.asset_id == asset_id, Finding.software_id == software.id, Finding.label != "not_affected")):
        labels.setdefault(label, set()).add(cve)
    sure, maybe = labels.get("affected", set()) | set(hand), labels.get("possibly_affected", set())
    cves = sorted(sure | maybe)
    given = software.version is not None and version_status not in ("owner_unknown", "missing")
    usable = given and readable(software.version)
    targets = editions.cpes(found, software.product, software.version)
    ready = lookup.lookup_state(db, targets) if targets else None
    result["unknown"] = len(labels.get("unknown", ())) if usable else 0
    result["old_entries"] = sorted(labels.get("unconfirmed", ()))
    more = _more(result["unknown"], ready) if usable else ""
    vague = exactness == "branch"
    if info and info["state"] == "ended":
        return _finish(result, "out_of_support", (info.get("note") or "Its maker no longer sends security fixes.") +
                       " Plan an upgrade or replacement.", cves, kev, db, sure if vague else None)
    if cves and (sure or not vague):
        return _finish(result, "problems", "Install the latest update for this program." + more, cves, kev, db, sure if vague else None)
    if cves:
        return _finish(result, "possible", f"\"{software.version}\" is only the beginning of the version, so these problems may already be "
                       "fixed on yours. " + _find_it(found, "Give the full version") + more, cves, kev, db, sure)
    if not targets:
        split = found.entry_id in editions.CLIENTS or found.entry_id.startswith("microsoft-windows-server")
        if found.entry_id in WHERE_VERSION and (split or (not usable and info is None)):
            return _finish(result, "version_needed", "Find it here: " + WHERE_VERSION[found.entry_id], [], kev, db)
        return _finish(result, "cant_check", CANT_CHECK.get(found.entry_id, NOT_YET), [], kev, db)
    if not usable:
        start = f"\"{software.version}\" is not a version number. " if given else ""
        return _finish(result, "version_needed", start + _find_it(found, "Find it here") +
                       " CRQ then checks it against known problems.", [], kev, db)
    if ready == "checking":
        return _finish(result, "checking", "CRQ is downloading this product's known problems. Look again in a few minutes.", [], kev, db)
    if ready == "not_checked":
        return _finish(result, "not_checked", "CRQ couldn't reach the public vulnerability database yet; it tries again "
                       "by itself. Meanwhile, install the latest update.", [], kev, db)
    if exactness == "other":
        return _finish(result, "version_needed", f"The public list counts this product's versions in another way than \"{software.version}\". "
                       + _find_it(found, "Give the full version number"), [], kev, db)
    if found.entry_id in LINUX:
        return _finish(result, "cant_check", LINUX_ADVICE, [], kev, db)
    versioned, unversioned = lookup.listed(db, targets)
    if not versioned or unversioned > versioned:
        return _finish(result, "cant_check", "The public list names no versions for this product's problems, so CRQ can't tell "
                       "whether yours has one. Keep automatic updates on." if unversioned else
                       "The public list has no entry at all for this product. That is not proof that it is safe: keep automatic updates on.",
                       [], kev, db)
    quiet = lookup.quiet_since(db, targets)
    if quiet:
        return _finish(result, "cant_check", f"CRQ found nothing for your version, but the public list has no new entry under this "
                       f"product's name since {quiet}. Newer problems may be listed under another name, so CRQ can't say that it is "
                       "safe. Keep automatic updates on and look at the maker's security page.", [], kev, db)
    if not result["unknown"] and unversioned * 10 > versioned:   # e.g. Windows: thousands of entries without any build number
        result["unknown"] = unversioned
    old = len(result["old_entries"])
    if result["unknown"] or old:
        parts = [f"{result['unknown']:,} listed problem{'' if result['unknown'] == 1 else 's'} can't be compared with it"] if result["unknown"] else []
        if old:
            parts.append(f"{old} very old {'entry' if old == 1 else 'entries'} ({', '.join(result['old_entries'][:3])}{' …' if old > 3 else ''}) "
                         "can't be confirmed for your version, because the public list never says where it was fixed")
        return _finish(result, "partly_checked", f"CRQ found nothing that fits your version, but {' and '.join(parts)}. "
                       + ("Keep automatic updates on and look at the maker's security page." if result["unknown"] else
                          "It is not counted in the ₹ figure. There is nothing to install for it: keep automatic updates on."), [], kev, db)
    return _finish(result, "checked_ok", "Keep automatic updates on.", [], kev, db)


def _find_it(found, lead):
    return f"{lead}: " + WHERE_VERSION.get(found.entry_id, "open the program's Help → About screen.")


def _finish(result, status, advice, cves, kev, db, sure=None):
    """sure: when the version is only a beginning ("6.8"), the problems that hold for every such release; only those can
    be "attacked now" as a fact, the others are counted in kev_possible."""
    if cves:
        kev = kev_ids() if kev is None else kev
        stored = set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.cve_id.in_(cves), CVEIntel.kev.is_(True))).all())
        # Deep test: a denial-of-service-only CVE in KEV (e.g. HTTP/2 Rapid Reset) is not a break-in being used now
        dos = set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.cve_id.in_(cves), CVEIntel.dos_only.is_(True))).all())
        dos |= {c for c in cves if c in impact.KNOWN_DOS_ONLY}
        attacked = [c for c in cves if (c in kev or c in stored) and c not in dos]
        result["problems"] = len(cves)
        result["kev"] = len(attacked) if sure is None else len([c for c in attacked if c in sure])
        result["kev_possible"] = len(attacked) - result["kev"]
        result["dos_kev"] = len([c for c in cves if (c in kev or c in stored) and c in dos])
        result["cve_ids"] = cves
        # WF-1: the EPSS chance (next 30 days) of the most likely hole to be used, for the Threat check details
        scores = db.scalars(select(CVEIntel.epss).where(CVEIntel.cve_id.in_(cves))).all()
        result["epss_max"] = round(max((float(s) for s in scores if s is not None), default=0.0), 4) if scores else None
    kind, words = WORDS[status]
    if status == "problems":
        words = f"{len(cves)} problem{'' if len(cves) == 1 else 's'} found"
    elif status == "possible":
        words = f"Full version needed – {len(cves)} possible problem{'' if len(cves) == 1 else 's'}"
    elif status == "partly_checked":
        words = f"No known problems found, but {result['unknown']:,} could not be checked" if result["unknown"] else (
            f"No known problems found, but {len(result['old_entries'])} very old entr{'y' if len(result['old_entries']) == 1 else 'ies'} can't be confirmed")
    if result["eol"] and result["eol"]["state"] == "ends_soon" and status in ("checked_ok", "partly_checked", "cant_check", "version_needed"):
        advice += f" Note: support ends on {result['eol']['eol_date']}; plan the upgrade."
    return result | {"status": status, "kind": kind, "label": words, "advice": advice}


def asset_status(db, asset, kev=None, on=None):
    """{"status", "kind", "label", "advice", "software": [per row], "eol": [...]} for one asset."""
    links = {software_id: (status, exactness) for software_id, status, exactness in db.execute(
        select(asset_software.c.software_id, asset_software.c.version_status, asset_software.c.exactness)
        .where(asset_software.c.asset_id == asset.id))}
    rows = [link_status(db, asset.id, software, links.get(software.id, (None, None))[0], kev, on, links.get(software.id, (None, None))[1])
            for software in asset.software]
    if not rows:
        return {"status": "no_software", "kind": "is-warn", "label": "Add software", "kev": 0,
                "kev_possible": 0, "advice": "Tell CRQ which program runs on this system so it can be checked.", "software": [], "eol": []}
    worst = min(rows, key=lambda r: ORDER.index(r["status"]))
    total, kev_total = sum(r["problems"] for r in rows if r["status"] != "possible"), sum(r["kev"] for r in rows)
    kev_possible = sum(r["kev_possible"] for r in rows)
    label = worst["label"]
    if worst["status"] == "problems" or (worst["status"] == "out_of_support" and total):
        problems = f"{total} problem{'' if total == 1 else 's'} found"
        label = problems if worst["status"] == "problems" else f"{label} · {problems}"
    if kev_total:
        label += f" · {kev_total} actively exploited"
    elif kev_possible:
        label += f" · {kev_possible} of them used by attackers"
    eol_list = [r["eol"] | {"software": r["software"], "version": r["version"]} for r in rows if r["eol"]]
    # deep test: an often-attacked internet app (WordPress, GitLab, …) with no version is a risk, not "nothing found"
    from app.risk.lambda_rule import version_needed
    risky = version_needed(asset)
    if risky and worst["status"] in ("version_needed", "checked_ok", "partly_checked", "cant_check", "managed"):
        label = f"Version needed: {', '.join(risky)} is often attacked"
    return {"status": worst["status"], "kind": worst["kind"], "label": label, "advice": worst["advice"], "kev": kev_total,
            "kev_possible": kev_possible,
            "software": rows, "eol": eol_list, "risky_unknown": risky}
