"""Fetch newer REAL releases for the version catalogue (My Business > Add manually and the Mark-done picker).

Run:  python scripts/fetch_catalog_releases.py   then   python scripts/build_catalog_versions.py

Sources (official release data only, never made-up versions):
- https://endoflife.date/api/<product>.json (release cycles and their latest release, each linked to the maker's page);
- Chrome: Google's version history; Edge: Microsoft's update list; Synology DSM: Synology's download archive;
  FortiOS: Fortinet's documentation list; WinRAR, 7-Zip, AnyDesk, VLC: the makers' own change logs; GITHUB below: the projects' releases;
- Apache HTTP Server: the official change log https://downloads.apache.org/httpd/CHANGES_2.4 ("Changes with Apache 2.4.x");
- TallyPrime: Tally's release notes https://help.tallysolutions.com/release-notes-tallyprime/;
- TeamCity: JetBrains' release feed https://data.services.jetbrains.com/products/releases?code=TC&type=release.

Writes scripts/catalog_releases.json: {"fetched": date, "sources": {...}, "versions": {"vendor|product": [...]}}.
"patches" (H3): the newest patch release of every release line, old lines too.
For "versions", only versions NEWER than the newest one already in the catalogue are added, in the catalogue's own style
(a catalogue that lists "1.28" gets "1.29"; one that lists exact releases like "2.4.63" gets "2.4.64" …).
Versions released after today are left out.
"""
import json
import re
import sys
import urllib.request
from datetime import date
from functools import partial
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


def patches(slug, today, listed=()):
    """H3 (user test): the newest patch release of every release line ("6.8" → "6.8.13"), so an owner who installed every
    update finds the exact version in the list. Lines whose newest release has no longer number are left out."""
    found = []
    oldest = min((numbers(v) for v in listed if numbers(v)), default=[])
    for cycle in json.loads(get(API.format(slug))):
        if numbers(cycle["cycle"]) < oldest[:depth(str(cycle["cycle"]))]:
            continue   # older than everything the list offers (Ubuntu 6.06 …)
        latest, released = str(cycle.get("latest") or "").strip(), str(cycle.get("releaseDate") or "")
        if released <= today and re.fullmatch(r"\d+(\.\d+)+", latest) and depth(latest) > depth(str(cycle["cycle"])):
            found.append(latest)
    return found


def release_key(version):
    """"7.4.1-90080-2" is newer than "7.4-90075": the release number first, then the build."""
    release, _, build = str(version).partition("-")
    return (numbers(release) + [0, 0, 0, 0])[:4], numbers(build)


def newest_per_line(versions, parts):
    """The highest version of every line (a line = the first `parts` numbers), newest first."""
    best = {}
    for version in versions:
        line = tuple(numbers(version)[:parts])
        if line not in best or release_key(version) > release_key(best[line]):
            best[line] = version
    return sorted(best.values(), key=release_key, reverse=True)


def chrome_releases():
    page = json.loads(get("https://versionhistory.googleapis.com/v1/chrome/platforms/win/channels/stable/versions?pageSize=300"))
    return newest_per_line([row["version"] for row in page["versions"]], 1)


def edge_releases():
    products = json.loads(get("https://edgeupdates.microsoft.com/api/products"))
    return newest_per_line([r["ProductVersion"] for p in products if p["Product"] in ("Stable", "Extended Stable")
                            for r in p["Releases"] if r["Platform"] == "Windows"], 1)


def synology_releases():
    page = get("https://archive.synology.com/download/Os/DSM")
    return newest_per_line(re.findall(r"/download/Os/DSM/(\d+\.\d+(?:\.\d+)?-\d+(?:-\d+)?)\"", page), 2)


def fortinet_releases():
    """The FortiOS releases Fortinet has documentation for ("x.y.99" is their name for the newest cloud build)."""
    found = []
    for line in ("7.0", "7.2", "7.4", "7.6", "8.0"):
        page = get(f"https://docs.fortinet.com/product/fortigate/{line}")
        found += [v for v in set(re.findall(r"fortigate/(\d+\.\d+\.\d+)", page)) if v.startswith(line + ".") and not v.endswith(".99")]
    return newest_per_line(found, 2)


def github_releases(repository, parts=2):
    """The stable releases a project publishes on GitHub (no alpha, beta or release candidates)."""
    found = []
    for page in (1, 2, 3):
        rows = json.loads(get(f"https://api.github.com/repos/{repository}/releases?per_page=100&page={page}"))
        names = [re.search(r"\d+(?:[._]\d+)+$", row["tag_name"]) for row in rows if not row["prerelease"] and not row["draft"]]
        found += [name.group().replace("_", ".") for name in names if name]
        if len(rows) < 100:
            break
    return newest_per_line(found, parts)


def winrar_releases():
    return list(dict.fromkeys(re.findall(r"^\s+Version (\d+\.\d+)\s*$", re.sub(r"<[^>]*>", "", get("https://www.rarlab.com/rarnew.htm")), re.M)))


def seven_zip_releases():
    return re.findall(r"^(\d+\.\d+) +\d{4}-\d{2}-\d{2}", get("https://www.7-zip.org/history.txt"), re.M)


def anydesk_releases():
    return newest_per_line(re.findall(r"^[\d.]+ - (\d+\.\d+\.\d+) \(Windows\)", get("https://download.anydesk.com/changelog.txt"), re.M), 1)


def vlc_releases():
    return newest_per_line(re.findall(r'href="(\d+\.\d+\.\d+(?:\.\d+)?)/"', get("https://download.videolan.org/pub/videolan/vlc/")), 2)


GITHUB = {("Notepad++", "Notepad++"): "notepad-plus-plus/notepad-plus-plus", ("PrestaShop", "PrestaShop"): "PrestaShop/PrestaShop",
          ("osTicket", "osTicket"): "osTicket/osTicket", ("Ghost Foundation", "Ghost"): "TryGhost/Ghost",
          ("Matomo", "Matomo"): "matomo-org/matomo", ("SuiteCRM", "SuiteCRM"): "SuiteCRM/SuiteCRM",
          ("Vaultwarden", "Vaultwarden"): "dani-garcia/vaultwarden", ("OpenProject", "OpenProject"): "opf/openproject",
          ("WooCommerce", "WooCommerce"): "woocommerce/woocommerce", ("Frappe", "ERPNext"): "frappe/erpnext",
          ("phpBB", "phpBB"): "phpbb/phpbb", ("Caddy", "Caddy"): "caddyserver/caddy", ("RustDesk", "RustDesk"): "rustdesk/rustdesk",
          ("Chamilo", "Chamilo LMS"): "chamilo/chamilo-lms", ("OpenCart", "OpenCart"): "opencart/opencart",
          ("Shopware", "Shopware"): "shopware/shopware", ("Adminer", "Adminer"): "vrana/adminer"}


NO_PATCH_NUMBERS = {("Microsoft", "Exchange Server"), ("Microsoft", "SQL Server"), ("Microsoft", "SharePoint Server")}   # known by year and update, not by build
# H3: exact releases from the makers' own lists
MAKERS = {("Google", "Chrome"): chrome_releases, ("Microsoft", "Edge"): edge_releases, ("Synology", "DiskStation Manager"): synology_releases,
          ("Fortinet", "FortiOS"): fortinet_releases, ("Fortinet", "FortiGate"): fortinet_releases,
          ("RARLAB", "WinRAR"): winrar_releases, ("7-Zip", "7-Zip"): seven_zip_releases, ("AnyDesk", "AnyDesk"): anydesk_releases,
          ("VideoLAN", "VLC media player"): vlc_releases,
          **{key: partial(github_releases, repository, 1 if key[1] in ("ERPNext", "Ghost") else 2) for key, repository in GITHUB.items()}}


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
    exact = {key: found for key, found in old.get("patches", {}).items() if tuple(key.split("|")) not in NO_PATCH_NUMBERS}
    out, sources = dict(old.get("versions", {})), dict(old.get("sources", {}))   # earlier fetches are kept
    for item in products:
        key, listed = (item["vendor"], item["product"]), item["versions"]
        if not listed:
            continue
        if key in MAKERS:
            try:
                exact[f"{key[0]}|{key[1]}"] = MAKERS[key]()
            except Exception as error:
                print(f"skip {key}: {error}")
        try:
            if key == ("Apache", "Apache HTTP Server"):
                found, source = apache(listed), "https://downloads.apache.org/httpd/CHANGES_2.4"
            elif key == ("JetBrains", "TeamCity"):
                found, source = teamcity(listed), "https://data.services.jetbrains.com/products/releases?code=TC"
            elif key == ("Tally Solutions", "TallyPrime"):
                found, source = tally(listed), "https://help.tallysolutions.com/release-notes-tallyprime/"
            elif key in SLUGS:
                found, source = from_endoflife(SLUGS[key], listed, today), API.format(SLUGS[key])
                more = [] if key in MAKERS or key in NO_PATCH_NUMBERS else patches(SLUGS[key], today, item["versions"])
                if more:
                    exact[f"{key[0]}|{key[1]}"] = more
            else:
                continue
        except Exception as error:   # a source that is down or unknown leaves that product as it is
            print(f"skip {key}: {error}")
            continue
        if found:
            out[f"{key[0]}|{key[1]}"] = list(dict.fromkeys([*found, *out.get(f"{key[0]}|{key[1]}", [])]))
            sources[f"{key[0]}|{key[1]}"] = source
            print(key, found)
    OUT.write_text(json.dumps({"fetched": today, "sources": sources, "versions": out, "patches": exact}, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
