# S0-T2 · Start Git — evidence

- **Date:** 2026-11-19
- **Branch:** `main`
- **Commits:**
  1. `b034f31` Original CRQ demo (started by a friend), unchanged
  2. `75e1d73` Add product plan (₹0, Option A) and link it from ARCHITECTURE.md

## Checks

| Check | Expected | Actual |
|---|---|---|
| `.gitignore` blocks databases, venvs, backups, data, secrets | yes | yes ✅ |
| No `*.db` file tracked (`git ls-files '*.db'`) | empty | empty ✅ |
| Secret pattern scan on committed files | nothing found | nothing found ✅ |
| `git status` after commits | clean | clean ✅ |
