"""Fetch newer REAL releases for the version catalogue (My Business > Add manually and the Mark-done picker).

Run:  python scripts/fetch_catalog_releases.py   then   python scripts/build_catalog_versions.py

Sources (official release data only, never made-up versions):
- https://endoflife.date/api/<product>.json (release cycles and their latest release, each linked to the maker's page);
- Apache HTTP Server: the official change log https://downloads.apache.org/httpd/CHANGES_2.4 ("Changes with Apache 2.4.x");
- TallyPrime: Tally's release notes https://help.tallysolutions.com/release-notes-tallyprime/;
- TeamCity: JetBrains' release feed https://data.services.jetbrains.com/products/releases?code=TC&type=release.

Writes scripts/catalog_releases.json: {"fetched": date, "sources": {...}, "versions": {"vendor|product": [...]}}.
Only versions NEWER than the newest one already in the catalogue are added, in the catalogue's own style
(a catalogue that lists "1.28" gets "1.29"; one that lists exact releases like "2.4.63" gets "2.4.64" …).
Versions released after today are left out.
"""
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "scripts" / "catalog_releases.json"
CATALOG = ROOT / "app" / "web" / "static" / "catalog" / "software-catalog.json"
API = "https://endoflife.date/api/{}.json"
AGENT = {"User-Agent": "crq-catalogue-builder"}

SLUGS = {   # (vendor, product) in the catalogue -> endoflife.date product
    ("Apple", "macOS"): "macos", ("Apple", "iOS"): "ios", ("Apple", "iPadOS"): "ipados", ("Google", "Android"): "android",
    ("Canonical", "Ubuntu"): "ubuntu", ("Debian", "Debian"): "debian", ("Red Hat", "Red Hat Enterprise Linux"): "rhel",
    ("Rocky Enterprise Software Foundation", "Rocky Linux"): "rocky-linux", ("AlmaLinux", "AlmaLinux"): "almalinux",
    ("Linux Mint", "Linux Mint"): "linuxmint", ("VMware", "ESXi"): "esxi", ("Proxmox", "Proxmox Virtual Environment"): "proxmox-ve",
    ("The Document Foundation", "LibreOffice"): "libreoffice", ("Mozilla", "Thunderbird"): "thunderbird",
    ("Odoo", "Odoo"): "odoo", ("WordPress", "WordPress"): "wordpress", ("Drupal", "Drupal"): "drupal",
    ("Joomla", "Joomla!"): "joomla", ("Adobe", "Magento Open Source"): "magento", ("Moodle", "Moodle"): "moodle",
    ("MediaWiki", "MediaWiki"): "mediawiki", ("Nextcloud", "Nextcloud Server"): "nextcloud", ("GitLab", "GitLab"): "gitlab",
    ("Gitea", "Gitea"): "gitea", ("Jenkins", "Jenkins"): "jenkins", ("Grafana Labs", "Grafana"): "grafana",
    ("Zabbix", "Zabbix"): "zabbix", ("Elastic", "Kibana"): "kibana", ("Elastic", "Elasticsearch"): "elasticsearch",
    ("Redmine", "Redmine"): "redmine", ("F5", "nginx"): "nginx", ("Apache", "Tomcat"): "tomcat", ("Eclipse", "Jetty"): "eclipse-jetty",
    ("OpenJS Foundation", "Node.js"): "nodejs", ("PHP Group", "PHP"): "php", ("Oracle", "Java (JRE)"): "oracle-jdk",
    ("Python Software Foundation", "Python"): "python", ("Microsoft", ".NET"): "dotnet", ("Microsoft", ".NET Framework"): "dotnetfx",
    ("Apache", "Log4j"): "log4j", ("OpenSSL", "OpenSSL"): "openssl", ("Squid", "Squid"): "squid", ("Oracle", "MySQL"): "mysql",
    ("MariaDB", "MariaDB"): "mariadb", ("PostgreSQL", "PostgreSQL"): "postgresql", ("MongoDB", "MongoDB"): "mongodb",
    ("Redis", "Redis"): "redis", ("OpenVPN", "OpenVPN"): "openvpn", ("Fortinet", "FortiOS"): "fortios",
    ("Fortinet", "FortiGate"): "fortios", ("Palo Alto Networks", "PAN-OS"): "pan-os", ("Netgate", "pfSense"): "pfsense",
    ("Veeam", "Veeam Backup & Replication"): "veeam-backup-and-replication", ("Google", "Chrome"): "chrome",
    ("Mozilla", "Firefox"): "firefox", ("Atlassian", "Confluence Data Center"): "confluence",
    ("Atlassian", "Jira Software"): "jira-software", ("Citrix", "NetScaler ADC"): "citrix-adc",
    ("Docker", "Docker Engine"): "docker-engine", ("Synology", "DiskStation Manager"): "synology-dsm",
    ("SonicWall", "SonicOS"): "sonicos", ("Microsoft", "SQL Server"): "mssqlserver", ("Microsoft", "Edge"): "microsoft-edge",
    ("Microsoft", "Exchange Server"): "msexchange", ("Microsoft", "SharePoint Server"): "sharepoint",
    ("phpMyAdmin", "phpMyAdmin"): "phpmyadmin", ("Roundcube", "Roundcube Webmail"): "roundcube",
    ("OpenBSD", "OpenSSH"): "openssh", ("Apache", "OpenOffice"): "apache-openoffice",
}


def get(url):
    request = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(request, timeout=30) as answer:
        return answer.read().decode()


def numbers(text):
    return [int(n) for n in re.findall(r"\d+", str(text))]


def depth(text):
    return len(numbers(text))


def newer(a, b):
    return numbers(a) > numbers(b)


def from_endoflife(slug, listed, today):
    """Cycles (or their latest releases) newer than the newest version the catalogue lists, in its style."""
    cycles = json.loads(get(API.format(slug)))
    top = max(listed, key=numbers)
    style = depth(top)
    found = []
    for cycle in cycles:
        released = str(cycle.get("releaseDate") or "")
        if released and released > today:
            continue
        name = str(cycle["cycle"])
        if style > depth(name) and cycle.get("latest") and depth(str(cycle["latest"])) >= style:
            name = str(cycle["latest"])   # the catalogue lists exact releases: use the cycle's latest release
        parts = re.findall(r"\d+", name)
        if len(parts) < style or not re.fullmatch(r"[\d.]+", name.strip()):
            continue
        name = ".".join(parts[:style]) if "." in top or style > 1 else parts[0]
        if newer(name, top) and name not in found:
            found.append(name)
    return found


def apache(listed):
    log = get("https://downloads.apache.org/httpd/CHANGES_2.4")
    top = max(listed, key=numbers)
    return [v for v in dict.fromkeys(re.findall(r"^Changes with Apache (2\.4\.\d+)\s*$", log, re.M)) if newer(v, top)]


def teamcity(listed):
    feed = json.loads(get("https://data.services.jetbrains.com/products/releases?code=TC&latest=false&type=release"))
    top = max(listed, key=numbers)
    lines = [".".join(re.findall(r"\d+", r["version"])[:2]) for r in feed["TC"]]
    return [v for v in dict.fromkeys(lines) if newer(v, top)]


def tally(listed):
    page = re.sub(r"<[^>]*>", " ", get("https://help.tallysolutions.com/release-notes-tallyprime/"))
    top = max(listed, key=numbers)
    style = depth(top)
    names = [".".join(v.split(".")[:style]) for v in re.findall(r"Release Notes (\d+\.\d+(?:\.\d+)?)", page)]
    return [v for v in dict.fromkeys(names) if newer(v, top)]


def main():
    today = date.today().isoformat()
    products = json.loads(CATALOG.read_text())["products"]
    old = json.loads(OUT.read_text()) if OUT.is_file() else {}
    out, sources = dict(old.get("versions", {})), dict(old.get("sources", {}))   # earlier fetches are kept
    for item in products:
        key, listed = (item["vendor"], item["product"]), item["versions"]
        if not listed:
            continue
        try:
            if key == ("Apache", "Apache HTTP Server"):
                found, source = apache(listed), "https://downloads.apache.org/httpd/CHANGES_2.4"
            elif key == ("JetBrains", "TeamCity"):
                found, source = teamcity(listed), "https://data.services.jetbrains.com/products/releases?code=TC"
            elif key == ("Tally Solutions", "TallyPrime"):
                found, source = tally(listed), "https://help.tallysolutions.com/release-notes-tallyprime/"
            elif key in SLUGS:
                found, source = from_endoflife(SLUGS[key], listed, today), API.format(SLUGS[key])
            else:
                continue
        except Exception as error:   # a source that is down or unknown leaves that product as it is
            print(f"skip {key}: {error}")
            continue
        if found:
            out[f"{key[0]}|{key[1]}"] = list(dict.fromkeys([*found, *out.get(f"{key[0]}|{key[1]}", [])]))
            sources[f"{key[0]}|{key[1]}"] = source
            print(key, found)
    OUT.write_text(json.dumps({"fetched": today, "sources": sources, "versions": out}, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
