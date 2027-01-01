"""Version matcher (S3-T4): is this version inside a CVE's affected ranges?

Versions are compared part by part, never as text: as text "2.9" > "2.10", but 2.9 < 2.10.

Each version is split into parts. Numbers compare as numbers. Pre-release words come BEFORE the
release (2.0-beta9 < 2.0-rc1 < 2.0). Other letters come AFTER it, as in OpenSSL (1.1.1 < 1.1.1n
< 1.1.2). Trailing zeros don't matter (2.4 = 2.4.0).

The labels:
- affected:          the version is clearly inside a bad range,
- not_affected:      the version is clearly outside every bad range,
- possibly_affected: it may be inside (a rough version such as "5" or "2019 CU8", or a rule that
                     only applies together with another product),
- unconfirmed:       a very old entry NVD lists for every version ever made, and this version is much newer
                     (app.intel.unbounded): shown separately, never counted and never hidden;
- unknown:           not enough information: no version, a cloud service, a version we can't
                     read, or no range data. Unknown is NEVER reported as safe.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

AFFECTED, NOT_AFFECTED, POSSIBLY, UNKNOWN = "affected", "not_affected", "possibly_affected", "unknown"
UNCONFIRMED = "unconfirmed"
LABELS = (AFFECTED, NOT_AFFECTED, POSSIBLY, UNKNOWN, UNCONFIRMED)

# Pre-release words and their order (all before the final release).
PRE_RELEASE = {"dev": 0, "snapshot": 0, "alpha": 1, "a": 1, "beta": 2, "b": 2, "m": 2, "milestone": 2,
               "pre": 3, "preview": 3, "rc": 4, "cr": 4}
# Versions that mean "a service the provider runs and patches": not version-matched.
CLOUD_VERSIONS = {"cloud", "managed", "saas", "online", "hosted", "latest", "web"}
END = (1,)   # what a shorter version is padded with: after pre-releases, before numbers and letters

CLEAN = re.compile(r"^\d+(\.\d+)*[a-z]{0,2}([.\-_+]?(dev|snapshot|alpha|a|beta|b|m|milestone|pre|preview|rc|cr)[.\-_]?\d*)?$")

# Synology writes DSM as release-build-update ("7.1-42661-4"). Only for Synology: in every other product a dash starts a package
# revision or words, and "2.4.49-5" says nothing more exact than 2.4.49.
SYNOLOGY_BUILD = re.compile(r"^\d+\.\d+(?:\.\d+)?-\d{4,6}(?:-\d+)?$")


@dataclass
class Match:
    label: str
    reason: str
    range: object = None


def parse(text):
    """Comparable key for a version string, or None when it can't be read (no digit at the start)."""
    return _parse((text or "").strip().lower())


@lru_cache(maxsize=100_000)   # the same few thousand range bounds are read again and again; a key never changes
def _parse(text):
    if not text or not text[0].isdigit():
        return None
    key = []
    tokens = list(re.finditer(r"\d+|[a-z]+", text))
    for number, found in enumerate(tokens):
        token = found.group()
        # A last single letter stuck to a number is a patch letter (OpenSSL 1.1.1a), not "alpha".
        patch_letter = (number == len(tokens) - 1 and len(token) == 1 and found.start() > 0
                        and text[found.start() - 1].isdigit())
        if token.isdigit():
            key.append((2, int(token)))
        elif token in PRE_RELEASE and not patch_letter:
            key.append((0, PRE_RELEASE[token]))
        else:
            key.append((1, token))
    run = 0   # the leading numbers (the release part); its trailing zeros don't matter: 2.4.0 = 2.4
    while run < len(key) and key[run][0] == 2:
        run += 1
    release = key[:run]
    while len(release) > 1 and release[-1] == (2, 0):
        release.pop()
    return tuple(release + key[run:])


def compare(a, b):
    """-1, 0 or 1 for two version keys (from parse)."""
    length = max(len(a), len(b))
    a, b = a + (END,) * (length - len(a)), b + (END,) * (length - len(b))
    return (a > b) - (a < b)


def is_rough(text):
    """A version too vague to place exactly: one number only ("5"), or extra words ("2019 CU8", "23H2")."""
    text = (text or "").strip().lower()
    return not CLEAN.match(text) or "." not in text.split("-")[0]


def rough_interval(text):
    """The versions a rough version may stand for: "5" -> [5, 6); "2019 CU8" -> [2019, 2020); None if unreadable."""
    prefix = re.match(r"^\d+(\.\d+)*", (text or "").strip())
    if not prefix:
        return None
    numbers = [int(n) for n in prefix.group().split(".")]
    low = parse(prefix.group())
    high = parse(".".join(map(str, numbers[:-1] + [numbers[-1] + 1])))
    return low, high


def _get(rule, name):
    value = rule.get(name) if isinstance(rule, dict) else getattr(rule, name, None)
    return None if value == "-" and name == "version_start" else value   # NVD writes "from - to 18.009": no first version given


def is_synology(product):
    return bool(re.match(r"cpe:2\.3:[aho]:synology:", product or ""))


def parse_synology(text):
    """"7.1-42661" is 7.1.0 build 42661: older than 7.1.1-42962, not "release 7.1.42661"."""
    text = (text or "").strip()
    if SYNOLOGY_BUILD.match(text):
        release, rest = text.split("-", 1)
        text = ".".join((release.split(".") + ["0"])[:3]) + "-" + rest
    return parse(text)


def parser(rule):
    """How the versions of this rule's product are read."""
    return parse_synology if is_synology(_get(rule, "product")) else parse


def _placed(text, rule):
    """(rough?, interval) for a version against one rule. A Synology build is exact, and without its update number it stands
    for that build's updates only, but ONLY against a limit that names a build too. Against "6.2" every build of 6.2 may be
    meant, so there it is read like any rough version: [6.2, 6.3)."""
    limit = _get(rule, "version_exact") or _get(rule, "version_end")
    if is_synology(_get(rule, "product")) and SYNOLOGY_BUILD.match(text) and (not limit or re.search(r"[-_]\d{4,6}", limit)):
        head, _, last = text.rpartition("-")
        return False, (parse_synology(text), parse_synology(f"{head}-{int(last) + 1}"))
    return is_rough(text), rough_interval(text)


def _released_later(rule, key):
    """The rule names one release CRQ can't read ("pl1"), but this version is proven to be years younger than the entry
    (app.intel.unbounded), so it can't be that release."""
    after = parser(rule)(_get(rule, "not_after") or "")
    return after is not None and compare(key, after) >= 0


def describe(rule):
    if _get(rule, "all_versions") or _get(rule, "never_bounded"):
        return "every version"
    if _get(rule, "version_exact"):
        return f"exactly {_get(rule, 'version_exact')}"
    parts = []
    if _get(rule, "version_start"):
        parts.append(f"from {_get(rule, 'version_start')} ({'including' if _get(rule, 'start_including') is not False else 'excluding'})")
    if _get(rule, "version_end"):
        parts.append(f"up to {_get(rule, 'version_end')} ({'including' if _get(rule, 'end_including') else 'excluding'})")
    return " ".join(parts) or "no bounds"


def _inside(key, rule):
    """True / False, or None when a bound can't be read."""
    read = parser(rule)
    if _get(rule, "all_versions"):
        return True
    exact = _get(rule, "version_exact")
    if exact:
        bound = read(exact)
        if bound is None:
            return False if _released_later(rule, key) else None
        return compare(key, bound) == 0
    start, end = _get(rule, "version_start"), _get(rule, "version_end")
    if not start and not end:
        return None
    if start:
        bound = read(start)
        if bound is None:
            return None
        c = compare(key, bound)
        if c < 0 or (c == 0 and _get(rule, "start_including") is False):
            return False
    if end:
        bound = read(end)
        if bound is None:
            return None
        c = compare(key, bound)
        if c > 0 or (c == 0 and not _get(rule, "end_including")):
            return False
    return True


def _overlaps(low, high, rule):
    """Can any version in [low, high) be inside the rule? True / False / None (unreadable bound)."""
    read = parser(rule)
    if _get(rule, "all_versions"):
        return True
    exact = _get(rule, "version_exact")
    if exact:
        bound = read(exact)
        if bound is None:
            return False if _released_later(rule, low) else None
        return compare(bound, low) >= 0 and compare(bound, high) < 0
    start, end = _get(rule, "version_start"), _get(rule, "version_end")
    if not start and not end:
        return None
    start_key = read(start) if start else None
    end_key = read(end) if end else None
    if (start and start_key is None) or (end and end_key is None):
        return None
    if end_key is not None:   # the interval starts after the range ends
        c = compare(low, end_key)
        if c > 0 or (c == 0 and not _get(rule, "end_including")):
            return False
    if start_key is not None and compare(high, start_key) <= 0:   # the interval ends before the range starts
        return False
    return True


def _covers(low, high, rule):
    """Is EVERY version in [low, high) inside the rule?"""
    read = parser(rule)
    if _get(rule, "all_versions"):
        return True
    start, end = _get(rule, "version_start"), _get(rule, "version_end")
    if _get(rule, "version_exact") or not (start or end):
        return False
    start_key, end_key = read(start) if start else None, read(end) if end else None
    if (start and start_key is None) or (end and end_key is None):
        return False
    if start_key is not None:
        c = compare(start_key, low)
        if c > 0 or (c == 0 and _get(rule, "start_including") is False):
            return False
    return end_key is None or compare(end_key, high) >= 0


def match_range(version, rule, rough=False, branch=False):
    """The label for one version against one range rule. rough: self-reported, so never more than "possibly".
    branch (H3): only the beginning of a longer version ("6.8" for 6.8.13, see app.intel.exactness)."""
    text = (version or "").strip()
    if not text:
        return Match(UNKNOWN, "no version given, so CRQ can't tell", rule)
    if text.lower() in CLOUD_VERSIONS:
        return Match(UNKNOWN, "a cloud service patched by its provider; not matched by version", rule)
    key = parser(rule)(text)
    if key is None:
        return Match(UNKNOWN, f"the version \"{text}\" can't be compared", rule)
    where = describe(rule)
    vague, interval = _placed(text, rule)
    if branch and not rough and not _get(rule, "condition") and interval and _covers(*interval, rule):
        return Match(AFFECTED, f"every {text} release is inside {where}", rule)
    rough = rough or branch or vague
    if rough:
        overlap = None if interval is None else _overlaps(*interval, rule)
        if overlap is None:
            return Match(UNKNOWN, f"the range ({where}) or the version \"{text}\" can't be compared", rule)
        if not overlap:
            return Match(NOT_AFFECTED, f"every release \"{text}\" can stand for is outside {where}", rule)
        return Match(POSSIBLY, f"\"{text}\" is a rough version that may fall inside {where}", rule)
    inside = _inside(key, rule)
    if inside is None:
        return Match(UNKNOWN, f"the range ({where}) can't be compared", rule)
    if not inside:
        return Match(NOT_AFFECTED, f"{text} is outside {where}", rule)
    condition = _get(rule, "condition")
    if condition:
        return Match(POSSIBLY, f"{text} is inside {where}, but {condition}", rule)
    return Match(AFFECTED, f"{text} is inside {where}", rule)


def match_cve(version, rules, rough=False, branch=False):
    """The label for one version against every range rule of one CVE (for one product).

    Any affected -> affected; else any possibly -> possibly; else any unknown -> unknown;
    else (every rule clearly outside) -> not_affected. No rules at all -> unknown.
    """
    rules = list(rules)
    if not rules:
        return Match(UNKNOWN, "no affected-version data for this product")
    results = [match_range(version, rule, rough, branch) for rule in rules]
    for label in (AFFECTED, POSSIBLY, UNKNOWN):
        found = [r for r in results if r.label == label]
        if found:
            return found[0]
    # an unreadable release that got this far was only ruled out by age: likely, not proven, so shown and not called safe
    never = next((rule for rule in rules if _get(rule, "never_bounded")
                  or (_get(rule, "not_after") and _get(rule, "version_exact") and parse(_get(rule, "version_exact")) is None)), None)
    if never is not None:
        return Match(UNCONFIRMED, _get(never, "never_bounded") or f"NVD names a release CRQ can't read ({_get(never, 'version_exact')}) in an "
                     "entry that is years older than your version, so CRQ can't confirm that it still applies", never)
    return Match(NOT_AFFECTED, f"{(version or '').strip()} is outside every affected range ("
                 + "; ".join(describe(rule) for rule in rules) + ")")


class ClearCheck:
    """Is a version clearly outside EVERY affected range of a product? The same answer as asking match_cve about each
    CVE and getting "not_affected" (or "unconfirmed", which is shown but never blocks a fix) every time, but much faster,
    because the Action Plan asks it for hundreds of versions: the range bounds are read once, no explanation text is built, and the CVE that ruled out the last version
    is tried first (it usually rules out the next one too)."""

    def __init__(self, rules_by_cve):
        # Synology reads a version differently per limit (see _placed); its list is short, so match_cve itself is asked
        self._slow = list(rules_by_cve.values()) if any(is_synology(_get(rule, "product")) for rules in rules_by_cve.values()
                                                        for rule in rules) else None
        self._cves = [[self._bounds(rule) for rule in rules] for rules in rules_by_cve.values()]

    @staticmethod
    def _bounds(rule):
        exact, start, end = _get(rule, "version_exact"), _get(rule, "version_start"), _get(rule, "version_end")
        read = parser(rule)
        return (bool(_get(rule, "all_versions")), bool(exact), read(exact) if exact else None,
                bool(start), read(start) if start else None, _get(rule, "start_including") is False,
                bool(end), read(end) if end else None, bool(_get(rule, "end_including")), read(_get(rule, "not_after") or ""))

    def clear(self, version, rough=False):
        if self._slow is not None:
            return all(match_cve(version, rules, rough=rough).label in (NOT_AFFECTED, UNCONFIRMED) for rules in self._slow)
        text = (version or "").strip()
        if not text or text.lower() in CLOUD_VERSIONS or (key := parse(text)) is None:
            return not self._cves
        outside, value = self._outside, key
        if rough or is_rough(text):
            outside, value = self._interval_outside, rough_interval(text)
            if value is None:
                return not self._cves
        for number, rules in enumerate(self._cves):
            if not rules or not all(outside(value, bounds) for bounds in rules):
                if number:
                    self._cves.insert(0, self._cves.pop(number))
                return False
        return True

    @staticmethod
    def _outside(key, bounds):
        """Exactly `_inside(...) is False`."""
        every, has_exact, exact, has_start, start, start_open, has_end, end, end_closed, after = bounds
        if every:
            return False
        if has_exact:
            return compare(key, exact) != 0 if exact is not None else after is not None and compare(key, after) >= 0
        if has_start:
            if start is None:
                return False
            c = compare(key, start)
            if c < 0 or (c == 0 and start_open):
                return True
        if has_end and end is not None:
            c = compare(key, end)
            return c > 0 or (c == 0 and not end_closed)
        return False

    @staticmethod
    def _interval_outside(interval, bounds):
        """Exactly `_overlaps(...) is False`."""
        low, high = interval
        every, has_exact, exact, has_start, start, _, has_end, end, end_closed, after = bounds
        if every:
            return False
        if has_exact:
            if exact is None:
                return after is not None and compare(low, after) >= 0
            return not (compare(exact, low) >= 0 and compare(exact, high) < 0)
        if (has_start and start is None) or (has_end and end is None):
            return False
        if has_end:
            c = compare(low, end)
            if c > 0 or (c == 0 and not end_closed):
                return True
        return has_start and compare(high, start) <= 0
