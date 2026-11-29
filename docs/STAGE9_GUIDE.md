# Stage 9 guide: packaging, CI and public demo

**Goal:** anyone can **install CRQ with one command** or **try it online**.
**Time:** about 2–3 weeks at 20 hours a week.
**Starts after:** Gate G8 (alerts and AI explanations).

## Why this stage matters

So far CRQ runs on your Mac. A product must be easy for **other people** to get:
- **Docker:** one command installs everything, on any computer,
- **CI (GitHub Actions):** every change is tested automatically, with a green badge,
- **a public demo:** recruiters and customers click a link and play (fake data only),
- **a landing page and good docs:** people understand CRQ in 2 minutes.

> **Analogy:** a recipe only you can cook vs. a packaged meal with instructions on the box.
> Stage 9 puts CRQ in the box.

## Before this stage: a decision for you

The repo is **private** today. Two things to know:
- A **public demo website** is fine with a private repo (visitors see the app, not the code).
- A **public Docker image contains the Python source code**, so publishing the image = publishing the code.
  So the image stays **private** until you decide to make the code public.

You'll decide whether to make the **code** public (good for your CV) and which **license** to use. Claude will explain the options in S9-T6.

## How we work in this stage

Same as before. Some steps need **your** accounts (Oracle Cloud, Sentry). Claude guides; you click and sign up.
**One task = one branch → one PR → check → merge → next task.** Short report after every task.

## Golden rules for this stage

1. **The public demo uses demo data only.** Never real customer data.
2. **Still ₹0:** free plans only (GitHub Actions, Oracle Always Free, Sentry free, GitHub Pages).
3. **No secrets in images or logs.** Sentry gets no personal data.
4. **Port 8002 stays** inside Docker too.
5. **Docs are tested by a real person:** a friend installs CRQ from the docs alone.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S9-T1 | Dockerfile and docker-compose | Claude builds · you check | ✅ built (⏳ your `docker compose up` check) |
| S9-T2 | GitHub Actions CI + image publish | Claude builds · you check | ✅ built, CI green (⏳ your check; image stays private) |
| S9-T3 | Public demo on Oracle Always Free | Claude guides · **you sign up** | ✅ demo mode, HTTPS set-up, nightly reset and guide built (⏳ your Oracle sign-up + deploy: `docs/deploy/ORACLE_DEMO.md`) |
| S9-T4 | Sentry error reporting | Claude builds · **you sign up** | ✅ built, off until you add `SENTRY_DSN` (⏳ your Sentry sign-up + test error) |
| S9-T5 | Landing page (GitHub Pages) + video | Together | ✅ page built in `site/` (⏳ you: public `crq-site` repo + Pages, the video, the demo link) |
| S9-T6 | Docs polish + license | Claude writes · **you decide license** | ✅ docs written + license options explained (⏳ your license choice + the friend test) |

**Claude's part is done (PRs #70–#75). What waits for you, in order:**
1. **Docker check:** stop your normal CRQ, `colima start`, `docker compose up --build`, open http://127.0.0.1:8002 (S9-T1).
2. **CI check:** open a merged PR's *Checks* tab, and GitHub → Packages → `crq` shows **Private** (S9-T2).
3. **Sentry:** free sign-up, `SENTRY_DSN` in `.env`, `pip install -r requirements.txt -c requirements-lock.txt`, `python -m app.monitoring --test` (S9-T4).
4. **License decision:** read `docs/LICENSE_CHOICES.md` and tell Claude (S9-T6).
5. **Public demo:** Oracle Always Free + DuckDNS, `docs/deploy/ORACLE_DEMO.md` (S9-T3).
6. **Landing page:** record the 2-minute video, add the demo link, publish `site/` as the public `crq-site` repo (S9-T5).
7. **Friend test:** a friend installs CRQ from `README.md` alone and fills in `docs/evidence/S9/S9-T6-docs.md`.

## New words in this stage

| Word | Meaning |
|---|---|
| **Docker / container** | A sealed box with the app and everything it needs, which runs the same everywhere |
| **Image** | The packed box file; **docker-compose** starts it with settings |
| **Volume** | A folder outside the box where the database is kept safe |
| **Non-root user** | The app runs without admin power, so a bug can't take over the machine |
| **CI** | Continuous Integration: tests run automatically on every push |
| **GitHub Actions** | GitHub's free CI service |
| **Registry (GHCR)** | Where images are stored for others to download |
| **Oracle Always Free** | A free-forever small cloud server |
| **HTTPS** | The secure padlock in the browser |
| **Sentry** | A service that reports crashes so you can fix them |
| **GitHub Pages** | Free website hosting from a GitHub repo |
| **License** | The legal rules for how others may use your code |

---

## S9-T1 · Dockerfile and docker-compose

**What and why.** Package CRQ: port 8002, a data volume, a health check (`/health/ready` from Stage 1) and a non-root user.

**Careful:** `run.py` listens on `127.0.0.1`, which inside a container means "only inside this box", so nothing could reach it. In Docker, the app listens on all addresses **inside** the container, and docker-compose publishes it on your Mac as `127.0.0.1:8002` only. Locally nothing changes: `.venv/bin/python run.py` stays exactly as it is.

**Your check** (first stop your normal CRQ with Ctrl+C: only one program can use port 8002)
```sh
colima start             # starts Docker on your Mac (Colima is already installed)
docker compose up --build   # open http://127.0.0.1:8002 (a fresh, empty database in the volume)
```

**Understand it**
- Why keep the database in a volume, outside the container?

**Evidence:** `docs/evidence/S9/S9-T1-docker.md`

---

## S9-T2 · GitHub Actions CI

**What and why.** On every push: lint, run all tests, build the Docker image, and publish it to GitHub Container Registry (**private** until you decide to open the code; see the decision above). A green badge goes in the README. Private repos get about 2,000 free GitHub Actions minutes a month, which is plenty for CRQ.

**Your check:** open the PR's "Checks" tab and see everything green.

**Understand it**
- Why let a robot run tests instead of trusting "it worked on my Mac"?

**Evidence:** `docs/evidence/S9/S9-T2-ci.md`

---

## S9-T3 · Public demo

**Note:** Oracle's sign-up asks for a card **only to verify you**; Always Free resources cost ₹0. Only create resources marked "Always Free".

**What and why.** A server on Oracle Always Free runs CRQ in **demo mode only**, with free HTTPS, and resets every night so visitors can't break it permanently.

**Your check:** open the demo link on your phone; next morning it's reset.

**Understand it**
- Why does the demo reset every night?

**Evidence:** `docs/evidence/S9/S9-T3-demo.md` (link)

---

## S9-T4 · Sentry error reporting

**What and why.** Crashes are reported to Sentry (free plan) so you hear about bugs before users complain. No personal data is sent.

**Your check:** a test error appears in your Sentry dashboard.

**Understand it**
- Why must personal data be scrubbed before sending errors?

**Evidence:** `docs/evidence/S9/S9-T4-sentry.md`

---

## S9-T5 · Landing page

**Note:** GitHub Pages is free only for **public** repos. So the landing page lives in its own small **public** repo (e.g. `NamanVasani/crq-site`), and the CRQ code stays private.

**What and why.** A simple website on GitHub Pages: what CRQ does, screenshots, demo link, install command and a 2-minute video (you record it).

**Your check:** the page is live and works on a phone.

**Understand it**
- What should a visitor understand in the first 10 seconds?

**Evidence:** `docs/evidence/S9/S9-T5-landing.md` (link)

---

## S9-T6 · Docs polish and license

**What and why.** README, user guide, methodology, model card and security notes, all up to date. You choose a license (Claude explains MIT vs AGPL vs "source-available" in plain words). Final test: **a friend installs and uses CRQ from the docs alone.**

**Your check:** your friend succeeds without asking you anything. (If the code is still private, first give the friend read access on GitHub.)

**Understand it**
- What does a license protect, and what does it allow?

**Evidence:** `docs/evidence/S9/S9-T6-docs.md` (friend's notes)

---

## Gate G9: Stage 9 is complete when ALL are true

- [ ] A clean install works with `docker compose up`
- [ ] CI is green on main, and the image visibility matches your public/private decision
- [ ] The public demo is live and resets nightly (demo data only)
- [ ] Sentry receives errors, with no personal data
- [ ] The landing page and docs are complete; a friend installed CRQ alone
- [ ] Still ₹0 spent

Say **"Stage 9 done, please verify"**.

## What you can say in interviews after Stage 9

- "I containerised the app with a non-root user, health checks and persistent volumes, and published images through GitHub Actions CI."
- "I run a public, self-resetting demo on a free cloud tier, with error monitoring."
