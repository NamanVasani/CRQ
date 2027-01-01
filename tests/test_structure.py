"""Guards for the S1-T1 package layout: the entry point, page location and public API stay stable."""
import main
from app.config import ROOT, WEB_DIR
from app.main import app


def test_entry_point_exposes_the_package_app():
    assert main.app is app


def test_dashboard_page_and_seed_file_exist():
    assert (WEB_DIR / "index.html").is_file()
    assert (ROOT / "assets.json").is_file()


def test_public_api_paths():
    assert sorted(app.openapi()["paths"]) == [
        "/api/ai/explain", "/api/ai/language", "/api/ai/status", "/api/alerts", "/api/alerts/channels", "/api/alerts/channels/email", "/api/alerts/channels/telegram/link",
        "/api/alerts/channels/telegram/link/check", "/api/alerts/channels/{channel}", "/api/alerts/channels/{channel}/test", "/api/assessments", "/api/assessments/compare", "/api/assessments/{assessment_id}", "/api/assessments/{assessment_id}/verify", "/api/audit",
        "/api/auth/2fa", "/api/auth/2fa/disable", "/api/auth/2fa/enable", "/api/auth/2fa/setup",
        "/api/auth/login", "/api/auth/login/2fa", "/api/auth/logout", "/api/auth/me", "/api/auth/password", "/api/auth/signup", "/api/auth/status", "/api/backups", "/api/backups/drill",
        "/api/dashboard", "/api/export/{name}", "/api/findings", "/api/findings/{finding_id}", "/api/inventory", "/api/inventory/assets", "/api/inventory/assets/undo", "/api/inventory/assets/{asset_id}",
        "/api/inventory/catalogue", "/api/inventory/catalogue/{entry_id}/versions", "/api/inventory/end-of-life",
        "/api/inventory/import", "/api/inventory/quality", "/api/inventory/questionnaire", "/api/inventory/software",
        "/api/inventory/software/{asset_id}/{software_id}", "/api/inventory/status", "/api/inventory/template.csv", "/api/inventory/template.xlsx", "/api/inventory/uploads", "/api/inventory/uploads/{job_id}", "/api/inventory/uploads/{job_id}/cancel", "/api/inventory/uploads/{job_id}/save", "/api/invites/accept", "/api/jobs",
        "/api/orgs", "/api/orgs/current", "/api/orgs/current/invites", "/api/orgs/current/invites/{invite_id}",
        "/api/orgs/current/members", "/api/orgs/current/members/{user_id}", "/api/orgs/current/members/{user_id}/2fa", "/api/orgs/switch",
        "/api/planner/options", "/api/planner/plan", "/api/report",
        "/api/risk/controls", "/api/risk/explain", "/api/risk/lambda-rule", "/api/risk/lambda/{asset_id}", "/api/risk/scenarios", "/api/risk/scenarios/{key}", "/api/risk/shared",
        "/api/v2/account/delete", "/api/v2/actions", "/api/v2/actions/done", "/api/v2/actions/version", "/api/v2/alerts", "/api/v2/alerts/resolved", "/api/v2/business/questions", "/api/v2/business/wizard", "/api/v2/calibration", "/api/v2/habits", "/api/v2/insurer", "/api/v2/profile", "/api/v2/reports", "/api/v2/reports/sent", "/api/v2/summary", "/api/v2/whatif",
        "/health", "/health/feeds", "/health/live", "/health/ready",
    ]
