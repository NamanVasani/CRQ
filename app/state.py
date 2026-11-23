"""Process-wide live state, shared by the API, the live loop and the demo simulation.

Each object exists exactly once. Other modules import and mutate these same objects.
"""
import numpy as np

from app.config import LIVE_SEED

clients = set()
poll_status = {"state": "starting", "last_poll": None, "errors": []}
live_state = {"sequence": 0, "cycle": 0}

live_rng = np.random.default_rng(seed=LIVE_SEED)
live_rng_start = live_rng.bit_generator.state

# Demo mode only: simulated values shown on the dashboard instead of the stored ones.
# "assets" maps asset id -> simulated risk numbers, alerts, risk multiplier and drift scale; "intel" maps CVE id -> simulated
# EPSS/CVSS/KEV. Both stay empty in real mode. Nothing in here is ever written to a database (R07).
demo_overlay = {"assets": {}, "intel": {}}
