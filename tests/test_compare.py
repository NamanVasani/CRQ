"""S7-T5: compare two frozen snapshots: ₹ change per asset, the reasons, and that it all adds up."""
import json

import pytest
from sqlalchemy.orm import Session

import app.api.assessments as assessments_api
import app.api.inventory as inventory_api
import app.api.risk as risk_api
from app.db.models import Asset
from tests.fake_request import OWNER, VIEWER, as_user


pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


def snapshot(**options):
    return body(assessments_api.create_assessment(OWNER, options))["id"]


def edit_loss(engine, asset_id, likely):
    with Session(engine) as db:
        a = db.get(Asset, asset_id)
        data = {"name": a.name, "asset_type": a.asset_type, "criticality_tier": a.criticality_tier, "internet_facing": a.internet_facing,
                "loss_low_inr": a.loss_low_inr, "loss_likely_inr": likely, "loss_high_inr": max(a.loss_high_inr, likely),
                "software": [{"vendor": s.vendor, "product": s.product, "version": s.version} for s in a.software]}
    assert body(inventory_api.edit_asset(OWNER, asset_id, data))["ok"]


def test_compare_same_inputs_change_nothing(stored_db):
    first, second = snapshot(), snapshot()
    result = body(assessments_api.compare_assessments(VIEWER, first, second))
    assert result["total"]["change"] == 0 and all(row["change"] == 0 for row in result["assets"])
    assert all(row["reasons"] == ["no input changed"] for row in result["assets"])
    assert any("identical" in note for note in result["notes"])


def test_compare_shows_rupee_change_per_asset_and_why(stored_db):
    old = snapshot()
    edit_loss(stored_db, "EIS-WEB-01", 9_000_000)
    risk_api.set_controls(OWNER, {"answers": {"mfa": True}})
    new = snapshot()
    result = body(assessments_api.compare_assessments(VIEWER, old, new))
    web = next(row for row in result["assets"] if row["id"] == "EIS-WEB-01")
    old_res = body(assessments_api.assessment(VIEWER, old))["results"]
    new_res = body(assessments_api.assessment(VIEWER, new))["results"]
    before = next(a["ale"] for a in old_res["assets"] if a["id"] == "EIS-WEB-01")
    after = next(a["ale"] for a in new_res["assets"] if a["id"] == "EIS-WEB-01")
    assert (web["before"], web["after"]) == (before, after) and web["change"] == pytest.approx(after - before)
    assert web["change"] > 0 and any(reason.startswith("loss likely:") for reason in web["reasons"])
    assert result["assets"][0]["id"] == "EIS-WEB-01"   # biggest change first
    assert any("protections (controls) changed" in note for note in result["notes"])
    portal = next(row for row in result["assets"] if row["id"] == "EIS-VPN-01")
    assert portal["reasons"] == ["no input changed"]   # MFA lowers non-CVE risks only, so the VPN's CVE risk is the same
    risk_api.set_controls(OWNER, {"answers": {"patching": True}})
    patched = body(assessments_api.compare_assessments(VIEWER, new, snapshot()))
    vpn = next(row for row in patched["assets"] if row["id"] == "EIS-VPN-01")
    assert vpn["change"] < 0 and vpn["reasons"] == ["your protections changed: CVE λ × 1 → × 0.5"]
    stolen = next(s for s in result["scenarios"] if s["key"] == "stolen_credentials")
    assert stolen["change"] < 0   # MFA lowers the stolen-password risk
    added_up = sum(r["change"] for r in result["assets"]) + sum(s["change"] for s in result["scenarios"])
    assert added_up == pytest.approx(result["total"]["change"], abs=0.05)   # every rupee of the change is accounted for
    assert result["headline"].startswith("Expected loss per year down: ₹")   # λ rule v3: MFA saves more than the bigger loss adds


def test_compare_marks_added_and_removed_assets_and_a_different_seed(stored_db):
    old = snapshot()
    assert body(inventory_api.remove_asset(OWNER, "EIS-CRM-01"))["ok"]
    new = snapshot(seed=5)
    rows = {row["id"]: row for row in body(assessments_api.compare_assessments(VIEWER, old, new))["assets"]}
    assert rows["EIS-CRM-01"]["status"] == "removed" and rows["EIS-CRM-01"]["after"] == 0
    back = body(assessments_api.compare_assessments(VIEWER, new, old))
    assert {row["id"]: row["status"] for row in back["assets"]}["EIS-CRM-01"] == "added"
    assert any("random wobble" in note for note in back["notes"])


def test_compare_only_your_own_snapshots_and_they_stay_frozen(stored_db):
    old, new = snapshot(), snapshot()
    frozen = body(assessments_api.assessment(VIEWER, old))
    assert assessments_api.compare_assessments(as_user(org_id=2), old, new).status_code == 404
    assert assessments_api.compare_assessments(VIEWER, old, 999).status_code == 404
    assessments_api.compare_assessments(VIEWER, old, new)
    assert body(assessments_api.assessment(VIEWER, old)) == frozen
