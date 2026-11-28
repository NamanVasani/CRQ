"""Login rate limits (S7-T1): stop password guessing.

A sliding window kept in memory (CRQ is one process on one computer; nothing to install):
- per e-mail address: at most LOGIN_FAILURES_PER_EMAIL wrong passwords in WINDOW_SECONDS;
- per computer (IP address): at most LOGIN_TRIES_PER_IP tries of any kind in WINDOW_SECONDS;
- sign-up: at most SIGNUPS_PER_IP tries per computer in WINDOW_SECONDS.
When a limit is reached, CRQ answers "429 Too Many Requests" with how long to wait, without even
checking the password. A restart forgets the counts (acceptable for a local app; written down).
"""
import threading
import time
from collections import defaultdict, deque

WINDOW_SECONDS = 15 * 60
LOGIN_FAILURES_PER_EMAIL = 5
LOGIN_TRIES_PER_IP = 30
SIGNUPS_PER_IP = 10


class SlidingWindow:
    def __init__(self, limit, window=WINDOW_SECONDS, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def _trim(self, key):
        hits, cutoff = self.hits[key], self.clock() - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if not hits:
            self.hits.pop(key, None)
        return hits

    def wait_seconds(self, key):
        """0 when another try is allowed, else the seconds until one is."""
        with self.lock:
            hits = self._trim(key)
            if len(hits) < self.limit:
                return 0
            return max(1, int(hits[0] + self.window - self.clock()) + 1)

    def add(self, key):
        with self.lock:
            self.hits[key].append(self.clock())

    def clear(self, key):
        with self.lock:
            self.hits.pop(key, None)


failed_logins = SlidingWindow(LOGIN_FAILURES_PER_EMAIL)
login_tries = SlidingWindow(LOGIN_TRIES_PER_IP)
signup_tries = SlidingWindow(SIGNUPS_PER_IP)


def reset_all():
    """Forget every count (used by tests)."""
    for window in (failed_logins, login_tries, signup_tries):
        with window.lock:
            window.hits.clear()
