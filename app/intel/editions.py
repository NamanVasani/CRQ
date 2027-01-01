"""Which NVD name, and which version number, one program is checked under (C5, user test Jan 2027).

Most products have one NVD name and the version the owner sees is the version NVD uses. Some are split:
- Adobe Reader: the normal "DC / Continuous" Reader is acrobat_reader_dc, the "Classic 2017/2020/2024" one acrobat_reader;
- Windows and Windows Server: one NVD name per release (windows_11_24h2, windows_server_2019), and NVD's versions are
  Windows' own build numbers (10.0.26100.4946 = what winver shows as "OS Build 26100.4946");
- SQL Server: one name per year (sql_server_2019) with versions such as 15.0.4430.1.
targets() turns (product, version) into the (NVD name, version to compare) pairs. Checked against NVD on 1 Jan 2027.
"""
import re
from types import SimpleNamespace

CPE_MS = "cpe:2.3:o:microsoft:"
# release -> Windows build (Microsoft's release information pages)
WINDOWS_11 = {"21H2": 22000, "22H2": 22621, "23H2": 22631, "24H2": 26100, "25H2": 26200, "26H1": 28000, "26H2": 26300}
SERVERS = {"2016": 14393, "2019": 17763, "2022": 20348, "2025": 26100}
READER = "adobe-acrobat-reader"
CLIENTS = ("microsoft-windows", "microsoft-windows-11")
BUILD = re.compile(r"(?:^|10\.0\.|[^\d.])(\d{5})(?:\.(\d{1,5}))?\b")


def _build(version):
    """"10.0.26100.4946", "26100.4946" or "24H2 (OS Build 26100.4946)" -> (26100, "4946"); (None, None) when not given."""
    found = BUILD.search(version or "")
    return (int(found.group(1)), found.group(2)) if found else (None, None)


def _numbers(build, revision):
    return f"10.0.{build}" + (f".{revision}" if revision else "")


def windows_target(entry_id, product, version):
    """((NVD name, version),) for Windows 11 and Windows Server 2016 and newer. () until the full OS build is given:
    "24H2" alone says nothing about the monthly updates, which is where every fix is."""
    text = f"{product or ''} {version or ''}"
    build, revision = _build(version)
    if not revision:
        return ()
    if "server" in entry_id:
        year = next((y for y in SERVERS if re.search(rf"(?<!\d){y}(?!\d)", f"{entry_id} {text}")), None)
        by_build = next((y for y, number in SERVERS.items() if number == build), None)
        if by_build is None or (year and year != by_build):   # the build belongs to another Windows: don't guess
            return ()
        return ((f"{CPE_MS}windows_server_{by_build}", _numbers(build, revision)),)
    release = next((r for r, number in WINDOWS_11.items() if number == build), None)
    return ((f"{CPE_MS}windows_11_{release.lower()}", _numbers(build, revision)),) if release else ()


def reader_targets(version):
    """Adobe Reader: 2023.001.20093 (Help → About) is 23.001.20093 in NVD. The last part tells the kind: 30000 and more is
    the "Classic" Reader (fixed separately, listed as acrobat_reader), anything else the normal one."""
    text = plain_version(READER, version)
    parts = re.findall(r"\d+", text or "")
    if len(parts) >= 3 and int(parts[2]) >= 30000:
        return (("cpe:2.3:a:adobe:acrobat_reader", text),)
    return (("cpe:2.3:a:adobe:acrobat_reader", text), ("cpe:2.3:a:adobe:acrobat_reader_dc", text))


# Java 5 to 8 count "updates", and everybody writes them differently. Each way of writing → 1.8.0_202:
JAVA_INSTALLED = re.compile(r"^([5-8])\.0\.(\d+?)0\.\d+$")   # Windows' list of programs: 8.0.2020.8
JAVA_PACKAGE = re.compile(r"^([5-8])\.0\.([1-9]\d*)$")   # 8.0.202
JAVA_UPDATE = re.compile(r"^(?:java\s*)?(?:1\.)?([5-8])(?:\.0)?(?:[-\s]*(?:_|u|update[ _]?)\s*(\d+))?(?:[-. _].*)?$", re.I)


def java_version(text):
    """"8u202", "8 Update 202", "1.8.0-update202", "8.0-update_202", "8.0.2020.8" → 1.8.0_202; "8" → 1.8.0. Java 9 and newer
    have ordinary versions and stay as they are. NVD uses five of these ways for the same Java."""
    found = JAVA_INSTALLED.match(text) or JAVA_PACKAGE.match(text) or JAVA_UPDATE.match(text)
    return f"1.{found.group(1)}.0" + (f"_{int(found.group(2))}" if found.group(2) else "") if found else text


JAVA, SYNOLOGY, ESXI = "oracle-java-jre", "synology-diskstation-manager", "vmware-esxi"


def plain_version(entry_id, version):
    """The version in the public list's own way of writing it."""
    text = (version or "").strip()
    if not text:
        return version
    if entry_id == READER:
        return re.sub(r"^20(\d{2})(?=\.\d|$)", r"\1", text)
    if entry_id == JAVA:
        return java_version(text)
    if entry_id == SYNOLOGY:   # DSM shows "7.1.1-42962 Update 6"
        return re.sub(r"\s*update\s*", "-", text, flags=re.I)
    if entry_id == ESXI:   # "8.0 U3e", "8.0 Update 3e", "8.0.3" → 8.0-update_3e
        found = re.match(r"^(\d+\.\d+)(?:\s*(?:u|-?update[ _]?)\s*|\.)([1-9]\d?[a-z]?)$", text, re.I)
        return f"{found.group(1)}-update_{found.group(2).lower()}" if found else text
    return text


SQL_SERVER = {"2014": 12, "2016": 13, "2017": 14, "2019": 15, "2022": 16, "2025": 17}


def sql_targets(version):
    """"2019" → sql_server 2019 and sql_server_2019 15.0 (only the beginning: the problems are possible); "15.0.4430.1" or
    "2019 15.0.4430.1" → sql_server_2019 15.0.4430.1."""
    text = (version or "").strip()
    found = re.search(r"(?<![\d.])(\d{2}\.\d{1,2}\.\d{3,5}(?:\.\d+)?)", text)
    if found:
        year = next((y for y, major in SQL_SERVER.items() if major == int(found.group(1).split(".")[0])), None)
        return ((f"cpe:2.3:a:microsoft:sql_server_{year}", found.group(1)),) if year else ()
    year = re.match(r"(20\d{2})", text)
    main = ("cpe:2.3:a:microsoft:sql_server", text)
    if year and year.group(1) in SQL_SERVER:
        return (main, (f"cpe:2.3:a:microsoft:sql_server_{year.group(1)}", f"{SQL_SERVER[year.group(1)]}.0"))
    return (main,)


EXCHANGE = "microsoft-exchange-server"
EXCHANGE_SE = "cpe:2.3:a:microsoft:exchange_server_subscription_edition"
EXCHANGE_YEARS = {"8": "2007", "14": "2010", "15.0": "2013", "15.1": "2016", "15.2": "2019"}
SE_BUILD = 2562   # 15.2.2562 is the first build of the Subscription Edition; Exchange 2019 stays below it
EXCHANGE_BUILD = re.compile(r"(?<![\d.])(8|14|15)\.0?(\d)\.0*(\d{1,4})(?:\.0*(\d+))?(?![\d])")


def exchange_release(product, version):
    """("2016", "15.1.2507.6") for an Exchange build, ("SE", …) for the Subscription Edition, ("2016", None) for a year,
    (None, None) when neither is given. Microsoft shows the build in two ways: 15.1.2507.6 and 15.01.2507.006."""
    text = f"{version or ''} {product or ''}"
    found = EXCHANGE_BUILD.search(version or "")
    if found:
        major, minor, build, last = found.groups()
        number = ".".join(part for part in (major, minor, build, last) if part)
        if (major, minor) == ("15", "2") and int(build) >= SE_BUILD:
            return "SE", number
        year = EXCHANGE_YEARS.get(major if major != "15" else f"{major}.{minor}")
        return (year, number) if year else (None, None)
    if re.search(r"subscription|\bSE\b", text, re.I):
        return "SE", None
    year = re.search(r"(?<!\d)20(07|10|13|16|19)(?!\d)", text)
    return (year.group(), None) if year else (None, None)


def exchange_targets(found, product, version):
    """NVD lists Exchange problems by year ("2016", mostly with a cumulative update) and never says which build fixed them. So a
    build is asked as its year: the exact number can't show less danger than "2016" does. Only for the Subscription Edition does
    NVD use builds."""
    release, build = exchange_release(product, version)
    if release == "SE":
        return ((EXCHANGE_SE, build or version),)
    return ((found.cpe, release if build else version),)


def release_name(entry_id, product, version):
    """The name a maker sells a build under, for the support end dates: Exchange 15.1.2507.6 → "2016", SQL Server 12.0.6024.0 →
    "2014". None when the version is no such build."""
    if entry_id == EXCHANGE:
        release, build = exchange_release(product, version)
        return release if build or release == "SE" else None
    if entry_id == "microsoft-sql-server" and (found := re.match(r"(\d{1,2})\.(\d{1,2})\.\d{3,5}", (version or "").strip())):
        return SQL_RELEASES.get(found.group(1) if found.group(1) != "10" else f"10.{found.group(2)}".rstrip("0").rstrip("."))
    return None


SQL_RELEASES = {"9": "2005", "10": "2008", "10.5": "2008 R2", "11": "2012"} | {str(major): year for year, major in SQL_SERVER.items()}


def targets(found, product, version):
    """((NVD name, version to compare), …) for a recognised product; () = CRQ has no NVD name for it."""
    if found is None or found.cloud:
        return ()
    if found.entry_id in CLIENTS or found.entry_id.startswith("microsoft-windows-server"):
        return windows_target(found.entry_id, product, version)
    if found.entry_id == READER:
        return reader_targets(version)
    if found.entry_id == "microsoft-sql-server":
        return sql_targets(version)
    if found.entry_id == "netgate-pfsense":   # pfSense Plus counts in years (23.09.1), the free edition does not (2.7.2)
        plus = bool(re.match(r"\s*2\d\.\d\d", version or ""))
        return tuple((cpe, version) for cpe in found.cpes if cpe.endswith("_plus") == plus or cpe == found.cpe)
    if found.entry_id == EXCHANGE:
        return exchange_targets(found, product, version)
    text = plain_version(found.entry_id, version)
    return tuple((cpe, text) for cpe in found.cpes if cpe not in ONLY_FOR or ONLY_FOR[cpe].match(text or ""))


# NVD names that stand for some versions of the product only (docs/nvd_names_audit.md). For all other versions they are neither
# downloaded nor asked: "Mac OS X" is macOS 10, and its 3,000 entries say nothing about macOS 15.
ONLY_FOR = {f"cpe:2.3:{name}": re.compile(pattern) for name, pattern in {
    "o:apple:mac_os_x": r"10\b", "a:apple:mac_os_x": r"10\b", "o:apple:mac_os": r"10\b",
    "a:microsoft:office_long_term_servicing_channel": r"20(2[1-9]|[3-9]\d)\b",
    "a:microsoft:office_excel": r"(2000|2002|2003|2007)\b", "a:microsoft:office_outlook": r"(2000|2002|2003|2007)\b",
    "a:microsoft:office_sharepoint_server": r"2007\b",
    "a:microsoft:internet_information_server": r"[1-6]\b",   # its name up to IIS 6
    "a:adobe:photoshop_cc": r"(1[4-9]|20)\b", "a:adobe:photoshop_2020": r"21\b", "a:adobe:photoshop_2021": r"22\b",
    "a:adobe:photoshop_2022": r"23\b", "a:adobe:photoshop_2023": r"24\b", "a:adobe:photoshop_2024": r"25\b",
    "a:adobe:photoshop_cs6": r"13\b", "a:adobe:photoshop_cs5.5": r"12\b", "a:adobe:photoshop_cs5": r"12\b",
    "a:adobe:photoshop_cs4": r"11\b",
    "a:apache:openoffice.org": r"[0-3]\b", "a:openoffice:openoffice": r"[0-3]\b", "a:openoffice:openoffice.org": r"[0-3]\b",
    "a:sun:openoffice.org": r"[0-3]\b",   # "OpenOffice.org" became Apache OpenOffice with version 3.4
    "a:oracle:database_11g": r"11\b", "a:oracle:database_10g": r"10\b", "a:oracle:database_9i": r"9\b",
    "a:sun:jre": r"1\.[0-7]\b", "a:sun:jdk": r"1\.[0-7]\b", "a:sun:java_se": r"1\.[0-7]\b",
}.items()}


NGINX = "cpe:2.3:a:f5:nginx"
RELEASE_NUMBER = re.compile(r"r\d+(\s*p\d+)?$", re.I)


ANDROID = "cpe:2.3:o:google:android"
DATE = re.compile(r"(19|20)\d\d-\d\d?-\d\d?$")


def _dated(cpe, version, grouped):
    """Now and then NVD gives a date instead of a version: "osTicket up to 2022-05-19". Read as a number, 1.18 would be far below
    2022 and every osTicket for ever affected. Such a limit can't be compared with an ordinary version, and CRQ says so."""
    number = re.match(r"\d+", (version or "").strip())
    if not number or int(number.group()) >= 1990 or cpe == ANDROID:   # Android's dates are real: its monthly patch level
        return grouped
    fields = ("version_start", "version_end")

    def mine(rule):
        dated = {name: f"the date {value}" for name in fields if (value := getattr(rule, name)) and DATE.match(value)}
        return _changed(rule, **dated) if dated else rule
    return {cve: [mine(rule) for rule in rules] for cve, rules in grouped.items()}


def own_numbers(cpe, version, grouped):
    """NVD lists two editions under "nginx": the free one (1.28.0) and the paid NGINX Plus (R27), in the same entry with a
    range for each. A free nginx is compared with the free edition's ranges only. An entry that has nothing but the other
    edition's numbers keeps them, and stays "can't be compared"."""
    grouped = _dated(cpe, version, grouped)
    if cpe == EDGE and (found := re.match(r"\d+", (version or "").strip())) and int(found.group()) >= 79:
        return {cve: rules for cve, rules in grouped.items() if not old_edge(cpe, cve)}
    if cpe in JAVA_NAMES and (line := re.match(r"(1\.[5-8])\.0_\d", version or "")):
        return _java_line(line.group(1), grouped)
    if cpe != NGINX:
        return grouped
    plus = bool(RELEASE_NUMBER.match((version or "").strip()))

    def mine(rule):
        named = [value for value in (rule.version_exact, rule.version_start, rule.version_end) if value]
        return not named or all(bool(RELEASE_NUMBER.match(value)) == plus for value in named)
    return {cve: [rule for rule in rules if mine(rule)] or rules for cve, rules in grouped.items()}


# "Edge" was another program until January 2020 (version 79): built on other parts, replaced by today's Edge. NVD kept the name.
EDGE = "cpe:2.3:a:microsoft:edge"


def old_edge(cpe, cve_id):
    """True for an entry about the old Edge, which says nothing about version 79 and newer."""
    return cpe == EDGE and "1999" < (cve_id or "")[4:8] <= "2020"


# NVD copies Oracle's tables for Java, which name only the newest release of each line that is affected ("17.0.20"). Oracle
# means that one and everything older in the same line, so an older 17.0.9 is affected too.
NAMES_ONLY_THE_NEWEST = ("cpe:2.3:a:oracle:jre", "cpe:2.3:a:oracle:jdk", "cpe:2.3:a:oracle:java_se")
JAVA_NAMES = (*NAMES_ONLY_THE_NEWEST, "cpe:2.3:a:sun:jre", "cpe:2.3:a:sun:jdk", "cpe:2.3:a:sun:java_se")
SAME_DAY = ("Oracle released this update on the same day as the one before it, with the same security fixes, and the public list "
            "names only the other one")
NO_UPDATE = "{line}.0 without an update number"


def _changed(rule, **fields):
    return SimpleNamespace(**{**(dict(rule._mapping) if hasattr(rule, "_mapping") else dict(vars(rule))), **fields})


def java_rules(cpe, rules):
    """One entry's rules with every Java version written the same way, and "exactly 17.0.20" read as "from 17 up to and
    including 17.0.20" for Oracle's own names."""
    out, newest = [], {}
    for rule in rules:
        exact, start, end = (value and java_version(value) for value in (rule.version_exact, rule.version_start, rule.version_end))
        line = re.match(r"1\.\d+|\d+", exact) if exact and cpe in NAMES_ONLY_THE_NEWEST else None
        rule = (_changed(rule, version_exact=None, version_start=line.group(), start_including=True, version_end=exact, end_including=True)
                if line else _changed(rule, version_exact=exact, version_start=start, version_end=end))
        out.append(rule)
        if line and (update := re.match(r"(1\.[5-8]\.0)_(\d+)$", exact)):
            newest[update.group(1)] = max(newest.get(update.group(1), (0, None)), (int(update.group(2)), rule), key=lambda pair: pair[0])
    for start, (update, rule) in newest.items():
        if update % 2:   # 8u201 and 8u202 came out together
            out.append(_changed(rule, version_start=None, version_end=None, version_exact=f"{start}_{update + 1}", condition=SAME_DAY))
    return out


def _java_line(line, grouped):
    """For "1.8.0_202": an entry that names Java 8 but no update of it anywhere doesn't say from which update on it is fixed. It
    must not read as "fixed in the first release", so CRQ says it can't compare it."""
    def mine(rules):
        ends = [value for rule in rules for value in (rule.version_exact, rule.version_end) if value and re.match(rf"{re.escape(line)}(\.0)?(_|$)", value)]
        spelled = any("_" in value for rule in rules for value in (rule.version_exact, rule.version_end) if value)
        if not ends or spelled:
            return rules
        return [_changed(rule, version_exact=NO_UPDATE.format(line=f"Java {line}"), version_start=None, version_end=None)
                if (rule.version_exact in ends or (rule.version_end in ends and rule.end_including)) else rule for rule in rules]
    return {cve: mine(rules) for cve, rules in grouped.items()}


def cpes(found, product, version):
    return tuple(dict.fromkeys(cpe for cpe, _ in targets(found, product, version)))
