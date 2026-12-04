"""CSV-1: the upload runs as a background job with live steps, shows a preview, and reads files forgivingly.

The owner's real 50-row file (tests/fixtures/owner_upload_50.csv) must import completely: 50 systems, 100 programs
(the web app + its server), the single "version" column on the SERVER, "Low" accepted. Routes are called directly
(no network); the job's thread does the work and the test polls it like the browser does.
"""
import asyncio
import json
import time
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
from app.db.models import Asset
from app.inventory import upload
from app.inventory.upload import looks_like_server_version, tier_of, yes_no
from app.risk.lambda_rule import BASE_RATE
from tests.fake_request import OWNER, VIEWER

OWNER_FILE = Path(__file__).parent / "fixtures" / "owner_upload_50.csv"


class FakeRequest:
    def __init__(self, body, who=OWNER):
        self.body, self.state = body, who.state

    async def stream(self):
        for start in range(0, len(self.body), 65_536):
            yield self.body[start:start + 65_536]


def data(response):
    return (response.status_code, json.loads(response.body)) if hasattr(response, "body") else (200, response)


def start(body, filename="list.csv", who=OWNER):
    return data(asyncio.run(inventory_api.upload_start(FakeRequest(body, who), filename)))


def wait(job_id, states=("preview", "done", "error", "cancelled"), seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        job = inventory_api.upload_status(OWNER, job_id)
        job = json.loads(job.body) if hasattr(job, "body") else job
        if job["state"] in states:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job still {job['state']} after {seconds} s")


def save(job_id, edits=None, version_for=None):
    status, job = data(inventory_api.upload_save(OWNER, job_id, {"edits": edits or {}, "version_for": version_for}))
    assert status == 202, job
    return wait(job_id, ("done", "error"))


def org_assets(engine, org_id=1):
    with Session(engine) as db:
        return {a.name: (a.criticality_tier, a.internet_facing, a.loss_likely_inr,
                         sorted((s.product, s.version) for s in a.software))
                for a in db.scalars(select(Asset).where(Asset.org_id == org_id))}


def test_owner_file_imports_completely_with_versions_on_the_server(stored_db):
    began = time.time()
    status, job = start(OWNER_FILE.read_bytes(), "owner_upload_50.csv")
    assert status == 202 and job["state"] == "running"   # answers at once, the work goes on in the background
    job = wait(job["id"])
    assert job["state"] == "preview", job["error"]
    assert [s["state"] for s in job["steps"]] == ["done"] * 4
    assert job["steps"][1]["label"] == "Reading 50 rows" and job["steps"][2]["label"] == "Checking rows (50/50)"
    preview = job["preview"]
    assert preview["totals"] == {**preview["totals"], "rows": 50, "systems": 50, "programs": 100}
    assert all(not s["problems"] for s in preview["systems"])   # "Low" is fine now
    question = preview["version_question"]
    assert question["default"] == "server" and question["rows"] == 50 and "look like server versions" in question["why"]
    assert any("'Website / web app' was not used: it only repeats 'product'" in n for n in preview["notes"])
    assert any("'Type' was not used" in n for n in preview["notes"])
    wordpress = next(s for s in preview["systems"] if s["name"] == "WordPress - Web Asset 01")
    assert [(p["product"], p["version"], p["role"]) for p in wordpress["programs"]] == [
        ("WordPress", None, "app"), ("Apache HTTP Server", "2.4.63", "server")]
    assert wordpress["loss"]["default"] and "default for critical" in wordpress["loss_words"]
    assert org_assets(stored_db).get("WordPress - Web Asset 01") is None   # nothing saved before the owner says so

    done = save(job["id"])
    assert done["state"] == "done" and done["result"]["saved_systems"] == 50 and done["result"]["saved_programs"] == 100
    assert [s["key"] for s in done["steps"]] == ["upload", "read", "check", "match", "save", "problems", "risk", "done"]
    assert all(s["state"] == "done" for s in done["steps"])
    assets = org_assets(stored_db)
    assert len(assets) == 11 + 50
    assert assets["WordPress - Web Asset 01"] == ("critical", True, assets["WordPress - Web Asset 01"][2],
                                                   [("Apache HTTP Server", "2.4.63"), ("WordPress", None)])
    assert assets["Magento Open Source - Web Asset 04"][0] == "low"
    assert assets["Jenkins - Web Asset 25"][3] == [("Jenkins", None), ("Jetty", "12.0.16")]
    assert assets["Joomla - Web Asset 03"][1] is False
    critical, low = assets["WordPress - Web Asset 01"][2], assets["Magento Open Source - Web Asset 04"][2]
    assert critical > 0 and 0 < low < critical   # a default loss, never ₹0; "low" is the smallest
    with Session(stored_db) as db:
        risky = db.scalar(select(func.count()).select_from(Asset).where(Asset.org_id == 1, Asset.name.like("% - Web Asset %"),
                                                                        Asset.ale.is_not(None)))
    assert risky == 50   # the risk was recalculated (once, at the end)
    assert time.time() - began < 20


def test_version_can_go_to_the_app_instead(stored_db):
    status, job = start(OWNER_FILE.read_bytes())
    job = wait(job["id"])
    save(job["id"], version_for="app")
    assert org_assets(stored_db)["Drupal - Web Asset 02"][3] == [("Drupal", "1.28.0"), ("Nginx", None)]


def test_bad_rows_never_block_good_rows_and_the_owner_can_fix_or_skip(stored_db):
    body = ("System,How important,Internet,Software,Version\r\n"
            "Shop site,HIGH,y,WordPress,6.4.2\r\n"
            "Billing PC,urgent,n,TallyPrime,4.1\r\n"
            "Old NAS,low,maybe,,\r\n"
            ",medium,no,Windows,10\r\n"
            "Mail Server,Critical,TRUE,Postfix,3.8\r\n").encode()
    status, job = start(body)
    job = wait(job["id"])
    by_name = {s["name"]: s for s in job["preview"]["systems"]}
    assert "'How important' should be low, medium, high or critical; it says 'urgent'." in by_name["Billing PC"]["problems"]
    assert "'Internet' should be Yes or No; it says 'maybe'." in by_name["Old NAS"]["problems"]
    assert any("no name" in p for p in by_name[""]["problems"])
    assert "already in your list" in " ".join(by_name["Mail Server"]["problems"]) or not by_name["Mail Server"]["problems"]
    edits = {by_name["Billing PC"]["key"]: {"criticality": "critical"}, by_name["Old NAS"]["key"]: {"skip": True}}
    done = save(job["id"], edits)
    assert done["result"]["saved_systems"] == 3 and len(done["result"]["skipped"]) == 2
    assets = org_assets(stored_db)
    assert assets["Shop site"][:2] == ("high", True) and assets["Shop site"][3] == [("WordPress", "6.4.2")]
    assert assets["Billing PC"][0] == "critical" and assets["Mail Server"][:2] == ("critical", True)
    assert "Old NAS" not in assets


def test_unreadable_files_fail_clearly_and_never_hang(stored_db):
    for body, words in ((b"", "empty"), (b"\x00\x01\x02 not text", "not a CSV"),
                        (b"System\r\n", "no systems"), (b"colour,size\r\nred,big\r\n", "system name column")):
        status, job = start(body)
        job = wait(job["id"])
        assert job["state"] == "error" and words in job["error"], (body, job["error"])
    status, job = start(b"a,b", "list.xlsx")
    assert status == 415 and "csv" in job["error"].lower()


def test_cancel_and_stall_and_other_organisations(stored_db, monkeypatch):
    status, job = start(OWNER_FILE.read_bytes())
    job = wait(job["id"])
    assert inventory_api.upload_cancel(OWNER, job["id"])["ok"]
    assert wait(job["id"])["state"] == "cancelled"
    assert inventory_api.upload_save(OWNER, job["id"], {}).status_code == 409
    assert len(org_assets(stored_db)) == 11
    other = type(OWNER)(state=type(OWNER.state)(user={**OWNER.state.user, "org_id": 2}))
    assert inventory_api.upload_status(other, job["id"]).status_code == 404   # another business never sees it
    # a job that stops moving is reported as failed, never a spinner forever
    status, job = start(OWNER_FILE.read_bytes())
    job = wait(job["id"])
    upload._jobs[job["id"]]["state"], upload._jobs[job["id"]]["updated"] = "running", time.time() - 999
    stalled = wait(job["id"], ("error",))
    assert "took too long" in stalled["error"]


def test_viewers_cannot_upload(stored_db):
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        start(b"System\r\nA\r\n", who=VIEWER)


def test_forgiving_words_and_server_versions():
    assert [tier_of(w) for w in ("Low", "CRITICAL", " med ", "Very high", "urgent")] == ["low", "critical", "medium", "critical", None]
    assert [yes_no(w) for w in ("Yes", "N", "true", "FALSE", "y", "maybe")] == [True, False, True, False, True, None]
    assert looks_like_server_version("Apache HTTP Server", "2.4.63") and looks_like_server_version("Nginx", "1.28.0")
    assert looks_like_server_version("Jetty", "12.0.16") and looks_like_server_version("Microsoft IIS", "10.0")
    assert not looks_like_server_version("Apache HTTP Server", "6.4.2") and not looks_like_server_version("Nginx", "4.1")
    assert BASE_RATE["low"] < BASE_RATE["medium"]
