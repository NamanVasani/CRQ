"""S9-T6: the documentation stays complete and correct: every local link works, every setting CRQ reads is
explained in INSTALL.md, and the docs never name secrets or private data."""
import re

from app.config import ROOT

DOCS = [ROOT / "README.md", ROOT / "SECURITY.md", ROOT / "docs" / "INSTALL.md", ROOT / "docs" / "USER_GUIDE.md",
        ROOT / "docs" / "LICENSE_CHOICES.md", ROOT / "docs" / "deploy" / "ORACLE_DEMO.md"]


def test_docs_exist():
    for path in DOCS:
        assert path.is_file(), path


def test_docs_local_links_work():
    for path in DOCS:
        for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text()):
            if re.match(r"[a-z]+:", target) or target.startswith("#"):
                continue
            file = target.split("#")[0]
            assert (path.parent / file).exists(), f"{path.name}: broken link {target}"


def test_docs_explain_every_setting_crq_reads():
    code = "\n".join(p.read_text() for p in (ROOT / "app").rglob("*.py"))
    names = set(re.findall(r'(?:getenv|env_setting)\("([A-Z_]+)"', code))
    assert len(names) > 20
    install = (ROOT / "docs" / "INSTALL.md").read_text()
    missing = sorted(name for name in names if f"`{name}`" not in install)
    assert missing == [], f"settings not explained in docs/INSTALL.md: {missing}"


def test_docs_install_keeps_the_fixed_port_and_commands():
    install = (ROOT / "docs" / "INSTALL.md").read_text()
    readme = (ROOT / "README.md").read_text()
    for text in (install, readme):
        assert "http://127.0.0.1:8002" in text and "docker compose up --build" in text
        assert ".venv/bin/python run.py" in text and "-c requirements-lock.txt" in text


def test_docs_readme_has_badge_license_status_and_doc_index():
    readme = (ROOT / "README.md").read_text()
    assert "actions/workflows/ci.yml/badge.svg" in readme
    assert "No license has been chosen yet" in readme and "docs/LICENSE_CHOICES.md" in readme
    choices = (ROOT / "docs" / "LICENSE_CHOICES.md").read_text()
    for option in ("MIT", "AGPL-3.0", "Source-available"):
        assert option in choices


def test_docs_name_no_secrets():
    secret_value = re.compile(r"(?:TOKEN|API_KEY|SECRET_KEY|DSN)=\S{8,}")
    for path in DOCS:
        assert not secret_value.search(path.read_text()), path.name
