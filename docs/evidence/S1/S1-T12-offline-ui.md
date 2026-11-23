# S1-T12 evidence: works without internet, plus the new layout and theme

**Date:** 23 November 2026 · **Branch:** `s1-t12-offline-ui` · **PR:** #13

## What changed

| File | Change |
|---|---|
| `app/web/static/vendor/chart.umd.js`, `chart.js-LICENSE.md` | Chart.js **4.4.7** (the version the page already used) and its MIT licence, taken from the official npm registry package `chart.js-4.4.7.tgz`. Its published integrity hash matched the download exactly (`sha512-pwkcKfdz…uHWuw==`). Local file SHA-256: `2812cb88…b632cb`. |
| `app/web/static/css/crq.css` (new) | Hand-written theme replacing the Tailwind CDN: light by default, dark automatically; no flashing animations; motion off under "reduce motion" |
| `app/web/static/js/dashboard.js` (new) | Page logic moved out of the HTML and rewritten; server text inserted with `textContent` only |
| `app/web/index.html` | New layout (Naman asked for a proper layout and theme): top bar with demo badge and status; threat-data strip; 4 key figures (company ALE, bad year P95, typical year P50, highest-risk asset); trend chart; **company loss exceedance curve** (from S1-T7); asset table with CVE details (KEV, EPSS, CVSS + version), tier and internet exposure; alerts panel. Loads only `/static/...` files. |
| `app/main.py` | Serves `app/web/static` at `/static` |
| `tests/test_offline_ui.py`, `tests/test_demo_isolation.py` | 5 offline tests; the demo-label test also reads `dashboard.js` |
| Docs | `ARCHITECTURE.md` (Frontend section rewritten; CDN limitation removed), `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` |

## Checks

| Check | Result |
|---|---|
| Full suite | **73 passed** |
| `-k offline` | 5 passed: no `http(s)://` address in the page, CSS or JS; every `/static` file exists; Chart.js is 4.4.7 with its licence; `/static` is served; no flashing animations |
| Real browser (headless Chromium via Playwright), **every request outside CRQ blocked**, real mode, light theme | Page, CSS, JS and Chart.js all loaded from CRQ; **0 outside requests, 0 browser errors**; 11 assets, 4 key figures, both charts drawn |
| Same, demo mode, dark theme, after 35 s | Demo badge shown; 4 alerts; trend chart with 20 points; 0 outside requests, 0 errors |
| Widths 1360 px and 1100 px | Table fits without sideways scrolling; page never wider than the screen |
| Phone width 390 px | Everything stacks in one column; the page is not wider than the screen; the table scrolls sideways inside its own card |
| Honest status seen live | During one run NVD's free rate limit (about 5 requests per 30 s without a key) made the NVD refresh partly fail; the page said so ("last refresh partly failed") and the top bar said "Degraded" |

Two layout problems found in the screenshots and fixed before the PR: the trend chart looked empty with only
one point (dots are now drawn when there are few points), and the asset table was too wide (tier and
internet exposure moved under the asset name).

Screenshots: `img/S1-T12-real-light.png`, `img/S1-T12-demo-dark.png`, `img/S1-T12-phone.png`.

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| npm registry + `integrity` hash | The official store for JavaScript packages; each version publishes a SHA-512 fingerprint | Downloaded Chart.js 4.4.7 and proved the file is genuine |
| openssl, shasum | Fingerprint tools | Checked the download against the published hash; recorded the local file's hash |
| CSS custom properties + `prefers-color-scheme` | Named colours that switch automatically when the computer is in dark mode | Light and dark theme from one stylesheet |
| Chart.js | Free (MIT) charting library | Trend chart and company loss curve |
| FastAPI `StaticFiles` | Serves a folder of files | `/static` for CSS, JS and Chart.js |
| **Playwright** + headless Chromium *(new, scratch only)* | Free browser-automation tool; runs a real browser without a window | Loaded the page with all outside requests blocked, collected errors, took screenshots at 3 widths. Installed in a scratch environment, not part of CRQ |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #13, check, merge |
