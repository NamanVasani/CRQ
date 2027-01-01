"""End-of-life (EOL) rules (R1-A): is this software past the date its maker stopped security fixes?

The rules live in app/intel/eol_rules.json: one line per product branch, each with its date, a source
URL and an "estimate" flag when the maker publishes no firm date. They work offline (no NVD needed).

A rule names a product (the name matcher's entry id) and, optionally, a version branch ("cycle"):
- cycle null: the product itself is the branch ("Windows 10", "Tally.ERP 9");
- cycle "7.0": versions "7.0", "7.0.12" … (the next character after the cycle is not a digit).
The branch can come from the version field or from a number typed in the name ("Office 2016").
The most specific (longest) cycle wins, so "3.7" beats "3".
"""
import json
import re
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path

RULES_FILE = Path(__file__).with_name("eol_rules.json")
SOON_DAYS = 180   # "ends soon" warning window


@lru_cache(maxsize=1)
def rules():
    data = json.loads(RULES_FILE.read_text())
    return tuple(sorted(data["rules"], key=lambda r: -len(r.get("cycle") or "")))


@lru_cache(maxsize=1)
def _by_entry():
    """Each product's own rules: the Action Plan asks for hundreds of versions."""
    mine = {}
    for rule in rules():
        mine.setdefault(rule["entry"], []).append(rule)
    return mine


def today():
    return datetime.now(timezone.utc).date()


def _fits(cycle, text):
    if not text:
        return False
    text = text.strip().lower()
    return re.match(re.escape(cycle.lower()) + r"(?![0-9])", text) is not None


def _name_branch(product):
    """"Office 2016" -> "2016"; "Windows Server 2012 R2" -> "2012 r2"."""
    found = re.search(r"(\d+(?:\.\d+)*(?:\s*r2)?)\s*$", (product or "").strip().lower())
    return found.group(1) if found else None


def _still_supported(rule, text):
    """The maker still looks after some releases of an ended branch (SonicOS 6.5.5 while "6" ended). Those releases, and a shorter
    version that may be one of them ("6.5"), are not out of support as a fact."""
    text = text.strip().lower()
    return any(_fits(name, text) or name.startswith(text) for name in rule.get("except", ()))


def find_rule(entry_id, product, version):
    """The EOL rule for this product and version, or None."""
    candidates = [v for v in (version, _name_branch(product)) if v]
    for rule in _by_entry().get(entry_id, ()):
        cycle = rule.get("cycle")
        if cycle is None or any(_fits(cycle, text) for text in candidates):
            return None if any(_still_supported(rule, text) for text in candidates) else rule
    return None


# Deep test: inventory tools report Windows as its NT version "10.0.<build>". Builds from 22000 are Windows 11
# (Microsoft's release information); the feature update is the newest one at or below the build.
WINDOWS_11_BUILDS = ((26200, "25H2"), (26100, "24H2"), (22631, "23H2"), (22621, "22H2"), (22000, "21H2"))
WINDOWS_ENTRIES = ("microsoft-windows", "microsoft-windows-10", "microsoft-windows-11")
NT_BUILD = re.compile(r"^\s*10\.0\.(\d{5})(?:\.\d+)?\s*$")


def windows_build(entry_id, version):
    """(entry id, version) with a Windows NT build turned into what it is: 10.0.22631 → Windows 11 23H2."""
    found = NT_BUILD.match(version or "") if entry_id in WINDOWS_ENTRIES else None
    if not found:
        return entry_id, version
    build = int(found.group(1))
    for first, release in WINDOWS_11_BUILDS:
        if build >= first:
            return "microsoft-windows-11", release
    return "microsoft-windows", "10"


def lookup(entry_id, product, version, on=None):
    """{"name", "eol_date", "state": "ended" | "ends_soon" | "supported", "days", "source", "estimate", "note"} or None."""
    if not entry_id:
        return None
    from app.intel.editions import release_name
    entry_id, version = windows_build(entry_id, version)
    version = release_name(entry_id, product, version) or version   # Exchange 15.1.2507.6 is Exchange 2016
    rule = find_rule(entry_id, product, version)
    if rule is None:
        return None
    on = on or today()
    end = date.fromisoformat(rule["eol"])
    days = (end - on).days
    state = "ended" if days < 0 else ("ends_soon" if days <= SOON_DAYS else "supported")
    return {"name": rule["name"], "eol_date": rule["eol"], "state": state, "days": days, "source": rule["source"],
            "estimate": bool(rule.get("estimate")), "note": rule.get("note")}


def software_eol(vendor, product, version, on=None):
    from app.intel.names import match
    found = match(vendor, product)
    return lookup(found.entry_id, product, version, on) if found and not found.cloud else None


def asset_ended(asset, on=None):
    """The names of the asset's software that is past its end-of-life date (used by the λ rule)."""
    names = []
    for software in getattr(asset, "software", None) or []:
        info = software_eol(getattr(software, "vendor", None), getattr(software, "product", ""), getattr(software, "version", None), on)
        if info and info["state"] == "ended":
            names.append(info["name"])
    return sorted(set(names))
