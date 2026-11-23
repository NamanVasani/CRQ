"""Bring the database schema up to date with Alembic migrations.

- Empty database: create every table by running all migrations.
- Database created by the original demo (tables exist, no alembic_version table):
  stamp it at the baseline revision 0001, then apply any newer migrations. No data is touched.
- Partly created database (only some baseline tables): stop with a clear error instead of guessing.
"""
import logging

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, pool

from app.config import DATABASE_URL, LOGGER_NAME, ROOT

log = logging.getLogger(LOGGER_NAME)

BASELINE_REVISION = "0001"  # the schema the original demo created with create_all
BASELINE_TABLES = {"assets", "cve_intel"}


def alembic_config(url):
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    # ConfigParser treats "%" as special, so escape it in the URL.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


def head_revision():
    """The newest migration revision in migrations/versions."""
    return ScriptDirectory.from_config(alembic_config("sqlite://")).get_current_head()


def existing_tables(url):
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def run_migrations(url=DATABASE_URL):
    config = alembic_config(url)
    tables = existing_tables(url)
    if "alembic_version" not in tables:
        found = tables & BASELINE_TABLES
        if found == BASELINE_TABLES:
            log.info("Existing demo database without migration history: stamping revision %s", BASELINE_REVISION)
            command.stamp(config, BASELINE_REVISION)
        elif found:
            raise RuntimeError(
                f"Database has only some baseline tables ({sorted(found)}); refusing to guess. "
                "Restore it from a backup or move it aside and start with an empty database."
            )
    command.upgrade(config, "head")
