"""All settings in one place: paths, database address, feed URLs and simulation constants."""
import os
from pathlib import Path

# Project root (the CRQ folder), one level above this package.
ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = Path(__file__).resolve().parent / "web"

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///evergreen.db")

# EPSS model v4/v5 still uses FIRST's API v1 path.
EPSS_URL = "https://api.first.org/data/v1/epss"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"

ITERATIONS = 10_000
LIVE_SEED = 42
EVENT_MEAN_SECONDS = 22.5
NEW_FLAG_SECONDS = 7

LOGGER_NAME = "evergreen-risk"
