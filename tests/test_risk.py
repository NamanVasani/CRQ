from types import SimpleNamespace

import numpy as np

from app.config import LIVE_SEED
from app.demo.simulation import build_session_plan
from app.risk.engine import quantify_risk


def test_quantify_risk():
    asset = SimpleNamespace(
        id="test", criticality_tier="critical",
        loss_low_inr=125_000, loss_likely_inr=500_000, loss_high_inr=1_250_000, internet_facing=True,
        software=[SimpleNamespace(cve_list=["CVE-2021-44228"])],
    )
    intel = {"CVE-2021-44228": SimpleNamespace(epss=0.8, cvss=10.0, kev=True)}
    result = quantify_risk(asset, intel)
    assert result["tef"] == 0.09   # v3: 0.02 calibration × 4.5
    assert result["vulnerability"] == 0.8
    assert result["lef"] == 0.0305   # 0.072 a year would be 6.9%: capped at 3% a year for one system
    assert result["ale"] > 0 and result["p50"] == 0   # v3: a hit in about 3% of years, so most years cost nothing
    assert max(point["loss_inr"] for point in result["curve"]) > result["ale"]
    assert len(result["curve"]) == 11


def test_live_plan_is_reproducible():
    asset_ids = ["asset-a", "asset-b", "asset-c"]
    first = build_session_plan(np.random.default_rng(LIVE_SEED), asset_ids)
    second = build_session_plan(np.random.default_rng(LIVE_SEED), asset_ids)
    assert first == second
    duration, timeline = first
    event_times = [item["at"] for item in timeline if item["kind"] == "event"]
    drift_times = [item["at"] for item in timeline if item["kind"] == "drift"]
    assert 180 <= duration <= 300
    assert len(set(round(b - a, 3) for a, b in zip(drift_times, drift_times[1:]))) > 1
    assert len(set(round(b - a, 3) for a, b in zip(event_times, event_times[1:]))) > 1


if __name__ == "__main__":
    test_quantify_risk()
    test_live_plan_is_reproducible()
    print("risk engine check passed")
