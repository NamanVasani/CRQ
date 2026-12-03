# V2-P1: Dashboard "Am I safe?" and My Business wizard

## In plain words

**What the task is:** customers (small Indian businesses) should see answers, not our internals. This first part
of "Customer UI v2" replaces the old "Start here" page with a **Dashboard** that answers "Am I safe?", and adds
**My Business**, where an owner describes the business with simple questions instead of software tables.

**What I did:**

- **Dashboard** (`#home`): a big **Low / Medium / High** risk level, one line "Expected loss this year ≈ ₹X",
  and three cards: **Biggest risk**, **Quickest fix** (least work that still saves money, with its time, cost
  and ₹ saved) and **What changed recently** (newest attack alert, change between the last two saved checks,
  newest change to the business list). P50, P95, λ and CVE IDs are not shown. The Getting started list stays.
- **Risk level rule:** compared with turnover if the owner gives a band (below 1% Low, 1-3% Medium, 3%+ High),
  otherwise ₹ bands (below ₹5 lakh Low, ₹5-25 lakh Medium, ₹25 lakh+ High). The rule used is written under the
  level. Details and reasons: [docs/v2_customer_rules.md](../../v2_customer_rules.md).
- **My Business** (`#business`): the list of the business's things (what, software, "if it stopped or leaked":
  Small / Medium / Large / own ₹ / Not sure, with Remove); a **step-by-step wizard** (turnover band, then 8 plain
  questions with pick-lists: WordPress, Shopify, Wix; TallyPrime, Tally.ERP 9, Busy, Marg, Zoho Books, QuickBooks;
  Gmail / Google Workspace, Microsoft 365, Zoho Mail, Rediffmail; Windows; AnyDesk, TeamViewer, Remote Desktop,
  VPN; Razorpay, PayU, Cashfree, Paytm; Google Drive, OneDrive, Dropbox, NAS; MySQL, SQL Server, PostgreSQL),
  each "yes" followed by the cost question; and **Upload a list** (the same CSV import as before). No CPE or
  vendor-matching words appear.
- The old modules are unchanged and grouped under **Expert view** in the menu (P4 hides them behind the
  "Advanced view" switch).
- New API (`app/api/customer.py`, all per organisation, changes need analyst/owner, in the audit log):
  `GET /api/v2/summary`, `GET/PUT /api/v2/profile`, `GET /api/v2/business/questions`, `POST /api/v2/business/wizard`.
  No database change: the turnover band is stored in the existing `risk_settings` table (`profile:turnover_band`).
  No existing API changed.

**Tools used (explained simply):**

- **FastAPI** (Python web framework): the four new `/api/v2/...` addresses the page asks for its answers.
- **SQLAlchemy** (Python library that talks to the database): reads assets, saved checks and the audit log.
- The existing **budget planner** engine: works out how many ₹ a year each fix saves (used for "Quickest fix").
- **Plain JavaScript** (`app/web/static/js/customer.js`): draws the Dashboard and the wizard. Server text is put
  in with `textContent` only, no inline scripts or styles (the strict security rules, CSP, stay on).
- **pytest** (Python test runner) + **Playwright** (a hidden Chrome browser driven by the tests): check the API
  and click through the real page. **ruff**: checks the Python code style.

## Tests

- `tests/test_customer_v2.py` (19 new): risk-level edges with and without turnover, short ₹ words, summary has
  level + one ₹ line + 3 cards and no P50/P95/λ, turnover band per organisation and viewer refused, wizard creates
  assets with software, no guessed version and the right ₹ ranges, never duplicates, bad answers save nothing,
  "Not sure" leaves the cost empty, the action list comes from findings + protections and is reproducible.
- `tests/test_browser.py` (3 new, 4 updated): Dashboard in plain words; the wizard clicked end to end (Back keeps
  answers, Large and own ₹ amount, turnover band shows on the Dashboard, "what changed" shows the wizard);
  upload a list + Remove. Updated: module list (+ My Business), checklist test reads the new ₹ line, the
  "every ₹ figure is explained" test skips the customer modules on purpose (the maths lives in the expert view).
- `tests/test_structure.py` / `tests/test_offline_ui.py`: the new API paths and `customer.js` are listed.

## Screenshots (demo data, made by the tests with `CRQ_EVIDENCE_SHOTS=docs/evidence/V2`)

| What | Screenshot |
|---|---|
| Dashboard | ![Dashboard](V2-P1-dashboard.png) |
| Wizard, last question | ![Wizard](V2-P1-wizard-last-step.png) |
| My Business after the wizard | ![My Business](V2-P1-my-business.png) |

The orange "Degraded" chip is from the test computer, which has no internet.
