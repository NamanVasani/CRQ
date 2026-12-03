# V2-P3: Alerts in plain words, and Reports & Compliance

## In plain words

**What the task is:** alerts an owner understands ("what is happening, what do I do"), a 1-page summary they can
print or send, their progress over time, and an honest view of how ready they are for India's rules.

**What I did:**

- **Alerts** (`#alerts`, now in the customer menu): only this business's alerts (CRQ already matches CISA's
  daily list of weaknesses attackers use against the business's own software). Each alert says, in plain words,
  which program on which thing is under attack and **what to do** ("Update Apache Log4j 2.14.1 today. It is at the
  top of your Action Plan."; for unknown versions: "check which version you have …"). The CVE ID and source are
  under **Details**. E-mail / Telegram set-up is the existing S8-T2 code, on its own card "Where should alerts
  reach you?". The technical KEV table and live events stay on the page, marked for the Advanced view (P4 hides
  them by default). The Dashboard's "What changed recently" also shows the newest alert.
- **Reports & Compliance** (`#reports`, new):
  - **1-page summary for the owner** (`GET /summary`): risk level and ₹ line, biggest risk, habits score, what
    changed, top 5 tasks, progress, readiness bars. "Print / Save as PDF" uses the browser (₹0, no PDF library);
    the test prints it and checks it is exactly **one A4 page**. Example: [V2-P3-owner-summary.pdf](V2-P3-owner-summary.pdf).
  - **Progress over time**: "Save today's check" (the existing snapshot), then a table of saved checks with
    expected loss and the change from the one before.
  - **Compliance readiness** bars for **DPDP Act 2023**, **CERT-In guidelines** (Directions of April 2022: 6-hour
    reporting, 180-day logs, …) and **ISO 27001 basics** (12 Annex A controls), each requirement mapped to one
    Security Habits question; % = requirements met; "What is missing" lists the rest. Always shown with:
    *"Readiness indicator from your own Security Habits answers, not a certification, audit or legal advice."*
- New API: `GET /api/v2/alerts`, `GET /api/v2/reports`, page `GET /summary`. No existing API changed, **no
  database change**. Bars are `<meter>` elements (no inline styles, strict CSP kept); every value on the summary
  page is HTML-escaped (tested with a company name containing `<b>`).
- Clean-up: screenshots from older tests that were saved into this folder by mistake in P2 were removed.

**Tools used (explained simply):**

- **Browser "Print / Save as PDF"**: the browser itself turns the page into a PDF, so no paid or extra PDF library.
  The test uses **Playwright**'s `page.pdf()` (the same Chrome engine) to make the PDF and count its pages.
- **`<meter>`**: a built-in HTML bar that needs no styling code, so the strict security rules (CSP) stay on.
- **FastAPI**, **SQLAlchemy**, **plain JavaScript** (`app/web/static/js/reports.js`), **pytest**, **ruff**: as before.

## Tests

- `tests/test_customer_v2.py` (+5): plain alerts only for this org's software, CVE ID only in Details, Dashboard
  shows the alert; readiness bars start at 0%, move with habits (CERT-In 83% "Mostly ready", 1 missing), carry the
  disclaimer, every mapped item is a real habit question; progress from saved checks (MFA lowers the loss);
  the summary page is plain (no P50/P95/λ/CVE IDs), escaped, has the disclaimer and no inline script/style.
- `tests/test_browser.py` (+2, module list +2): Alerts clicked (Details reveals the CVE ID); Reports: save a
  check, habits move the CERT-In bar 0% → 50%, a second check, open the summary, print → ONE A4 page.

## Screenshots

| What | Screenshot |
|---|---|
| Alerts | ![Alerts](V2-P3-alerts.png) |
| Reports & Compliance | ![Reports](V2-P3-reports-compliance.png) |
| 1-page owner summary | ![Summary](V2-P3-owner-summary.png) |
