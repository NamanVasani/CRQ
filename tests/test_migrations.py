"""S1-T2: Alembic migrations create, adopt and protect the database schema.

Every test uses a temporary SQLite file created by pytest; the real evergreen.db is never used.
"""
import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, pool, text
from sqlalchemy.orm import Session

from app.db.migrate import alembic_config, head_revision, run_migrations
from app.db.models import Asset, Base


def sqlite_url(tmp_path, name="test.db"):
    return f"sqlite:///{tmp_path / name}"


def current_revision(url):
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return MigrationContext.configure(conn).get_current_revision()
    finally:
        engine.dispose()


def schema_differences(url):
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return compare_metadata(MigrationContext.configure(conn), Base.metadata)
    finally:
        engine.dispose()


def make_demo_database(url):
    """Create a database the way the original demo did: its tables (revision 0001), no migration history."""
    command.upgrade(alembic_config(url), "0001")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
    with Session(engine) as db:
        for i in range(11):
            db.add(Asset(
                id=f"A-{i}", name=f"Asset {i}", asset_type="web app", criticality_tier="high",
                business_impact_usd=1000.0 + i, internet_facing=bool(i % 2),
                software_stack=json.dumps([{"product": "X", "version": "1", "cve_ids": [f"CVE-2024-{i}"]}]),
                ale=10.0 * i, p50=5.0, p95=50.0, tef=0.6, vulnerability=0.2, lef=0.12,
                exceedance_curve="[]", flags="[]", updated_at="2026-11-01T00:00:00+00:00",
            ))
        db.commit()
    with engine.begin() as conn:  # raw SQL: the 0001 table has no cvss_version column
        for i in range(5):
            conn.execute(text(
                "INSERT INTO cve_intel (cve_id, epss, cvss, kev, kev_date_added, updated_at) "
                "VALUES (:cve, :epss, 7.5, :kev, '', '2026-11-01T00:00:00+00:00')"
            ), {"cve": f"CVE-2024-{i}", "epss": 0.1 * i, "kev": i == 0})
    engine.dispose()


def row_counts(url):
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in ("assets", "cve_intel")}
    finally:
        engine.dispose()


def test_empty_database_gets_all_tables(tmp_path):
    url = sqlite_url(tmp_path)
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    assert {"assets", "cve_intel", "alembic_version"} <= set(inspect(engine).get_table_names())
    engine.dispose()
    assert current_revision(url) == head_revision()


def test_migrations_match_the_models(tmp_path):
    url = sqlite_url(tmp_path)
    run_migrations(url)
    assert schema_differences(url) == []


def test_demo_database_is_adopted_without_data_loss(tmp_path):
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    assert current_revision(url) is None
    run_migrations(url)
    assert current_revision(url) == head_revision()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    assert schema_differences(url) == []


def test_running_migrations_twice_is_safe(tmp_path):
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    run_migrations(url)
    assert current_revision(url) == head_revision()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}


def test_partial_database_is_refused(tmp_path):
    url = sqlite_url(tmp_path)
    engine = create_engine(url, poolclass=pool.NullPool)
    Base.metadata.tables["assets"].create(engine)
    engine.dispose()
    with pytest.raises(RuntimeError, match="only some baseline tables"):
        run_migrations(url)


def test_baseline_can_be_downgraded_and_upgraded(tmp_path):
    url = sqlite_url(tmp_path)
    run_migrations(url)
    config = alembic_config(url)
    command.downgrade(config, "base")
    engine = create_engine(url, poolclass=pool.NullPool)
    assert not {"assets", "cve_intel"} & set(inspect(engine).get_table_names())
    engine.dispose()
    command.upgrade(config, "head")
    assert current_revision(url) == head_revision()


def test_cvss_zero_from_the_old_code_becomes_unknown(tmp_path):
    """Migration 0002: the old code stored 0.0 for "no score found"; that now reads as unknown (NULL)."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("UPDATE cve_intel SET cvss = 0 WHERE cve_id = 'CVE-2024-0'"))
    engine.dispose()
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        rows = dict(conn.execute(text("SELECT cve_id, cvss FROM cve_intel")).all())
    engine.dispose()
    assert rows["CVE-2024-0"] is None
    assert rows["CVE-2024-1"] == 7.5
    command.downgrade(alembic_config(url), "0001")   # undo: unknown goes back to 0.0
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT cvss FROM cve_intel WHERE cve_id = 'CVE-2024-0'")).scalar() == 0
    engine.dispose()
