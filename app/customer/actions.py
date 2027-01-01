"""V2-P1/P2, rebuilt in FIX-M2: the Action Plan, a ranked to-do list built from THIS business's systems and answers.

Tasks come from what CRQ already knows, never typed in by the owner:
1. the business list (My Business), per program, using the truthful status of R1-A (app.intel.software_status):
   - out of support (end of life)      → "Upgrade <program> on <system>" (e.g. Windows 10, FortiOS 7.0);
   - known problems (CVEs), some maybe used by attackers now (CISA KEV) → "Update <program> on <system>";
   - version missing                   → "Find the version of <program>" (where to look);
   - remote access (AnyDesk, TeamViewer, Remote Desktop) → "Lock down remote access";
   - a NAS box                         → "Keep the NAS box off the internet";
   - custom-built software             → "Ask the maker of <program> about security updates";
   - WhatsApp Business / an online payment dashboard → "Turn on 2-step login there";
2. every protection (control) not answered "yes" (MFA, backups, updates, antivirus, training);
3. every other habit not answered "yes" (payment safety, own logins, leavers, Wi-Fi, incident plan, logs, …).
merge-habits: the Security Habits page is gone; its questions are Action Plan tasks (same stored answers).
Each task: plain title, why, cost and time (rules of thumb, app/calibration_sources.json), ₹ saved a year and
3-6 "How to do it" steps an owner can follow.

₹ saved a year:
- protections (MFA, backups, updates, antivirus, training): the Dashboard's own figure now minus the Dashboard's
  figure with that protection "yes" (app.services.assessment.expected_loss_with), so Mark done moves the Dashboard
  by exactly that amount;
- update tasks: the budget planner's saving of that task alone (app.risk.planner: same random years
  before and after, so the difference is the fix, not luck);
- a task about one system that the planner cannot price (no CVE fixed: end of life, remote access, …): that system's
  expected loss, shared equally between the open tasks on it (fixing them all removes the system's known risk);
- other habits: ₹0, because ticking them does not change the Dashboard ₹ (no number may contradict the Dashboard).
Urgent first (attackers use the problem now, or the maker stopped fixes), then by ₹ saved.

"Mark done": a habit task is done exactly when its habit answer is "yes" (one source of truth, R1-C);
a system task is ticked off (the risk drops once the new version is entered in My Business and CRQ re-checks it).
Stored in risk_settings as "actions:done" = {task key: date} (no new table).
"""
import hashlib
import json
import re
from collections import Counter, OrderedDict

from sqlalchemy import func, select

from app import calibration, mlscore
from app.clock import utcnow
from app.customer import habits
from app.db.models import COUNTED_LABELS, Asset, CVEIntel, asset_cve_labels, asset_software
from app.risk import controls as control_model
from app.risk import planner
from app.risk.settings import read_settings, write_setting
from app.risk.snapshot import collect_inputs
from app.wording import count_of, plain_day

PREFIX = "actions:"
UPDATE_COST, UPDATE_HOURS = calibration.value("task.update_cost"), 2   # costs: app/calibration_sources.json (RISK-T5)
UPGRADE_COST = calibration.value("task.upgrade_cost")
# M8 (user test): programs that update themselves or with one click, free of charge: no ₹5,000 and no IT visit
FREE_UPDATES = {"google-chrome", "mozilla-firefox", "microsoft-edge", "rarlab-winrar", "7-zip-7-zip", "adobe-acrobat-reader",
                "notepad-notepad", "videolan-vlc-media-player", "zoom-zoom-workplace", "anydesk-anydesk",
                "filezilla-filezilla-client", "simon-tatham-putty", "the-document-foundation-libreoffice", "apache-openoffice",
                "mozilla-thunderbird"}
FREE_TIME = (0.25, "about 15 minutes")
# control -> (task in plain words, typical one-time cost ₹, hours of work, time in words)
CONTROL_TASKS = {
    "mfa": ("Turn on 2-step login for email and remote access", calibration.value("task.mfa_cost"), 8, "about 1 day"),
    "patching": ("Switch on automatic updates on every computer", calibration.value("task.patching_cost"), 2, "about 2 hours"),
    "offline_backups": ("Keep a backup copy that is not connected, and test it", calibration.value("task.offline_backups_cost"), 8, "about 1 day"),
    "training": ("Teach staff to spot fake emails and messages", calibration.value("task.training_cost"), 4, "about half a day"),
    "edr": ("Put good antivirus on every computer", calibration.value("task.edr_cost"), 16, "about 2 days"),
}
# FIX-M2: habit (not in the ₹ model directly) -> (task, cost, hours, time); priced from the Payment fraud risk
HABIT_TASKS = {
    "pay_verify": ("Phone to confirm before paying to changed bank details", 0, 1, "about 1 hour to agree the rule"),
    "pay_dual": ("Have a second person approve payments", 0, 1, "about 1 hour to set up"),
    # merge-habits: every other habit question is an Action Plan task too (one list, one Mark done)
    "own_accounts": ("Give every person their own login", 0, 2, "about 2 hours"),
    "leavers": ("Remove a leaver's access the same day", 0, 1, "about 1 hour to write the checklist"),
    "admin_rights": ("Use computers without administrator rights", 0, 3, "about half a day"),
    "wifi": ("Protect the office Wi-Fi and add a guest network", 0, 1, "about 1 hour"),
    "incident_plan": ("Write a one-page plan for when you are hacked", 0, 2, "about 2 hours"),
    "customer_data": ("List where customer data is kept and who can see it", 0, 2, "about 2 hours"),
    "privacy_notice": ("Tell customers what data you collect and ask consent", 0, 2, "about 2 hours"),
    "logs": ("Keep computer and firewall logs for 6 months", 0, 3, "about half a day"),
    "report_6h": ("Know how to report an attack to CERT-In within 6 hours", 0, 1, "about 1 hour"),
}
HABIT_WHY = {
    "pay_verify": "Fake \"our bank details changed\" emails and UPI tricks are the most common way small businesses lose money.",
    "pay_dual": "A second check stops one tricked or rushed person from sending money to a fraudster.",
    "own_accounts": "Shared passwords spread fast and you cannot tell who did what, or lock out just one person.",
    "leavers": "An old login that still works is an open door for a former employee or anyone who finds the password.",
    "admin_rights": "Most harmful programs can only install themselves when the person using the computer is an administrator.",
    "wifi": "Anyone near the office can reach your computers through weak Wi-Fi; guests should never share your network.",
    "incident_plan": "In the first hours after an attack, knowing who to call saves money and the 6-hour CERT-In deadline.",
    "customer_data": "India's data protection law (DPDP Act) expects you to know and protect customers' personal data.",
    "privacy_notice": "India's DPDP Act asks businesses to tell people what they collect and to get their consent.",
    "logs": "CERT-In rules ask businesses to keep logs for 180 days; without them nobody can tell what happened.",
    "report_6h": "CERT-In rules say serious cyber attacks must be reported within 6 hours.",
}
STEPS = {
    "control:patching": ["On each computer open Settings → Windows Update.",
                         "Click \"Check for updates\" and install everything offered, then restart.",
                         "Under Advanced options, switch on \"Receive updates for other Microsoft products\".",
                         "Do the same on phones and tablets used for work (Settings → Software update → Automatic)."],
    "control:offline_backups": ["Buy an external hard disk (about ₹5,000-8,000) or use a second backup service.",
                                "Copy your important files and accounts data (e.g. Tally data folder) to it once a week.",
                                "Unplug it after the copy and keep it in a different place (home or a locker).",
                                "Every 6 months, try restoring one file from it to check that it works."],
    "control:training": ["Book a 1-hour talk for all staff (a local IT person, or free CERT-In / Cyber Dost videos).",
                         "Show real examples: fake bank emails, \"urgent\" WhatsApp payment requests, fake courier links.",
                         "Agree one rule: never click a link or share an OTP when someone asks urgently; call to check first.",
                         "Repeat once a year and when someone new joins."],
    "control:edr": ["On Windows 10/11 open Windows Security and check that Virus & threat protection is On (Microsoft Defender).",
                    "Make sure no second, expired antivirus is installed (it can switch Defender off).",
                    "For more protection buy a business antivirus (for example Defender for Business, Quick Heal, Seqrite) for every computer.",
                    "Check once a month that every computer shows \"protected\"."],
    "habit:pay_verify": ["Write a rule: no change of bank or UPI details is accepted only by email or WhatsApp.",
                         "Before the first payment to new details, phone the supplier on a number you already had (not one in the email).",
                         "Tell your accountant and staff about the rule, and tell your suppliers too.",
                         "If you are not sure, pay a small test amount and confirm by phone first."],
    "habit:pay_dual": ["Choose an amount (for example ₹50,000) above which a second person must approve.",
                       "In your bank's net banking, set up \"maker / checker\" (one person enters, another approves).",
                       "Do the same in the payment app or accounts software if it allows it.",
                       "The approver checks the bank details against the supplier's earlier invoices before approving."],
    "habit:own_accounts": ["List every shared login (email, Tally, bank, Wi-Fi admin, cloud apps).",
                           "Create a separate account for each person who needs it (most email and accounting apps allow this).",
                           "Change the old shared passwords and stop using them.",
                           "Keep the admin passwords with the owner only, in a password manager (Bitwarden is free)."],
    "habit:leavers": ["Write a short leaver checklist: email, Tally, bank, WhatsApp Business, cloud apps, office Wi-Fi.",
                      "On the last day, disable each login and change any password the person knew.",
                      "Collect the office laptop, phone, keys and ID card.",
                      "Tick the checklist and keep it with the person's file."],
    "habit:admin_rights": ["On each Windows computer open Settings → Accounts → Other users.",
                           "Create a separate admin account with a strong password, kept by the owner or IT person.",
                           "Change each staff member's own account to \"Standard user\".",
                           "When software must be installed, the owner or IT person types the admin password."],
    "habit:wifi": ["Log in to the Wi-Fi router (the address is on its sticker) and change the admin password.",
                   "Set the Wi-Fi to WPA2 or WPA3 with a long password (12+ characters).",
                   "Switch on the \"Guest network\" and give visitors only that password.",
                   "Change the staff Wi-Fi password when someone leaves."],
    "habit:incident_plan": ["Write one page: who decides, your IT person's number, your bank's fraud number and 1930 (cyber crime helpline).",
                            "Add the first steps: unplug affected computers from the network, do not pay, call IT, call the bank if money moved.",
                            "Add how to report to CERT-In (incident@cert-in.org.in) within 6 hours.",
                            "Print it, keep a copy away from the computers, and show it to staff."],
    "habit:customer_data": ["List the places customer details are kept: Tally, Excel files, email, WhatsApp, the website, paper files.",
                            "Next to each, write who can open it.",
                            "Remove access for people who do not need it, and delete old copies you no longer need.",
                            "Check the list once a year."],
    "habit:privacy_notice": ["Write a short notice: what personal data you collect, why, how long you keep it and who to contact.",
                             "Show it on your website, invoices or forms where you collect the data.",
                             "Ask for a clear \"yes\" before using data for marketing messages.",
                             "Give customers a way to ask you to correct or delete their data."],
    "habit:logs": ["On Windows computers, increase the size of the Security event log (Event Viewer → Windows Logs → Security → Properties).",
                   "In the firewall or router settings, switch on logging and send the logs to a storage that keeps 180 days.",
                   "Ask your IT person or provider to confirm the logs are kept for 180 days.",
                   "Check once a quarter that old logs are still there."],
    "habit:report_6h": ["Save CERT-In's email incident@cert-in.org.in and the cyber crime helpline 1930 in your phone.",
                        "Read CERT-In's list of incidents that must be reported (cert-in.org.in → Directions of 28 April 2022).",
                        "Decide who in the business sends the report.",
                        "Add these steps to your incident plan."],
}
MFA_STEPS = {
    "google": ["Go to admin.google.com and sign in as the admin.",
               "Open Security → Authentication → 2-Step Verification.",
               "Tick \"Allow users to turn on 2-Step Verification\", then set Enforcement to On (give staff a week).",
               "Ask each person to open myaccount.google.com → Security → 2-Step Verification and add their phone."],
    "microsoft": ["Go to entra.microsoft.com (or admin.microsoft.com) and sign in as the admin.",
                  "Open Identity → Overview → Properties → Manage security defaults, and set them to Enabled.",
                  "Ask each person to install Microsoft Authenticator on their phone.",
                  "At their next login each person scans the code shown and is protected."],
    "other": ["Open the settings of your email service and look for \"2-step verification\" or \"two-factor\".",
              "Switch it on for the admin account first, then for every staff account.",
              "Use an app like Google Authenticator or Microsoft Authenticator rather than SMS when possible.",
              "Turn it on also for remote access (AnyDesk, VPN) and for your bank and payment dashboards."],
}
_cache = OrderedDict()
CACHE_SIZE = 32


def habit_key(key):
    """The task key of a habit question: "control:mfa" (in the ₹ model) or "habit:pay_verify"."""
    return f"{'control' if habits.KINDS.get(key) == 'control' else 'habit'}:{key}"


TASK_HABITS = set(CONTROL_TASKS) | set(HABIT_TASKS)


def done_marks(db, org_id):
    return read_settings(db, org_id, PREFIX).get("done", {})


def _task(key, title, why, cost, hours, time, steps, asset=None, cves=(), urgent=False, kind="system"):
    return {"key": key, "kind": kind, "task": title, "why": why, "cost_inr": cost, "hours": hours, "time": time,
            "steps": list(steps), "cves": sorted(cves), "asset_id": asset.id if asset else None,
            "asset_name": asset.name if asset else None, "urgent": urgent,
            "fixes": [{"asset_id": asset.id, "cve_id": cve} for cve in cves] if asset else [], "controls": []}


def _steps_eol(row, asset):
    product = (row["eol"] or {}).get("name") or row["software"]
    name = (row["software"] or "").lower()
    if "windows" in name and product.startswith("Windows 10"):   # by the rule's name: "10.0.22631" is Windows 11
        return [f"On each computer in \"{asset.name}\" run Microsoft's PC Health Check app to see if it can take Windows 11.",
                "If it can: Settings → Windows Update → \"Upgrade to Windows 11\" (free), then restart.",
                "If it cannot: buy Extended Security Updates (ESU) for it for one year, or plan to replace it.",
                "Until then, do not use that computer for net banking or payments.",
                "When done, press Mark done here and choose the Windows 11 version you have now. CRQ checks it again."]
    if "windows server" in name:
        return ["Ask your IT person to move this server to a Windows Server version that still gets security fixes (2022 or 2025).",
                "Take a full backup first and check that it can be restored.",
                "Until then, close Remote Desktop from the internet and limit who can log in.",
                CONFIRM_REPLACED]
    if "windows" in name:
        return ["Open Settings → Windows Update and click \"Check for updates\".",
                "Install the newest Windows 11 version offered (\"Download and install\"), then restart.",
                "Press Windows+R, type winver, and check the new version number.",
                CONFIRM_STEP]
    if "fortios" in name or "fortinet" in name:
        return ["Ask your IT person or Fortinet partner to upgrade the firewall to a supported FortiOS branch (7.4 or newer).",
                "Before the upgrade they should save a backup of the firewall settings.",
                "They follow Fortinet's upgrade path tool (some versions must be installed in steps).",
                "Ask them to switch off the SSL-VPN web page and admin login from the internet if you do not need them.",
                CONFIRM_STEP]
    return [f"Ask the maker or your IT person for a version of {product} that still gets security fixes.",
            "Plan the upgrade or a replacement (keep a backup before you start).",
            "Until then, keep it off the internet and limit who can use it.",
            CONFIRM_REPLACED]


CONFIRM_STEP = "Press Mark done here and choose the version you have now. CRQ checks it again."
CONFIRM_REPLACED = "Press Mark done here and choose what you have now (also when it is a new product). CRQ checks it again."
FIXED_IN = re.compile(r"up to (\S+) \((excluding|including)\)")


def safe_version(findings):
    """Deep test: the first version that fixes every listed problem, from the ranges the version fell in, in words
    ("10.1.35 or newer", "newer than 9.0.4"), or None when the ranges don't say."""
    from app.intel.versions import compare, parse
    best = None
    for finding in findings:
        for found in FIXED_IN.finditer(finding.reason or ""):
            key = parse(found.group(1))
            if key is None:
                continue
            candidate = (key, found.group(1), found.group(2) == "excluding")
            if best is None or compare(key, best[0]) > 0 or (compare(key, best[0]) == 0 and not candidate[2]):
                best = candidate
    if best is None:
        return None
    return f"{best[1]} or newer" if best[2] else f"newer than {best[1]}"


def product_words(software):
    """"Apache HTTP Server", never "Apache Apache HTTP Server" (the vendor is only added when the name lacks it)."""
    vendor, product = (software.vendor or "").strip(), (software.product or "").strip()
    return product if not vendor or vendor.lower() in product.lower() else f"{vendor} {product}"


def _steps_update(row, asset, target=None, software_name=None, free=False):
    name = (row["software"] or "").lower()
    target_words = f" (version {target})" if target else ""
    if "wordpress" in name:
        return ["Log in to your website's admin page (yoursite.com/wp-admin).",
                "Make a backup first (most hosting control panels have a \"Backup\" button).",
                f"Open Dashboard → Updates and click \"Update to version …\" for WordPress{target_words}.",
                "On the same page, update all plugins and themes; delete plugins you do not use.",
                CONFIRM_STEP]
    if "anydesk" in name or "teamviewer" in name:
        product = "AnyDesk" if "anydesk" in name else "TeamViewer"
        return [f"Download the latest {product}{target_words} only from its official website.",
                "Install it over the old version on every computer that has it.",
                f"Open {product} → About to check the new version number.",
                CONFIRM_STEP]
    if free:
        return [f"Open {software_name or row['software']} on {asset.name} → Help → About (or \"Check for updates\") and install the update"
                + (f" (version {target})." if target else "."),
                "If it offers no update, download it again, only from the maker's own website, and install it over the old one.",
                "Switch on automatic updates for it if it offers them.",
                CONFIRM_STEP]
    return [f"Ask your IT person or the vendor to install the latest version of {software_name or row['software']} on {asset.name}"
            + (f": version {target} has none of the problems CRQ knows about." if target else "."),
            "Take a backup before updating.",
            "Switch on automatic updates for it if it offers them.",
            CONFIRM_STEP]


REMOTE_WORDS = ("anydesk", "teamviewer", "remote desktop")
NAS_WORDS = ("synology", "diskstation", "qnap", " qts", "my cloud", "nas (")


def system_tasks(db, org_id, statuses=None, assets=None):
    """FIX-M2: the tasks from the business list, one or more per program on a system (see the module docstring).
    statuses: {asset id: asset_status()} when the caller already worked them out;
    assets: this business's systems when already read."""
    from app.intel.software_status import CUSTOM_WORDS, WHERE_VERSION, asset_status
    from app.intel.names import match
    from app.customer.confirm import LATEST_WORDS, safe_target, target_words
    tasks, cache = [], {}
    sources = {(a, s): src for a, s, src in db.execute(select(asset_software.c.asset_id, asset_software.c.software_id,
                                                              asset_software.c.source))}
    if assets is None:
        assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()
    assets = sorted(assets, key=lambda a: a.name.encode())   # as the database sorts names
    kinds = Counter(a.name for a in assets)
    for asset in assets:
        status = (statuses or {}).get(asset.id) or asset_status(db, asset)
        counted = asset_cve_labels(asset, include_fixed=True)   # fix-8: a task marked done keeps its CVEs
        checked = {finding.software_id for finding in asset.findings}
        by_id = {software.id: software for software in asset.software}
        for row in status["software"]:
            software = by_id.get(row["software_id"])
            if software is None:
                continue
            if software.id in checked:
                cves = sorted({f.cve_id for f in asset.findings if f.software_id == software.id and f.label in COUNTED_LABELS})
            else:
                cves = sorted(cve for cve in software.cve_list if cve in counted)
            label = software.product + (f" {software.version}" if software.version else "")
            lower = f"{software.vendor or ''} {software.product}".lower()
            kev = row.get("kev", 0)
            extra = {"kev": kev, "epss_max": row.get("epss_max") or 0.0}
            used_now = f" Attackers worldwide are already using {'it' if len(cves) == 1 else 'one of them' if kev == 1 else f'{kev} of them'}." if kev else ""
            if row["status"] == "out_of_support":
                eol = row.get("eol") or {}
                tasks.append(_task(f"upgrade:{asset.id}:{software.id}", f"Upgrade {label} on {asset.name}",
                                   f"Its maker stopped security fixes on {plain_day(eol['eol_date']) if eol.get('eol_date') else 'an earlier date'}, so new problems in it stay open."
                                   + (f" CRQ also found {count_of(len(cves), 'known problem')} in it." if cves else "") + used_now,
                                   0 if "windows" in lower and str(eol.get("name", "")).startswith("Windows 10") else UPGRADE_COST,
                                   8, "about 1 day", _steps_eol(row, asset), asset, cves, urgent=True, kind="update") | extra)
            elif cves:
                # fix-8 + safe-version: the LOWEST version with no known weakness at all (the same matcher as the Mark-done
                # check, so the title's version is exactly what the pop-up accepts), the same words everywhere
                version = safe_target(db, asset, software, sources.get((asset.id, software.id)), cache)
                target = target_words(version)
                to = f" to {target}" if target else f" to {LATEST_WORDS}"
                product = match(software.vendor, software.product)
                free = product is not None and product.entry_id in FREE_UPDATES
                steps = _steps_update(row, asset, target, product_words(software), free)
                same = software.product.strip().lower() in asset.name.lower()   # L5: never "Update Chrome 120 on Google Chrome"
                where = "" if same and kinds[asset.name] == 1 and len(asset.software) == 1 else f" on {asset.name}"
                title, why = f"Update {label}{where}{to}", f"This version has {count_of(len(cves), 'known security problem')}.{used_now}"
                if row["status"] == "possible":   # H3: "6.8" may be a release that is already fixed
                    maybe = row.get("kev_possible", 0)
                    title = f"Check the full version of {label}{where}, and update{to if target else f' it{to}'} if it is older"
                    why = (f"You gave only the beginning of the version (\"{software.version}\"). Depending on the full number, "
                           f"up to {count_of(len(cves), 'known problem')} can still be in it"
                           + (f"; attackers use {maybe} of them" if maybe else "") + ". If yours is already fixed, just tell CRQ the full version.")
                    steps = [WHERE_VERSION.get(product.entry_id if product else "", "Open the program and look under Help → About for the full version."),
                             *steps]
                hours, time = FREE_TIME if free else (UPDATE_HOURS, "about 2 hours")
                tasks.append(_task(f"update:{asset.id}:{software.id}", title, why + (f" Safe version: {target}." if target else ""),
                                   0 if free else UPDATE_COST, hours, time, steps, asset, cves,
                                   urgent=bool(kev), kind="update") | extra | {"target_version": target})
            elif row["status"] == "version_needed":
                found = match(software.vendor, software.product)
                place = WHERE_VERSION.get(found.entry_id if found else "", "Open the program and look under Help → About.")
                tasks.append(_task(f"version:{asset.id}:{software.id}", f"Find which version of {software.product} you have",
                                   "Without the version, CRQ cannot tell you whether it has known problems." if not software.version else
                                   f"\"{software.version}\" is not enough to check it for known problems.",
                                   0, 0.25, "about 10 minutes",
                                   [place, "Press Add version here and choose it from the list (or type it).",
                                    "CRQ checks it at once and adds a task here if it needs an update."], asset))
            elif row["status"] == "cant_check" and (match(software.vendor, software.product) is None
                                                    or any(w in lower for w in CUSTOM_WORDS)):
                tasks.append(_task(f"vendor:{asset.id}:{software.id}", f"Ask the maker of {software.product} about security updates",
                                   "CRQ has no public list of problems for this software, so only its maker can tell you if it is safe.",
                                   0, 1, "about 1 hour",
                                   ["Call or email the company that made or supports it.",
                                    "Ask: when was it last updated, and how do you send security fixes?",
                                    "Ask who can log in to it from outside the office, and switch that off if nobody needs it.",
                                    "Ask for a daily backup of its data and try restoring it once.",
                                    "Put their answers and the support contract date in a safe place."], asset))
            if any(w in lower for w in REMOTE_WORDS):
                product = "AnyDesk" if "anydesk" in lower else "TeamViewer" if "teamviewer" in lower else "Remote Desktop"
                steps = ([f"Open {product} → Settings → Security.",
                          "Set a long password for unattended access (or switch unattended access off if nobody needs it).",
                          "Turn on two-factor authentication for unattended access.",
                          "Use the access list (whitelist) so only your own staff's IDs can connect.",
                          "Never accept a connection from someone who calls you unexpectedly (\"bank\", \"support\")."]
                         if product != "Remote Desktop" else
                         ["Do not open Remote Desktop (port 3389) directly to the internet; ask your IT person to close it on the router.",
                          "Let staff connect through a VPN with 2-step login instead.",
                          "Give every person their own Windows account with a long password.",
                          "Turn on account lockout after a few wrong passwords (Local Security Policy)."])
                tasks.append(_task(f"remote:{asset.id}:{software.id}", f"Lock down {product} remote access",
                                   f"Criminals often get in through {product} with a guessed password or by phoning staff.",
                                   0, 1, "about 1 hour", steps, asset, urgent=False))
            if asset.asset_type == "nas" or any(w in lower for w in NAS_WORDS):
                tasks.append(_task(f"nas:{asset.id}:{software.id}", "Keep the NAS box off the internet",
                                   "Attackers lock files on NAS boxes that can be reached from the internet (I4C warning, 2026).",
                                   0, 2, "about 2 hours",
                                   ["Log in to the NAS and install the latest system update.",
                                    "Switch off QuickConnect / myQNAPcloud / remote access and port forwarding on the router.",
                                    "Change the admin password and turn on 2-step login for it.",
                                    "Keep one more backup copy that is not connected to the NAS."], asset, urgent=True))
            if "whatsapp" in lower:
                tasks.append(_task(f"whatsapp:{asset.id}:{software.id}", "Turn on two-step verification in WhatsApp Business",
                                   "A stolen WhatsApp account is used to ask your customers for money in your name.",
                                   0, 0.25, "about 5 minutes",
                                   ["Open WhatsApp Business → Settings → Account → Two-step verification.",
                                    "Choose a 6-digit PIN and add an email address.",
                                    "Never share the 6-digit SMS code with anyone, even if they say they are WhatsApp.",
                                    "Check Settings → Linked devices and log out any computer you do not know."], asset))
            if asset.asset_type == "payment gateway" or "payment gateway" in lower:
                provider = software.vendor or "payment"
                tasks.append(_task(f"payments:{asset.id}:{software.id}", f"Turn on 2-step login for your {provider} dashboard",
                                   "Someone with your payments login can change where your money is settled.",
                                   0, 0.25, "about 15 minutes",
                                   [f"Log in to your {provider} dashboard as the owner.",
                                    "Open Account / Settings → Security and turn on 2-step (two-factor) login.",
                                    "Remove team members who no longer need access.",
                                    "Turn on alerts for any change to your bank (settlement) account."], asset))
    # mark-done-confirm-version: an update, upgrade or "find the version" task is done only when the owner tells CRQ the
    # new version; the picker needs the catalogue entry (newest-first list), the current version and where to look
    from app.customer.confirm import needs_version, picker
    software_of = {(a.id, s.id): s for a in assets for s in a.software}
    for task in tasks:
        if needs_version(task["key"]):
            _, asset_id, software_id = task["key"].split(":", 2)
            software = software_of.get((asset_id, int(software_id)))
            task["needs_version"] = True
            task["pick"] = picker(software) if software else None
    return tasks


def update_tasks(db, org_id):
    """Kept for older callers: the system tasks that fix known problems (CVEs)."""
    return [task for task in system_tasks(db, org_id) if task["cves"]]


def _mfa_steps(assets):
    names = " ".join(f"{s.vendor or ''} {s.product}".lower() for a in assets for s in a.software)
    if "google" in names or "workspace" in names or "gmail" in names:
        return MFA_STEPS["google"]
    if "365" in names or "outlook" in names:
        return MFA_STEPS["microsoft"]
    return MFA_STEPS["other"]


def control_tasks(answers, mfa_steps=None):
    tasks = []
    for key, (text, cost, hours, time) in CONTROL_TASKS.items():
        if answers.get(key):
            continue
        tasks.append({"key": f"control:{key}", "kind": "habit", "task": text, "cost_inr": cost, "hours": hours, "time": time,
                      "cves": [], "fixes": [], "controls": [key], "urgent": False,
                      "steps": (mfa_steps or MFA_STEPS["other"]) if key == "mfa" else STEPS[f"control:{key}"],
                      "why": control_model.CONTROLS[key]["effects"][0][3].capitalize() + "."})
    return tasks


def payment_tasks(answers):
    """The habit tasks (habit questions that are not ₹-model protections), one per habit not yet "yes".
    merge-habits: they carry no ₹ saving, because the Dashboard's ₹ does not change when they are ticked
    (a saving the Dashboard would never show is a number that contradicts it)."""
    tasks = []
    for key, (text, cost, hours, time) in HABIT_TASKS.items():
        if answers.get(key):
            continue
        tasks.append({"key": f"habit:{key}", "kind": "habit", "task": text, "cost_inr": cost, "hours": hours, "time": time,
                      "cves": [], "fixes": [], "controls": [], "urgent": False, "steps": STEPS[f"habit:{key}"],
                      "fixed_saving": 0.0, "why": HABIT_WHY[key]})
    return tasks


def _planned(inputs, options, budget):
    key = hashlib.sha256(json.dumps([inputs, options, budget], sort_keys=True, default=str).encode()).hexdigest()
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    result = planner.plan(inputs, options, budget)
    _cache[key] = result
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return result


def _asset_figures(assets):
    """{asset id: expected loss}: the same figures the Dashboard shows."""
    from app.services.assessment import asset_view
    return {asset.id: asset_view(asset)["ale"] for asset in assets}


def _open_tasks(assets, systems, marks, answers):
    """The open tasks, still with their "fixes" / "controls" (what the planner changes) and "fixed_saving".
    mark-done-confirm-version: an update ticked off before without a new version is open again, with a note."""
    from app.customer.confirm import CONFIRM_NOTE, needs_version
    opened = []
    for task in systems:
        if task["key"] in marks and needs_version(task["key"]):
            task = {**task, "confirm_note": CONFIRM_NOTE}
        elif task["key"] in marks:
            continue
        opened.append(task)
    return opened + control_tasks(answers, _mfa_steps(assets)) + payment_tasks(answers)


def what_if(db, org_id, keys):
    """WF-1 "What if I fix…": the expected loss a year if these open tasks were done, simulated together.
    Returns {"ok", "before", "after", "saved", "keys"} or {"ok": False, "errors"}. "before" is the Dashboard figure,
    so the two screens agree; the saving comes from the planner's before/after runs on the same random years."""
    from app.customer.summary import summary as dashboard_summary
    from app.services.assessment import LossModel
    keys = [key for key in dict.fromkeys(keys) if isinstance(key, str)]
    assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()   # kept here, so nothing is read twice
    systems = system_tasks(db, org_id, assets=assets)
    marks = done_marks(db, org_id)
    answers = habits.answers_of(db, org_id)
    tasks = _open_tasks(assets, systems, marks, answers)
    known = {task["key"]: task for task in tasks}
    unknown = [key for key in keys if key not in known]
    if unknown:
        return {"ok": False, "errors": [f"not an open task: {unknown[0]}"]}
    before_total = float(dashboard_summary(db, org_id).get("expected_loss") or 0.0)
    picked = [known[key] for key in keys]
    reduction = combined_saving(db, org_id, picked, LossModel(db, org_id, assets)) if assets else 0.0
    reduction = min(round(reduction, 2), round(before_total, 2))
    return {"ok": True, "keys": keys, "before": round(before_total, 2), "saved": reduction,
            "after": round(before_total - reduction, 2)}


def variant_of(tasks):
    """fix-8: what doing these tasks changes in the risk model: {"answers": protections now "yes",
    "fixed": {asset id: CVEs marked fixed}}. Tasks that change nothing in the model add nothing."""
    answers, fixed = {}, {}
    for task in tasks:
        for control in task.get("controls") or []:
            answers[control] = True
        for fix in task.get("fixes") or []:
            fixed.setdefault(fix["asset_id"], set()).add(fix["cve_id"])
    return {"answers": answers, "fixed": fixed}


def combined_saving(db, org_id, tasks, model=None):
    """₹ a year the Dashboard drops when ALL these tasks are marked done (the same engine and random years)."""
    from app.services.assessment import LossModel
    variant = variant_of(tasks)
    if not variant["answers"] and not variant["fixed"]:
        return 0.0
    now, after = (model or LossModel(db, org_id)).losses([{}, variant])
    return round(max(0.0, now - after), 2)


def no_saving_note(task):
    """fix-8: the plain line shown instead of a ₹ saving for a task that does not change the ₹ model by itself."""
    if task["key"].startswith(CHORES):
        return "Helps CRQ check this system properly."
    if task["key"].startswith("habit:"):
        return "Not counted in your ₹ figure, but it stops real attacks and counts for compliance."
    if task["key"].startswith("control:"):
        return "Already counted: your ₹ figure does not change with this right now."
    return "Makes this system harder to break into. CRQ's ₹ figure does not count this step."


LEFT_OUT_NOTE = "Your ₹ figure leaves this risk out until you add your business details, so CRQ cannot show a saving yet. Do it anyway: it stops real attacks."
BEST_HABITS = 3
BEST_WITHOUT_DETAILS = ("control:mfa", "control:offline_backups", "control:training")   # the biggest ones once the whole business is counted


def best_habits(tasks, today, left_out):
    """The few habits shown right after "Today", because they take the most off the ₹ figure. Returns their task keys.
    tasks: the plan's open tasks with their exact saved_inr; today: how many of them are "Today" (a habit that is there
    counts as shown). left_out: no business details yet, so the ₹ of 2-step login, backups and training is not counted:
    the best counted habit, then those, without a ₹ figure and with the reason."""
    room = BEST_HABITS - sum(1 for t in tasks[:today] if not t.get("asset_id"))
    habits_left = {t["key"]: t for t in tasks[today:] if t["key"].startswith("control:")}
    best = sorted((t for t in habits_left.values() if t["saved_inr"] > 0), key=lambda t: -t["saved_inr"])
    keys = [t["key"] for t in best]
    if left_out:
        keys = keys[:1] + [k for k in BEST_WITHOUT_DETAILS if k in habits_left and k not in keys[:1]]
    return keys[:max(0, room)]


TODAY = 3   # deep test: "Today: 3 things" on the Action Plan = the Dashboard's top 3 fixes
CHORES = ("version:", "vendor:")


def rank(task, cvss=0.0):
    """Deep test: the ONE priority order used everywhere (Action Plan, Dashboard "Do this first" and "Top 3 fixes"):
    0 actively attacked (CISA KEV, break-in), 1 out of support / NAS on the internet, 2 a weakness likely to be used
    (EPSS ≥ 10%), 3 everything else that lowers risk (habits, other updates; by ₹ saved), 4 chores ("find which version",
    "ask the maker"). Inside a group: KEV count, EPSS, CVSS, then ₹ saved. A chore never outranks a real fix."""
    key = task["key"]
    group = (0 if task.get("kev") else 1 if key.startswith(("upgrade:", "nas:")) else 4 if key.startswith(CHORES)
             else 2 if task.get("epss_max", 0) >= 0.1 else 3)
    if group >= 3:   # habits and low-likelihood updates: the bigger ₹ saving first
        return (group, 0, 0.0, 0.0, -task.get("saved_inr", 0), task["cost_inr"], task["task"])
    return (group, -task.get("kev", 0), -task.get("epss_max", 0), -cvss, -task.get("saved_inr", 0), task["cost_inr"], task["task"])


_plans = OrderedDict()


def plan_fingerprint(db, org_id, budget):
    """Everything the Action Plan depends on, hashed: same fingerprint → the cached plan is still right. Read as plain
    rows (no objects), because this runs on every request: this business's systems, software, versions, weaknesses,
    settings (habits, tasks ticked off, profile, controls), the threat data for everybody (scores, CISA's list, CERT-In
    notes) and today's date (support end dates). org_id is part of it, so two businesses never share a plan."""
    from app.db.models import CertInNote, Finding, ProductDownload, RiskSetting, Software, VulnRange
    from app.intel import eol
    from app.intel.software_status import kev_ids
    mine = select(Asset.id).where(Asset.org_id == org_id)
    links = asset_software
    queries = (
        select(Asset.__table__).where(Asset.org_id == org_id).order_by(Asset.id),
        select(links).where(links.c.asset_id.in_(mine)).order_by(links.c.asset_id, links.c.software_id),
        select(Software.__table__).where(Software.id.in_(select(links.c.software_id).where(links.c.asset_id.in_(mine)))).order_by(Software.id),
        select(Finding.asset_id, Finding.software_id, Finding.cve_id, Finding.label, Finding.reason)
        .where(Finding.asset_id.in_(mine)).order_by(Finding.id),
        select(CVEIntel.cve_id, CVEIntel.epss, CVEIntel.cvss, CVEIntel.kev, CVEIntel.dos_only, CVEIntel.epss_at.is_(None)).order_by(CVEIntel.cve_id),
        select(ProductDownload.product, ProductDownload.loaded_at).order_by(ProductDownload.product),
        select(RiskSetting.key, RiskSetting.value).where(RiskSetting.org_id == org_id).order_by(RiskSetting.key),
        select(func.count(), func.max(CertInNote.fetched_at)).select_from(CertInNote),
        select(func.count(), func.max(VulnRange.id), func.max(VulnRange.loaded_at)).select_from(VulnRange),
    )
    digest = hashlib.sha256(repr((org_id, budget, str(eol.today()), sorted(kev_ids()), mlscore.mode())).encode())
    for query in queries:
        digest.update(repr([tuple(row) for row in db.execute(query)]).encode())
    return digest.hexdigest()


def action_plan(db, org_id, budget=None):
    """{"tasks": open tasks (one priority order, see rank), "done": ticked-off tasks, "today": how many are "Today",
    "top": the first TODAY tasks' saving done together, "budget", "within_budget", "spent_inr", "saved_inr"}.
    Cached per organisation until anything it depends on changes (deep test: it took 30 s on a phone)."""
    key = plan_fingerprint(db, org_id, budget)
    if key in _plans:
        _plans.move_to_end(key)
        return json.loads(_plans[key])
    result = _action_plan(db, org_id, budget)
    _plans[key] = json.dumps(result)
    while len(_plans) > CACHE_SIZE:
        _plans.popitem(last=False)
    return result


def _action_plan(db, org_id, budget):
    from app.intel.software_status import asset_status
    from app.services.assessment import LossModel
    marks = done_marks(db, org_id)
    answers = habits.answers_of(db, org_id)
    assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()   # kept here, so nothing is read twice
    statuses = {asset.id: asset_status(db, asset) for asset in assets}
    systems = system_tasks(db, org_id, statuses, assets)
    asset_ale = _asset_figures(assets)
    # R1-C: a habit task is done exactly when its habit answer is "yes" (one source of truth);
    # the mark only remembers the date it was ticked.
    from app.customer.confirm import needs_version
    done = [{**task, "done_on": marks[task["key"]]} for task in systems if task["key"] in marks and not needs_version(task["key"])]
    done += [{"key": habit_key(key), "kind": "habit", "task": (CONTROL_TASKS.get(key) or HABIT_TASKS[key])[0],
              "done_on": marks.get(habit_key(key), ""), "cves": []} for key in (*CONTROL_TASKS, *HABIT_TASKS) if answers.get(key)]
    # M9: updates the owner confirmed (Mark done with the new version), while that system has no open fix left
    still_open = {task["asset_id"] for task in systems if not is_chore(task) and task["key"] not in marks}
    names_now = {asset.id for asset in assets}
    done += [{"key": f"fixed:{key}", "kind": "update", "task": row["task"], "done_on": row["on"], "asset_id": row["asset_id"], "cves": [], "fixed": True}
             for key, row in read_settings(db, org_id, PREFIX).get("fixed", {}).items()
             if row["asset_id"] in names_now and row["asset_id"] not in still_open]
    for task in done:
        task.pop("fixes", None), task.pop("controls", None)
    open_tasks = _open_tasks(assets, systems, marks, answers)
    names = set()
    for task in open_tasks:   # the planner needs unique names
        name, number = task["task"], 2
        while name.lower() in names:
            name, number = f"{task['task']} ({number})", number + 1
        names.add(name.lower())
        task["name"] = name
    result = {"tasks": [], "done": done, "has_systems": bool(asset_ale), "budget": budget, "within_budget": None, "spent_inr": 0,
              "saved_inr": 0, "today": 0, "best_habits": [], "top": {"keys": [], "saved": 0.0, "pending": False}}
    if not open_tasks:
        return result
    priced = [t for t in open_tasks if t["fixes"] or t["controls"]]
    options = [{"name": t["name"], "cost_inr": t["cost_inr"], "fixes": t["fixes"], "controls": t["controls"]} for t in priced]
    saving, chosen, planned = {}, set(), None
    if options and budget is not None:   # the budget planner only picks; the ₹ lines below are the Dashboard's own
        total_cost = sum(t["cost_inr"] for t in priced)
        planned = _planned(collect_inputs(db, org_id), options, total_cost if budget is None else budget)
        saving = {option["name"]: option["reduction_alone"] for option in planned["options"]}
        chosen = {option["name"] for option in planned["chosen"]}
    # fix-8: a task shows a ₹ saving only when marking it done moves the Dashboard, and then exactly by that amount:
    # the Dashboard's figure now minus the Dashboard's figure with that task done (same engine, same random years).
    # Tasks that do not change the ₹ model by themselves ("find the version", "ask the maker", lock down remote
    # access, habits) show a plain line instead (saving_note).
    exact = {}
    model = LossModel(db, org_id, assets)
    if asset_ale and priced:
        figures = model.losses([{}] + [variant_of([t]) for t in priced])
        exact = {t["key"]: max(0.0, round(figures[0] - after, 2)) for t, after in zip(priced, figures[1:])}
    from app.intel import scores
    from app.risk.scenarios import counted as scenarios_counted
    left_out = not scenarios_counted(db, org_id)
    unscored = set(scores.missing(db, org_id))   # C3: no attack score yet: a ₹ saving would be far too low
    for task in open_tasks:
        task.pop("fixed_saving", None)
        pending = bool(unscored.intersection(task["cves"]))
        task["saved_inr"] = 0.0 if pending else exact.get(task["key"], 0.0)
        task["in_budget"] = None
        if pending:
            task["saving_pending"], task["saving_note"] = True, "CRQ is still working out how much this saves."
        elif task["saved_inr"] <= 0:
            task["saving_note"] = no_saving_note(task) if asset_ale else ""
            if asset_ale and left_out and task["controls"]:   # "already counted" would be wrong: that risk is not in the figure
                task["saving_note"], task["needs_details"] = LEFT_OUT_NOTE, True
    if budget is not None:   # the planner's pick, then free tasks and the cheapest of the rest while money is left
        left = budget - (planned["spent_inr"] if planned else 0)
        for task in sorted(open_tasks, key=lambda t: (t["cost_inr"], -t["saved_inr"])):
            if task["name"] in chosen:
                task["in_budget"] = True
            elif task["cost_inr"] <= left and task["name"] not in saving:
                task["in_budget"], left = True, left - task["cost_inr"]
            else:
                task["in_budget"] = False
    counted = set().union(*(asset_cve_labels(asset) for asset in assets))
    cvss = {cve: score for cve, score in db.execute(select(CVEIntel.cve_id, CVEIntel.cvss)) if cve in counted}
    # the ONE system order (app.customer.priority): a system's tasks follow its place; habits and other tasks after
    from app.customer.priority import ordered_ids
    place = {asset_id: number for number, asset_id in enumerate(ordered_ids(db, org_id, statuses, assets))}
    open_tasks.sort(key=lambda t: (place.get(t.get("asset_id"), len(place)),
                                   rank(t, max((cvss.get(c) or 0 for c in t["cves"]), default=0.0))))
    open_tasks = chores_after_fixes(open_tasks)
    top = open_tasks[:TODAY]
    result["today"] = len(top)
    result["best_habits"] = best_habits(open_tasks, len(top), left_out) if asset_ale else []
    result["top"] = {"keys": [t["key"] for t in top], "saved": combined_saving(db, org_id, top, model) if asset_ale else 0.0,
                     "pending": any(t.get("saving_pending") for t in top)}
    for task in open_tasks:
        del task["fixes"], task["controls"]
    result["tasks"] = open_tasks
    if budget is not None:
        picked = [t for t in open_tasks if t["in_budget"]]
        result.update(within_budget=len(picked), spent_inr=sum(t["cost_inr"] for t in picked),
                      saved_inr=round(sum(t["saved_inr"] for t in picked), 2))
    return result


def is_chore(task):
    return task["key"].startswith(CHORES)


def chores_after_fixes(tasks):
    """Naman: chores go after real fixes. tasks: already in the shared priority order (system place, then rank).
    "Today" = the top TODAY real fixes (a system's task that is not a chore), filled with chores, then anything else,
    when there are fewer. Then every other real fix, system by system in the same order; only then the chores (those of
    systems that have a real fix first), so no chore stands before another system's "Attacked now" fix; habits last.
    The Action Plan draws one row per system, so a chore sits inside its system's row when that row has a fix."""
    real = [t for t in tasks if t.get("asset_id") and not is_chore(t)]
    chores = [t for t in tasks if t.get("asset_id") and is_chore(t)]
    others = [t for t in tasks if not t.get("asset_id")]
    today = (real + chores + others)[:TODAY]
    picked = {id(t) for t in today}
    fixed_systems = {t["asset_id"] for t in real}
    position = {id(t): number for number, t in enumerate(tasks)}
    rest = [t for t in tasks if id(t) not in picked]
    first = {}
    for number, t in enumerate(tasks):
        first.setdefault(t.get("asset_id"), number)
    rest.sort(key=lambda t: (3 if not t.get("asset_id") else 0 if not is_chore(t) else 1 if t["asset_id"] in fixed_systems else 2,
                             first[t.get("asset_id")], position[id(t)]))
    return today + rest


def first_step(plan):
    """FIX-M2: the Dashboard's "Do this first" card is the Action Plan's first task (they always agree)."""
    return plan["tasks"][0] if plan["tasks"] else None


def quickest_fix(plan):
    """The task with the least work that still saves money (ties: the bigger saving)."""
    useful = [task for task in plan["tasks"] if task["saved_inr"] > 0]
    return min(useful, key=lambda t: (t["hours"], t["cost_inr"], -t["saved_inr"])) if useful else None


def valid_keys(db, org_id):
    return {task["key"] for task in system_tasks(db, org_id)} | {habit_key(k) for k in TASK_HABITS}


def mark(db, org_id, key, done):
    """Tick a task off (done=True) or put it back. Returns an error text or None. Does not commit.
    mark-done-confirm-version: update / upgrade / "find the version" tasks are never ticked off here; they need the new
    version (app.customer.confirm), so the ₹ drops only for a real update."""
    from app.customer.confirm import NEEDS_VERSION, needs_version
    systems = {task["key"]: task for task in system_tasks(db, org_id)}
    if key not in systems and key not in {habit_key(k) for k in TASK_HABITS}:
        return "unknown task"
    if done and needs_version(key):   # mark-done-confirm-version: only the real new version counts (POST …/version)
        return NEEDS_VERSION
    if key in systems and systems[key]["cves"] and not done:   # an old fix-8 tick put back: its weaknesses count again
        asset = db.get(Asset, systems[key]["asset_id"])
        asset.fixed_cves = json.dumps(sorted(asset.fixed_list - set(systems[key]["cves"])))
    marks = dict(done_marks(db, org_id))
    if done:
        marks[key] = utcnow()[:10]
    else:
        marks.pop(key, None)
    write_setting(db, org_id, PREFIX + "done", marks or None)
    if key.startswith(("control:", "habit:")):   # R1-C: the same stored habit answer
        habits.save(db, org_id, {key.split(":", 1)[1]: bool(done)}, sync_actions=False)
    return None


def sync_from_habits(db, org_id, answers):
    """R1-C: habit answers saved {question: yes/no}: tick the matching task off (with today's date) or put it back."""
    marks = dict(done_marks(db, org_id))
    for question, yes in answers.items():
        if question not in TASK_HABITS:
            continue
        key = habit_key(question)
        if yes:
            marks.setdefault(key, utcnow()[:10])
        else:
            marks.pop(key, None)
    if marks != done_marks(db, org_id):
        write_setting(db, org_id, PREFIX + "done", marks or None)
