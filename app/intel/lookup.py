"""Check new software at once (R1-A): saved feed copies first, a background NVD lookup only when needed.

C2 (user test, Jan 2027): "ready" means that this product's OWN full list was loaded (table product_downloads), for
EVERY name NVD uses for it. A few rows left behind by another product's download never count.

When software is added, edited or imported, recalculate_risk() calls prepare(db):
1. a recognised product whose full list is not loaded yet is loaded from the saved NVD copy in the feed cache
   (data/feeds/nvd), if there is one. That is local and fast, so the status is right on the very next screen, offline
   too. A database from before product_downloads existed already holds those rows: then it is only noted, not loaded again;
2. products with no saved copy are put in a queue. A background thread asks NVD for them one at a time, first come first
   served (NVD without an API key is slow and often answers 429), loads the list and recalculates the businesses that
   use the product. Saving never waits for NVD. Until the answer arrives the product shows "Checking…"; if NVD can't be
   reached it shows "Not checked yet" and CRQ tries again after RETRY_MINUTES, and in the daily refresh.

CRQ_NVD_QUEUE=off keeps the threads from starting (the tests use this): queued products then show
"Not checked yet" instead of "Checking…".
"""
import logging
import os
import threading
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import LOGGER_NAME
from app.db.models import Asset, ProductDownload, Software, VulnRange, asset_software
from app.intel import adapters, editions
from app.intel.names import match

log = logging.getLogger(LOGGER_NAME)

# cpe -> "queued" | "running" | "failed" | "done" (done: NVD answered, maybe with no CVEs at all)
state = {}
RETRY_MINUTES = (1, 5, 15, 30, 60)   # after a failed download: wait this long, then the hourly check and the daily refresh
_lock = threading.Lock()
_worker = None


def queue_enabled():
    return os.getenv("CRQ_NVD_QUEUE", "on").strip().lower() not in ("off", "0", "false", "no")


def has_ranges(db, cpe):
    """True when this product's own full list was loaded (never because another product left a few rows)."""
    return db.get(ProductDownload, cpe) is not None


def has_all(db, cpes):
    return all(has_ranges(db, cpe) for cpe in _names(cpes))


def saved_copy(cpe):
    return adapters.read_cache("nvd", f"product-{cpe}")


def _names(cpes):
    return (cpes,) if isinstance(cpes, str) else tuple(cpes)


def lookup_state(db, cpes):
    """"ready" (the full list of every NVD name is loaded), "checking" (queued or running), or "not_checked"."""
    missing = [cpe for cpe in _names(cpes) if not has_ranges(db, cpe)]
    if not missing:
        return "ready"
    return "checking" if any(state.get(cpe) in ("queued", "running") for cpe in missing) else "not_checked"


def listed(db, cpes):
    """(problems NVD lists with versions, problems it lists without any version) for the product, all its names."""
    rows = [row for row in (db.get(ProductDownload, cpe) for cpe in _names(cpes)) if row]
    unversioned = sum(row.unversioned or 0 for row in rows)
    return sum(row.cves for row in rows) - unversioned, unversioned


QUIET_YEARS = 5


def quiet_since(db, cpes):
    """The year of the product's newest entry when the public list stopped following it (nothing new for QUIET_YEARS years
    while it went on for other products), else None. NVD files new IIS problems under Windows and new Opera problems under
    Chrome: "nothing found" under the old name proves nothing."""
    year = func.max(func.substr(VulnRange.cve_id, 5, 4))
    newest = db.scalar(select(year).where(VulnRange.product.in_(_names(cpes))))
    if "newest_cve_year" not in db.info:
        db.info["newest_cve_year"] = db.scalar(select(year))
    return int(newest) if newest and int(newest) + QUIET_YEARS <= int(db.info["newest_cve_year"]) else None


def wanted_cpes(db, org_id=None):
    """Every NVD name of the software in use, in the order it was added."""
    query = select(Software.vendor, Software.product, Software.version).where(Software.id.in_(select(asset_software.c.software_id)))
    if org_id is not None:
        query = query.where(Software.id.in_(select(asset_software.c.software_id).join(Asset, Asset.id == asset_software.c.asset_id)
                                            .where(Asset.org_id == org_id)))
    cpes = {}
    for vendor, product, version in db.execute(query.order_by(Software.id)):
        cpes.update(dict.fromkeys(editions.cpes(match(vendor, product), product, version)))
    return list(cpes)


def already_loaded(db, cpe, answer):
    """True when every CVE of this saved copy that names the product already has its rows: a database from before
    product_downloads existed. Then nothing has to be loaded again."""
    from app.intel.ranges import parse_nvd
    expected = {item["cve"]["id"] for item in answer.get("vulnerabilities") or [] if item.get("cve", {}).get("id")
                and any(row["product"] == cpe for row in parse_nvd(item["cve"]))}
    return bool(expected) and expected <= set(db.scalars(select(VulnRange.cve_id).where(
        VulnRange.product == cpe, VulnRange.source == "nvd").distinct()))


def prepare(db, org_id=None):
    """Load saved NVD copies for products not loaded yet; queue the rest. Commits after each product (short write
    transactions). Returns the queued CPEs."""
    from app.intel.ranges import load_product, mark_complete
    queued = []
    for cpe in wanted_cpes(db, org_id):
        if has_ranges(db, cpe):
            continue
        cached = saved_copy(cpe)
        if cached is not None:
            if already_loaded(db, cpe, cached["data"]):
                mark_complete(db, cpe, cached["data"])
            else:
                load_product(db, cpe, cached["data"])
            db.commit()
            continue
        if state.get(cpe) not in ("queued", "running"):
            queued.append(cpe)
    if queued:
        enqueue(queued)
    return queued


def enqueue(cpes):
    global _worker
    with _lock:
        for cpe in cpes:
            if state.get(cpe) not in ("queued", "running"):
                state.pop(cpe, None)   # to the end of the line: first come, first served
                state[cpe] = "queued" if queue_enabled() else "failed"
        if queue_enabled() and (_worker is None or not _worker.is_alive()):
            _worker = threading.Thread(target=_work, name="crq-nvd-lookup", daemon=True)
            _worker.start()


def _work():
    """The background thread: the queue, then failed products again after a growing pause."""
    global _worker
    tries = 0
    while True:
        run_queue()
        with _lock:   # inside the lock: a product queued from now on starts a new thread
            if any(status == "queued" for status in state.values()):
                continue
            if tries == len(RETRY_MINUTES) or "failed" not in state.values():
                _worker = None
                return
        deadline = time.monotonic() + RETRY_MINUTES[tries] * 60
        tries += 1
        while time.monotonic() < deadline:
            time.sleep(2)
            run_queue()   # new software does not wait for the pause
        with _lock:
            state.update({cpe: "queued" for cpe, status in state.items() if status == "failed"})


def orgs_using(db, cpe):
    """The businesses that run this product: only they are recalculated."""
    rows = db.execute(select(Asset.org_id, Software.vendor, Software.product, Software.version).distinct()
                      .join(asset_software, asset_software.c.asset_id == Asset.id)
                      .join(Software, Software.id == asset_software.c.software_id)).all()
    return sorted({org for org, vendor, product, version in rows if cpe in editions.cpes(match(vendor, product), product, version)})


def run_queue():
    """Work through the queue (also callable directly). Each product: NVD (or saved copy), ranges, risk."""
    from app.intel.ranges import load_product
    from app.services import assessment
    while True:
        with _lock:
            cpe = next((c for c, s in state.items() if s == "queued"), None)
            if cpe is None:
                return
            state[cpe] = "running"
        try:
            result = adapters.nvd_product(cpe)
            with Session(assessment.engine) as db:
                load_product(db, cpe, result.data)
                db.commit()
                state[cpe] = "done"   # before the recalculation, so its result never says "Checking…"
                for org_id in orgs_using(db, cpe):
                    assessment.recalculate_risk(db, org_id=org_id)
        except Exception as exc:   # no internet, NVD 429 after retries …: tried again later
            log.warning("NVD lookup for %s failed: %s", cpe, exc)
            state[cpe] = "failed"
