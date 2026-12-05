"""S9-T5: the landing page is plain static files: nothing loaded from the internet, every local file exists,
no personal or private data, readable on a phone."""
import re

from app.config import ROOT

SITE = ROOT / "site"
PAGE = (SITE / "index.html").read_text()
CSS = (SITE / "style.css").read_text()


def test_site_files_exist():
    for name in ("index.html", "style.css", "README.md", "img/dashboard.png", "img/login.png"):
        assert (SITE / name).is_file(), name


def test_site_loads_nothing_from_the_internet():
    assert "<script" not in PAGE.lower()
    for url in re.findall(r'(?:src|href)="([^"]+)"', PAGE):
        if url.startswith("#"):
            continue
        assert not re.match(r"[a-z]+:", url), url          # no http(s): files, fonts or CDNs
        assert (SITE / url).is_file(), url
    assert "@import" not in CSS
    for url in re.findall(r"url\(([^)]+)\)", CSS):   # WF-1: only the local copies of the wireframe's fonts
        assert url.startswith("fonts/") and (SITE / url).is_file(), url


def test_site_images_have_alt_text_and_size():
    for tag in re.findall(r"<img [^>]+>", PAGE):
        assert re.search(r'alt="[^"]{10,}"', tag) and "width=" in tag and "height=" in tag


def test_site_is_made_for_phones_and_dark_mode():
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in PAGE
    assert "prefers-color-scheme: dark" in CSS and "max-width: 760px" in CSS


def test_site_has_no_private_data_or_secrets():
    text = PAGE + CSS + (SITE / "README.md").read_text()
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", PAGE)
    for word in ("evergreen.db", "CRQ_SECRET_KEY", "SENTRY_DSN", "token=", "password"):
        assert word not in text
    assert "fictional" in PAGE or "made-up" in PAGE


def test_site_is_kept_out_of_the_docker_image():
    assert "site/" in (ROOT / ".dockerignore").read_text().split()
