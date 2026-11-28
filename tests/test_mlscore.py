"""S6-T7: the CRQ model inside CRQ. Run:  pytest -v -k mlscore

Off (or display only) -> every risk result is exactly the same as before Stage 6.
"""
import gzip

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.findings as findings_api
import app.api.risk as risk_api
import app.services.assessment as assessment
from app import mlscore
from app.db.models import CVEIntel
from app.risk import snapshot


def write_scores(path, scores, in_range=True):
    with gzip.open(path, "wt") as handle:
        handle.write("#version:crq-exploit-v1-deploy,trained_on:2021-11-01 → 2025-11-27,kev_as_of:2026-11-27\n")
        handle.write("cve_id,probability,in_range\n")
        for cve, p in scores.items():
            handle.write(f"{cve},{p},{int(in_range)}\n")


def results(engine):
    """Every number a user sees about risk: dashboard, stored asset values, a snapshot's inputs and results."""
    with Session(engine) as db:
        assessment.recalculate_risk(db, now="2026-11-28T00:00:00+00:00")
        inputs = snapshot.collect_inputs(db, 1)
    data = assessment.dashboard_payload(1)
    keep = ("ale", "p50", "p95", "tef", "vulnerability", "lef", "ale_error", "loss_exceedance_curve")
    found = findings_api.findings(OWNER)["findings"]
    return ({a["id"]: {k: a[k] for k in keep} for a in data["assets"]}, data["aggregate_ale"], data["aggregate_p95"],
            snapshot.input_hash(inputs), snapshot.run(inputs, iterations=10_000)["total"],
            [f["evidence"].get("lambda") for f in found], risk_api.asset_lambda_api(OWNER, "EIS-WEB-01"))


@pytest.fixture
def scored(stored_db, tmp_path, monkeypatch):
    with Session(stored_db) as db:
        cves = [row.cve_id for row in db.scalars(select(CVEIntel))]
    path = tmp_path / "scores.csv.gz"
    write_scores(path, {cve: 0.9 for cve in cves})   # far above every EPSS (0.20), so λ would change
    monkeypatch.setenv("CRQ_ML_SCORES", str(path))
    return stored_db, cves, path


def test_mlscore_off_and_show_leave_every_result_unchanged(scored, tmp_path, monkeypatch):
    engine, _, path = scored
    monkeypatch.setenv("CRQ_ML_SCORES", str(tmp_path / "missing.csv.gz"))
    before = results(engine)                                   # no model at all (as before Stage 6)
    monkeypatch.setenv("CRQ_ML_SCORES", str(path))
    for mode in ("off", "show"):
        monkeypatch.setenv("CRQ_ML_MODEL", mode)
        assert results(engine) == before, mode


def test_mlscore_lambda_mode_is_an_optional_labelled_input(scored, monkeypatch):
    engine, _, _ = scored
    plain = results(engine)
    monkeypatch.setenv("CRQ_ML_MODEL", "lambda")
    changed = results(engine)
    assert changed[1] > plain[1]                                # higher chance -> higher expected loss
    rule = risk_api.lambda_rule()
    assert rule["crq_model"]["used_in_lambda"] and "optional" in rule["crq_model"]["note"]
    explained = risk_api.asset_lambda_api(OWNER, "EIS-WEB-01")
    assert "higher of EPSS 0.20 and CRQ model 0.90" in explained["cves"][0]["text"]
    assert "CRQ_ML_MODEL=lambda" in explained["steps"][3]["source"]
    with Session(engine) as db:
        inputs = snapshot.collect_inputs(db, 1)
    first = next(iter(inputs["intel"].values()))
    assert first["epss"] == 0.9 and first["raw_epss"] == 0.2 and first["crq_model"] == 0.9
    assert snapshot.run(inputs, iterations=10_000) == snapshot.run(inputs, iterations=10_000)   # still reproducible


def test_mlscore_shown_next_to_epss(scored, monkeypatch):
    _, cves, _ = scored
    data = assessment.dashboard_payload(1)
    shown = [c for a in data["assets"] for c in a["cves"] if c["cve_id"] in cves]
    assert shown and all(c["crq_model"]["text"] == "CRQ model: 90.0%" for c in shown)
    assert all(c["epss"] == 0.2 for c in shown)                 # EPSS itself is never replaced on screen
    assert data["crq_model"] == {"mode": "show", "used_in_lambda": False}
    monkeypatch.setenv("CRQ_ML_MODEL", "off")
    assert all(c["crq_model"] is None for a in assessment.dashboard_payload(1)["assets"] for c in a["cves"])


def test_mlscore_texts(tmp_path, monkeypatch):
    monkeypatch.setenv("CRQ_ML_SCORES", str(tmp_path / "missing.csv.gz"))
    assert mlscore.score("CVE-1")["text"].startswith("CRQ model: not built")
    path = tmp_path / "old.csv.gz"
    write_scores(path, {"CVE-2001-0001": 0.0123}, in_range=False)
    monkeypatch.setenv("CRQ_ML_SCORES", str(path))
    assert mlscore.score("CVE-2001-0001")["text"] == "CRQ model: 1.2% (older CVE than its training data: less reliable)"
    assert mlscore.score("CVE-9")["probability"] is None
    monkeypatch.setenv("CRQ_ML_MODEL", "nonsense")
    assert mlscore.mode() == "off" and mlscore.score("CVE-2001-0001") is None


from tests.test_browser import page, playwright_api, server  # noqa: E402,F401  (shared browser fixtures)
from tests.fake_request import OWNER


def test_mlscore_browser_shows_both_scores(scored, server, page, monkeypatch):  # noqa: F811
    """The dashboard shows "EPSS x% · CVSS … · CRQ model: y%" on each CVE.

    Evidence screenshot: CRQ_SHOT=path.png (and CRQ_SHOT_SCORES=a real score list) when running this test."""
    import os
    if os.getenv("CRQ_SHOT_SCORES"):
        monkeypatch.setenv("CRQ_ML_SCORES", os.environ["CRQ_SHOT_SCORES"])
    page.goto(server)
    chip = page.locator(".cve .crq-model").first
    playwright_api.expect(chip).to_contain_text("CRQ model:")
    playwright_api.expect(page.locator(".cve").first).to_contain_text("EPSS")
    if os.getenv("CRQ_SHOT"):
        page.set_viewport_size({"width": 1400, "height": 1000})
        page.locator("#assets").scroll_into_view_if_needed()
        page.screenshot(path=os.environ["CRQ_SHOT"], full_page=False)
