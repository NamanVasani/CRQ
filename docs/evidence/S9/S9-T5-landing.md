# S9-T5 evidence: landing page

**Date:** 29 November 2026 · **Branch:** `s9-t5-landing`

## Live link

⏳ **Waiting for Naman**: create the public `crq-site` repo and switch on GitHub Pages (steps in
[`site/README.md`](../../../site/README.md)). Put the link here: `https://namanvasani.github.io/crq-site/`

## What was built

- **`site/`**: `index.html`, `style.css`, `img/dashboard.png`, `img/login.png`. Plain static files: **no scripts,
  no fonts or files from the internet**, light and dark, made for phones.
- **Content, in the order a visitor reads it:** the headline "Your cyber risk, in ₹, not in colours" + one sentence
  (the first 10 seconds) → a dashboard screenshot → how it works in 4 steps → 4 reasons (explainable, private by
  default, honest about unknowns, built for small teams) → try the demo → install commands.
- **Screenshots** were taken from the real public-demo set-up (S9-T3) with the **fictional** company; the log-in
  screenshot shows only the public demo log-in.
- **`site/README.md`**: how to publish it in a separate **public** repo with GitHub Pages (the CRQ code stays private),
  and where to fill in the demo link, the video link and contact details.
- **Not published.** Nothing was made public.

## Check in a real browser (Chromium)

| Size | Result |
|---|---|
| phone 390 px, light | page width 390 px (no sideways scrolling), images loaded |
| desktop 1280 px, dark | page width 1280 px, images loaded |
| requests to anything but the local files | **none** |

## Tests

`tests/test_site.py` (6): files exist; nothing from the internet (every `src`/`href` is a local file or `#anchor`, no
`url()` / `@import` in CSS, no scripts); images have alt text and sizes; phone and dark mode; no e-mail addresses,
secrets or real-data names; `site/` stays out of the Docker image.

## Your part (waiting for Naman)

1. Record the 2-minute video (log in → dashboard → "Explain this number" → a finding "in plain words" → budget
   planner → report), upload it to YouTube and add the link.
2. Add the demo link (after S9-T3) and your contact.
3. Publish: `site/README.md` steps 1–4. Open it on your phone and put the link above.

**Understand it:** in 10 seconds a visitor should know *what it is* (cyber risk in ₹), *who it's for* (small Indian
businesses) and *what to do next* (try the demo).
