"""Backup and restore (S7-T7). A backup that was never restored is not a backup yet, so every backup
comes with a restore drill.

    .venv/bin/python -m app.backup create            # a backup now (keeps the newest 7)
    .venv/bin/python -m app.backup list              # the backups, newest first
    .venv/bin/python -m app.backup drill [FILE]      # restore drill ON A COPY (default: the newest backup)
    .venv/bin/python -m app.backup restore FILE NEW  # restore into a NEW file (never over an existing one)

- create: SQLite's own online backup API (sqlite3.Connection.backup) copies the database page by
  page while CRQ keeps running, giving a consistent copy. Then a MANIFEST (.json next to it) records,
  per table, the row count and a SHA-256 fingerprint of every row, plus SQLite's integrity check.
  Rotation keeps the newest KEEP backups in the folder and deletes only older crq-*.db files there.
- drill: restores the backup into a temporary copy with the same backup API, runs the integrity
  check, and compares every table's row count and fingerprint with the manifest. The backup itself and
  the live database are never changed.
- restore: writes the backup into a NEW file you name, then checks it like the drill. To switch to
  it: stop CRQ, keep the old database aside TOGETHER with its "-wal" and "-shm" files when they exist (they belong to
  the old database and must not stay next to the new one), put the restored file in its place, start CRQ.
Backups go to data/crq-backups/ (git-ignored; set CRQ_BACKUP_DIR to change it). The project's own
backups/ folder is never used or touched.
A backup contains every organisation's data: from the screen, only owners of the first organisation
(the installation owner) can make one, and it stays on this computer (nothing is uploaded).
"""
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.config import DATABASE_URL, ROOT, sqlite_file

KEEP = 7
NAME = re.compile(r"^crq-\d{8}-\d{6}(-\d+)?\.db$")


def backup_dir():
    return Path(os.getenv("CRQ_BACKUP_DIR") or ROOT / "data" / "crq-backups").resolve()


def live_database():
    path = sqlite_file(DATABASE_URL)
    if path is None:
        raise RuntimeError("backups need a SQLite database file (DATABASE_URL)")
    return path


def _copy(source, target):
    """SQLite online backup API: a consistent copy even while the source is in use."""
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
        # C4: CRQ's database runs in WAL mode (changes wait in a second file, "-wal"). The backup command read both; the
        # copy is switched to the plain mode, so this ONE file is the whole backup and can be moved on its own.
        dst.execute("PRAGMA journal_mode=DELETE")
    finally:
        dst.close()
        src.close()


def fingerprint(path):
    """{"integrity": "ok", "tables": {table: {"rows": n, "sha256": ...}}, "revision": alembic revision}."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {}
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        for table in names:
            columns = len(con.execute(f'SELECT * FROM "{table}" LIMIT 0').description)
            order = ", ".join(str(i) for i in range(1, columns + 1))
            digest, count = hashlib.sha256(), 0
            for row in con.execute(f'SELECT * FROM "{table}" ORDER BY {order}'):
                digest.update(json.dumps(row, default=lambda v: v.hex() if isinstance(v, bytes) else str(v)).encode())
                count += 1
            tables[table] = {"rows": count, "sha256": digest.hexdigest()}
        revision = con.execute("SELECT version_num FROM alembic_version").fetchone()[0] if "alembic_version" in names else None
        return {"integrity": integrity, "tables": tables, "revision": revision}
    finally:
        con.close()


def manifest_path(backup):
    return Path(backup).with_suffix(".json")


def list_backups(folder=None):
    folder = Path(folder or backup_dir())
    if not folder.is_dir():
        return []
    found = []
    for path in sorted((p for p in folder.iterdir() if NAME.match(p.name)), reverse=True):
        meta = json.loads(manifest_path(path).read_text()) if manifest_path(path).is_file() else {}
        found.append({"file": path.name, "path": str(path), "size_bytes": path.stat().st_size, "created_at": meta.get("created_at"),
                      "tables": len(meta.get("fingerprint", {}).get("tables", {})), "last_drill": meta.get("last_drill")})
    return found


def rotate(folder, keep=KEEP):
    """Delete all but the newest `keep` CRQ backups in this folder (and their manifests). Returns the deleted names."""
    old = [Path(b["path"]) for b in list_backups(folder)][keep:]
    for path in old:
        path.unlink()
        manifest_path(path).unlink(missing_ok=True)
    return [p.name for p in old]


def create(source=None, folder=None, keep=KEEP, now=None):
    """Make a backup and its manifest, then rotate. Returns the manifest (with "deleted": old backups removed)."""
    source = Path(source or live_database())
    folder = Path(folder or backup_dir())
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)   # SEC-T1: a backup holds every org's data; only you (the computer user) may open it
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S")
    target, number = folder / f"crq-{stamp}.db", 1
    while target.exists():
        number += 1
        target = folder / f"crq-{stamp}-{number}.db"
    _copy(source, target)
    meta = {"file": target.name, "created_at": datetime.now(timezone.utc).isoformat(), "source": str(source),
            "fingerprint": fingerprint(target), "last_drill": None}
    if meta["fingerprint"]["integrity"] != "ok":
        target.unlink()
        raise RuntimeError(f"the new backup failed SQLite's integrity check: {meta['fingerprint']['integrity']}")
    manifest_path(target).write_text(json.dumps(meta, indent=1))
    for path in (target, manifest_path(target)):
        path.chmod(0o600)   # SEC-T1: readable by you only, not by other users of this computer
    meta["deleted"] = rotate(folder, keep)
    return meta


def check_copy(restored, expected):
    """Compare a restored file with the manifest. Returns (ok, problems, per-table rows)."""
    found = fingerprint(restored)
    problems = []
    if found["integrity"] != "ok":
        problems.append(f"integrity check: {found['integrity']}")
    for table, want in expected["tables"].items():
        got = found["tables"].get(table)
        if got is None:
            problems.append(f"{table}: missing")
        elif got != want:
            problems.append(f"{table}: {got['rows']} rows (expected {want['rows']}), fingerprint {'same' if got['sha256'] == want['sha256'] else 'DIFFERENT'}")
    problems += [f"{table}: not in the backup's manifest" for table in found["tables"] if table not in expected["tables"]]
    return not problems, problems, {table: info["rows"] for table, info in found["tables"].items()}


def drill(backup=None, folder=None):
    """Restore drill on a temporary copy. Returns {"ok", "problems", "rows", ...}. Records the result in the manifest."""
    if backup is None:
        backups = list_backups(folder)
        if not backups:
            raise RuntimeError("no backups yet; run: python -m app.backup create")
        backup = backups[0]["path"]
    backup = Path(backup)
    meta = json.loads(manifest_path(backup).read_text())
    with tempfile.TemporaryDirectory(prefix="crq-restore-drill-") as scratch:
        restored = Path(scratch) / "restored.db"
        _copy(backup, restored)
        ok, problems, rows = check_copy(restored, meta["fingerprint"])
    result = {"ok": ok, "backup": backup.name, "checked_at": datetime.now(timezone.utc).isoformat(), "problems": problems,
              "tables": len(rows), "rows": rows, "revision": meta["fingerprint"]["revision"]}
    meta["last_drill"] = {k: result[k] for k in ("ok", "checked_at", "problems")}
    manifest_path(backup).write_text(json.dumps(meta, indent=1))
    return result


def restore(backup, target):
    """Restore into a NEW file (never over an existing file, never over the live database), then check it."""
    backup, target = Path(backup), Path(target).resolve()
    if target.exists():
        raise RuntimeError(f"{target} already exists; restore into a new file, then swap files while CRQ is stopped")
    if sqlite_file(DATABASE_URL) == target:
        raise RuntimeError("refusing to write over the database CRQ is using")
    meta = json.loads(manifest_path(backup).read_text())
    _copy(backup, target)
    ok, problems, rows = check_copy(target, meta["fingerprint"])
    return {"ok": ok, "restored_to": str(target), "problems": problems, "rows": rows}


def main(argv=None, out=print):
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "help"
    if command == "create":
        meta = create()
        out(f"Backup made: {backup_dir() / meta['file']} ({len(meta['fingerprint']['tables'])} tables, integrity ok)")
        if meta["deleted"]:
            out(f"Removed older backups (keeping the newest {KEEP}): {', '.join(meta['deleted'])}")
        return 0
    if command == "list":
        for item in list_backups():
            drill_text = ("never drilled" if not item["last_drill"] else
                          f"drill {'OK' if item['last_drill']['ok'] else 'FAILED'} {item['last_drill']['checked_at'][:16]}")
            out(f"{item['file']}  {item['size_bytes']:>10,} bytes  {drill_text}")
        return 0
    if command == "drill":
        result = drill(args[1] if len(args) > 1 else None)
        out(f"Restore drill of {result['backup']} on a temporary copy: {'PASSED' if result['ok'] else 'FAILED'}")
        for table, rows in sorted(result["rows"].items()):
            out(f"  {table:<20} {rows:>8} rows")
        for problem in result["problems"]:
            out(f"  PROBLEM: {problem}")
        return 0 if result["ok"] else 1
    if command == "restore" and len(args) == 3:
        result = restore(args[1], args[2])
        out(f"Restored to {result['restored_to']}: {'checked OK' if result['ok'] else 'PROBLEMS: ' + '; '.join(result['problems'])}")
        out("To use it: stop CRQ, move the old database aside (with its -wal and -shm files, if there are any), "
            "put this file in its place, start CRQ.")
        return 0 if result["ok"] else 1
    out(__doc__.split("\n\n")[1])
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
