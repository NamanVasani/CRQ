"""S1-T2: Alembic migrations create, adopt and protect the database schema.

Every test uses a temporary SQLite file created by pytest; the real evergreen.db is never used.
"""
import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, pool, text

from app.db.migrate import alembic_config, head_revision, run_migrations
from app.db.models import Base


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
    with engine.begin() as conn:  # raw SQL: the 0001 tables differ from today's models
        for i in range(11):
            # Asset 0 runs two programs; every asset shares product "X" 1, so it must be stored once.
            stack = [{"product": "X", "version": "1", "cve_ids": [f"CVE-2024-{i}"]}]
            if i == 0:
                stack.append({"product": "Y", "version": "", "cve_ids": []})
            conn.execute(text(
                "INSERT INTO assets (id, name, asset_type, criticality_tier, business_impact_usd, internet_facing, "
                "software_stack, ale, p50, p95, tef, vulnerability, lef, exceedance_curve, flags, updated_at) "
                "VALUES (:id, :name, 'web app', 'high', :usd, :internet, :stack, :ale, 5, 50, 0.6, 0.2, 0.12, "
                "'[]', '[]', '2026-11-01T00:00:00+00:00')"
            ), {"id": f"A-{i}", "name": f"Asset {i}", "usd": 1000.0 + i, "internet": i % 2,
                "stack": json.dumps(stack), "ale": 10.0 * i})
    with engine.begin() as conn:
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


def table_rows(url, sql):
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return conn.execute(text(sql)).all()
    finally:
        engine.dispose()


def test_migration_0004_moves_assets_into_inventory_tables(tmp_path):
    """S2-T1: every old asset, its ₹ loss range and its software survive the move."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    assets = {row[0]: row[1:] for row in table_rows(
        url, "SELECT id, loss_low_inr, loss_likely_inr, loss_high_inr, source, owner FROM assets")}
    assert len(assets) == 11
    # $1,000 x 93.35 = ₹93,350 likely; low 0.25x, high 2.5x (the old maths' multipliers).
    assert assets["A-0"] == (23_337.5, 93_350.0, 233_375.0, "imported", None)
    assert assets["A-10"][1] == pytest.approx(1010 * 93.35)
    software = table_rows(url, "SELECT vendor, product, version, known_cves FROM software ORDER BY id")
    assert len(software) == 2                     # "X 1" stored once although 11 assets run it
    assert software[0][:3] == ("", "X", "1")
    assert json.loads(software[0][3]) == sorted(f"CVE-2024-{i}" for i in range(11))
    assert software[1][:3] == ("", "Y", None)     # an empty version becomes "not known"
    links = table_rows(url, "SELECT asset_id, software_id FROM asset_software")
    assert len(links) == 12
    columns = {c["name"] for c in inspect(create_engine(url, poolclass=pool.NullPool)).get_columns("assets")}
    assert not {"business_impact_usd", "software_stack"} & columns


def test_migration_0004_downgrade_restores_the_old_columns(tmp_path):
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    command.downgrade(alembic_config(url), "0003")
    rows = dict(table_rows(url, "SELECT id, business_impact_usd FROM assets"))
    assert rows["A-0"] == 1000.0
    stack = json.loads(table_rows(url, "SELECT software_stack FROM assets WHERE id = 'A-0'")[0][0])
    assert [item["product"] for item in stack] == ["X", "Y"]
    command.upgrade(alembic_config(url), "head")
    assert len(table_rows(url, "SELECT * FROM asset_software")) == 12


def test_migration_0005_backfills_software_link_details(tmp_path):
    """S2-T6: every existing link gets its asset's source, a version status and a catalogue flag."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    command.downgrade(alembic_config(url), "0004")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:   # one asset made by hand, one known product
        conn.execute(text("UPDATE assets SET source = 'manual' WHERE id = 'A-1'"))
        conn.execute(text("INSERT INTO software (vendor, product, version, known_cves) VALUES ('', 'WordPress', '6.4', '[]')"))
        conn.execute(text("INSERT INTO asset_software (asset_id, software_id) VALUES ('A-1', (SELECT max(id) FROM software))"))
    engine.dispose()
    run_migrations(url)
    links = {(a, p): (src, status, listed) for a, p, src, status, listed in table_rows(url,
             "SELECT l.asset_id, s.product, l.source, l.version_status, l.in_catalogue FROM asset_software l "
             "JOIN software s ON s.id = l.software_id")}
    assert len(links) == 13
    assert links[("A-0", "X")] == ("imported", "known", 0)
    assert links[("A-0", "Y")] == ("imported", "missing", 0)    # blank version: missing, never guessed
    assert links[("A-1", "WordPress")] == ("manual", "known", 1)
    assert not schema_differences(url)


def test_migration_0005_downgrade_drops_the_columns(tmp_path):
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    command.downgrade(alembic_config(url), "0004")
    columns = {c["name"] for c in inspect(create_engine(url, poolclass=pool.NullPool)).get_columns("asset_software")}
    assert columns == {"asset_id", "software_id"}
    assert len(table_rows(url, "SELECT * FROM asset_software")) == 12
    command.upgrade(alembic_config(url), "head")
    assert table_rows(url, "SELECT DISTINCT source, version_status FROM asset_software ORDER BY 2") == [("imported", "known"), ("imported", "missing")]


def test_migration_0006_creates_and_drops_the_jobs_table(tmp_path):
    """S3-T2: a new, empty jobs table; existing data is untouched and the downgrade removes it."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    assert "jobs" in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert table_rows(url, "SELECT COUNT(*) FROM jobs") == [(0,)]
    command.downgrade(alembic_config(url), "0005")
    assert "jobs" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0007_creates_and_drops_vuln_ranges(tmp_path):
    """S3-T3: a new, empty vuln_ranges table with its indexes; the downgrade removes it."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    inspector = inspect(create_engine(url, poolclass=pool.NullPool))
    assert {i["name"] for i in inspector.get_indexes("vuln_ranges")} == {"ix_vuln_ranges_cve_id", "ix_vuln_ranges_product"}
    command.downgrade(alembic_config(url), "0006")
    assert "vuln_ranges" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0008_creates_and_drops_findings(tmp_path):
    """S3-T6: a new, empty findings table; the hand-typed CVEs are untouched; the downgrade removes it."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    assert table_rows(url, "SELECT COUNT(*) FROM findings") == [(0,)]
    command.downgrade(alembic_config(url), "0007")
    assert "findings" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert len(json.loads(table_rows(url, "SELECT known_cves FROM software WHERE product = 'X'")[0][0])) == 11
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0009_adds_and_drops_the_lambda_override(tmp_path):
    """S4-T1: two empty columns for the user's λ override; existing rows untouched; the downgrade removes them."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    assert table_rows(url, "SELECT COUNT(*) FROM assets WHERE lambda_override IS NULL AND lambda_override_reason IS NULL") == [(11,)]
    command.downgrade(alembic_config(url), "0008")
    columns = {c["name"] for c in inspect(create_engine(url, poolclass=pool.NullPool)).get_columns("assets")}
    assert "lambda_override" not in columns and "lambda_override_reason" not in columns
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0010_creates_and_drops_risk_settings(tmp_path):
    """S4-T2: a new, empty risk_settings table (empty = labelled defaults); the downgrade removes it."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    assert table_rows(url, "SELECT COUNT(*) FROM risk_settings") == [(0,)]
    command.downgrade(alembic_config(url), "0009")
    assert "risk_settings" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0011_snapshot_table_refuses_update_and_delete(tmp_path):
    """S4-T4: a new assessments table; the database itself refuses UPDATE and DELETE; the downgrade removes it."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO assessments (created_at, input_hash, seed, iterations, model_version, data_dates, inputs, results) "
                          "VALUES ('2026-11-27', 'abc', 1, 10000, 'v', '{}', '{}', 'kept')"))
    for sql in ("UPDATE assessments SET results = '{}'", "DELETE FROM assessments"):
        with pytest.raises(Exception, match="frozen"):
            with engine.begin() as conn:
                conn.execute(text(sql))
    assert table_rows(url, "SELECT results FROM assessments") == [('kept',)]
    engine.dispose()
    command.downgrade(alembic_config(url), "0010")
    assert "assessments" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0012_creates_and_drops_the_account_tables(tmp_path):
    """S7-T1: new, empty users and user_sessions tables; the downgrade removes them and keeps the data."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    assert table_rows(url, "SELECT COUNT(*) FROM users") == [(0,)]
    assert table_rows(url, "SELECT COUNT(*) FROM user_sessions") == [(0,)]
    command.downgrade(alembic_config(url), "0011")
    tables = inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert "users" not in tables and "user_sessions" not in tables
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0013_puts_existing_data_in_org_1_and_keeps_snapshots_frozen(tmp_path):
    """S7-T2: org 1 gets every existing asset, snapshot, setting and account; the snapshot triggers survive;
    the downgrade removes the org tables and columns and keeps the data."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    command.stamp(alembic_config(url), "0001")   # as run_migrations does for an old demo database
    command.upgrade(alembic_config(url), "0012")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (email, password_hash, created_at) VALUES ('a@b.in', 'x', 'now')"))
        conn.execute(text("INSERT INTO risk_settings (key, value, updated_at) VALUES ('controls:answers', '{}', 'now')"))
        conn.execute(text("INSERT INTO assessments (created_at, input_hash, seed, iterations, model_version, data_dates, inputs, results) "
                          "VALUES ('2026-11-27', 'abc', 1, 10000, 'v', '{}', '{}', 'kept')"))
    command.upgrade(alembic_config(url), "head")
    assert table_rows(url, "SELECT id, name FROM orgs") == [(1, "Evergreen Infotech Solutions")]
    assert table_rows(url, "SELECT org_id, role FROM memberships") == [(1, "owner")]
    assert table_rows(url, "SELECT DISTINCT org_id FROM assets") == [(1,)]
    assert table_rows(url, "SELECT org_id, results FROM assessments") == [(1, "kept")]
    assert table_rows(url, "SELECT org_id, key FROM risk_settings") == [(1, "controls:answers")]
    with pytest.raises(Exception, match="frozen"):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM assessments"))
    command.downgrade(alembic_config(url), "0012")
    tables = inspect(engine).get_table_names()
    assert not {"orgs", "memberships", "invites"} & set(tables)
    assert "org_id" not in {c["name"] for c in inspect(engine).get_columns("assets")}
    assert table_rows(url, "SELECT key FROM risk_settings") == [("controls:answers",)]
    assert table_rows(url, "SELECT results FROM assessments") == [("kept",)]
    with pytest.raises(Exception, match="frozen"):
        with engine.begin() as conn:
            conn.execute(text("UPDATE assessments SET results = 'x'"))
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    engine.dispose()
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0014_audit_log_refuses_update_and_delete(tmp_path):
    """S7-T8: a new audit_log table; the database itself refuses UPDATE and DELETE; the downgrade removes it."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO audit_log (created_at, org_id, user_id, user_email, action, target, detail) "
                          "VALUES ('2026-11-28', 1, 1, 'a@b.in', 'asset.edit', 'x', '{}')"))
    for sql in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"):
        with pytest.raises(Exception, match="append-only"):
            with engine.begin() as conn:
                conn.execute(text(sql))
    assert table_rows(url, "SELECT action FROM audit_log") == [("asset.edit",)]
    engine.dispose()
    command.downgrade(alembic_config(url), "0013")
    assert "audit_log" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0015_adds_two_factor_and_downgrades_without_losing_accounts(tmp_path):
    """S7-T9: 2FA columns + recovery_codes table; existing sessions stay fully logged in (mfa_pending 0);
    the downgrade removes the 2FA data, ends half-logged-in sessions and keeps accounts, members and sessions."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    command.stamp(alembic_config(url), "0001")
    command.upgrade(alembic_config(url), "0014")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, email, password_hash, created_at) VALUES (1, 'a@b.in', 'x', 'now')"))
        conn.execute(text("INSERT INTO memberships (user_id, org_id, role, created_at) VALUES (1, 1, 'owner', 'now')"))
        conn.execute(text("INSERT INTO user_sessions (token_hash, user_id, csrf_token, created_at, expires_at) "
                          "VALUES ('old', 1, 'c', 'now', '2999-01-01')"))
    command.upgrade(alembic_config(url), "head")
    assert table_rows(url, "SELECT token_hash, mfa_pending FROM user_sessions") == [("old", 0)]
    assert table_rows(url, "SELECT totp_secret, totp_enabled_at FROM users") == [(None, None)]
    assert table_rows(url, "SELECT COUNT(*) FROM recovery_codes") == [(0,)]
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET totp_secret = 'fernet1:x', totp_last_step = 5"))
        conn.execute(text("INSERT INTO recovery_codes (user_id, code_hash, created_at) VALUES (1, 'h', 'now')"))
        conn.execute(text("INSERT INTO user_sessions (token_hash, user_id, csrf_token, created_at, expires_at, mfa_pending) "
                          "VALUES ('half', 1, 'c', 'now', '2999-01-01', 1)"))
    engine.dispose()
    command.downgrade(alembic_config(url), "0014")
    inspector = inspect(create_engine(url, poolclass=pool.NullPool))
    assert "recovery_codes" not in inspector.get_table_names()
    assert not {"totp_secret", "totp_pending", "totp_enabled_at", "totp_last_step"} & {c["name"] for c in inspector.get_columns("users")}
    assert "mfa_pending" not in {c["name"] for c in inspector.get_columns("user_sessions")}
    assert table_rows(url, "SELECT token_hash FROM user_sessions") == [("old",)]   # the half one is gone
    assert table_rows(url, "SELECT email FROM users") == [("a@b.in",)]
    assert table_rows(url, "SELECT user_id, role FROM memberships") == [(1, "owner")]
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0016_kev_diff_tables_one_alert_per_org_and_downgrade(tmp_path):
    """S8-T1: kev_catalog + alerts tables; the database allows one alert per org per CVE; the
    downgrade removes both tables and keeps everything else."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    insert = ("INSERT INTO alerts (org_id, kind, cve_id, title, detail, created_at) "
              "VALUES (:org, 'kev', 'CVE-2021-44228', 't', '{}', 'now')")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO kev_catalog (cve_id, date_added, first_seen_at) VALUES ('CVE-2021-44228', '2021-12-10', 'now')"))
        conn.execute(text(insert), {"org": 1})
        conn.execute(text(insert), {"org": 2})   # another org may get the same alert
    with pytest.raises(Exception, match="UNIQUE"):
        with engine.begin() as conn:
            conn.execute(text(insert), {"org": 1})
    assert table_rows(url, "SELECT org_id FROM alerts ORDER BY org_id") == [(1,), (2,)]
    engine.dispose()
    command.downgrade(alembic_config(url), "0015")
    tables = inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert "alerts" not in tables and "kev_catalog" not in tables
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0017_alert_delivery_tables_and_downgrade(tmp_path):
    """S8-T2: alert_channels + alert_deliveries; one delivery per alert per channel; the downgrade
    removes both tables and keeps the alerts and accounts."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, email, password_hash, created_at) VALUES (1, 'a@b.in', 'x', 'now')"))
        conn.execute(text("INSERT INTO alerts (id, org_id, kind, cve_id, title, detail, created_at) VALUES (1, 1, 'kev', 'CVE-1', 't', '{}', 'now')"))
        conn.execute(text("INSERT INTO alert_channels (id, user_id, org_id, channel, destination, created_at) VALUES (1, 1, 1, 'email', 'a@b.in', 'now')"))
        conn.execute(text("INSERT INTO alert_deliveries (alert_id, channel_id, status, attempts, last_try_at) VALUES (1, 1, 'sent', 1, 'now')"))
    with pytest.raises(Exception, match="UNIQUE"):
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO alert_deliveries (alert_id, channel_id, status, attempts, last_try_at) VALUES (1, 1, 'sending', 1, 'now')"))
    engine.dispose()
    command.downgrade(alembic_config(url), "0016")
    tables = inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert "alert_channels" not in tables and "alert_deliveries" not in tables
    assert table_rows(url, "SELECT cve_id FROM alerts") == [("CVE-1",)]
    assert table_rows(url, "SELECT email FROM users") == [("a@b.in",)]
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0018_explanations_cache_and_downgrade(tmp_path):
    """S8-T3: a new, empty explanations table (cache); the downgrade drops it and keeps everything else."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    run_migrations(url)
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO explanations (key, org_id, asset_id, cve_id, language, model, source, text, facts, created_at) "
                          "VALUES ('k', 1, 'A-0', 'CVE-1', 'en', 'm', 'ai', 'words', '[]', 'now')"))
    assert table_rows(url, "SELECT source, text FROM explanations") == [("ai", "words")]
    engine.dispose()
    command.downgrade(alembic_config(url), "0017")
    assert "explanations" not in inspect(create_engine(url, poolclass=pool.NullPool)).get_table_names()
    assert row_counts(url) == {"assets": 11, "cve_intel": 5}
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)


def test_migration_0019_user_language_defaults_to_english_and_downgrades(tmp_path):
    """S8-T5: users.language; existing users get "en"; the downgrade removes it and keeps the accounts."""
    url = sqlite_url(tmp_path)
    make_demo_database(url)
    command.stamp(alembic_config(url), "0001")
    command.upgrade(alembic_config(url), "0018")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, email, password_hash, created_at) VALUES (1, 'a@b.in', 'x', 'now')"))
    engine.dispose()
    command.upgrade(alembic_config(url), "head")
    assert table_rows(url, "SELECT email, language FROM users") == [("a@b.in", "en")]
    command.downgrade(alembic_config(url), "0018")
    assert "language" not in {c["name"] for c in inspect(create_engine(url, poolclass=pool.NullPool)).get_columns("users")}
    assert table_rows(url, "SELECT email FROM users") == [("a@b.in",)]
    command.upgrade(alembic_config(url), "head")
    assert not schema_differences(url)
