"""S2-T1: inventory tables (assets, software, asset_software) and the ₹ loss range."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Asset, Software, asset_software
from app.inventory.store import get_or_create_software
from app.risk.engine import quantify_risk

INTEL = {"CVE-1": SimpleNamespace(epss=0.4, cvss=8.0, kev=True)}


def asset(low, likely, high):
    return SimpleNamespace(id="A", criticality_tier="high", internet_facing=True, software=[SimpleNamespace(cve_list=["CVE-1"])],
                           loss_low_inr=low, loss_likely_inr=likely, loss_high_inr=high)


def test_inventory_seed_has_11_assets_with_rupee_ranges(stored_db):
    with Session(stored_db) as db:
        assets = db.scalars(select(Asset)).all()
        assert len(assets) == 11
        for row in assets:
            assert 0 < row.loss_low_inr <= row.loss_likely_inr <= row.loss_high_inr
            assert row.source == "imported" and row.software
        web = db.get(Asset, "EIS-WEB-01")
        assert web.loss_likely_inr == 6500 * 93.35
        assert [(s.product, s.version) for s in web.software] == [("Apache Log4j", "2.14.1"), ("NGINX", "1.24.0")]


def test_inventory_same_software_is_stored_once_and_shared(stored_db):
    with Session(stored_db) as db:
        tomcat = get_or_create_software(db, "Apache", "Tomcat", "9.0.80", ["CVE-1"])
        again = get_or_create_software(db, " Apache ", "Tomcat", "9.0.80 ", ["CVE-2"])
        assert again is tomcat and tomcat.cve_list == ["CVE-1", "CVE-2"]
        unknown = get_or_create_software(db, "Apache", "Tomcat", "")
        assert unknown is not tomcat and unknown.version is None
        assert get_or_create_software(db, "Apache", "Tomcat", None) is unknown
        for i in range(3):
            db.add(Asset(org_id=1, id=f"T-{i}", name=f"Server {i}", asset_type="server", criticality_tier="high",
                         internet_facing=False, software=[tomcat]))
        db.commit()
        assert db.scalar(select(func.count()).select_from(Software).where(Software.product == "Tomcat")) == 2
        db.delete(db.get(Asset, "T-0"))
        db.commit()
        # Deleting an asset removes its links only; the software stays for the other two servers.
        links = db.scalar(select(func.count()).select_from(asset_software).where(asset_software.c.software_id == tomcat.id))
        assert links == 2


def test_inventory_results_scale_exactly_with_the_rupee_amounts():
    """Converting $ to ₹ multiplies every result by the rate and changes nothing else."""
    base = quantify_risk(asset(25_000.0, 100_000.0, 250_000.0), INTEL)
    scaled = quantify_risk(asset(25_000.0 * 93.35, 100_000.0 * 93.35, 250_000.0 * 93.35), INTEL)
    for key in ("ale", "p50", "p95"):
        assert scaled[key] == pytest.approx(base[key] * 93.35, rel=1e-7)   # results are rounded to the paisa
    assert (scaled["tef"], scaled["lef"]) == (base["tef"], base["lef"])


def test_inventory_asset_without_a_loss_estimate_has_zero_loss():
    result = quantify_risk(asset(None, None, None), INTEL)
    assert result["ale"] == result["p95"] == 0


@pytest.mark.parametrize("values", [(None, 5.0, 10.0), (10.0, 5.0, 20.0), (-1.0, 5.0, 10.0), (1.0, float("nan"), 10.0)])
def test_inventory_broken_loss_range_is_rejected(values):
    with pytest.raises(ValueError):
        quantify_risk(asset(*values), INTEL)


def test_inventory_dashboard_shows_rupee_range_and_software(stored_db):
    import app.services.assessment as assessment
    web = next(a for a in assessment.dashboard_payload(1)["assets"] if a["id"] == "EIS-WEB-01")
    assert web["loss_likely_inr"] == 6500 * 93.35 and web["source"] == "imported"
    assert web["software"][0]["product"] == "Apache Log4j" and web["software"][0]["cve_ids"] == ["CVE-2021-44228"]
    assert "loss_inr" in web["loss_exceedance_curve"][0]
