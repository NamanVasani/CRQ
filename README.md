# CRQ: Cyber Risk Quantification in ₹

[![CI](https://github.com/NamanVasani/CRQ/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/NamanVasani/CRQ/actions/workflows/ci.yml)

CRQ turns a company's software list and public threat data (CISA KEV, FIRST EPSS, NVD) into
**explainable rupee figures**: expected loss per year and a bad-year loss, per asset and in total.
It runs on your own computer; the AI explanations use a local model (Ollama), never an outside service.

## Start it

**On your computer (Python 3.12):**

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -c requirements-lock.txt
.venv/bin/python run.py            # open http://127.0.0.1:8002
```

**With Docker (one command):**

```sh
docker compose up --build          # open http://127.0.0.1:8002
```

The first account you create becomes the owner. Your data stays on your computer
(in `evergreen.db`, or in the `crq-data` Docker volume).

## Checks

Every pull request runs lint, all tests (with a real browser) and a Docker build in GitHub Actions
(the badge above). To run the tests yourself:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q
```

## Learn more

- [PRODUCT_PLAN.md](PRODUCT_PLAN.md): what CRQ is becoming, stage by stage
- [ARCHITECTURE.md](ARCHITECTURE.md): how the parts fit together
- [docs/methodology.md](docs/methodology.md): how the ₹ numbers are calculated
- [ml/models/model_card.md](ml/models/model_card.md): the machine-learning model card
