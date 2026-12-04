"""S2-T4: the guided questionnaire creates "self-reported" inventory rows."""
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
from app.db.models import Asset
from app.inventory.questionnaire import QUESTIONS
from tests.fake_request import OWNER


def answer(answers):
    response = inventory_api.questionnaire_answers(OWNER, answers)
    return response.status_code, json.loads(response.body)


def count(engine):
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(Asset))


def test_questionnaire_lists_plain_questions_with_a_no_option():
    questions = inventory_api.questionnaire_questions()["questions"]
    assert [q["id"] for q in questions] == ["tally", "website", "windows", "email", "remote", "payments", "database"]
    assert questions[0]["question"] == "Do you use Tally for accounts? Which version?"
    for question in QUESTIONS:   # every answer is valid input, and every question can be skipped
        assert question["answers"][0][2] is None


def test_questionnaire_answers_create_self_reported_rows(stored_db):
    status, result = answer({"tally": "prime4", "website": "unknown", "windows": "win10", "remote": "no"})
    assert status == 200 and result["ok"]
    assert result["created"] == ["Accounts computer (Tally)", "Company website", "Staff computers"]
    assert 'Company website: version of WordPress is missing (saved; add it later so CRQ can check it for known security holes)' in result["warnings"]
    assert count(stored_db) == 14
    with Session(stored_db) as db:
        tally = db.scalar(select(Asset).where(Asset.name == "Accounts computer (Tally)"))
        assert tally.source == "self-reported" and tally.criticality_tier == "critical" and tally.internet_facing is False
        assert [(s.vendor, s.product, s.version) for s in tally.software] == [("Tally Solutions", "TallyPrime", "4")]
        assert tally.loss_likely_inr is None    # not asked here; S2-T5 shows it as missing
        website = db.scalar(select(Asset).where(Asset.name == "Company website"))
        assert website.software[0].version is None and website.internet_facing is True
    names = {a["name"]: a["source"] for a in inventory_api.inventory_list(OWNER)["assets"]}
    assert names["Staff computers"] == "self-reported" and names["Logistics Customer Portal"] == "imported"


def test_questionnaire_all_no_adds_nothing(stored_db):
    status, result = answer({q["id"]: "no" for q in QUESTIONS})
    assert status == 200 and result["created"] == [] and count(stored_db) == 11


def test_questionnaire_bad_answers_save_nothing(stored_db):
    status, result = answer({"tally": "prime4", "windows": "windows95", "pets": "cat"})
    assert status == 422 and not result["ok"]
    assert any("unknown answer 'windows95'" in e for e in result["errors"])
    assert "unknown question 'pets'" in result["errors"]
    assert count(stored_db) == 11     # all or nothing: Tally was not saved either


def test_questionnaire_answering_twice_is_refused(stored_db):
    assert answer({"payments": "razorpay"})[1]["ok"]
    status, result = answer({"payments": "payu", "database": "mysql"})
    assert status == 422 and "already exists" in result["errors"][0]
    assert count(stored_db) == 12


def test_questionnaire_rejects_non_object(stored_db):
    status, result = answer(["tally"])
    assert status == 422 and not result["ok"]
