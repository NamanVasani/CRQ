# UX-T1: the dashboard split into modules, with plain-language help

**Why:** the dashboard was one long page of cards, hard to follow for a beginner. It is now split into modules,
one shown at a time, each opening with a *What is this? / What should I do here?* box.

**What changed (no feature removed, no backend change):**

- A left menu (a scrollable row at the top on phones) with 9 modules + Glossary: Start here, My assets,
  Weaknesses found, Money at risk, My protections, Plan & budget, History & reports, Alerts, Team & security.
- The address keeps the module (`#money`); old card addresses (`#security`) open the module that holds the card.
- **Start here**: what CRQ does, the ₹ summary (expected loss per year, 1-in-20 bad year, top 3 risks; every ₹ is
  clickable) and a **Getting started** checklist that ticks itself from real data (assets, protections answered,
  snapshot saved, 2FA on, an alert channel set up).
- Technical words have an ⓘ (hover = one-line meaning, click = Glossary entry). 27 Glossary words.
- Plain labels: "1-in-20 bad year (P95)", "Typical year (median, P50)", "Expected loss per year (ALE)", …
- Empty states say what to do next ("No snapshots yet → click "Save a snapshot now" above …").
- Keyboard: a "Skip to content" link, a visible focus ring everywhere, and focus moves to the new module's heading.
- New file: `app/web/static/js/modules.js`. Everything is still served by CRQ itself (no CDN).

**Tests** (`tests/test_browser.py`): every module opens, has its help box and content; refresh keeps the module;
ⓘ opens the Glossary; the checklist ticks after saving a snapshot and answering a protection; at 390 px nothing
scrolls sideways and Tab + Enter opens a module. The "every ₹ figure is clickable" test now visits every module.

Screenshots (demo data, made by the tests with `CRQ_EVIDENCE_SHOTS=docs/evidence/UX`; the orange "partial"
lines are from the test computer, which has no internet):

| Module | Screenshot |
|---|---|
| Start here | ![Start here](UX-T1-home.png) |
| Start here on a phone (390 px) | ![phone](UX-T1-phone-home.png) |
| My assets | ![My assets](UX-T1-assets.png) |
| Weaknesses found | ![Weaknesses found](UX-T1-weaknesses.png) |
| Money at risk | ![Money at risk](UX-T1-money.png) |
| My protections | ![My protections](UX-T1-protections.png) |
| Plan & budget | ![Plan & budget](UX-T1-plan.png) |
| History & reports | ![History & reports](UX-T1-history.png) |
| Alerts | ![Alerts](UX-T1-alerts.png) |
| Team & security | ![Team & security](UX-T1-team.png) |
| Glossary | ![Glossary](UX-T1-glossary.png) |
