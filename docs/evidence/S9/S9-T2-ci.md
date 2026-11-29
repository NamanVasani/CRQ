# S9-T2 evidence: GitHub Actions CI

**Date:** 29 November 2026 · **Branch:** `s9-t2-ci` · **PR:** #71

## What was built

- **`.github/workflows/ci.yml`**, three jobs, each only after the previous one passed:
  1. **lint**: `ruff check` (free, open source; rules in `ruff.toml`: Python syntax errors and Pyflakes:
     unused imports, undefined names, broken f-strings). The 11 existing findings were fixed (unused imports,
     two f-strings without values); generated notebooks are skipped.
  2. **test**: installs CRQ with the locked versions, installs Chromium for the browser tests, runs **all** tests;
     the job **fails if even one test is skipped** (a missing browser can't hide).
  3. **docker**: builds the image, starts it (no port published, read-only, no capabilities) and waits until Docker's
     health check says **healthy** and the user is **not root**.
     **Only on main** (after a merge) it logs in to GitHub Container Registry with the built-in `GITHUB_TOKEN`
     and publishes `ghcr.io/namanvasani/crq:latest` + `:sha-<commit>`. The repo is private, so the image is **private**.
- **When it runs:** pull requests to main and pushes to main. Pushing to a branch alone does **not** run it (its PR
  does), so nothing runs twice; a newer push cancels the older run.
- **Saving minutes:** pip download cache, Chromium cache (keyed by the Playwright version), Docker layer cache.
- **Secrets:** none. Only `GITHUB_TOKEN` (made by GitHub for each run, expires when the run ends). Default permission
  is read-only; only the docker job may write packages. Checkouts don't keep the token on disk.
- **README.md** (new) with the CI badge. In a private repo the badge is visible only to people with access.
- **`tests/test_ci.py`** (9): triggers, order, browser + "none skipped", caches, health check, publish only from main
  with only `GITHUB_TOKEN`, minimal permissions, nothing made public, badge in README.

## First run on the pull request: green

Run https://github.com/NamanVasani/CRQ/actions/runs/46267385683

| Job | Result | Time | Detail |
|---|---|---|---|
| lint | ✅ pass | 16 s | `All checks passed!` |
| test | ✅ pass | 5 min 8 s | **606 passed** in 3 min 18 s, 0 skipped (browser cache was empty: first run) |
| docker | ✅ pass | 1 min 3 s | `health: healthy`, `uid=10001(crq)`; not published (pull request) |

About **6.5 minutes per run**. Private repos get 2,000 free minutes a month, so about 300 runs: plenty.
Later runs are faster (the browser comes from the cache).

## After the merge: the run on main published the image, privately

Run https://github.com/NamanVasani/CRQ/actions/runs/46268620512: lint ✅ 10 s · test ✅ 4 min 24 s · docker ✅ 1 min 9 s.

```
pushing manifest for ghcr.io/namanvasani/crq:latest@sha256:3f38a8c0…
tags: ghcr.io/namanvasani/crq:latest, ghcr.io/namanvasani/crq:sha-78bb7d2b…
anonymous pull token  → {"code":"UNAUTHORIZED","message":"authentication required"}
anonymous manifest    → HTTP 403            ← private: strangers can't download it
```

## Your check (waiting for Naman)

Open PR #71 → **Checks** tab: lint, test and docker are green. After the merge, the run on main also publishes the
private image: GitHub → your profile → **Packages** → `crq` shows **Private**. Keep it private until you decide to
open the code (S9-T6).
