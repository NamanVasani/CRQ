"""Throw the demo database away and make it again from the fictional data (S9-T3).

    DATA_MODE=demo python -m app.demo.reset

Run every night on the public demo server (deploy/demo/reset-demo.sh), so whatever visitors changed is
gone by morning. It refuses to run unless DATA_MODE=demo, and refuses any database that is (or is
named like) the real one: it can only ever delete the demo database.
"""
import logging
import sys
from pathlib import Path

from app.config import LOGGER_NAME, sqlite_file

log = logging.getLogger(LOGGER_NAME)
REAL_NAMES = {"evergreen.db"}


def demo_file(database_url, real_url, data_mode):
    """The demo database file this reset may delete. Raises ValueError for anything else."""
    if data_mode != "demo":
        raise ValueError("refusing: DATA_MODE is not demo (the reset only ever touches the demo database)")
    target = sqlite_file(database_url)
    if target is None:
        raise ValueError("refusing: only a SQLite demo database file can be reset")
    if target == sqlite_file(real_url) or target.name in REAL_NAMES:
        raise ValueError(f"refusing: {target.name} is the real database")
    return target


def reset(engine, real_url, data_mode):
    """Delete the demo database file, then seed the fictional company and the demo log-ins again."""
    from app.db.seed import seed_assets
    from app.demo import public

    target = demo_file(engine.url.render_as_string(hide_password=False), real_url, data_mode)
    engine.dispose()
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{target}{suffix}").unlink(missing_ok=True)
    seed_assets()                  # migrations + the fictional Evergreen company (assets.json)
    public.ensure_accounts(engine)
    return target


def main():
    from app.config import DATA_MODE, REAL_DATABASE_URL
    from app.db.session import engine

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        target = reset(engine, REAL_DATABASE_URL, DATA_MODE)
    except ValueError as problem:
        print(problem, file=sys.stderr)
        return 2
    log.info("Demo database %s made fresh from the fictional data", target.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
