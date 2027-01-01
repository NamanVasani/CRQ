"""Which NVD name, and which version number, one program is checked under (C5, user test Jan 2027).

Most products have one NVD name and the version the owner sees is the version NVD uses. Some are split:
- Adobe Reader: the normal "DC / Continuous" Reader is acrobat_reader_dc, the "Classic 2017/2020/2024" one acrobat_reader;
- Windows and Windows Server: one NVD name per release (windows_11_24h2, windows_server_2019), and NVD's versions are
  Windows' own build numbers (10.0.26100.4946 = what winver shows as "OS Build 26100.4946");
- SQL Server: one name per year (sql_server_2019) with versions such as 15.0.4430.1.
targets() turns (product, version) into the (NVD name, version to compare) pairs. Checked against NVD on 1 Jan 2027.
"""
import re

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


JAVA, SYNOLOGY, ESXI = "oracle-java-jre", "synology-diskstation-manager", "vmware-esxi"


def plain_version(entry_id, version):
    """The version in the public list's own way of writing it."""
    text = (version or "").strip()
    if not text:
        return version
    if entry_id == READER:
        return re.sub(r"^20(\d{2})(?=\.\d|$)", r"\1", text)
    if entry_id == JAVA:   # "8u202", "8 Update 202", "1.8.0_202" → 1.8.0-update202; "8" → 1.8.0
        found = re.match(r"^(?:1\.)?([5-8])(?:\.0)?(?:\s*(?:_|u|-?update[ _]?)\s*(\d+))?(?:[-. ].*)?$", text, re.I)
        return f"1.{found.group(1)}.0" + (f"-update{found.group(2)}" if found.group(2) else "") if found else text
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
    return tuple((cpe, plain_version(found.entry_id, version)) for cpe in found.cpes)


NGINX = "cpe:2.3:a:f5:nginx"
RELEASE_NUMBER = re.compile(r"r\d+(\s*p\d+)?$", re.I)


def own_numbers(cpe, version, grouped):
    """NVD lists two editions under "nginx": the free one (1.28.0) and the paid NGINX Plus (R27), in the same entry with a
    range for each. A free nginx is compared with the free edition's ranges only. An entry that has nothing but the other
    edition's numbers keeps them, and stays "can't be compared"."""
    if cpe != NGINX:
        return grouped
    plus = bool(RELEASE_NUMBER.match((version or "").strip()))

    def mine(rule):
        named = [value for value in (rule.version_exact, rule.version_start, rule.version_end) if value]
        return not named or all(bool(RELEASE_NUMBER.match(value)) == plus for value in named)
    return {cve: [rule for rule in rules if mine(rule)] or rules for cve, rules in grouped.items()}


# NVD copies Oracle's tables for Java, which name only the newest release of each line that is affected ("17.0.20"). Oracle
# means that one and everything older in the same line, so an older 17.0.9 is affected too.
NAMES_ONLY_THE_NEWEST = ("cpe:2.3:a:oracle:jre", "cpe:2.3:a:oracle:jdk")


def cpes(found, product, version):
    return tuple(dict.fromkeys(cpe for cpe, _ in targets(found, product, version)))
