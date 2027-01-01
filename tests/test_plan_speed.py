"""The fast Action Plan gives the same answers as the slow one, and its cache never shows an old or another
business's plan.

- ClearCheck (the quick "is this version clear of every known weakness?") = match_cve asked CVE by CVE;
- LossModel's shared years = app.risk.shared.combine, and company_ale = company_summary's "ale";
- the plan cache: any change of versions, threat data, habits, profile or CERT-In notes gives a new plan, and two
  businesses never share one.
"""
import json

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st
from sqlalchemy import select, update

from app.customer import actions, habits
from app.db.models import Asset, CertInNote, CVEIntel, Finding, Org, Software, asset_software
from app.intel import adapters
from app.intel.versions import NOT_AFFECTED, ClearCheck, match_cve
from app.risk import shared
from app.risk.engine import company_ale, company_summary
from app.risk.settings import write_setting

VERSION = st.sampled_from(["", "cloud", "abc", "1", "2", "2.4", "2.4.1", "2.4.49", "2.4.49-rc1", "2.5", "3.0", "10", "10.0.1",
                           "7.0.12", "2.4.x", "1.0a", "2019", "8u202", "v2.4"])
BOUND = st.one_of(st.none(), VERSION)
RULE = st.fixed_dictionaries({
    "version_exact": BOUND, "version_start": BOUND, "version_end": BOUND, "start_including": st.sampled_from([True, False, None]),
    "end_including": st.sampled_from([True, False, None]), "all_versions": st.sampled_from([False, False, False, True])})


@settings(max_examples=600, deadline=None)
@given(rules=st.dictionaries(st.sampled_from("abcd"), st.lists(RULE, max_size=3), max_size=4),
       versions=st.lists(VERSION, min_size=1, max_size=5), rough=st.booleans())
def test_the_quick_check_gives_the_same_answer_as_every_cve_one_by_one(rules, versions, rough):
    check = ClearCheck(rules)   # one object for many versions, as the Action Plan uses it
    for version in versions:
        slow = all(match_cve(version, r, rough).label == NOT_AFFECTED for r in rules.values())
        assert check.clear(version, rough) is slow


def test_company_ale_is_the_summary_average():
    years = [np.random.default_rng(n).random(10_000) * 1e6 for n in range(5)]
    for cap in (None, 1.5e6, 2.5e6):
        assert company_ale(years, cap) == company_summary(years, cap)["ale"]


def plan(db, org_id=1):
    return json.loads(json.dumps(actions.action_plan(db, org_id)))


def fresh(db, org_id=1):
    actions._plans.clear()
    return plan(db, org_id)


def first_software(db, org_id=1):
    return db.scalar(select(Software).join(asset_software).join(Asset).where(Asset.org_id == org_id).order_by(Software.id))


def change_version(db):
    first_software(db).version = "0.0.1-other"


def change_findings(db):
    found = first_software(db)
    asset = db.scalar(select(Asset).join(asset_software).where(asset_software.c.software_id == found.id))
    db.add(Finding(asset_id=asset.id, software_id=found.id, cve_id="CVE-2099-0001", label="affected", reason="test",
                   product=found.product, name_match="exact", ranges="[]", source="test", data_date="2099-01-01",
                   created_at="2099-01-01T00:00:00+00:00"))


CHANGES = {
    "version": change_version,
    "finding": change_findings,
    "attack score": lambda db: db.execute(update(CVEIntel).values(epss=0.987)),
    "attacked now": lambda db: db.execute(update(CVEIntel).values(kev=True)),
    "habit": lambda db: habits.save(db, 1, {"mfa": True}),
    "payment habit": lambda db: habits.save(db, 1, {next(iter(actions.HABIT_TASKS)): True}),
    "turnover": lambda db: write_setting(db, 1, "profile:turnover_inr", 5_00_000),
    "importance": lambda db: db.execute(update(Asset).values(criticality_tier="low")),
    "CERT-In note": lambda db: db.add(CertInNote(civn_id="CIVN-2099-0001", issued="2099-01-01", title="A note", severity="HIGH",
                                                 affected="[]", cves="[]", fetched_at="2099-01-01T00:00:00+00:00")),
}


@pytest.mark.parametrize("what", CHANGES)
def test_a_change_is_never_answered_from_the_cache(stored_db, what):
    from sqlalchemy.orm import Session
    with Session(stored_db) as db:
        before_print, before = actions.plan_fingerprint(db, 1, None), fresh(db)
        assert actions.plan_fingerprint(db, 1, None) == before_print and plan(db) == before   # nothing changed: same plan
        CHANGES[what](db)
        db.commit()
        db.expire_all()
        assert actions.plan_fingerprint(db, 1, None) != before_print
        assert plan(db) == fresh(db)   # what the cache answers is what a full calculation gives


def test_two_businesses_never_share_a_plan(stored_db):
    from sqlalchemy.orm import Session
    with Session(stored_db) as db:
        other = Org(name="Other shop", created_at="2026-01-01T00:00:00+00:00")
        db.add(other)
        db.commit()
        mine = fresh(db)
        theirs = plan(db, other.id)
        assert mine["has_systems"] and not theirs["has_systems"]
        assert actions.plan_fingerprint(db, 1, None) != actions.plan_fingerprint(db, other.id, None)
        habits.save(db, other.id, {"mfa": True})
        db.commit()
        assert plan(db) == mine and "control:mfa" in {t["key"] for t in plan(db)["tasks"]}


@pytest.mark.parametrize("turnover", [None, 20_00_000, 50_00_00_000])
def test_the_loss_model_matches_the_dashboards_own_simulation(stored_db, turnover):
    """The quick shared-incident years are the ones app.risk.shared.combine gives, so a plan's ₹ stays the Dashboard's."""
    from sqlalchemy.orm import Session

    from app.services.assessment import LossModel
    with Session(stored_db) as db:
        if turnover:
            write_setting(db, 1, "profile:turnover_inr", turnover)
            db.commit()
        model = LossModel(db, 1)
        model.losses([{}])
        if not turnover:
            assert model.company_cap is None
            return
        controls = model._by_controls["{}"][0]
        parts = {row.id: model._parts(row, controls) for row in model.rows}
        together = shared.combine({**parts}, model.groups)
        scenario_members = [key for key in model._shared if key not in parts]
        assert scenario_members   # phishing, ransomware … are in the company total too
        nobody = shared.shared_uniforms({key: np.full(len(p[2]), -1.0) for key, p in parts.items()}, model.groups)
        model._shared = nobody
        for key, part in parts.items():
            assert np.array_equal(model._years(key, part), together[key])


def test_saved_feed_dates_are_read_again_when_the_file_changes(tmp_path):
    saved = tmp_path / "kev.json"
    saved.write_text(json.dumps({"fetched_at": "2026-01-01", "source_date": "2026-01-01"}))
    assert adapters._saved_dates(saved) == ("2026-01-01", "2026-01-01")
    saved.write_text(json.dumps({"fetched_at": "2026-02-02T00", "source_date": "2026-02-02"}))
    assert adapters._saved_dates(saved) == ("2026-02-02T00", "2026-02-02")
