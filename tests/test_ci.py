"""S9-T2: the CI robot (GitHub Actions) runs lint → tests (with a browser, none skipped) → Docker build,
publishes the image only from main, uses only the built-in GITHUB_TOKEN and keeps minutes low."""
import re

import yaml

from app.config import ROOT

WORKFLOW_TEXT = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
WORKFLOW = yaml.safe_load(WORKFLOW_TEXT)
JOBS = WORKFLOW["jobs"]
MAIN_ONLY = "github.event_name == 'push' && github.ref == 'refs/heads/main'"


def steps(job):
    return JOBS[job]["steps"]


def runs(job):
    return "\n".join(step.get("run", "") for step in steps(job))


def test_ci_runs_on_pull_requests_and_main_only_once():
    triggers = WORKFLOW.get("on") or WORKFLOW.get(True)   # YAML 1.1 reads the key "on" as True
    assert triggers["pull_request"]["branches"] == ["main"]
    assert triggers["push"]["branches"] == ["main"]       # branch pushes run only through their PR
    assert WORKFLOW["concurrency"]["cancel-in-progress"] is True


def test_ci_order_is_lint_then_tests_then_docker():
    assert "needs" not in JOBS["lint"]
    assert JOBS["test"]["needs"] == "lint" and JOBS["docker"]["needs"] == "test"
    assert "ruff check" in runs("lint")
    assert (ROOT / "ruff.toml").is_file()


def test_ci_runs_every_test_with_a_browser_and_none_skipped():
    text = runs("test")
    assert "playwright install --with-deps chromium" in text and "python -m pytest" in text
    assert "skipped" in text and "exit 1" in text and "set -o pipefail" in text
    assert "-c requirements-lock.txt" in text


def test_ci_caches_to_save_minutes():
    setup = next(s for s in steps("test") if s.get("uses", "").startswith("actions/setup-python"))
    assert setup["with"]["cache"] == "pip"
    assert any(s.get("uses", "").startswith("actions/cache") and "ms-playwright" in s["with"]["path"] for s in steps("test"))
    build = next(s for s in steps("docker") if s.get("uses", "").startswith("docker/build-push-action"))
    assert build["with"]["cache-from"] == "type=gha"


def test_ci_starts_the_image_and_waits_for_healthy():
    text = runs("docker")
    assert "docker run" in text and "Health.Status" in text and "healthy" in text
    assert " -p " not in text and "--publish" not in text
    assert "id -u" in text   # not root


def test_ci_publishes_only_from_main_with_the_builtin_token():
    publish = [s for s in steps("docker") if s.get("with", {}).get("push") is True]
    login = [s for s in steps("docker") if s.get("uses", "").startswith("docker/login-action")]
    assert len(publish) == 1 and len(login) == 1
    for step in publish + login:
        assert step["if"] == MAIN_ONLY
    assert next(s for s in steps("docker") if s.get("with", {}).get("tags") == "crq:ci")["with"]["push"] is False
    assert all(tag.startswith("ghcr.io/namanvasani/crq:") for tag in publish[0]["with"]["tags"].splitlines() if tag.strip())
    assert set(re.findall(r"secrets\.([A-Z_]+)", WORKFLOW_TEXT)) == {"GITHUB_TOKEN"}


def test_ci_permissions_are_minimal():
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert JOBS["docker"]["permissions"] == {"contents": "read", "packages": "write"}
    assert "permissions" not in JOBS["lint"] and "permissions" not in JOBS["test"]
    for job in JOBS:
        checkout = next(s for s in steps(job) if s.get("uses", "").startswith("actions/checkout"))
        assert checkout["with"]["persist-credentials"] is False


def test_ci_never_makes_anything_public():
    assert "visibility" not in WORKFLOW_TEXT.lower().replace("private", "")
    assert "gh repo edit" not in WORKFLOW_TEXT and "--visibility" not in WORKFLOW_TEXT


def test_ci_badge_is_in_the_readme():
    readme = (ROOT / "README.md").read_text()
    assert "actions/workflows/ci.yml/badge.svg" in readme


def test_ci_actions_are_pinned_to_exact_commits():
    """SEC-T1: a tag like @v7 can be moved by whoever controls the action; a 40-character commit can't."""
    used = re.findall(r"uses:\s*(\S+)", WORKFLOW_TEXT)
    assert used and all(re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", ref) for ref in used), used
    dependabot = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
    assert any(u["package-ecosystem"] == "github-actions" for u in dependabot["updates"])   # pins are kept fresh
