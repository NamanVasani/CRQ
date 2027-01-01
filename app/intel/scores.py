"""Attack scores for newly found problems, soon after software is added (C3, user test Jan 2027).

A ₹ figure needs, for every counted problem, its chance of being attacked (FIRST EPSS) and whether attackers use it now (CISA KEV).
Both used to arrive only in the nightly refresh, at the end of a queue that could take hours, so a first-day figure was
hundreds of times too low (WordPress ₹20 instead of ₹7,366) and looked final.

Now recalculate_risk() calls start(db): a background thread asks FIRST for the missing scores, 100 problems at a time, and
SAVES EACH BATCH as it arrives. KEV comes from the saved list (downloaded first when there is none). CVSS and "only knocks
it over" are read from the product's NVD copy that is already on this computer, so NVD is not asked once per problem. Then
the businesses concerned are recalculated.

figure(db, org_id) says how far a business's ₹ figure can be trusted; every screen and report uses it:
- "ready":   every program that can be checked was checked and every counted problem has its score;
- "working": something is being downloaded now → "Still working this out", never a low ₹ figure;
- "partial": it could not be downloaded (offline …) → "At least ₹X so far", and CRQ tries again by itself.
"""
import logging
import threading
import time

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.config import LOGGER_NAME
from app.db.models import COUNTED_LABELS, Asset, CVEIntel, FeedStatus, Finding, Software, asset_software
from app.intel import adapters, editions, impact, lookup
from app.intel.exactness import readable
from app.intel.names import match

log = logging.getLogger(LOGGER_NAME)
BATCH = 100
RETRY_MINUTES = (1, 5, 15, 30, 60)
NO_SCORE = and_(CVEIntel.epss_at.is_(None), CVEIntel.epss <= 0)   # a stored score above 0 was certainly answered
_lock = threading.Lock()
_worker = None
_running = False
_failed = False   # the last try did not work (offline …): only then may a page say "a download did not work"


def missing(db, org_id=None):
    """{CVE: {org ids}} of counted problems (and CVEs typed in by hand) whose attack score was never answered."""
    found = {}
    query = (select(Finding.cve_id, Asset.org_id).distinct().join(Asset, Asset.id == Finding.asset_id)
             .outerjoin(CVEIntel, CVEIntel.cve_id == Finding.cve_id)
             .where(Finding.label.in_(COUNTED_LABELS), or_(CVEIntel.cve_id.is_(None), NO_SCORE)))
    hand = (select(Software.id, Software.known_cves, Asset.org_id).distinct()
            .join(asset_software, asset_software.c.software_id == Software.id).join(Asset, Asset.id == asset_software.c.asset_id)
            .where(Software.known_cves != "[]"))
    if org_id is not None:
        query, hand = query.where(Asset.org_id == org_id), hand.where(Asset.org_id == org_id)
    for cve, org in db.execute(query):
        found.setdefault(cve, set()).add(org)
    typed = [(db.get(Software, software_id).cve_list, org) for software_id, _, org in db.execute(hand).all()]
    if typed:
        wanted = {cve for cves, _ in typed for cve in cves}
        known = set()
        for start in range(0, len(wanted), 500):
            known |= set(db.scalars(select(CVEIntel.cve_id).where(CVEIntel.cve_id.in_(sorted(wanted)[start:start + 500]),
                                                                  ~NO_SCORE)))
        for cves, org in typed:
            for cve in set(cves) - known:
                found.setdefault(cve, set()).add(org)
    return found


def _from_products(db, cve_ids):
    """{CVE: (CVSS, CVSS version, only denial of service)} from the NVD product copies saved on this computer. Each answer is
    also kept as that CVE's own saved copy, so the nightly refresh does not ask NVD for it again."""
    from app.intel.feeds import parse_nvd_cvss
    wanted, out = set(cve_ids), {}
    if not wanted:
        return out
    for cpe in sorted(set(db.scalars(select(Finding.product).where(Finding.label.in_(COUNTED_LABELS)).distinct()))):
        cached = adapters.read_cache("nvd", f"product-{cpe}")
        for item in (cached or {}).get("data", {}).get("vulnerabilities") or []:
            cve = (item.get("cve") or {}).get("id")
            if cve not in wanted or cve in out:
                continue
            answer = {"vulnerabilities": [item]}
            dos = impact.dos_only_from_nvd(answer)
            out[cve] = (*parse_nvd_cvss(answer), dos if dos is not None else cve in impact.KNOWN_DOS_ONLY)
            path = adapters.cache_path("nvd", f"cve-{cve}")
            if not path.is_file() or (adapters._saved_dates(path)[0] or "") < cached["fetched_at"]:
                adapters.write_cache(adapters.FeedResult(answer, "nvd", cached["fetched_at"], item["cve"].get("lastModified")), f"cve-{cve}")
    return out


def apply_saved(db, cve_ids):
    """CVSS and the denial-of-service mark from the saved product copies, for rows that exist. Commits."""
    found = _from_products(db, cve_ids)
    for row in db.scalars(select(CVEIntel)):
        if row.cve_id in found:
            score, version, dos = found[row.cve_id]
            if score is not None and (row.cvss, row.cvss_version) != (score, version):
                row.cvss, row.cvss_version = score, version
            if row.dos_only != dos:
                row.dos_only = dos
    db.commit()


def _kev_list():
    """CISA's list: the saved copy, or downloaded now when there is none (a new installation)."""
    from app.services.alerts import kev_from_cache
    saved, _ = kev_from_cache()
    return saved if saved is not None else adapters.kev().data


def save_batch(db, batch, epss, when, kev, details):
    """One batch of answers in one short transaction. A CVE FIRST has no score for is answered too: score 0, known."""
    for cve in batch:
        row = db.get(CVEIntel, cve) or CVEIntel(cve_id=cve, epss=0.0, kev=False, kev_date_added="", updated_at="")
        row.epss, row.epss_at, row.updated_at = epss.get(cve, 0.0), when, when
        row.kev, row.kev_date_added = cve in kev, kev.get(cve, "")
        if cve in details:
            score, version, dos = details[cve]
            row.dos_only = dos
            if score is not None:
                row.cvss, row.cvss_version = score, version
        db.add(row)
    db.commit()


def fetch():
    """Get every missing score now. Returns the businesses recalculated. Raises when a download fails; what had arrived
    by then is saved and counted."""
    from app.services import assessment
    with Session(assessment.engine) as db:
        wanted = missing(db)
        if not wanted:
            return []
        details, kev, ids, got = _from_products(db, wanted), _kev_list(), sorted(wanted), set()
        db.rollback()   # nothing stays open while the internet is asked
        try:
            for start in range(0, len(ids), BATCH):
                batch = ids[start:start + BATCH]
                answer = adapters.epss(batch)
                save_batch(db, batch, answer.data, answer.fetched_at, kev, details)
                got |= {org for cve in batch for org in wanted[cve]}
        finally:
            for org_id in sorted(got):
                assessment.recalculate_risk(db, org_id=org_id)
        return sorted(got)


def start(db):
    """Start the background thread when scores are missing (nothing when it runs already, or CRQ_NVD_QUEUE=off)."""
    global _worker, _running
    if not lookup.queue_enabled() or not missing(db):
        return False
    with _lock:
        if _worker is None or not _worker.is_alive():
            _running = True   # at once, so the very next screen already says "working this out"
            _worker = threading.Thread(target=_work, name="crq-attack-scores", daemon=True)
            _worker.start()
    return True


def _work():
    global _worker, _running, _failed
    tries = 0
    while True:
        problem = None
        try:
            _running = True
            while fetch():   # again for what was added meanwhile
                _failed = False
            _failed = False
        except Exception as exc:   # offline, FIRST down: say so, keep what arrived, try again
            log.warning("Attack scores could not be downloaded: %s", exc)
            problem, _failed = exc, True
        from app.services import assessment
        with _lock:
            _running = False
            with Session(assessment.engine) as db:
                more = bool(missing(db))
            if not more or tries == len(RETRY_MINUTES):
                _worker = None   # inside the lock: work that appears from now on starts a new thread
                return
        if problem is not None:
            time.sleep(RETRY_MINUTES[tries] * 60)
            tries += 1


def working():
    return _running


def resume():
    """At start-up and every hour: carry on with downloads that were cut short (products and scores)."""
    from app.services import assessment
    with Session(assessment.engine) as db:
        lookup.prepare(db)
        start(db)


def _names(rows):
    names = list(dict.fromkeys(rows))
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def figure(db, org_id):
    """{"state", "words", "checking": [programs], "waiting": [programs], "scores_missing": n}: see the module text."""
    checking, waiting, seen = [], [], set()
    for software in db.scalars(select(Software).where(Software.id.in_(
            select(asset_software.c.software_id).join(Asset, Asset.id == asset_software.c.asset_id).where(Asset.org_id == org_id)))
            .order_by(Software.id)):
        found = match(software.vendor, software.product)
        cpes = editions.cpes(found, software.product, software.version)
        if not cpes or cpes in seen or not readable(software.version):
            continue
        seen.add(cpes)
        state = lookup.lookup_state(db, cpes)
        if state != "ready":
            (checking if state == "checking" else waiting).append(software.product)
    gap = len(missing(db, org_id))
    asking = bool(gap) and (working() or (lookup.queue_enabled() and not _failed and start(db)))   # also in the second before it starts
    kev = db.get(FeedStatus, "kev")
    no_kev = bool(gap) and not (kev and kev.last_success_at) and adapters.read_cache("kev", "catalog") is None
    if checking or asking:
        what = f"checking {_names(checking)} against the public list of known problems" if checking else "looking up how likely each problem is to be attacked"
        state, words = "working", f"Still working this out: CRQ is {what}. This page updates by itself."
    elif waiting or gap:
        parts = ([f"{_names(waiting)} could not be checked yet"] if waiting else []) + (
            [f"attack scores are missing for {gap:,} problem{'' if gap == 1 else 's'}"] if gap else [])
        state, words = "partial", ("This is the least it can be: " + " and ".join(parts) + ", because a download did not work. "
                                   "CRQ tries again by itself.")
    else:
        state, words = "ready", ""
    return {"state": state, "words": words, "checking": checking, "waiting": waiting, "scores_missing": gap, "no_kev": no_kev}


