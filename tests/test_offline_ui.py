"""S1-T12: the dashboard loads everything from CRQ itself, so it works offline and tells no one else
when it is opened. Chart.js is a pinned local copy with its MIT licence."""
import re

from app.config import WEB_DIR
from app.main import app

PAGE_FILES = [WEB_DIR / "index.html", WEB_DIR / "login.html", WEB_DIR / "static" / "css" / "crq.css", WEB_DIR / "static" / "css" / "report.css",
              WEB_DIR / "static" / "js" / "app.js",
              WEB_DIR / "static" / "js" / "auth.js",
              WEB_DIR / "static" / "js" / "busy.js",
              WEB_DIR / "static" / "js" / "dashboard.js",
              WEB_DIR / "static" / "js" / "upload.js",
              WEB_DIR / "static" / "js" / "mybusiness.js",
              WEB_DIR / "static" / "js" / "howcalc.js",
              WEB_DIR / "static" / "js" / "actionplan.js",
              WEB_DIR / "static" / "js" / "alerts.js",
              WEB_DIR / "static" / "js" / "reports.js",
              WEB_DIR / "static" / "js" / "settings.js",
              WEB_DIR / "static" / "js" / "login.js",
              WEB_DIR / "static" / "js" / "password-eye.js",
              WEB_DIR / "static" / "js" / "report.js"]


def test_offline_page_files_load_nothing_from_the_internet():
    for path in PAGE_FILES:
        assert not re.search(r"https?://", path.read_text()), f"{path.name} refers to an internet address"


def test_offline_every_local_file_the_page_uses_exists():
    page = (WEB_DIR / "index.html").read_text()
    used = re.findall(r'(?:src|href)="(/static/[^"]+)"', page)
    assert sorted(used) == ["/static/css/crq.css", "/static/js/actionplan.js", "/static/js/alerts.js", "/static/js/app.js", "/static/js/auth.js", "/static/js/busy.js", "/static/js/dashboard.js", "/static/js/howcalc.js", "/static/js/mybusiness.js", "/static/js/password-eye.js", "/static/js/remove.js", "/static/js/reports.js", "/static/js/settings.js", "/static/js/upload.js"]   # WF-1: the wireframe app
    for url in used:
        assert (WEB_DIR / url.removeprefix("/")).is_file()
    login = re.findall(r'(?:src|href)="(/static/[^"]+)"', (WEB_DIR / "login.html").read_text())
    assert sorted(login) == ["/static/css/crq.css", "/static/js/login.js", "/static/js/password-eye.js"]   # S7-T1 login page


def test_offline_chartjs_is_the_pinned_version_with_its_licence():
    assert "Chart.js v4.4.7" in (WEB_DIR / "static" / "vendor" / "chart.umd.js").read_text()[:200]
    assert "The MIT License" in (WEB_DIR / "static" / "vendor" / "chart.js-LICENSE.md").read_text()


def test_offline_static_folder_is_served():
    assert any(getattr(route, "path", None) == "/static" for route in app.routes)


def test_offline_ui_has_no_flashing_animations():
    for path in PAGE_FILES:
        text = path.read_text()
        assert "@keyframes" not in text and "animate-pulse" not in text and "arrival-glow" not in text
