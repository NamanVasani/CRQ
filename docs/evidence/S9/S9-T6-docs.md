# S9-T6 evidence: docs polish and license choice

**Date:** 29 November 2026 · **Branch:** `s9-t6-docs`

## What was written

| File | What |
|---|---|
| `README.md` | what CRQ is, a screenshot, features, both ways to start, a table of all docs, quality checks, license status |
| `docs/INSTALL.md` | Docker or Python (macOS, Linux, Windows), first start, optional extras, **every setting CRQ reads** with its default, backups, tests, troubleshooting |
| `docs/USER_GUIDE.md` | using CRQ screen by screen: inventory, dashboard, findings, planner, report and exports, alerts, people and security, glossary |
| `SECURITY.md` | how to report a problem, what CRQ does (log-in, 2FA, sessions, CSRF, isolation, audit, local AI, Sentry scrubbing, Docker, demo), what the user must do, known limits |
| `docs/LICENSE_CHOICES.md` | MIT vs AGPL-3.0 vs source-available in plain words, a comparison table, questions to decide, next steps |
| `ARCHITECTURE.md` | a "read this first" note (it describes the original demo) and a new section 9 on Stage 9 packaging |

Methodology (`docs/methodology.md`) and the model card (`ml/models/model_card.md`) were already complete; the model
card's summary is marked to be written by Naman in his own words (⏳), so it was left for him.

## Tests

`tests/test_docs.py` (6): docs exist; every local link works; **every setting the code reads is explained in
`docs/INSTALL.md`** (so the docs can't silently fall behind the code); the fixed port and start commands; the README's
badge, license status and doc index; no secret values in the docs.

## License: waiting for Naman's decision

No license file was added: until you choose, all rights are reserved (the safest default for a private repo).
Read `docs/LICENSE_CHOICES.md` and tell Claude your choice; the `LICENSE` file then comes in its own PR.

## Friend test: waiting for Naman

Give a friend read access to the repo (GitHub → Settings → Collaborators), send them only the link to `README.md`, and
don't help. Ask them to write notes here:

| Question | Friend's answer |
|---|---|
| Computer and system (Mac / Windows / Linux) | |
| Which way (Docker / Python) | |
| Time from clone to dashboard | |
| Where did you get stuck or unsure? | |
| Did you create an account and see the ₹ numbers? | |
| Could you import or add one asset of your own? | |
| Could you make the report PDF? | |
| What was confusing in the docs? | |

**Understand it:** a license decides what others may do with your code: use it, change it, sell it, host it, and
whether they must share their changes. It protects your rights as the author while allowing what you choose.
