"""Very old entries that NVD lists for "every version" (H2, user test Jan 2027). Full text: docs/unconfirmed_old_entries.md

NVD lists CVE-2007-2627 for every WordPress version ever made, because nobody ever wrote down where it was fixed. Taken
literally, no WordPress can ever be safe, not even one released 18 years later. Hiding it would be wrong too.

The rule (general, no list of CVE numbers). An entry is "can't be confirmed for your version" only when ALL are true:
1. every rule it has for the product says "every version", with no start and no end;
2. it is not on CISA's list of problems attackers use now;
3. the installed version is provably released at least YEARS years after the entry: the product has another problem,
   numbered at least YEARS years later, whose newest FIXED version is not newer than the installed one. A fix for a 2017
   problem is not from 2007. (A version that is only named as affected proves nothing: it may be much older than the entry.)
Such an entry is shown separately, is not counted in the ₹ figure and does not block a fix. A newer entry for "every version"
(no fix exists yet), or an old version, still counts as a real problem.
"""
from types import SimpleNamespace

from app.intel.versions import compare, parse, parser

YEARS = 5
REASON = ("NVD lists this entry from {year} for every version and never says where it was fixed. Your version was released at "
          "least {gap} years later, so CRQ can't confirm that it still applies")


def _get(rule, name):
    return rule.get(name) if isinstance(rule, dict) else getattr(rule, name, None)


def _fields(rule):
    return rule if isinstance(rule, dict) else dict(rule._mapping) if hasattr(rule, "_mapping") else dict(vars(rule))


def cve_year(cve_id):
    try:
        return int(cve_id.split("-")[1])
    except (IndexError, ValueError):
        return None


def newest_named(rules):
    """The newest version these rules name (key, text) when it is the one with the fix ("up to, not including"); None when a
    rule has no end, or when the newest one is only named as affected: that can be years older than the entry."""
    best, fixed = None, False
    for rule in rules:
        text = _get(rule, "version_exact") or _get(rule, "version_end")
        key = parser(rule)(text) if text else None
        if key is None:
            return None
        if best is None or compare(key, best[0]) > 0:
            best = (key, text)
            fixed = not _get(rule, "version_exact") and not _get(rule, "end_including")
    return best if best and fixed else None


def soften(grouped, attacked=()):
    """The same rules per CVE, where an old never-bounded entry ends at the version that proves rule 3 above: versions
    below it are still affected, versions from it on are "unconfirmed" (rule.never_bounded tells the matcher)."""
    old = {cve: cve_year(cve) for cve, rules in grouped.items()
           if cve not in attacked and cve_year(cve) and rules and all(_get(rule, "all_versions") for rule in rules)}
    # the same for an old entry that also names a release CRQ can't read (PHP "pl1" in an entry from 2006): a version released
    # years later is hardly that release. "Unconfirmed" too (shown, not called safe), and never for a problem attackers use
    unread = {cve: cve_year(cve) for cve, rules in grouped.items() if cve not in old and cve not in attacked and cve_year(cve)
              and any(_get(rule, "version_exact") and parse(_get(rule, "version_exact")) is None for rule in rules)}
    if not old and not unread:
        return grouped
    proofs = [(cve_year(cve), found) for cve, rules in grouped.items() if cve not in old and cve_year(cve)
              and (found := newest_named(rules))]
    result = dict(grouped)
    for cve, year in {**old, **unread}.items():
        later = [found for when, found in proofs if when >= year + YEARS]
        if not later:
            continue
        proof = later[0]
        for found in later[1:]:
            if compare(found[0], proof[0]) < 0:
                proof = found
        if cve in unread:
            result[cve] = [SimpleNamespace(**_fields(rule), not_after=proof[1]) for rule in grouped[cve]]
            continue
        result[cve] = [SimpleNamespace(
            cve_id=cve, product=_get(rule, "product"), version_exact=None, version_start=None, start_including=True,
            version_end=proof[1], end_including=False, all_versions=False, condition=_get(rule, "condition"),
            data_date=_get(rule, "data_date"), source=_get(rule, "source"), record_id=_get(rule, "record_id"),
            never_bounded=REASON.format(year=year, gap=YEARS)) for rule in grouped[cve]]
    return result
