"""S10: the research notes stay private (roles only, no contact details or secrets) and every local link works."""
import re

from app.config import ROOT

RESEARCH = ROOT / "docs" / "research"
EVIDENCE = ROOT / "docs" / "evidence" / "S10"

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
SECRET = re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}|rzp_(live|test)_\w+|ghp_\w+")


def _files():
    return sorted(RESEARCH.glob("*.md")) + sorted(EVIDENCE.glob("*.md"))


def test_research_files_exist():
    for name in ("README.md", "interview_questions.md", "interviews.md", "pilot_guide.md", "pilots.md"):
        assert (RESEARCH / name).is_file(), name


def test_research_has_no_contact_details_or_secrets():
    for path in _files():
        text = path.read_text()
        assert not EMAIL.search(text), f"{path.name}: e-mail address"
        assert not PHONE.search(text), f"{path.name}: phone number"
        assert not SECRET.search(text), f"{path.name}: looks like a secret"


def test_privacy_checks_catch_bad_text():
    assert EMAIL.search("write to someone@example.com")
    assert PHONE.search("call +91 98765 43210") and PHONE.search("9876543210")
    assert not PHONE.search("652 tests, 15 clients, ₹2,00,000")
    assert SECRET.search("key rzp_test_abcdef123")


def test_research_local_links_work():
    for path in _files():
        for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text()):
            if re.match(r"[a-z]+:", target) or target.startswith("#"):
                continue
            assert (path.parent / target.split("#")[0]).exists(), f"{path.name}: broken link {target}"


def test_interview_notes_have_ten_slots_and_roles_only():
    text = (RESEARCH / "interviews.md").read_text()
    assert len(re.findall(r"^## Interview \d+$", text, re.M)) == 10
    assert text.count("**Role:**") == 10


def test_pilot_guide_keeps_data_local_and_uses_the_anonymiser():
    guide = (RESEARCH / "pilot_guide.md").read_text()
    assert "python -m app.inventory.anonymise" in guide and "stays on their laptop" in guide
    assert "http://127.0.0.1:8002" in guide
    assert len(re.findall(r"^## Pilot \d$", (RESEARCH / "pilots.md").read_text(), re.M)) == 3


def test_pilot_problem_template_is_private_and_scored():
    template = (ROOT / ".github" / "ISSUE_TEMPLATE" / "pilot_problem.md").read_text()
    assert "never names" in template and "never real data" in template and "hurt × often" in template
    assert not EMAIL.search(template) and not PHONE.search(template)


def test_fixes_evidence_is_honest_until_pilots_exist():
    text = (EVIDENCE / "S10-T3-fixes.md").read_text()
    assert "blocked" in text and text.count("| ⏳ |") == 5


def test_linkedin_numbers_come_from_the_evidence():
    drafts = (RESEARCH / "linkedin_drafts.md").read_text()
    eda = (ROOT / "docs" / "evidence" / "S5" / "S5-T2-eda.md").read_text()
    model = (ROOT / "docs" / "evidence" / "S6" / "S6-T6-evaluation.md").read_text()
    post1, post2 = drafts.split("## Post 2")[0].split("## Post 1")[1], drafts.split("## Post 2")[1].split("## Post 3")[0]
    for number in ("413,855", "0.44%", "54%", "0.90%", "99%", "89%"):
        assert number in post1 and number in eda, number
    for number in ("0.054", "0.047", "2–3×"):
        assert number in post2 and number in model, number


def test_linkedin_drafts_are_not_marked_posted():
    assert "Claude never posts" in (RESEARCH / "linkedin_drafts.md").read_text()
    assert (EVIDENCE / "S10-T4-posts.md").read_text().count("| ⏳ |") == 3


def test_decision_lists_options_and_no_payment_code_exists():
    text = (RESEARCH / "decision.md").read_text()
    for option in ("A · Charge (Razorpay)", "B · Keep it free", "C · Open source", "D · Portfolio", "E · Continue later"):
        assert option in text
    assert "**Chosen option(s):** _" in text   # Naman's choice, not Claude's
    code = "\n".join(p.read_text() for p in (ROOT / "app").rglob("*.py"))
    assert "rzp_live_" not in code and "rzp_test_" not in code and "razorpay" not in code.lower()
