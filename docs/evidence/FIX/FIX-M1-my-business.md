# FIX-M1: My Business works, software dropdowns

What we did: ran CRQ on a random port twice — once with an empty database (signed up as a new business) and
once with the demo database (`CRQ_SEED_DEMO=on`) — and used My Business like an owner in a hidden browser, on a
desktop (1280 px) and a phone (390 px). Every problem we found is listed below with what we changed.
The "Upload a list" card was left alone (another task, CSV-1, is fixing it).

## Problems found (before)

| # | Problem | Screenshot |
|---|---------|-----------|
| 1 | "Software" and "Version" were plain empty boxes. You had to know the exact name and version; nothing helped you pick. No company (vendor) box, so the list showed "Workspace", "365", "Payment Gateway". | FIX-M1-before-add-manually.png |
| 2 | "Type" had only 6 choices (no payments, network/firewall, NAS, phone, accounting, remote access). There was no way to say how important a system is, and no "Low". | FIX-M1-before-add-manually.png |
| 3 | The help box was long (two paragraphs) and repeated the tab names. | FIX-M1-before-add-manually.png |
| 4 | A "Download as CSV" link sat in the list header: extra clutter for an owner. | FIX-M1-before-add-manually.png |
| 5 | Empty list: a grey sentence only, with no button to start. Table headings were shown above an empty table. | FIX-M1-before-add-manually.png |
| 6 | Phone 390 px: the page was wider than the screen; the Version and Status columns were cut off on every card. | FIX-M1-before-phone-list.png |
| 7 | Save gave no "Saving…" feedback; buttons could be pressed twice; a stuck network call could hang forever. After Save the page jumped back to the questions tab. | — |
| 8 | Delete: no "Deleting…" feedback, and a failed delete always said "your role may only look" even when the real cause was the network. | — |
| 9 | Edit: the form opened at the top of the page while you were looking at the list (on a long list nothing seemed to happen). Old types such as "payment gateway" appeared as odd lower-case extra choices. | FIX-M1-before-edit.png |
| 10 | Loss column for your own ₹ figure showed just "about ₹72,800" with no word, unlike Small/Medium/Large. | FIX-M1-before-phone-list.png |
| 11 | Simple questions: the turnover showed as "20000000" (no commas) and a long technical hint; "Add to my business" gave no saving feedback. | FIX-M1-before-questions.png |
| 12 | Saving a second system with the same name showed a technical message ("an asset named … already exists"). | — |

## Fixed (after)

1. **Company → Software → Version dropdowns** (type to search). The list is a new offline file,
   `app/web/static/catalog/software-catalog.json`: 222 products common in Indian small businesses (Windows 7–11 and
   Server, macOS, Ubuntu, CentOS, Android, iOS, Microsoft 365/Office/Outlook, Gmail/Google Workspace, Zoho,
   TallyPrime, Tally.ERP 9, Busy, Marg, ERPNext, Odoo, SAP B1, WordPress, Drupal, Joomla, Magento, Moodle,
   Nextcloud, GitLab, Jenkins, Grafana, Zabbix, phpMyAdmin, Apache, Nginx, IIS, Tomcat, Node.js, PHP, Java,
   MySQL, PostgreSQL, MongoDB, Redis, AnyDesk, TeamViewer, FortiOS, Sophos, SonicWall, Cisco, MikroTik, TP-Link,
   Synology, QNAP, Quick Heal, K7, Razorpay, Paytm, WhatsApp Business, Zoom, Chrome, Firefox, 7-Zip, WinRAR,
   "Clinic/Hospital software (custom)" and more). Each product carries its NVD name (when one exists), its main
   versions and a "managed by provider" flag for online services. Picking a company narrows the software list;
   picking a software fills the company and the kind of system, and shows its versions plus "I don't know".
   "Other / not in list" and free typing always work. One short line says what CRQ can do with the choice
   ("CRQ checks this for known problems" / "Managed by provider" / "Not in our list"). New products were added to
   the name matcher (`app/intel/aliases.json`) so what the dropdown saves is exactly what the weakness check
   understands (a test checks every one).
2. **Kind of system** has 13 plain choices. **How important is it?** has Low / Medium / High / Critical
   ("Low" is new: it counts half as often as Medium in the risk sum).
3. Help box cut to one line each.
4. "Download list" now sits in a small "⋯" menu (hidden while the list is empty).
5. Empty list: "Nothing here yet." and one button, **Add your first system**, which opens the form.
6. Phone: nothing is wider than the screen; status sits on its own line in each card.
7. Save: the button says "Saving…", both buttons are locked, then "Added Office website ✓ It is in your list
   below." Every call gives up after 20 seconds with "Could not reach CRQ. Check your internet connection…".
8. Delete: confirm, then "Deleting…", then "Office website deleted ✓"; real error words when it fails.
9. Edit scrolls to the form, fills the same dropdowns, and old types show as the matching choice.
10. Own ₹ figure shows "Your amount · about ₹X".
11. Questions: turnover shown as 2,00,00,000, one-line hint, "Saving…" on finish, "Added ✓ …".
12. Same name: "You already have a system called … Pick another name, or Edit that one."

Screenshots: FIX-M1-after-empty.png, FIX-M1-after-dropdowns.png, FIX-M1-after-saved.png,
FIX-M1-after-phone-list.png, FIX-M1-after-phone-edit.png.

## Tests

`tests/test_fix_m1.py`: catalog sanity (size, fields, must-have products, every product resolves to the same NVD
name and managed flag in the matcher, "low" importance); in a browser: empty state → pick WordPress 6.4 → saved
with the right product and a real status → "Other / not in list" with free text → Edit with the same dropdowns →
Download in the menu → Delete → empty again; phone 390 px with nothing cut off. `tests/test_ui_w1.py` updated for
the new labels.

## Not changed here

- The "Upload a list" card (task CSV-1).
- The left menu/header (task FIX-M3) and the Dashboard (FIX-M2).
- Delete still uses the browser's own "OK / Cancel" box: clear and works on phones.
