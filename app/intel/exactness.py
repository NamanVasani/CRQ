"""Is the version the owner gave exact enough? (H3, user test Jan 2027)

"WordPress 6.8" may be 6.8.0 or the fully patched 6.8.13. CRQ must not state as a fact that it is attacked, nor that it is
safe. A version is a BRANCH (not exact) when CRQ knows a more detailed release that starts with it: 6.8 → 6.8.13,
FortiOS 7.2 → 7.2.11, Chrome 159 → 159.0.7000.10. The known releases are the catalogue's plus every version named in the
product's own NVD data. A version nobody has a longer form of ("Office 2016", "IIS 10.0", WordPress 7.2 on its first day) is
exact. Somebody who really runs the first release writes the zero: "6.8.0".

Also here: words that are no version at all ("latest", "new", "DC"), and numbers from another numbering (Windows Server
"2019" against NVD's 10.0.17763.x): neither can be compared, so both need the real version.
"""
import re
from functools import lru_cache

from app.intel.versions import CLOUD_VERSIONS, parse

LEADING = re.compile(r"^\d+(?:[.\-_ ]\d+)*")


@lru_cache(maxsize=100_000)
def numbers(text):
    """The leading numbers, zeros kept: "6.8.0" -> (6, 8, 0), "7.1.1-42962-3" -> (7, 1, 1, 42962, 3); () when none."""
    found = LEADING.match((text or "").strip())
    return tuple(int(n) for n in re.findall(r"\d+", found.group())) if found else ()


def readable(version):
    """False for a missing version and for words CRQ can't compare ("latest", "new", "DC")."""
    text = (version or "").strip()
    return bool(text) and text.lower() not in CLOUD_VERSIONS and parse(text) is not None


def _value(rule, name):
    return rule.get(name) if isinstance(rule, dict) else getattr(rule, name, None)


def named_versions(grouped):
    """Every version the product's NVD rules name."""
    return {value for rules in grouped.values() for rule in rules
            for value in (_value(rule, "version_exact"), _value(rule, "version_start"), _value(rule, "version_end")) if value}


class KnownReleases:
    """Which versions are only the beginning of a longer one, for one product."""

    def __init__(self, versions):
        self._longer = set()
        self._years = self._others = False
        for version in versions:
            found = numbers(version)
            if not found:
                continue
            if 1990 <= found[0] < 2100:
                self._years = True
            else:
                self._others = True
            for end in range(1, len(found)):
                if any(found[end:]):
                    self._longer.add(found[:end])

    def is_branch(self, version):
        return numbers(version) in self._longer

    def other_numbering(self, version):
        """"2019" when the product's data only knows numbers like 10.0.17763 (or the other way round)."""
        found = numbers(version)
        if not found or not (self._years or self._others):
            return False
        year = 1990 <= found[0] < 2100
        return not self._years if year else not self._others
