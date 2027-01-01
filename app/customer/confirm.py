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

from app.clock import utcnow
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
    from app.inventory.successors import successors
    return {"entry_id": entry, "current": software.version, "product": software.product,
            "replacements": [{**item, "where": WHERE_VERSION.get(item["entry_id"], WHERE_DEFAULT)} for item in successors(entry)],
            "where": WHERE_VERSION.get(entry or "", WHERE_DEFAULT)}


def _data(db, software, version, cache=None):
    """The stored rules for this program at `version`, under every NVD name it has (app.intel.findings.ProductData)."""
    from app.intel.findings import ProductData
    return ProductData(db, software.vendor, software.product, version, cache)


def _judge_all(db, data, source, system):
    """(counted CVEs, unknown CVEs) for the version in `data` against every stored rule (the same matcher as the findings)."""
    from app.intel.findings import advisory_rules
    from app.intel.versions import UNKNOWN
    judged = data.judge_all("known", source, lambda c: advisory_rules(db, system, data.found, c))
    return ([cve for cve, (result, _, _) in judged.items() if result.label in COUNTED_LABELS],
            [cve for cve, (result, _, _) in judged.items() if result.label == UNKNOWN])


def version_key(entry_id, version):
    """The comparable key of a version the way the matcher reads it: Synology builds as builds, packages by their upstream."""
    from app.intel.distro import upstream
    from app.intel.editions import SYNOLOGY, plain_version
    from app.intel.versions import parse, parse_synology
    if entry_id == SYNOLOGY:
        return parse_synology(plain_version(entry_id, version))
    return parse(plain_version(entry_id, upstream(version)))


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

    from app.intel import eol, lookup
    from app.intel.distro import distro_of
    from app.intel.editions import cpes, plain_version
    from app.intel.findings import asset_systems
    from app.intel.names import match
    from app.intel.versions import ClearCheck, compare
    found = match(software.vendor, software.product)
    names_used = cpes(found, software.product, software.version)
    if not names_used or not lookup.has_all(db, names_used):   # C2: half a list can never name a safe version
        return None
    cache = {} if cache is None else cache
    data = _data(db, software, software.version, cache)
    if not data.rules:
        return None
    if ("systems",) not in cache:
        cache[("systems",)] = asset_systems(db)
    system = cache[("systems",)].get(asset.id)
    checks = cache.get(("check", names_used))
    if checks is None:
        checks = cache[("check", names_used)] = [(ClearCheck(grouped), known) for _, _, grouped, known in data.parts]
    current = version_key(found.entry_id, software.version) if software.version else None
    names = cache.get(("candidates", names_used, software.vendor, software.product))
    if names is None:
        names = cache[("candidates", names_used, software.vendor, software.product)] = _candidates(db, found, software)
    keyed = {}
    for name in names:
        key = version_key(found.entry_id, name)
        if key is None or (current is not None and compare(key, current) <= 0):
            continue
        if key not in keyed or len(name) < len(keyed[key]):
            keyed[key] = name
    for key in sorted(keyed, key=cmp_to_key(compare)):
        version = keyed[key]
        verdict = cache.get(("ok", names_used, version, source, system))
        if verdict is None:
            info = eol.lookup(found.entry_id, software.product, version)
            ended = bool(info and info["state"] == "ended")
            if ended:
                verdict = False
            elif distro_of(version):   # a Linux package version: also read the distribution's own advisories
                verdict = not any(_judge_all(db, _data(db, software, version, cache), source, system))
            else:
                text = plain_version(found.entry_id, version)
                verdict = all(not known.other_numbering(text) and check.clear(text, rough=source == "self-reported" or known.is_branch(text))
                              for check, known in checks)
            cache[("ok", names_used, version, source, system)] = verdict
        if verdict:
            return version
    return None


def target_words(version):
    """"2.4.71 or newer", or the honest words when no safe version is known."""
    return f"{version} or newer" if version else None


def preview(db, asset, software, version, source=None):
    """How the new version would look, nothing saved: {"cves": still counted, "out_of_support", "target", "checked",
    "verified": really checked and clear, "vague": only the beginning of a version, "minor_unknown"}."""
    from app.intel import editions, eol, lookup
    from app.intel.exactness import readable
    from app.intel.findings import asset_systems
    from app.intel.names import match
    found = match(software.vendor, software.product)
    names_used = editions.cpes(found, software.product, version)
    data = _data(db, software, version)
    checked = bool(names_used) and lookup.has_all(db, names_used) and data.rules
    cves, unknown = _judge_all(db, data, source, asset_systems(db).get(asset.id)) if data.rules else ([], [])
    info = eol.lookup(found.entry_id, software.product, version) if found else None
    ended = bool(info and info["state"] == "ended")
    target = safe_target(db, asset, software, source) if checked else None
    exactness = data.exactness()
    return {"cves": sorted(cves), "out_of_support": ended, "eol_name": (info or {}).get("name"),
            "target": target_words(target), "unknown": sorted(unknown), "checked": checked, "vague": exactness == "branch",
            "verified": checked and not unknown and exactness != "other" and readable(version)}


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
    if result.get("vague"):
        return (f"\"{version}\" is only the beginning of the version, and some of its releases still have known weaknesses. "
                f"Give the full version; the safe one is {target}.")
    return (f"Still at risk — version {version} still has {count} known weakness{'' if count == 1 else 'es'}. "
            f"Update to {target}.")


def confirm(db, org_id, key, raw_version, save_anyway=False, replace_with=None):
    """Returns (http status, body). Saves only when the version is newer AND (safe OR save_anyway).
    replace_with (H1): the catalogue id of the product that replaces this one (Windows 10 → Windows 11); only the ones
    app.inventory.successors names for it. The system then runs the new product."""
    from app.customer import actions
    from app.intel.names import match
    from app.intel.versions import compare
    from app.inventory import software_rows
    from app.inventory.successors import successor
    from app.services.assessment import recalculate_risk
    found = find_task(db, org_id, key)
    if found is None:
        problem = check_version(raw_version)[1]
        return (422, {"ok": False, "code": "bad_version", "errors": [problem]}) if problem else (404, {"ok": False, "errors": ["unknown task"]})
    task, asset, software, source = found
    known = match(software.vendor, software.product)
    entry = known.entry_id if known else None
    new = successor(entry, replace_with) if replace_with else None
    if replace_with and new is None:
        return 422, {"ok": False, "code": "bad_product", "errors": ["Choose one of the products in the list."]}
    if new and new["cloud"]:
        raw_version = "cloud"   # the provider keeps it up to date: there is no version to give
    version, problem = check_version(raw_version)
    if problem:
        return 422, {"ok": False, "code": "bad_version", "errors": [problem]}
    target = SimpleNamespace(id=software.id, vendor=new["vendor"], product=new["product"], version=None) if new else software
    current = None if new else software.version
    new_key = version_key(entry, version)
    old_key = version_key(entry, current) if current else None
    if new_key is None and not (new and new["cloud"]):
        return 422, {"ok": False, "code": "bad_version",
                     "errors": ["Start with the version number, for example 2.4.62."]}
    fuller = False
    if key.startswith(("update:", "upgrade:")) and old_key is not None:
        from app.intel.exactness import numbers
        mine, theirs = numbers(current), numbers(version)
        fuller = len(theirs) > len(mine) and theirs[:len(mine)] == mine   # H3: "6.8" → "6.8.0": the same one, said fully
        if compare(new_key, old_key) <= 0 and not fuller:
            same = compare(new_key, old_key) == 0
            return 422, {"ok": False, "code": "not_newer", "errors": [
                f"{version} is {'the same version you have now' if same else 'older than the version you have now'} "
                f"({current}). Choose the version you updated to."]}
    if new and new["cloud"]:
        result = {"cves": [], "out_of_support": False, "target": None, "verified": True, "vague": False, "unknown": []}
    else:
        result = preview(db, asset, target, version, source)
    risky = bool(result["cves"]) or result["out_of_support"]
    unsure = not risky and not result["verified"]   # CRQ cannot check it: never counted as safe
    if key.startswith("version:"):
        save_anyway = True   # telling CRQ the version is information: always saved, then checked honestly
    supported = key.startswith("upgrade:") and unsure   # the task was to get security fixes again, and that is done
    if unsure and not save_anyway and not supported:
        return 409, {"ok": False, "code": "not_verified", "still_at_risk": False, "count": 0,
                     "errors": [f"CRQ cannot check {target.product} {version} yet, so it cannot count this fix. "
                                "Check the version number, or choose \"Save this version anyway\" (the ₹ is then "
                                "worked out honestly from what CRQ knows)."]}
    if risky and not save_anyway:
        return 409, {"ok": False, "code": "still_at_risk", "still_at_risk": True,
                     "count": len(result["cves"]), "out_of_support": result["out_of_support"],
                     "target": result["target"], "errors": [still_at_risk_text(version, result, target.product)]}
    before = _expected(db, org_id)
    software_was = (software.vendor, software.product)
    row, errors, _ = software_rows.edit_row(db, org_id, asset.id, software.id,
                                            {"vendor": target.vendor, "product": target.product, "version": version})
    if errors:
        return 422, {"ok": False, "errors": errors}
    asset = db.get(Asset, asset.id)
    if new:
        asset.name = _renamed(db, org_id, asset, software_was, target)
    old_cves = set(task["cves"])
    asset.fixed_cves = json.dumps(sorted(asset.fixed_list - old_cves))   # real data counts from now on
    marks = dict(actions.done_marks(db, org_id))
    marks.pop(key, None)
    write_setting(db, org_id, actions.PREFIX + "done", marks or None)
    if not risky and (not unsure or supported) and not key.startswith("version:"):   # M9: progress counts what was fixed
        fixed = dict(read_settings(db, org_id, actions.PREFIX).get("fixed", {}))
        fixed[f"{asset.id}:{key.split(':')[0]}:{target.product}"] = {"asset_id": asset.id, "on": utcnow()[:10],
                                                                    "task": f"{target.product} on {asset.name} is now {version}" if version != "cloud"
                                                                    else f"{asset.name} now uses {target.product}"}
        write_setting(db, org_id, actions.PREFIX + "fixed", dict(list(fixed.items())[-200:]))
    db.commit()
    recalculate_risk(db, org_id=org_id)
    safe = not risky and not unsure
    if safe:
        _resolve_alerts(db, org_id, asset.id, old_cves)
    after = _expected(db, org_id)
    return 200, {"ok": True, "safe": safe, "verified": result["verified"], "version": version, "software_id": row["software_id"],
                 "before": before, "after": after, "saved": round(max(0.0, before - after), 2),
                 "still_at_risk": risky, "count": len(result["cves"]), "target": result["target"],
                 "product": target.product,
                 "message": _done_words(target.product, asset.name, version, result, safe, risky, supported, bool(new))}


def _renamed(db, org_id, asset, old, new):
    """H1: a system CRQ itself named after its program ("Microsoft Windows 10", "… (2)") gets the new program's name. A name the
    owner typed is never changed."""
    def automatic(vendor, product):   # as My Business names it
        return f"{vendor} {product}" if vendor and not product.lower().startswith(vendor.lower()) else product
    if not re.fullmatch(re.escape(automatic(*old)) + r"( \(\d+\))?", asset.name):
        return asset.name
    taken = {name.lower() for name in db.scalars(select(Asset.name).where(Asset.org_id == org_id, Asset.id != asset.id))}
    base, number = automatic(new.vendor, new.product), 1
    name = base
    while name.lower() in taken:
        number += 1
        name = f"{base} ({number})"
    return name


def _done_words(product, system, version, result, safe, risky, supported, replaced):
    named = product if version == "cloud" else f"{product} {version}"
    if safe:
        return f"Done ✓ {system} now has {named}." if replaced else f"Done ✓ {product} on {system} is now {version}."
    if risky:
        return still_at_risk_text(version, result, product) + " Saved anyway; the task stays."
    if supported:
        return f"Saved ✓ {system} now has {named}, which gets security fixes. CRQ has not checked it for known problems yet; see My Business."
    return f"Saved: {product} is now {version}. CRQ cannot check it yet."
