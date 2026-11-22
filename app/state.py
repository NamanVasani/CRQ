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
