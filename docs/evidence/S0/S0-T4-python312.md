# S0-T4 · Upgrade to Python 3.12 — evidence

- **Date:** 2026-11-19
- **Done by:** Claude, at the owner's request
- **Python:** 3.9.6 → **3.12.16** (Homebrew `python@3.12`)
- **Old environment:** kept as `.venv-py39-legacy` (git-ignored). Delete it after Stage 1.
- **Start command unchanged:** `.venv/bin/python run.py` on 127.0.0.1:8002
- **Locked versions:** `requirements-lock.txt` (22 packages, e.g. fastapi 0.165.0, numpy 2.5.5, SQLAlchemy 2.1.9, uvicorn 0.54.0)

## Checks

| Check | Expected | Actual |
|---|---|---|
| `.venv/bin/python --version` | 3.12.x | 3.12.16 ✅ |
| `pip check` | no broken requirements | none ✅ |
| `test_risk.py` | passed | passed ✅ |
| `test_local_port` | OK | OK ✅ |
| App: `GET /` | 200 | 200 ✅ |
| App: `GET /api/dashboard` | 11 assets | 11 ✅ |
| Errors in app log | none | none ✅ |

## Roll back if ever needed

```sh
rm -rf .venv && mv .venv-py39-legacy .venv
```
