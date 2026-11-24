# Stage 0 guide: your tasks, step by step

> **✅ Stage 0 is finished (Gate G0 passed 19 Nov 2026).** This guide is kept as a record. The expected outputs below
> (2 commits, 3 tests …) were correct **at that time**; today there are many more commits and tests (73 after Stage 1).

This guide is for **you** (the CRQ owner). Follow it exactly, top to bottom. After each task, run its **Check** and compare with the **Expected** result. If they don't match, **stop** and ask before going further.

## Golden rules (for this stage and every later one)

1. **One task at a time.** Finish its check before starting the next.
2. **Always work from the CRQ folder.** Before running any command, run `cd ~/Desktop/PROJECT/CRQ`.
3. **Run `git status` before and after every task.** It tells you what changed.
4. **Never commit** `*.db`, `.env`, `.venv`, `backups/` or passwords. The `.gitignore` blocks these, but look at `git status` anyway.
5. **Never delete** `backups/2026-11-19-original/`. It's the only copy of the original.
6. **Copy and paste commands exactly.** One line at a time unless told otherwise.
7. **Save evidence.** When a task is done, tick its box in `PRODUCT_PLAN.md` only after the check passes.
8. **If unsure, ask.** A question costs nothing, but a wrong delete can cost the project.

---

## Progress

| Task | Who | Status |
|---|---|---|
| S0-T1 · Back up the original | Claude | ✅ Done: see `docs/evidence/S0/S0-T1-backup.md` |
| S0-T2 · Start Git | Claude | ✅ Done: see `docs/evidence/S0/S0-T2-git.md` |
| S0-T3 · Private GitHub repo | You + Claude | ✅ Done: see `docs/evidence/S0/S0-T3-github.md` |
| S0-T4 · Upgrade to Python 3.12 | Claude | ✅ Done: see `docs/evidence/S0/S0-T4-python312.md` |
| S0-T5 · Move tests to pytest | Claude | ✅ Done: see `docs/evidence/S0/S0-T5-pytest.md` |
| S0-T6 · Ownership note | You | ✅ Done: you are the sole owner (`docs/ownership.md`) |

---

## Learn first: 6 Git commands you'll use every day

| Command | What it does | House analogy |
|---|---|---|
| `git status` | Shows what changed since the last save | "What did I move in the room?" |
| `git add <file>` | Picks the files to include in the next save | Putting items in a box |
| `git commit -m "message"` | Saves a snapshot with a note | Sealing and labelling the box |
| `git log --oneline` | Lists all saved snapshots | The list of labelled boxes |
| `git diff` | Shows exact line changes not yet saved | Before/after photos |
| `git push` | Uploads your snapshots to GitHub | Sending boxes to a safe locker |

Try them now (they're safe, they only *show* things):

```sh
cd ~/Desktop/PROJECT/CRQ
git status
git log --oneline
```

**Expected:** two commits, "Original CRQ demo…" and "Add product plan…", and a clean status.

---

## S0-T3 · Create a private GitHub repo and push

**Why:** if your Mac breaks, the code is safe online. Your friend can also access it later.

**Steps**

1. Go to <https://github.com> and log in (or sign up for free).
2. Click **+** (top right) → **New repository**.
3. Fill in:
   - Repository name: `CRQ` (the real repo is `NamanVasani/CRQ`)
   - Visibility: **Private** ⚠️ (important: it must be private for now)
   - **Do NOT** tick "Add a README", ".gitignore" or "license". The repo must be empty.
4. Click **Create repository**. GitHub shows a page with commands. Ignore them and use these instead:

```sh
cd ~/Desktop/PROJECT/CRQ
git remote add origin https://github.com/<YOUR-USERNAME>/CRQ.git
git push -u origin main
```

Replace `<YOUR-USERNAME>` with your GitHub username.

5. When asked for a password, GitHub needs a **token**, not your password:
   GitHub → profile photo → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**
   - Repository access: *Only select repositories* → `CRQ`
   - Permissions: **Contents → Read and write**
   - Copy the token and paste it as the password. **Never share the token or put it in any file.**

   (Easier alternative: install the GitHub CLI with `brew install gh`, then run `gh auth login` and follow the prompts.)

**Check**

```sh
git remote -v
git status
```

**Expected:** `origin https://github.com/<you>/CRQ.git` and `Your branch is up to date with 'origin/main'`. On the GitHub website you see the files but **no** `.db` files and **no** `backups/` folder.

**If something goes wrong**
- `remote origin already exists` → run `git remote set-url origin https://github.com/<YOUR-USERNAME>/CRQ.git`
- `Authentication failed` → the token is wrong or lacks *Contents: Read and write*. Make a new one.

---

## S0-T4 · Upgrade to Python 3.12

**Why:** the current Python 3.9 is too old and no longer gets security fixes. The start command stays **`.venv/bin/python run.py`**; only what's inside `.venv` changes.

**Steps** (one line at a time)

```sh
cd ~/Desktop/PROJECT/CRQ

# 1. Install Python 3.12 (free, via Homebrew)
brew install python@3.12

# 2. Confirm it installed
/opt/homebrew/bin/python3.12 --version
```

Expected: `Python 3.12.x`. If not, stop and ask.

```sh
# 3. Keep the old environment as a fallback (renamed, NOT deleted)
mv .venv .venv-py39-legacy

# 4. Create the new environment
/opt/homebrew/bin/python3.12 -m venv .venv

# 5. Install CRQ's packages into it
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

# 6. Record the exact versions installed
.venv/bin/python -m pip freeze > requirements-lock.txt
```

**Check**

```sh
.venv/bin/python --version
.venv/bin/python -m pip check
.venv/bin/python test_risk.py
.venv/bin/python -m unittest -q test_local_port
```

**Expected:**
- `Python 3.12.x`
- `No broken requirements found.`
- `risk engine check passed`
- `OK`

Then start the app and open it in the browser:

```sh
.venv/bin/python run.py
```

Open <http://127.0.0.1:8002>. The dashboard should load. Press **Ctrl + C** in the terminal to stop.

**Save it in Git**

```sh
git status                      # should show only: requirements-lock.txt
git add requirements-lock.txt
git commit -m "Pin dependencies on Python 3.12 (S0-T4)"
git push
```

**If something goes wrong:** go back to the old environment and ask for help:

```sh
rm -rf .venv && mv .venv-py39-legacy .venv
```

Keep `.venv-py39-legacy` until Stage 1 is finished, then it can be deleted. (Done: it no longer exists.)

---

## S0-T5 · Move tests into a `tests/` folder and run them with pytest

**Why:** pytest is the standard Python test tool. Every later stage adds tests here.

**Steps**

```sh
cd ~/Desktop/PROJECT/CRQ

# 1. Install pytest (a development tool, kept in its own file)
echo "pytest>=8,<9" > requirements-dev.txt
.venv/bin/python -m pip install -r requirements-dev.txt

# 2. Move the tests (git mv keeps their history)
mkdir tests
git mv test_risk.py tests/test_risk.py
git mv test_local_port.py tests/test_local_port.py
```

3. Create a file called `pytest.ini` in the CRQ folder with exactly this content:

```ini
[pytest]
testpaths = tests
pythonpath = .
```

(`pythonpath = .` lets tests inside `tests/` import `main.py` from the main folder.)

4. Open `tests/test_local_port.py` and change **one line**. It must now look one folder up for `run.py`:

   Before:
   ```python
   runpy.run_path(str(Path(__file__).with_name("run.py")), run_name="__main__")
   ```
   After:
   ```python
   runpy.run_path(str(Path(__file__).resolve().parent.parent / "run.py"), run_name="__main__")
   ```

**Check**

```sh
.venv/bin/python -m pytest -v
```

**Expected:** 3 tests, all `PASSED`:
- `tests/test_local_port.py::LocalPortTest::test_environment_cannot_change_local_port`
- `tests/test_risk.py::test_quantify_risk`
- `tests/test_risk.py::test_live_plan_is_reproducible`

**Save it in Git**

```sh
git status        # should show: renamed tests, new pytest.ini, new requirements-dev.txt
git add -A
git status        # check again: no .db, no .venv
git commit -m "Run tests with pytest from tests/ (S0-T5)"
git push
```

---

## S0-T6 · Ownership note

**What actually happened (19 Nov 2026):** your friend handed CRQ over **fully**. You are the **sole owner**, and the friend keeps no rights or role. That is recorded in `docs/ownership.md`. The steps below were the general template used to reach that decision.

**Why:** your friend started CRQ. Before it becomes a product (or goes on your CV), you both need to agree, in writing, how it continues. It's free and easy now, but painful to sort out later.

**Steps**

1. Talk to your friend and agree on these points:
   - Is your friend handing CRQ over fully, or staying as a co-founder/contributor?
   - If CRQ ever earns money, how is it shared (or not)?
   - Can you both put CRQ on your CVs? (Suggested: yes, each describing your own part.)
   - Can CRQ be made open source later?
2. Send the agreed points to your friend by **email or WhatsApp** and get a clear "Yes, agreed" reply. Take a screenshot.
3. Create `docs/ownership.md` with the agreed points (no phone numbers or emails in it), for example:

```markdown
# CRQ ownership

- Original demo: created by <friend's first name>, Sep 2026.
- From Nov 2026: continued by <your first name> (and <friend> as <role>).
- Agreement on: <date>, via <email/WhatsApp> (screenshot kept privately).
- Money: <what you agreed>.
- CV: both may list CRQ, each describing their own contribution.
- Open source: <yes / decide later>.
```

**Save it in Git**

```sh
git add docs/ownership.md
git commit -m "Record ownership agreement (S0-T6)"
git push
```

> This is a simple practical record, not legal advice. If CRQ starts making real money, get a proper founders' agreement.

---

## Gate G0: Stage 0 is complete when ALL are true

```sh
cd ~/Desktop/PROJECT/CRQ
.venv/bin/python --version          # Python 3.12.x
.venv/bin/python -m pytest -q       # 3 passed
git status                          # nothing to commit, working tree clean
git log --oneline                   # shows your S0-T4, S0-T5, S0-T6 commits
```

- [x] Backup restores (done, see evidence)
- [x] Code is on GitHub (private) with no databases or secrets
- [x] Tests pass on Python 3.12 with pytest
- [x] Ownership note committed

When all four are ticked, tell Claude **"Stage 0 done, please verify"**. It will re-run every check before we start Stage 1.

**✅ Gate G0 passed on 19 Nov 2026.** Next: `docs/STAGE1_GUIDE.md`.
