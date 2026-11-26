"""OS-package handling (S3-T7): Linux distribution packages and backported fixes.

Ubuntu, Debian and Red Hat often fix a bug WITHOUT changing the main ("upstream") version: they
"backport" the fix. So "openssl 1.1.1f-1ubuntu2.12" on Ubuntu 20.04 contains the fix for
CVE-2022-0778 although upstream OpenSSL only fixed it in 1.1.1n.

Rules:
- a distro package version (e.g. "1.1.1f-1ubuntu2.12", "1:1.1.1n-0+deb11u5", "1.1.1k-7.el8_6") is
  split into its upstream part ("1.1.1f") and the distro's own part;
- the upstream part is checked against the NVD ranges as usual;
- upstream clearly outside every range -> not_affected (a backport only removes bugs);
- upstream inside a range -> possibly_affected, UNLESS a distribution advisory (OSV.dev's Ubuntu or
  Debian records) confirms it: installed package older than the distro's fixed package -> affected;
  the same or newer -> not_affected ("fixed by a backport").
Package versions are compared the Debian (dpkg) way, including epochs ("1:") and "~".
Red Hat advisories aren't loaded yet, so Red Hat packages stay possibly_affected.
"""
import re

from app.intel.versions import AFFECTED, NOT_AFFECTED, POSSIBLY, Match

DISTRO_MARKERS = (("ubuntu", re.compile(r"ubuntu", re.I)), ("debian", re.compile(r"(\+|~)deb\d+u?|\+b\d+$|~bpo", re.I)),
                  ("red hat", re.compile(r"\.el\d+", re.I)), ("fedora", re.compile(r"\.fc\d+", re.I)),
                  ("amazon linux", re.compile(r"\.amzn\d", re.I)))
# Debian/Ubuntu source package names where they differ from the product name (lower case otherwise).
DEB_PACKAGES = {"apache-apache-http-server": "apache2", "openbsd-openssh": "openssh", "oracle-mysql": "mysql-8.0",
                "mariadb-mariadb": "mariadb", "php-group-php": "php"}


def distro_of(version):
    """The distribution a package version belongs to ("ubuntu", "debian", "red hat" …), or None."""
    text = (version or "").strip()
    if "-" not in text and not re.match(r"^\d+:", text):
        return None
    for name, pattern in DISTRO_MARKERS:
        if pattern.search(text):
            return name
    return None


def upstream(version):
    """"1:1.1.1n-0+deb11u5" -> "1.1.1n"; "1.1.1f-1ubuntu2.12" -> "1.1.1f"; "1.1.1k-7.el8_6" -> "1.1.1k"."""
    text = re.sub(r"^\d+:", "", (version or "").strip())
    text = text.rsplit("-", 1)[0] if "-" in text else text
    return re.split(r"[~+]", text)[0]


# ---- Debian (dpkg) version comparison ------------------------------------------------------------

def _order(char):
    if char == "~":
        return -1
    if char.isdigit() or not char:
        return 0
    if char.isalpha():
        return ord(char)
    return ord(char) + 256


def _compare_part(a, b):
    while a or b:
        a_text = re.match(r"^[^0-9]*", a).group()
        b_text = re.match(r"^[^0-9]*", b).group()
        for i in range(max(len(a_text), len(b_text))):
            x = _order(a_text[i] if i < len(a_text) else "")
            y = _order(b_text[i] if i < len(b_text) else "")
            if x != y:
                return -1 if x < y else 1
        a, b = a[len(a_text):], b[len(b_text):]
        a_num = re.match(r"^[0-9]*", a).group()
        b_num = re.match(r"^[0-9]*", b).group()
        if int(a_num or 0) != int(b_num or 0):
            return -1 if int(a_num or 0) < int(b_num or 0) else 1
        a, b = a[len(a_num):], b[len(b_num):]
    return 0


def _split(version):
    epoch, rest = (version.split(":", 1) if re.match(r"^\d+:", version) else ("0", version))
    upstream_part, revision = rest.rsplit("-", 1) if "-" in rest else (rest, "")
    return int(epoch), upstream_part, revision


def compare_deb(a, b):
    """-1, 0 or 1, comparing two Debian/Ubuntu package versions like dpkg does."""
    ea, ua, ra = _split(a.strip())
    eb, ub, rb = _split(b.strip())
    if ea != eb:
        return -1 if ea < eb else 1
    return _compare_part(ua, ub) or _compare_part(ra, rb)


def advisory_verdict(installed, advisory_rules, advisory_name):
    """Label from a distro advisory's package ranges (OSV rows), or None when it says nothing."""
    for rule in advisory_rules:
        if rule.all_versions:
            return Match(AFFECTED, f"{advisory_name} lists every {installed.split('-')[0]}… package as affected, no fix yet", rule)
        start_ok = rule.version_start is None or compare_deb(installed, rule.version_start) >= 0
        if rule.version_exact:
            if compare_deb(installed, rule.version_exact) == 0:
                return Match(AFFECTED, f"{advisory_name} lists {installed} as affected", rule)
            continue
        if rule.version_end is None:
            if start_ok:
                return Match(AFFECTED, f"{advisory_name}: no fixed package yet, so {installed} is affected", rule)
            continue
        end = compare_deb(installed, rule.version_end)
        if start_ok and (end < 0 or (end == 0 and rule.end_including)):
            return Match(AFFECTED, f"{advisory_name}: {installed} is older than the fixed package {rule.version_end}", rule)
        if end >= 0:
            return Match(NOT_AFFECTED, f"{advisory_name}: fixed in package {rule.version_end}; {installed} already has the fix (backport)", rule)
    return None


def judge_package(version, upstream_result, distro, advisory_rules, advisory_name):
    """Final label for a distro package, from the upstream result and an optional distro advisory."""
    if upstream_result.label == NOT_AFFECTED:
        return Match(NOT_AFFECTED, f"upstream version {upstream(version)}: {upstream_result.reason}", upstream_result.range)
    if upstream_result.label not in (AFFECTED, POSSIBLY):
        return upstream_result
    if advisory_rules:
        verdict = advisory_verdict(version, advisory_rules, advisory_name)
        if verdict:
            return verdict
    return Match(POSSIBLY, f"{version} is a {distro.title()} package built from {upstream(version)}, which is inside the "
                 f"upstream range ({upstream_result.reason}); {distro.title()} may have backported the fix and no "
                 "distribution advisory confirms it, so: possibly affected", upstream_result.range)


def osv_ecosystem(os_entry_id, os_version):
    """OSV ecosystem for an asset's OS, e.g. ("canonical-ubuntu", "20.04") -> "Ubuntu:20.04:LTS"."""
    version = (os_version or "").strip()
    if os_entry_id == "canonical-ubuntu" and re.fullmatch(r"\d{2}\.\d{2}", version):
        lts = version.endswith(".04") and int(version[:2]) % 2 == 0
        return f"Ubuntu:{version}" + (":LTS" if lts else "")
    if os_entry_id == "debian-debian" and re.fullmatch(r"\d+", version):
        return f"Debian:{version}"
    return None


def deb_package(entry_id, product):
    return DEB_PACKAGES.get(entry_id, product.lower().replace(" ", "-"))
