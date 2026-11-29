# CRQ: Cyber Risk Quantification in ₹

[![CI](https://github.com/NamanVasani/CRQ/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/NamanVasani/CRQ/actions/workflows/ci.yml)

CRQ shows small and mid-size Indian businesses their **cyber risk in rupees** and **what to fix first within their
budget**. It turns a company's software list and public threat data (CISA KEV, FIRST EPSS, NVD) into explainable
figures: expected loss per year, a bad year and a typical year, per asset and for the whole company.

It runs on **your own computer**. The optional AI explanations use a **local** model (Ollama); nothing is sent to an
outside AI service. CRQ advises only: it never scans, attacks or changes anyone's systems.

![The CRQ dashboard with the made-up demo company](site/img/dashboard.png)

## What it does

- **Inventory** of assets and software versions (form, CSV import or a simple questionnaire); "unknown" is never treated as safe.
- **Findings**: which known weaknesses (CVEs) affect your software, with KEV, EPSS, CVSS and CRQ's own ML model.
- **₹ risk**: 10,000 simulated years per asset; every number has an *Explain this number* breakdown.
- **Budget planner**, protections (controls), non-software scenarios and a tornado chart of the guesses that matter most.
- **Report** (print to PDF), CSV/JSON exports, frozen snapshots you can compare, and an audit log.
- **Alerts** when attackers start using a weakness that affects you (screen, e-mail, Telegram).
- **Plain-words explanations** in English, Hindi or Gujarati, with every number checked.
- **Teams**: organisations, roles (owner / analyst / viewer), invites, two-factor log-in, backups with restore drills.

## Start it

**With Docker (one command):**

```sh
docker compose up --build          # then open http://127.0.0.1:8002
```

**With Python 3.12:**

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -c requirements-lock.txt
.venv/bin/python run.py            # then open http://127.0.0.1:8002
```

The first account you create becomes the owner. Full steps, settings and troubleshooting: **[docs/INSTALL.md](docs/INSTALL.md)**.

## Documentation

| Document | For |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | installing, settings (`.env`), backups, troubleshooting |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | using CRQ, screen by screen |
| [docs/methodology.md](docs/methodology.md) | how the ₹ numbers are calculated, and their limits |
| [ml/models/model_card.md](ml/models/model_card.md) | the machine-learning model: data, results, limits |
| [SECURITY.md](SECURITY.md) | security notes and how to report a problem |
| [docs/deploy/ORACLE_DEMO.md](docs/deploy/ORACLE_DEMO.md) | putting a public demo online (demo data only) |
| [ARCHITECTURE.md](ARCHITECTURE.md) · [PRODUCT_PLAN.md](PRODUCT_PLAN.md) | how it is built · where it is going |

## Quality checks

Every pull request runs **lint, all tests (with a real browser) and a Docker build** in GitHub Actions (the badge
above). To run the tests yourself:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt -c requirements-lock.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q
```

## License

No license has been chosen yet, so all rights are reserved. The options are explained in
[docs/LICENSE_CHOICES.md](docs/LICENSE_CHOICES.md). Third-party parts keep their own licenses
(e.g. Chart.js, MIT: `app/web/static/vendor/chart.js-LICENSE.md`).
