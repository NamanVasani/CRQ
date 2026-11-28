"""S7-T7: backup and restore. SQLite backup API, manifest with per-table fingerprints, rotation
(newest 7), a restore drill ON A COPY, and restore into a new file only. Only temporary databases."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

import app.api.backups as backups_api
import app.api.inventory as inventory_api
from app import backup
from tests.fake_request import OWNER, VIEWER, as_user


@pytest.fixture
def source(stored_db):
    return stored_db.url.database


def test_backup_restore_drill_on_a_copy_passes_and_matches_every_table(source, tmp_path):
    meta = backup.create(source, tmp_path / "b")
    path = tmp_path / "b" / meta["file"]
    assert meta["fingerprint"]["integrity"] == "ok" and meta["fingerprint"]["tables"]["assets"]["rows"] == 11
    before = path.read_bytes()
    result = backup.drill(path)
    assert result["ok"] and result["problems"] == [] and result["rows"]["assets"] == 11
    assert result["revision"] == meta["fingerprint"]["revision"] and result["revision"] is not None
    assert path.read_bytes() == before   # the drill never changes the backup
    assert json.loads(backup.manifest_path(path).read_text())["last_drill"]["ok"] is True


def test_backup_is_a_point_in_time_copy(source, tmp_path):
    meta = backup.create(source, tmp_path / "b")
    inventory_api.remove_asset(OWNER, "EIS-CRM-01")   # the live database changes afterwards
    result = backup.drill(tmp_path / "b" / meta["file"])
    assert result["ok"] and result["rows"]["assets"] == 11   # the backup still has the old data
    assert backup.fingerprint(source)["tables"]["assets"]["rows"] == 10


def test_backup_drill_catches_a_damaged_backup(source, tmp_path):
    meta = backup.create(source, tmp_path / "b")
    path = tmp_path / "b" / meta["file"]
    con = sqlite3.connect(path)   # someone changed the backup after it was made
    con.execute("UPDATE assets SET name = 'tampered' WHERE id = 'EIS-WEB-01'")
    con.commit()
    con.close()
    result = backup.drill(path)
    assert not result["ok"] and any("assets" in p and "DIFFERENT" in p for p in result["problems"])
    data = bytearray(path.read_bytes())
    data[100:4000] = b"\xff" * 3900   # broken pages
    path.write_bytes(bytes(data))
    with pytest.raises(sqlite3.DatabaseError):
        backup.drill(path)


def test_backup_keeps_only_the_newest_seven(source, tmp_path):
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    folder = tmp_path / "b"
    (folder).mkdir()
    (folder / "notes.txt").write_text("not a backup")   # other files are never deleted
    for day in range(9):
        meta = backup.create(source, folder, now=start + timedelta(days=day))
    names = [b["file"] for b in backup.list_backups(folder)]
    assert len(names) == 7 and names[0] == "crq-20261109-000000.db" and names[-1] == "crq-20261103-000000.db"
    assert meta["deleted"] == ["crq-20261102-000000.db"]
    assert (folder / "notes.txt").is_file() and not (folder / "crq-20261101-000000.json").exists()


def test_backup_restore_into_a_new_file_only(source, tmp_path):
    meta = backup.create(source, tmp_path / "b")
    path = tmp_path / "b" / meta["file"]
    result = backup.restore(path, tmp_path / "restored.db")
    assert result["ok"] and backup.fingerprint(tmp_path / "restored.db")["tables"] == meta["fingerprint"]["tables"]
    with pytest.raises(RuntimeError, match="already exists"):
        backup.restore(path, tmp_path / "restored.db")
    with pytest.raises(RuntimeError, match="already exists"):
        backup.restore(path, source)   # never over a database in use


def test_backup_command_line(source, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "live_database", lambda: source)
    lines = []
    assert backup.main(["create"], lines.append) == 0 and lines[0].startswith("Backup made:")
    assert backup.main(["drill"], lines.append) == 0
    assert any("PASSED" in line for line in lines) and any(line.strip().startswith("assets") and "11 rows" in line for line in lines)
    assert backup.main(["list"], lines.append) == 0 and "drill OK" in lines[-1]
    name = backup.list_backups()[0]["path"]
    assert backup.main(["restore", name, str(tmp_path / "new.db")], lines.append) == 0
    assert backup.main([], lines.append) == 2
    assert str(tmp_path) in str(backup.backup_dir())   # tests never write into data/ or backups/


def test_backup_api_only_for_the_installation_owner(stored_db):
    made = json.loads(backups_api.make_backup(OWNER).body)
    assert made["ok"] and made["drill"]["ok"] and made["drill"]["rows"]["assets"] == 11
    listed = backups_api.backups(OWNER)["backups"]
    assert listed[0]["file"] == made["file"] and listed[0]["last_drill"]["ok"]
    assert backups_api.drill(OWNER, {"file": made["file"]})["ok"]
    assert backups_api.drill(OWNER, {"file": "../../evergreen.db"}).status_code == 404
    for who in (VIEWER, as_user(role="analyst"), as_user(org_id=2, role="owner")):
        with pytest.raises(HTTPException) as refused:
            backups_api.make_backup(who)
        assert refused.value.status_code == 403
