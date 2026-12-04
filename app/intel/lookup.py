"""Check new software at once (R1-A): saved feed copies first, a background NVD lookup only when needed.

When software is added, edited or imported, recalculate_risk() calls prepare(db):
1. every recognised product with an NVD name (CPE) but no affected-version data in the database yet is
   loaded from the saved NVD copy in the feed cache (data/feeds/nvd), if there is one. That is local and
   fast, so the status is right on the very next screen, offline too;
2. products with no saved copy are put in a queue. A background thread asks NVD for them one at a time
   (NVD without an API key is slow and often answers 429), loads the ranges and recalculates the risk.
   Saving never waits for NVD. Until the answer arrives the product shows "Checking…"; if NVD can't be
   reached it shows "Not checked yet" and the daily refresh tries again.

CRQ_NVD_QUEUE=off keeps the thread from starting (the tests use this): queued products then show
"Not checked yet" instead of "Checking…".
"""
import logging
import os
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import LOGGER_NAME
from app.db.models import Software, VulnRange
from app.intel import adapters
from app.intel.names import match

log = logging.getLogger(LOGGER_NAME)

# cpe -> "queued" | "running" | "failed" | "done" (done: NVD answered, maybe with no CVEs at all)
state = {}
_lock = threading.Lock()
_worker = None


def queue_enabled():
    return os.getenv("CRQ_NVD_QUEUE", "on").strip().lower() not in ("off", "0", "false", "no")


def has_ranges(db, cpe):
    return db.scalar(select(VulnRange.id).where(VulnRange.product == cpe).limit(1)) is not None


def saved_copy(cpe):
    return adapters.read_cache("nvd", f"product-{cpe}")


def lookup_state(db, cpe):
    """"ready" (ranges loaded, or NVD said it has none), "checking", or "not_checked"."""
    if has_ranges(db, cpe) or state.get(cpe) == "done":
        return "ready"
    if saved_copy(cpe) is not None:
        return "ready"   # a saved answer with no CVEs: checked, nothing listed
    return "checking" if state.get(cpe) in ("queued", "running") else "not_checked"


def wanted_cpes(db):
    cpes = set()
    for software in db.scalars(select(Software)):
        found = match(software.vendor, software.product)
        if found and found.cpe and not found.cloud:
            cpes.add(found.cpe)
    return sorted(cpes)


def prepare(db):
    """Load saved NVD copies for products without range data; queue the rest. Returns the queued CPEs."""
    from app.intel.ranges import load_nvd
    queued = []
    for cpe in wanted_cpes(db):
        if has_ranges(db, cpe) or state.get(cpe) in ("queued", "running", "done"):
            continue
        cached = saved_copy(cpe)
        if cached is not None:
            load_nvd(db, cached["data"])
            continue
        queued.append(cpe)
    db.flush()
    if queued:
        enqueue(queued)
    return queued


def enqueue(cpes):
    global _worker
    with _lock:
        for cpe in cpes:
            if state.get(cpe) not in ("queued", "running"):
                state[cpe] = "queued" if queue_enabled() else "failed"
        if queue_enabled() and (_worker is None or not _worker.is_alive()):
            _worker = threading.Thread(target=run_queue, name="crq-nvd-lookup", daemon=True)
            _worker.start()


def run_queue():
    """Work through the queue (also callable directly). Each product: NVD (or saved copy), ranges, risk."""
    from app.intel.ranges import load_nvd
    from app.services import assessment
    while True:
        with _lock:
            cpe = next((c for c, s in sorted(state.items()) if s == "queued"), None)
            if cpe is None:
                return
            state[cpe] = "running"
        try:
            result = adapters.nvd_product(cpe)
            with Session(assessment.engine) as db:
                load_nvd(db, result.data)
                db.commit()
                assessment.recalculate_risk(db)
            state[cpe] = "done"
        except Exception as exc:   # no internet, NVD 429 after retries …: the daily refresh tries again
            log.warning("NVD lookup for %s failed: %s", cpe, exc)
            state[cpe] = "failed"
