# CRQ landing page (S9-T5)

A small static website: `index.html`, `style.css` and two screenshots in `img/` (made from the demo with the
fictional company). No scripts, no fonts or files from the internet. Works on phones, light and dark.

It is **not published yet**. GitHub Pages is free only for **public** repos, and the CRQ code repo stays private,
so the page goes in its own small public repo. **Naman decides and does this.**

## Publish it (about 10 minutes)

1. GitHub → **New repository** → name `crq-site`, **Public**, no README → *Create*.
2. On your Mac, from the CRQ folder:
   ```sh
   cp -R site /tmp/crq-site && cd /tmp/crq-site
   git init -b main && git add . && git commit -m "CRQ landing page"
   git remote add origin https://github.com/NamanVasani/crq-site.git
   git push -u origin main
   ```
   Only these site files go public, never the CRQ code.
3. `crq-site` → **Settings → Pages** → Source: *Deploy from a branch* → Branch `main`, folder `/ (root)` → *Save*.
4. After a minute the page is at **https://namanvasani.github.io/crq-site/**. Open it on your phone.

## Before or after publishing: fill in your parts

- **Demo link** (after S9-T3): in `index.html`, set the `href` of `id="demo-link"` to your demo address, and replace
  the text of `id="demo-status"` with a link to it.
- **Video** (you record it, about 2 minutes: log in → dashboard → a finding "in plain words" → planner → report).
  Upload it to YouTube as *Unlisted* or *Public* and replace "A 2-minute video tour is coming soon." with a link to it.
  (A link, not an embedded player, keeps the page free of outside scripts.)
- **Install section:** once you decide to make the code public (S9-T6), add the `git clone` line and a link to the repo.
- **Contact:** replace "get in touch" with your e-mail or LinkedIn.

Then copy the changed files to `crq-site` again, commit and push. Put the page link in
`docs/evidence/S9/S9-T5-landing.md`.
