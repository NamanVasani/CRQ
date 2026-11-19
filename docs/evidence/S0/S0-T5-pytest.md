# S0-T5 · Set up pytest — evidence

- **Date:** 2026-11-19
- **Done by:** Claude, at the owner's request
- **pytest:** 8.4.2 (from PyPI), listed in `requirements-dev.txt` as `pytest>=8,<9`
- **Changes:**
  - `test_risk.py` and `test_local_port.py` moved to `tests/` with `git mv` (history kept)
  - `pytest.ini`: `testpaths = tests`, `pythonpath = .`, and `norecursedirs` skips `backups`, `.venv*`, `data`, `docs`
  - `tests/test_local_port.py`: path to `run.py` changed to the parent folder
  - `ARCHITECTURE.md`: run/test commands updated

## Checks

| Check | Expected | Actual |
|---|---|---|
| `.venv/bin/python -m pytest -v` from the CRQ folder | 3 passed | 3 passed ✅ |
| pytest pointed at the CRQ folder from another directory | 3 passed | 3 passed ✅ (after adding `norecursedirs`) |

## Problem found and fixed

The first run from another directory failed with 2 collection errors. pytest was also collecting the **old test copies inside `backups/`**, and two test files with the same name confused it. Adding `norecursedirs` stops pytest from ever searching backups or environments.

# Gate G0 — Stage 0 complete

| Check | Result |
|---|---|
| Backup hashes | 0 mismatches ✅ |
| Python | 3.12.16 ✅ |
| `pip check` | no broken requirements ✅ |
| Tests | 3 passed ✅ |
| Databases/backups/envs/secrets in Git | 0 ✅ |
| Ownership note | present ✅ |
| GitHub repo | PRIVATE ✅ |
