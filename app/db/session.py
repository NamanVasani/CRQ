"""Database connection (one engine for the whole process).

C4 (user test, Jan 2027): one big upload made every other business's page fail with "database is locked". Two settings,
made on every connection to the SQLite file:
- WAL (write-ahead log): people can read while somebody saves. The newest changes live in a second file, "<database>-wal",
  until SQLite moves them into the main file, so copying only the main file of a RUNNING CRQ can miss them. CRQ's own
  backup (app/backup.py) uses SQLite's backup command, which always reads both.
- busy_timeout: a second save waits for the first one (up to BUSY_TIMEOUT_MS) instead of failing at once.
"""
import logging

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from app.config import DATABASE_URL, LOGGER_NAME, sqlite_file

log = logging.getLogger(LOGGER_NAME)
BUSY_TIMEOUT_MS = 30_000


@event.listens_for(Engine, "connect")
def _sqlite_settings(connection, record):
    """For every engine (also the migrations' own): wait instead of failing, and read while another one writes."""
    if type(connection).__module__.split(".")[0] != "sqlite3":
        return
    cursor = connection.cursor()
    try:
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        if (cursor.execute("PRAGMA journal_mode").fetchone() or [""])[0] == "delete":
            cursor.execute("PRAGMA journal_mode=WAL")
    except Exception as exc:   # noqa: BLE001  a read-only or network disk: CRQ still works, as before
        log.warning("SQLite could not switch to WAL mode: %s", exc)
    finally:
        cursor.close()


# SQLite creates the database file but not its folder (for example data/ for the demo database).
if (database_file := sqlite_file(DATABASE_URL)) is not None:
    database_file.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
