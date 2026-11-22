import json
from types import SimpleNamespace

import numpy as np

from app.config import LIVE_SEED
from app.demo.simulation import build_session_plan
from app.risk.engine import quantify_risk


def test_quantify_risk():
    asset = SimpleNamespace(
        id="test", criticality_tier="critical", business_impact_usd=500_000,
        internet_facing=True,
        software_stack=json.dumps([{"product": "Log4j", "version": "2.14.1", "cve_ids": ["CVE-2021-44228"]}]),
    )
    intel = {"CVE-2021-44228": SimpleNamespace(epss=0.8, cvss=10.0, kev=True)}
    result = quantify_risk(asset, intel)
    assert result["tef"] == 4.5
    assert result["vulnerability"] == 0.8
    assert result["lef"] == 3.6
    assert result["ale"] > result["p50"] > 0
    assert result["p95"] > result["ale"]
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
