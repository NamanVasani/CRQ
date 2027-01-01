"""What an out-of-support product is replaced BY when the new one has another name (H1, user test Jan 2027).

"Upgrade Windows 10" ends with Windows 11, which is another product, so a list of Windows 10 versions can never finish the
task. The Action Plan's version picker offers these products first; the owner's choice is saved as the new product.
Ids are catalogue / alias ids (app.intel.names)."""
from app.intel.names import entries

WINDOWS_PC = ("microsoft-windows-11",)
SERVERS = ("microsoft-windows-server-2025", "microsoft-windows-server-2022", "microsoft-windows-server-2019")
SUCCESSORS = {
    "microsoft-windows": WINDOWS_PC,
    "microsoft-windows-10": WINDOWS_PC,
    "microsoft-windows-8-1": WINDOWS_PC,
    "microsoft-windows-7": WINDOWS_PC,
    "microsoft-windows-server": SERVERS,
    "microsoft-windows-server-2008": SERVERS,
    "microsoft-windows-server-2012": SERVERS,
    "microsoft-windows-server-2016": SERVERS,
    "microsoft-internet-explorer": ("microsoft-edge", "google-chrome", "mozilla-firefox"),
    "microsoft-office": ("microsoft-365", "the-document-foundation-libreoffice"),
    "microsoft-exchange-server": ("microsoft-365", "google-workspace"),
    "tally-solutions-tally-erp-9": ("tally-solutions-tallyprime",),
    "centos-centos": ("rocky-enterprise-software-foundation-rocky-linux", "almalinux-almalinux", "red-hat-red-hat-enterprise-linux"),
}


def successors(entry_id):
    """[{"entry_id", "vendor", "product", "cloud"}] for a product, or []."""
    known = {entry["id"]: entry for entry in entries()}
    return [{"entry_id": key, "vendor": known[key]["vendor"], "product": known[key]["product"], "cloud": bool(known[key].get("cloud"))}
            for key in SUCCESSORS.get(entry_id or "", ()) if key in known]


def successor(entry_id, chosen):
    return next((item for item in successors(entry_id) if item["entry_id"] == chosen), None)
