"""RISK-T3: give the sample company (org 1) realistic loss sizes. Opt-in, dry run by default.

Org 1 in evergreen.db still carries loss ranges migrated from old US$ figures (₹ crore per incident). This script
sets each of the organisation's assets to the Small / Medium / Large size of the My Business wizard, chosen by the
asset's criticality, and sets a turnover band (default ₹5-50 crore):

    criticality critical -> Large   (5% of turnover:  ₹1 crore likely, ₹25 lakh low, ₹3 crore high for ₹5-50 crore)
    criticality high     -> Medium  (2% of turnover:  ₹40 lakh likely, ₹10 lakh low, ₹1.2 crore high)
    anything else        -> Small   (0.5% of turnover: ₹10 lakh likely, ₹2.5 lakh low, ₹30 lakh high)

The shares and the ¼× / 3× range are the same as app/customer/business.py (TURNOVER_SHARES, LOW_SHARE,
HIGH_MULTIPLE); tests/test_risk_t3.py checks they stay equal. Only plain sqlite3 is used (the app is not imported,
so its configured database is never opened).

    python scripts/reset_demo_losses.py --db evergreen.db            # dry run: shows what would change
    python scripts/reset_demo_losses.py --db evergreen.db --apply    # backup copy first, then change

--apply first copies the whole database to <db>.before-reset-<time> (SQLite backup API), then changes it in one
transaction. Running it again changes nothing (idempotent) and makes no new backup. Stop the app first, then start
it again (or press Refresh) so the risk numbers are recalculated with the new sizes.
"""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

BANDS = {"under_40l": 25_00_000, "40l_1_5cr": 1_00_00_000, "1_5cr_5cr": 3_00_00_000, "5cr_50cr": 20_00_00_000,
         "over_50cr": 75_00_00_000}   # representative turnover, = app/customer/profile.py TURNOVER_BANDS
SHARES = {"small": 0.005, "medium": 0.02, "large": 0.05}   # = business.TURNOVER_SHARES
SIZE_BY_TIER = {"critical": "large", "high": "medium"}       # everything else: small
LOW_SHARE, HIGH_MULTIPLE = 0.25, 3


def target(tier, band):
    likely = float(round(BANDS[band] * SHARES[SIZE_BY_TIER.get(tier, "small")]))
    return round(likely * LOW_SHARE, 2), likely, round(likely * HIGH_MULTIPLE, 2)


def rupees(value):
    if value is None:
        return "none"
    return f"₹{value / 1e7:.2f} crore" if value >= 1e7 else f"₹{value / 1e5:.1f} lakh"


def plan(con, org, band):
    changes = []
    for asset_id, name, tier, low, likely, high in con.execute(
            "SELECT id, name, criticality_tier, loss_low_inr, loss_likely_inr, loss_high_inr FROM assets "
            "WHERE org_id = ? ORDER BY id", (org,)):
        new = target(tier, band)
        if (low, likely, high) != new:
            changes.append((asset_id, name, tier, (low, likely, high), new))
    row = con.execute("SELECT value FROM risk_settings WHERE org_id = ? AND key = 'profile:turnover_band'", (org,)).fetchone()
    old_band = json.loads(row[0]) if row else None
    return changes, old_band


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, help="path of the SQLite database file")
    parser.add_argument("--org", type=int, default=1, help="organisation id (default 1, the sample company)")
    parser.add_argument("--band", default="5cr_50cr", choices=sorted(BANDS), help="turnover band to set")
    parser.add_argument("--apply", action="store_true", help="really change the database (default: dry run)")
    args = parser.parse_args(argv)
    path = Path(args.db)
    if not path.is_file():
        print(f"database not found: {path}", file=sys.stderr)
        return 2
    con = sqlite3.connect(path)
    try:
        if con.execute("SELECT 1 FROM orgs WHERE id = ?", (args.org,)).fetchone() is None:
            print(f"organisation {args.org} not found in {path}", file=sys.stderr)
            return 2
        changes, old_band = plan(con, args.org, args.band)
        print(("APPLY" if args.apply else "DRY RUN (nothing is changed; add --apply)") + f": {path}, organisation {args.org}")
        print(f"turnover band: {old_band or 'not set'} -> {args.band}")
        for _, name, tier, old, new in changes:
            print(f"  {name} ({tier}): {' / '.join(map(rupees, old))} -> {' / '.join(map(rupees, new))}")
        if not changes and old_band == args.band:
            print("nothing to change: already reset")
            return 0
        if not args.apply:
            return 0
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = path.with_name(f"{path.name}.before-reset-{stamp}")
        copy = sqlite3.connect(backup)
        try:
            con.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")   # one complete file, without a -wal next to it
        finally:
            copy.close()
        print(f"backup written: {backup}")
        now = datetime.now(timezone.utc).isoformat()
        with con:   # one transaction
            for asset_id, _, _, _, (low, likely, high) in changes:
                con.execute("UPDATE assets SET loss_low_inr = ?, loss_likely_inr = ?, loss_high_inr = ? WHERE id = ?",
                            (low, likely, high, asset_id))
            con.execute("INSERT INTO risk_settings (org_id, key, value, updated_at) VALUES (?, 'profile:turnover_band', ?, ?) "
                        "ON CONFLICT(org_id, key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                        (args.org, json.dumps(args.band), now))
        print(f"done: {len(changes)} assets changed. Restart CRQ or press Refresh to recalculate the numbers.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
