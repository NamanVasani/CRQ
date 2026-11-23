# S1-T10 evidence: stable WebSocket (fixes R09, R11)

**Date:** 23 November 2026 · **Branch:** `s1-t10-websocket` · **PR:** #11

## The bugs, shown before the fix

`tests/test_websocket.py` (6 tests, with stand-in browser objects) on the old code: **4 failed, 2 passed**.

| Test | Old result |
|---|---|
| A browser connects while an update is being sent (R09) | `RuntimeError: Set changed size during iteration` (crash) |
| The first message to a new browser fails (R11) | The browser **stays in the list** forever |
| Another error while connected | The browser stays in the list |
| One browser takes 30 s to accept an update | **Everyone waits**; the test's 1 s limit ran out (`TimeoutError`) |
| A send fails during a broadcast | Passed already (guard) |
| Normal disconnect | Passed already (guard) |

## What changed

| File | Change |
|---|---|
| `app/api/live.py` | `broadcast` sends to a copy of the list (`list(clients)`), to all browsers at once (`asyncio.gather`), each with a time limit (`asyncio.wait_for`); `drop` removes a failed or slow browser and closes its connection (the page reconnects by itself after 2 s). `/ws` uses `try/finally`, so a browser always leaves the list when its connection ends, and the first send has the same time limit. |
| `app/config.py` | `WEBSOCKET_SEND_TIMEOUT_SECONDS = 5.0` |
| `tests/test_websocket.py` | 6 tests |
| Docs | `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` |

## Checks

| Check | Result |
|---|---|
| Full suite | **59 passed** |
| `-k websocket`, 5 runs in a row | 6 passed each time |
| Live run with **real** WebSocket connections (demo mode, copy of the real database, Unix socket) | 2 steady browsers got **7 updates each** in 12 s while **20** others connected and disconnected (one vanished without closing); **0** crashes or errors in the server log |

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| asyncio (`gather`, `wait_for`) | Python's built-in tool for doing many waiting tasks at once; `wait_for` adds a time limit | Parallel sends with a per-browser time limit |
| `try` / `finally` | Python code that always runs at the end, error or not | Guaranteed removal from the list |
| Stand-in browser objects | Small test classes with the same methods as a WebSocket | Joining mid-send, failing, slow browsers, without a network |
| `websockets` library | WebSocket client (installed with Uvicorn) | The live check with real connections |
| Uvicorn `--uds` | Runs the app on a private socket file | Live check without using port 8002 |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #11, check, merge |
