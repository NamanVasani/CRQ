"""Very old entries that NVD lists for "every version" (H2, user test Jan 2027). Full text: docs/unconfirmed_old_entries.md

NVD lists CVE-2007-2627 for every WordPress version ever made, because nobody ever wrote down where it was fixed. Taken
literally, no WordPress could ever be finished. Hiding it, or calling the system safe, would be wrong too. So such an entry
can become "can't be confirmed for your version": shown, not counted in ₹, not blocking a fix, and the program is then
"partly checked", NEVER "no known problems". Nothing in this file can make a result "not affected".

An entry is marked only when ALL of this is known for certain; anything missing, unreadable, tied or stale = not marked:
1. CISA's list of attacked problems is loaded and recent, and the entry is not on it (attacked=None: nothing is marked);
2. every rule of the entry says "every version" without any bound, or the entry names a release CRQ can't read (PHP "pl1");
3. the installed version is at or above the BAR: the lowest version that fixed a problem numbered at least YEARS years after
   the entry AND is newer than every version named by the entries numbered before that. (The second half matters: a late
   number can describe an old release. CVE-2025-25226 was fixed in Joomla 3.4.0, which is from 2015.)
"""
import re
from functools import cmp_to_key, lru_cache
from types import SimpleNamespace

from app.clock import utcnow
from app.intel.versions import compare, parser

YEARS = 5
ORDER = cmp_to_key(compare)
BOUNDS = ("version_exact", "version_start", "version_end")
DATED = re.compile(r"(19|20)\d\d-\d\d?-\d\d?")
REASON = ("This entry from {year} {what}, and the public list never says where it was fixed. Your version is years newer, so CRQ "
          "can't confirm whether it still applies")


def _get(rule, name):
    return rule.get(name) if isinstance(rule, dict) else getattr(rule, name, None)


def _fields(rule):
    return rule if isinstance(rule, dict) else dict(rule._mapping) if hasattr(rule, "_mapping") else dict(vars(rule))


def cve_year(cve_id):
    """The year in the number; None for anything that is not a real year, so it never proves an age."""
    return _year(cve_id, utcnow()[:4])


@lru_cache(maxsize=100_000)   # the same numbers again for every version asked about
def _year(cve_id, this_year):
    found = re.fullmatch(r"CVE-(\d{4})-\d+", (cve_id or "").upper())
    year = int(found.group(1)) if found else 0
    return year if 1999 <= year <= int(this_year) else None


def fixed_in(rules):
    """(key, text) of the newest version these rules name, when it is the FIXED one. None when a rule names no readable end, or
    when ANY rule calls that newest version affected: an affected version can be years older than the entry."""
    ends = []
    for rule in rules:
        exact = _get(rule, "version_exact")
        text = exact or _get(rule, "version_end")
        key = parser(rule)(text) if text else None
        if key is None or _get(rule, "all_versions"):
            return None
        ends.append((key, text, not exact and _get(rule, "end_including") is False))
    top = max((key for key, _, _ in ends), key=ORDER, default=None)
    newest = [(key, text, is_fix) for key, text, is_fix in ends if compare(key, top) == 0]
    return min((text, key) for key, text, _ in newest)[::-1] if newest and all(is_fix for _, _, is_fix in newest) else None


def _without_end(rule):
    """True for "every version" (no bound at all) and for one named release that can't be read."""
    if _get(rule, "all_versions"):
        return not any(_get(rule, name) for name in BOUNDS)
    exact = _get(rule, "version_exact")
    return bool(exact) and parser(rule)(exact) is None


def _candidate(rules):
    every = [bool(_get(rule, "all_versions")) for rule in rules]
    return all(_without_end(rule) for rule in rules) if any(every) else any(_without_end(rule) for rule in rules)


def _bar(grouped, year, this_year):
    """The text of the version described in 3 above, or None when nothing proves it."""
    fixes, early = [], set()
    for cve, rules in grouped.items():
        when = _year(cve, this_year)
        if when is not None and when >= year + YEARS:
            fixes += [found] if (found := fixed_in(rules)) else []
            continue
        early.update((parser(rule), text) for rule in rules for name in BOUNDS if (text := _get(rule, name)))
    if not any(re.match(r"(19|20)\d\d\b", text) for _, text in fixes):   # a date given instead of a version names no version
        early = {(read, text) for read, text in early if not DATED.fullmatch(text)}
    top = max((key for read, text in early if (key := read(text)) is not None), key=ORDER, default=None)
    above = [fix for fix in fixes if top is None or compare(fix[0], top) > 0]
    return min(above, key=lambda fix: (ORDER(fix[0]), fix[1]))[1] if above else None


def soften(grouped, attacked, proof=None):
    """The same rules per CVE; the ones without an end, in entries that pass 1 and 2, also carry unconfirmed_from (the bar) and
    unconfirmed_why. Only app.intel.versions reads them: versions from the bar on are "unconfirmed", all others as before.
    attacked: the CVE numbers attackers use, or None when CRQ doesn't know them (then nothing is marked).
    proof: the rules of the same product's main NVD name, when `grouped` belongs to an older name of it: the bar is then looked for
    in both lists together."""
    if attacked is None:
        return grouped
    attacked = {cve.upper() for cve in attacked}
    evidence = {cve: [*grouped.get(cve, []), *proof.get(cve, [])] for cve in {**grouped, **proof}} if proof else grouped
    result, bars, this_year = dict(grouped), {}, utcnow()[:4]
    for cve, rules in grouped.items():
        if not rules or not _candidate(rules) or cve.upper() in attacked or (year := _year(cve, this_year)) is None:
            continue
        if year not in bars:
            bars[year] = _bar(evidence, year, this_year)
        if bars[year] is not None:
            result[cve] = [SimpleNamespace(**{**_fields(rule), "unconfirmed_from": bars[year], "unconfirmed_why": _why(rule, year)})
                           if _without_end(rule) else rule for rule in rules]
    return result


def _why(rule, year):
    return REASON.format(year=year, what="is listed for every version" if _get(rule, "all_versions")
                         else f"names a release CRQ can't compare (\"{_get(rule, 'version_exact')}\")")
