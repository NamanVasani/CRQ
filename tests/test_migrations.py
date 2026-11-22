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

from app.db.migrate import BASELINE_REVISION, alembic_config, run_migrations
from app.db.models import Asset, Base, CVEIntel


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
    """Create a database exactly the way the original demo did (create_all, no migration history)."""
    engine = create_engine(url, poolclass=pool.NullPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for i in range(11):
            db.add(Asset(
                id=f"A-{i}", name=f"Asset {i}", asset_type="web app", criticality_tier="high",
                business_impact_usd=1000.0 + i, internet_facing=bool(i % 2),
                software_stack=json.dumps([{"product": "X", "version": "1", "cve_ids": [f"CVE-2024-{i}"]}]),
                ale=10.0 * i, p50=5.0, p95=50.0, tef=0.6, vulnerability=0.2, lef=0.12,
                exceedance_curve="[]", flags="[]", updated_at="2026-11-01T00:00:00+00:00",
            ))
        for i in range(5):
            db.add(CVEIntel(cve_id=f"CVE-2024-{i}", epss=0.1 * i, cvss=7.5, kev=i == 0,
                            kev_date_added="", updated_at="2026-11-01T00:00:00+00:00"))
        db.commit()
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
    assert current_revision(url) == BASELINE_REVISION


def test_migrations_match_the_models(tmp_path):
    url = sqlite_url(tmp_path)
    run_migrations(url)
    assert schema_differences(url) == []


def test_demo_database_is_adopted_without_data_loss(tmp_path):
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    assert current_revision(url) is None
    run_migrations(url)
    assert current_revision(url) == BASELINE_REVISION
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    assert schema_differences(url) == []


def test_running_migrations_twice_is_safe(tmp_path):
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    run_migrations(url)
    assert current_revision(url) == BASELINE_REVISION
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
    assert current_revision(url) == BASELINE_REVISION
