"""FIX-M3: "Delete my account" for an owner: erase the business's data for real (DPDP Act: the right to erasure).

What is deleted, in one database transaction (all or nothing):
- the business's data: systems (assets) with their software links and findings, settings and answers (profile, habits,
  Action Plan ticks), saved checks (frozen snapshots: their guard trigger is lifted only inside this transaction and put
  back before it ends), alerts with their deliveries, alert channels, cached explanations and invites;
- every membership of the business; people who belonged ONLY to this business lose their account too (log-in, sessions,
  2FA recovery codes). People who also belong to another business keep their account there.
- the business itself. Organisation 1 (the installation's first one) is kept as an empty row named NEW_NAME, because the
  next first sign-up of the installation is placed in it.
Kept on purpose: the audit log (append-only, the record of who deleted what; it gets one "account.delete" entry).
"""
from sqlalchemy import text

from app.db.seed import EMPTY_ORG_NAME as NEW_NAME

FROZEN = ("CREATE TRIGGER assessments_no_delete BEFORE DELETE ON assessments "
          "BEGIN SELECT RAISE(ABORT, 'assessments are frozen snapshots'); END")


def same_name(typed, name):
    return isinstance(typed, str) and typed.strip().casefold() == (name or "").strip().casefold()


def delete_org(engine, org_id):
    """Erase one organisation as described above. Returns {"users_deleted": n, "users_kept": n}."""
    with engine.begin() as conn:
        run = lambda sql, **values: conn.execute(text(sql), {"org": org_id, **values})   # noqa: E731
        members = [row[0] for row in run("SELECT user_id FROM memberships WHERE org_id = :org")]
        only_here = [uid for uid in members if not conn.execute(text(
            "SELECT 1 FROM memberships WHERE user_id = :uid AND org_id != :org"), {"uid": uid, "org": org_id}).first()]
        assets = "SELECT id FROM assets WHERE org_id = :org"
        run(f"DELETE FROM findings WHERE asset_id IN ({assets})")
        run(f"DELETE FROM asset_software WHERE asset_id IN ({assets})")
        run("DELETE FROM assets WHERE org_id = :org")
        run("DELETE FROM risk_settings WHERE org_id = :org")
        sqlite = conn.dialect.name == "sqlite"
        if sqlite:
            run("DROP TRIGGER IF EXISTS assessments_no_delete")
        run("DELETE FROM assessments WHERE org_id = :org")
        if sqlite:
            run(FROZEN)
        run("DELETE FROM alert_deliveries WHERE alert_id IN (SELECT id FROM alerts WHERE org_id = :org)")
        run("DELETE FROM alert_deliveries WHERE channel_id IN (SELECT id FROM alert_channels WHERE org_id = :org)")
        run("DELETE FROM alerts WHERE org_id = :org")
        run("DELETE FROM alert_channels WHERE org_id = :org")
        run("DELETE FROM explanations WHERE org_id = :org")
        run("DELETE FROM invites WHERE org_id = :org")
        run("DELETE FROM memberships WHERE org_id = :org")
        run("DELETE FROM user_sessions WHERE org_id = :org")
        for uid in only_here:
            values = {"uid": uid}
            conn.execute(text("DELETE FROM alert_deliveries WHERE channel_id IN (SELECT id FROM alert_channels WHERE user_id = :uid)"), values)
            for table in ("alert_channels", "recovery_codes", "user_sessions"):
                conn.execute(text(f"DELETE FROM {table} WHERE user_id = :uid"), values)
            conn.execute(text("DELETE FROM users WHERE id = :uid"), values)
        if org_id == 1:
            run("UPDATE orgs SET name = :name WHERE id = :org", name=NEW_NAME)
        else:
            run("DELETE FROM orgs WHERE id = :org")
    return {"users_deleted": len(only_here), "users_kept": len(members) - len(only_here)}
