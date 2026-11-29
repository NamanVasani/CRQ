"""Docker health check (S9-T1): healthy only when CRQ answers 200 on /health/ready (database ready).

Uses only the Python standard library (the slim image has no curl). Exit 0 = healthy, 1 = not.
"""
import sys
from urllib.request import urlopen

URL = "http://127.0.0.1:8002/health/ready"


def check(url=URL, opener=urlopen):
    try:
        with opener(url, timeout=4) as answer:
            return answer.status == 200
    except Exception:   # not started yet, 503 (database not ready), crashed …
        return False


if __name__ == "__main__":
    sys.exit(0 if check() else 1)
