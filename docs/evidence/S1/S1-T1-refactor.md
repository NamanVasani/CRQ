# S1-T1 · Split `main.py` into an `app/` package — evidence

- **Date:** 2026-11-22 · **Branch:** `s1-t1-refactor` · **Done by:** Claude
- **Goal:** change the structure only. Behaviour must stay identical; known bugs stay until their own tasks.

## New layout

`main.py` (2 lines, kept for `run.py`) → `app/main.py`, `config.py`, `state.py`, `clock.py`, `db/{models,session,seed}.py`, `intel/feeds.py`, `risk/engine.py`, `services/assessment.py`, `demo/simulation.py`, `api/{routes,live}.py`, `web/index.html` (moved with `git mv`).

## How "no behaviour change" was proven

1. **Code comparison (Python AST).** All 30 functions, classes and `EVENT_TEMPLATES` from the old `main.py` were compared with their new copies: **28/30 identical**. The 2 intended differences:
   - `lifespan` calls `live.live_feed_loop()` (same function, imported from its new module)
   - `dashboard` serves `WEB_DIR / "index.html"` (the page's new location)
2. **Behaviour snapshot, before vs after.** This ran on a temporary DB copy with the network blocked, and covered: risk results for all 11 assets (×1.0 and ×1.3 multipliers), PERT samples, the seed-42 session plan, the state after applying the first 15 drift/event steps (numbers, curves, event IDs/texts, intel), dashboard field shape, values and asset order. **All identical.**
   - The snapshot's `routes` entry differed (8 → 6). Investigation showed this was a measurement artefact: newer FastAPI groups routes added with `include_router`, so a plain `app.routes` listing doesn't show them. Two independent checks proved the routes are unchanged:
     - the OpenAPI path list is identical, old vs new: `/api/dashboard`, `/health`
     - a live server check: `/` 200 (HTML, same title), `/api/dashboard` 200, `/health` 200, `/openapi.json` 200, `/docs` 200, and `/ws` sent 11 assets followed by a live push (sequence 0 → 1). No errors in the log.
3. **Tests:** 3 original tests pass (imports updated), plus 3 new structure tests in `tests/test_structure.py` → **6 passed**.
4. **Real database:** the SHA-256 of `evergreen.db` was unchanged after every check (only temporary copies were used).

## Other changes

- `ARCHITECTURE.md`: file table updated for the new layout.
- `docs/verify_baseline.py`: marked as historical; it targets the original single-file code in `backups/2026-11-19-original/source/`.

## Known issues still present (on purpose)

R01–R11 are unchanged and are fixed in S1-T3 to S1-T11. Each module's header note says which task fixes which issue.
