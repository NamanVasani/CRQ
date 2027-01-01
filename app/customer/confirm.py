"""Mark done on an update must ask for the new version (Dec 2026, "mark-done-confirm-version").

Before: "Mark done" on "Update X to version Y or newer" lowered the ₹ risk at once (assets.fixed_cves), even when
nothing was updated, and the system still said "Attacked now". Now the ₹ drops only when the owner tells CRQ the real
new version and CRQ checks it:

- update / upgrade task (known problems, or out of support) and "find the version" chore: Mark done opens a version
  picker (the same newest-first list as Add manually, plus "Other version");
- preview(): the new version is checked against the stored ranges and end-of-life rules BEFORE anything is saved;
- confirm():
  * not a version number, or the same / an older version than now → refused (nothing changes);
  * still has known problems or is still out of support → refused with "Still at risk …" unless save_anyway
    (then the version is saved and the risk recalculated honestly; the task stays, with the new target);
  * safe → the version is saved on that system (My Business row), findings re-matched, the risk recalculated,
    the system's alerts for the fixed weaknesses resolved; the task disappears.
- Later, a CSV import with "Update existing systems" carrying an older version simply wins (latest data wins): the
  findings and ₹ are recalculated from that version, so the task comes back honestly.
"""
import json
import re
from types import SimpleNamespace

from sqlalchemy import select

from app.db.models import COUNTED_LABELS, Asset, asset_software
from app.risk.settings import read_settings, write_setting

VERSION_TASKS = ("update:", "upgrade:", "version:")
MAX_VERSION = 64
SAFE_TEXT = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .+\-_~:()/]*$")
WHERE_DEFAULT = "Open the program and look under Help → About (or Settings → About)."
NEEDS_VERSION = "Tell CRQ the new version to mark this done."
CONFIRM_NOTE = "Confirm the new version to count this fix."


def needs_version(key):
    return isinstance(key, str) and key.startswith(VERSION_TASKS)


def check_version(text):
    """(clean version, error) for what the owner typed or picked."""
    if not isinstance(text, str) or not text.strip():
        return None, "Choose the new version, or type it."
    text = " ".join(text.split())
    if len(text) > MAX_VERSION:
        return None, f"The version is too long (at most {MAX_VERSION} characters)."
    if not SAFE_TEXT.match(text):
        return None, "Type the version number only, for example 2.4.62 (letters, numbers, dots and dashes)."
    from app.intel.distro import distro_of
    if re.match(r"^\d+:", text) and distro_of(text) is None:   # an epoch ("99:") outside a distro package version: the
        return None, "Type the version number only, for example 2.4.62 (without a \"1:\" in front)."   # matcher reads it differently
    return text, None


def _parts(key):
    try:
        _, asset_id, software_id = key.split(":", 2)
        return asset_id, int(software_id)
    except (ValueError, AttributeError):
        return None, None


def find_task(db, org_id, key):
    """(task, asset, software, link source) for an open version task of THIS business, else None (isolation: the task
    list is built from this business's systems only)."""
    from app.customer.actions import system_tasks
    if not needs_version(key):
        return None
    task = next((t for t in system_tasks(db, org_id) if t["key"] == key), None)
    if task is None:
        return None
    asset_id, software_id = _parts(key)
    asset = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.org_id == org_id))
    software = next((s for s in asset.software if s.id == software_id), None) if asset else None
    if software is None:
        return None
    source = db.scalar(select(asset_software.c.source).where(asset_software.c.asset_id == asset.id,
                                                             asset_software.c.software_id == software.id))
    return task, asset, software, source


def picker(software):
    """What the version picker needs: catalogue entry (for the newest-first list), current version, where to look."""
    from app.intel.names import match
    from app.intel.software_status import WHERE_VERSION
    found = match(software.vendor, software.product)
    entry = found.entry_id if found else None
    return {"entry_id": entry, "current": software.version, "product": software.product,
            "where": WHERE_VERSION.get(entry or "", WHERE_DEFAULT)}


def _judge_all(db, asset, found, grouped, version, source, system, stop_early=False):
    """(counted CVEs, unknown CVEs) for `version` against every stored range of the product (the Mark-done matcher)."""
    from app.intel.findings import advisory_rules, judge
    from app.intel.versions import UNKNOWN
    cves, reasons, unknown = [], [], []
    for cve_id, rules in grouped.items():
        result = judge(version, "known", source, rules, lambda c=cve_id: advisory_rules(db, system, found, c))
        if result.label in COUNTED_LABELS:
            cves.append(cve_id)
            reasons.append(SimpleNamespace(reason=result.reason))
        elif result.label == UNKNOWN:
            unknown.append(cve_id)
        if stop_early and (cves or unknown):
            break
    return cves, reasons, unknown


LATEST_WORDS = "the latest version from the maker"


def _candidates(db, found, software):
    """Versions that could be the safe one: the fix versions in the weakness data for the product (no pre-releases)
    plus the real releases in the version catalogue: exactly what the Mark-done picker lists (catalogue.versions)."""
    from app.inventory.catalogue import fix_versions, release_versions
    return set(fix_versions(db, found.entry_id)) | set(release_versions(found.entry_id, software.vendor, software.product))


def safe_target(db, asset, software, source=None, cache=None):
    """The LOWEST version newer than the one now that has NO known weakness (counted or unknown match) across every
    weakness CRQ knows for the product, and is still supported: exactly what confirm() accepts as safe. None when no
    such version is known (then say "the latest version from the maker")."""
    from functools import cmp_to_key

    from app.intel import eol
    from app.intel.distro import distro_of, upstream
    from app.intel.findings import asset_systems, ranges_by_cve
    from app.intel.names import match
    from app.intel.versions import ClearCheck, compare, parse
    found = match(software.vendor, software.product)
    if not (found and found.cpe and not found.cloud):
        return None
    cache = {} if cache is None else cache
    grouped = cache.get(("ranges", found.cpe))
    if grouped is None:
        grouped = cache[("ranges", found.cpe)] = ranges_by_cve(db, found.cpe)
    if not grouped:
        return None
    if ("systems",) not in cache:
        cache[("systems",)] = asset_systems(db)
    system = cache[("systems",)].get(asset.id)
    check = cache.get(("check", found.cpe))
    if check is None:
        check = cache[("check", found.cpe)] = ClearCheck(grouped)
    current = parse(upstream(software.version)) if software.version else None
    names = cache.get(("candidates", found.cpe, software.vendor, software.product))
    if names is None:
        names = cache[("candidates", found.cpe, software.vendor, software.product)] = _candidates(db, found, software)
    keyed = {}
    for name in names:
        key = parse(name)
        if key is None or (current is not None and compare(key, current) <= 0):
            continue
        if key not in keyed or len(name) < len(keyed[key]):
            keyed[key] = name
    for key in sorted(keyed, key=cmp_to_key(compare)):
        version = keyed[key]
        verdict = cache.get(("ok", found.cpe, version, source, system))
        if verdict is None:
            info = eol.lookup(found.entry_id, software.product, version)
            ended = bool(info and info["state"] == "ended")
            if ended:
                verdict = False
            elif distro_of(version):   # a Linux package version: also read the distribution's own advisories
                verdict = not any(_judge_all(db, asset, found, grouped, version, source, system, True)[::2])
            else:
                verdict = check.clear(version, rough=source == "self-reported")
            cache[("ok", found.cpe, version, source, system)] = verdict
        if verdict:
            return version
    return None


def target_words(version):
    """"2.4.71 or newer", or the honest words when no safe version is known."""
    return f"{version} or newer" if version else None


def preview(db, asset, software, version, source=None):
    """How the new version would look, nothing saved: {"cves": still counted, "out_of_support", "target", "checked"}."""
    from app.intel import eol
    from app.intel.findings import asset_systems, ranges_by_cve
    from app.intel.names import match
    found = match(software.vendor, software.product)
    cves, unknown, checked = [], [], False
    if found and found.cpe and not found.cloud:
        grouped = ranges_by_cve(db, found.cpe)
        checked = bool(grouped)
        system = asset_systems(db).get(asset.id)
        cves, _, unknown = _judge_all(db, asset, found, grouped, version, source, system)
    info = eol.lookup(found.entry_id, software.product, version) if found else None
    ended = bool(info and info["state"] == "ended")
    target = safe_target(db, asset, software, source) if checked else None
    return {"cves": sorted(cves), "out_of_support": ended, "eol_name": (info or {}).get("name"),
            "target": target_words(target), "unknown": sorted(unknown), "checked": checked,
            "verified": checked and not unknown}


def _expected(db, org_id):
    from app.customer.summary import summary
    return round(float(summary(db, org_id).get("expected_loss") or 0.0), 2)


AUTO_KEY = "alerts:auto_resolved"


def _live_cves(asset):
    """CVEs that still apply to the system (affected, possibly affected or unknown; hand-typed too)."""
    from app.intel.versions import NOT_AFFECTED
    live = {f.cve_id for f in asset.findings if f.label != NOT_AFFECTED}
    checked = {f.software_id for f in asset.findings}
    return live | {c for s in asset.software if s.id not in checked for c in s.cve_list}


def _resolve_alerts(db, org_id, asset_id, cves):
    """The system's alerts for weaknesses the confirmed update really removed are resolved automatically. They are
    stored apart from the owner's own dismissals ({member: [system, CVE]}), so they reopen if the weakness comes back."""
    from app.customer.alerts import member_key
    from app.services.alerts import org_alerts
    asset = db.get(Asset, asset_id)
    gone = set(cves) - _live_cves(asset)
    auto = dict(read_settings(db, org_id, AUTO_KEY).get("", {}))
    for row in org_alerts(org_id, 5000):
        if row["cve_id"] in gone:
            for a in row["assets"]:
                if (a.get("id") or a.get("name")) == asset_id:
                    auto[member_key(row["id"], a)] = [asset_id, row["cve_id"]]
    write_setting(db, org_id, AUTO_KEY, auto or None)
    db.commit()


def auto_resolved(db, org_id):
    """The automatic resolutions that still hold: a member whose weakness is back on its system is dropped."""
    auto = read_settings(db, org_id, AUTO_KEY).get("", {}) or {}
    live = {}
    kept = set()
    for member, (asset_id, cve) in auto.items():
        if asset_id not in live:
            asset = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.org_id == org_id))
            live[asset_id] = _live_cves(asset) if asset else set()
        if cve not in live[asset_id]:
            kept.add(member)
    return kept


def still_at_risk_text(version, result, product):
    if result["out_of_support"]:
        return (f"Still at risk — {product} {version} no longer gets security fixes from its maker. "
                "Choose a version that is still supported.")
    count = len(result["cves"])
    target = result["target"] or LATEST_WORDS
    return (f"Still at risk — version {version} still has {count} known weakness{'' if count == 1 else 'es'}. "
            f"Update to {target}.")


def confirm(db, org_id, key, raw_version, save_anyway=False):
    """Returns (http status, body). Saves only when the version is newer AND (safe OR save_anyway)."""
    from app.customer import actions
    from app.intel.versions import compare, parse
    from app.inventory import software_rows
    from app.services.assessment import recalculate_risk
    version, problem = check_version(raw_version)
    if problem:
        return 422, {"ok": False, "code": "bad_version", "errors": [problem]}
    found = find_task(db, org_id, key)
    if found is None:
        return 404, {"ok": False, "errors": ["unknown task"]}
    task, asset, software, source = found
    current = software.version
    from app.intel.distro import upstream
    new_key, old_key = parse(upstream(version)), parse(upstream(current)) if current else None
    if new_key is None:
        return 422, {"ok": False, "code": "bad_version",
                     "errors": ["Start with the version number, for example 2.4.62."]}
    if key.startswith(("update:", "upgrade:")):
        if old_key is not None and compare(new_key, old_key) <= 0:
            same = compare(new_key, old_key) == 0
            return 422, {"ok": False, "code": "not_newer", "errors": [
                f"{version} is {'the same version you have now' if same else 'older than the version you have now'} "
                f"({current}). Choose the version you updated to."]}
    result = preview(db, asset, software, version, source)
    risky = bool(result["cves"]) or result["out_of_support"]
    unsure = not risky and not result["verified"]   # CRQ cannot check it: never counted as safe
    if key.startswith("version:"):
        save_anyway = True   # telling CRQ the version is information: always saved, then checked honestly
    if unsure and not save_anyway:
        return 409, {"ok": False, "code": "not_verified", "still_at_risk": False, "count": 0,
                     "errors": [f"CRQ cannot check {software.product} {version} yet, so it cannot count this fix. "
                                "Check the version number, or choose \"Save this version anyway\" (the ₹ is then "
                                "worked out honestly from what CRQ knows)."]}
    if risky and not save_anyway:
        return 409, {"ok": False, "code": "still_at_risk", "still_at_risk": True,
                     "count": len(result["cves"]), "out_of_support": result["out_of_support"],
                     "target": result["target"], "errors": [still_at_risk_text(version, result, software.product)]}
    before = _expected(db, org_id)
    row, errors, _ = software_rows.edit_row(db, org_id, asset.id, software.id,
                                            {"vendor": software.vendor, "product": software.product, "version": version})
    if errors:
        return 422, {"ok": False, "errors": errors}
    asset = db.get(Asset, asset.id)
    old_cves = set(task["cves"])
    asset.fixed_cves = json.dumps(sorted(asset.fixed_list - old_cves))   # real data counts from now on
    marks = dict(actions.done_marks(db, org_id))
    marks.pop(key, None)
    write_setting(db, org_id, actions.PREFIX + "done", marks or None)
    db.commit()
    recalculate_risk(db)
    safe = not risky and not unsure
    if safe:
        _resolve_alerts(db, org_id, asset.id, old_cves)
    after = _expected(db, org_id)
    return 200, {"ok": True, "safe": safe, "verified": result["verified"], "version": version, "software_id": row["software_id"],
                 "before": before, "after": after, "saved": round(max(0.0, before - after), 2),
                 "still_at_risk": risky, "count": len(result["cves"]), "target": result["target"],
                 "message": (f"Done ✓ {software.product} on {asset.name} is now {version}." if safe else
                             still_at_risk_text(version, result, software.product) + " Saved anyway; the task stays."
                             if risky else f"Saved: {software.product} is now {version}. CRQ cannot check it yet.")}
