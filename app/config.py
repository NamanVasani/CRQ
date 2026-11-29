"""All settings in one place: paths, database address, feed URLs and simulation constants."""
import os
from pathlib import Path

from sqlalchemy.engine import make_url

# Project root (the CRQ folder), one level above this package.
ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = Path(__file__).resolve().parent / "web"

DATA_MODES = ("real", "demo")


def sqlite_file(url):
    """The resolved file path of a SQLite URL, or None for other databases and in-memory SQLite."""
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite" or parsed.database in (None, "", ":memory:"):
        return None
    return Path(parsed.database).resolve()


def resolve_database_url(mode, real_url, demo_url):
    """Pick the database for a data mode.

    real: the real database (no simulated events ever run).
    demo: a separate demo database, which must never be the real one.
    """
    if mode not in DATA_MODES:
        raise ValueError(f"DATA_MODE must be one of {DATA_MODES}, got {mode!r}")
    if mode == "real":
        return real_url
    if demo_url == real_url or (sqlite_file(demo_url) and sqlite_file(demo_url) == sqlite_file(real_url)):
        raise ValueError("Demo mode must use a different database from real mode; refusing to mix demo and real data")
    return demo_url


# real (default): real threat intel only. demo: simulated "live" events on a separate database.
DATA_MODE = os.getenv("DATA_MODE", "real").strip().lower()
REAL_DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///evergreen.db")
DEMO_DATABASE_URL = os.getenv("DEMO_DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'demo.db'}")
DATABASE_URL = resolve_database_url(DATA_MODE, REAL_DATABASE_URL, DEMO_DATABASE_URL)


def check_public_demo(mode, public):
    """S9-T3: the public online demo (CRQ_PUBLIC_DEMO=on) only ever runs on demo data."""
    if public and mode != "demo":
        raise ValueError("CRQ_PUBLIC_DEMO=on needs DATA_MODE=demo: the public demo never uses real data")


PUBLIC_DEMO = os.getenv("CRQ_PUBLIC_DEMO", "off").strip().lower() in ("on", "1", "true", "yes")
check_public_demo(DATA_MODE, PUBLIC_DEMO)

# EPSS model v4/v5 still uses FIRST's API v1 path.
EPSS_URL = "https://api.first.org/data/v1/epss"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"

ITERATIONS = 10_000
LIVE_SEED = 42
EVENT_MEAN_SECONDS = 22.5
NEW_FLAG_SECONDS = 7

# A threat-data source with no successful download for this long is reported as "stale".
FEED_STALE_AFTER_HOURS = 48

# A browser that takes longer than this to accept one live update is dropped (it reconnects itself).
WEBSOCKET_SEND_TIMEOUT_SECONDS = 5.0

LOGGER_NAME = "evergreen-risk"
