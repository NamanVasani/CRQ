"""Findings with evidence (S3-T6): asset -> software -> CVE -> label, and why.

build_findings(db) rebuilds the findings table from what is stored (no internet):
1. each software row's typed name is recognised by the name matcher (S3-T5) -> NVD product (CPE);
2. that product's affected ranges are read from vuln_ranges (S3-T3), grouped by CVE;
3. the version is checked against each CVE's ranges by the version matcher (S3-T4);
4. matching runs once per software row; every asset that runs it gets a finding with the evidence.

Per software link, the version status decides honesty:
- "I don't know" or missing version -> every CVE is "unknown" (never "not affected");
- self-reported -> treated as a rough version, so at most "possibly affected".

Software that can't be checked gets no findings and a plain status instead ("not recognised",
"cloud service", "no NVD name", "no range data yet"); its hand-typed CVEs keep driving the risk.
"""
import hashlib
import json
from functools import lru_cache

from sqlalchemy import bindparam, delete, func, insert, select, update

from app.clock import utcnow
from app import mlscore
from app.db.models import Asset, CVEIntel, Finding, Software, VulnRange, asset_software
from app.intel import distro, editions, unbounded
from app.intel.exactness import KnownReleases, named_versions
from app.intel.names import match as match_name
from app.risk.lambda_rule import finding_lambda
from app.intel.versions import AFFECTED, NOT_AFFECTED, POSSIBLY, UNCONFIRMED as OLD_ENTRY, UNKNOWN, Match, describe, match_cve

LABEL_ORDER = {AFFECTED: 0, POSSIBLY: 1, UNKNOWN: 2, OLD_ENTRY: 3, NOT_AFFECTED: 4}
UNCONFIRMED = (POSSIBLY, UNKNOWN)


def check_status(found, loaded):
    """Why a software row can or can't be checked automatically. loaded: the product's own full NVD list is there."""
    if found is None:
        return "not recognised: CRQ doesn't know this product name, so it can't look up its CVEs"
    if found.cloud:
        return "cloud service: the provider patches it, so it isn't matched by version (unknown)"
    if loaded is None:
        return "no NVD name for this product, so its CVEs can't be looked up"
    if not loaded:
        return "no affected-version data downloaded yet for this product"
    return "checked"


def ranges_by_cve(db, product, main=None):
    """{CVE: its rules for this NVD name}; very old "every version" entries are softened (app.intel.unbounded).
    main: the product's main NVD name. NVD stopped using the older names years ago, so the proof that a version is years newer
    than one of their entries is in the main name's list."""
    from app.intel.software_status import attacked_cves
    grouped = _stored(db, product)
    proof = _stored(db, main) if main and main != product and product not in OWN_NUMBERING else None
    return unbounded.soften(grouped, attacked_cves(db), proof)


OWN_NUMBERING = ("cpe:2.3:a:netgate:pfsense_plus", "cpe:2.3:a:adobe:acrobat_reader_dc", editions.EXCHANGE_SE)   # never compared with the main name's versions


def _stored(db, product):
    grouped = {}   # plain rows, not database objects: a popular product has thousands of ranges
    for row in db.execute(select(VulnRange.__table__).where(VulnRange.product == product, VulnRange.source == "nvd")
                          .order_by(VulnRange.cve_id, VulnRange.id)):
        grouped.setdefault(row.cve_id, []).append(row)
    if product in editions.JAVA_NAMES:
        grouped = {cve: editions.java_rules(product, rules) for cve, rules in grouped.items()}
    return grouped


class ProductData:
    """One program and version with its stored rules: every NVD name it is checked under (app.intel.editions).
    cache: a dict kept for one request or one recalculation, so the rules of a product are read once."""

    def __init__(self, db, vendor, product, version, cache=None):
        self.found = match_name(vendor, product)
        self.cache = {} if cache is None else cache
        self.targets = editions.targets(self.found, product, version)
        self.parts = []
        for cpe, text in self.targets:
            grouped, known = self._rules(db, cpe)
            self.parts.append((cpe, text, editions.own_numbers(cpe, text, grouped), known))

    def _rules(self, db, cpe):
        key = ("rules", cpe, self.found.entry_id)
        if key not in self.cache:
            grouped = ranges_by_cve(db, cpe, self.found.cpe if cpe in self.found.cpes else None)
            from app.inventory.catalogue import release_versions
            self.cache[key] = (grouped, KnownReleases([*named_versions(grouped), *release_versions(self.found.entry_id)]))
        return self.cache[key]

    @property
    def rules(self):
        return any(grouped for _, _, grouped, _ in self.parts)

    def exactness(self):
        """"branch" / "other" / "exact" for the version on every NVD name it is checked under (the vaguest counts)."""
        found = {"other" if known.other_numbering(text) else "branch" if known.is_branch(text) else "exact"
                 for _, text, _, known in self.parts}
        return next((word for word in ("branch", "other") if word in found), "exact")

    def judge_all(self, version_status, source, advisory=None):
        """{CVE: (Match, NVD name, its rules)}: for a CVE listed under several names the strongest answer counts."""
        out = {}
        for cpe, text, grouped, known in self.parts:
            branch, other = known.is_branch(text), known.other_numbering(text)
            for cve_id, rules in grouped.items():
                result = judge(text, version_status, source, rules, (lambda c=cve_id: advisory(c)) if advisory else None, branch, other)
                if cve_id not in out or LABEL_ORDER[result.label] < LABEL_ORDER[out[cve_id][0].label]:
                    out[cve_id] = (result, cpe, rules)
        return out


OS_ENTRIES = ("canonical-ubuntu", "debian-debian", "red-hat-red-hat-enterprise-linux")


def asset_systems(db):
    """asset id -> (OS catalogue id, OS version) for assets that list Ubuntu, Debian or Red Hat."""
    systems = {}
    rows = db.execute(select(asset_software.c.asset_id, Software.vendor, Software.product, Software.version)
                      .join(Software, Software.id == asset_software.c.software_id)).all()
    for asset_id, vendor, product, version in rows:
        found = match_name(vendor, product)
        if found and found.entry_id in OS_ENTRIES:
            systems[asset_id] = (found.entry_id, version)
    return systems


def advisory_rules(db, system, found, cve_id):
    """(OSV distro advisory ranges for this package and CVE, advisory name), S3-T7."""
    ecosystem = distro.osv_ecosystem(*system) if system else None
    if not ecosystem:
        return [], None
    package = distro.deb_package(found.entry_id, found.product)
    rules = db.scalars(select(VulnRange).where(VulnRange.product == f"osv:{ecosystem}:{package}",
                                               VulnRange.cve_id == cve_id)).all()
    name = f"{ecosystem.replace(':', ' ')} advisory {rules[0].record_id}" if rules else None
    return rules, name


def judge(version, version_status, source, rules, advisory=None, branch=False, other_numbering=False):
    """The label for one software link and one CVE (rules = that CVE's ranges for the product).
    branch: the version is only the beginning of a longer one (app.intel.exactness); other_numbering: it is counted in
    another way than the product's data ("2019" against 15.0.4430), so it can't be compared.

    advisory: a function giving (distro advisory rules, name), used for distro packages (S3-T7)."""
    if version is None or version_status in ("owner_unknown", "missing"):
        why = "the owner chose \"I don't know my version\"" if version_status == "owner_unknown" else "no version was given"
        return Match(UNKNOWN, f"{why}, so CRQ can't tell; this is not the same as safe")
    if other_numbering:
        return Match(UNKNOWN, f"the public list counts this product's versions in another way than \"{version}\", so CRQ can't compare them")
    rough = source == "self-reported"
    which = distro.distro_of(version)
    if which:
        upstream_result = match_cve(distro.upstream(version), rules, rough=rough)
        found_rules, name = advisory() if advisory and which in ("ubuntu", "debian") else ([], None)
        return distro.judge_package(version, upstream_result, which, found_rules, name)
    return match_cve(version, rules, rough=rough, branch=branch)


RULES_VERSION = "trust-8"   # raise it when the matching rules change: every system is then checked again once
INSERT_ROWS = 2000


@lru_cache(maxsize=1)
def _catalogue_stamp():
    from app.inventory import catalogue
    return hashlib.sha256(catalogue.RELEASES_FILE.read_bytes() + catalogue.CATALOGUE_FILE.read_bytes()).hexdigest()[:12]


def _stamp(db, product, cache):
    """Changes whenever the stored rules of this NVD name (or "osv:…" package) change."""
    key = ("stamp", product)
    if key not in cache:
        cache[key] = tuple(db.execute(select(func.count(), func.max(VulnRange.id), func.max(VulnRange.loaded_at))
                                      .where(VulnRange.product == product)).one())
    return cache[key]


def build_findings(db, org_id=None):
    """Bring the findings up to date from stored data (one business, or all). Returns {software_id: check status}.

    C4: only links whose version, threat data or rules changed since they were last checked are judged again
    (asset_software.checked_key). All the work is done before anything is written; then one short transaction. Commits."""
    from app.intel.lookup import has_all
    from app.intel.software_status import attacked_cves
    now, cache, statuses = utcnow(), {}, {}
    systems = asset_systems(db)
    mine = select(Asset.id) if org_id is None else select(Asset.id).where(Asset.org_id == org_id)
    links = db.execute(select(asset_software.c.asset_id, asset_software.c.software_id, asset_software.c.source,
                              asset_software.c.version_status, asset_software.c.checked_key,
                              Software.vendor, Software.product, Software.version)
                       .join(Software, Software.id == asset_software.c.software_id)
                       .where(asset_software.c.asset_id.in_(mine))
                       .order_by(asset_software.c.asset_id, asset_software.c.software_id)).all()
    attacked = attacked_cves(db)   # which ones, not how many: CISA may take one off its list on the day it adds another
    common = f"{RULES_VERSION}|{_catalogue_stamp()}|" + hashlib.sha256(repr(attacked and sorted(attacked)).encode()).hexdigest()
    changed, keys, judged, exactness = [], [], {}, {}
    for asset_id, software_id, source, version_status, checked_key, vendor, product, version in links:
        found = match_name(vendor, product)
        cpes = editions.cpes(found, product, version)
        statuses[software_id] = check_status(found, has_all(db, cpes) if cpes else None)
        system = systems.get(asset_id) if distro.distro_of(version) else None
        ecosystem = distro.osv_ecosystem(*system) if system else None
        package = f"osv:{ecosystem}:{distro.deb_package(found.entry_id, found.product)}" if ecosystem and found else None
        status = version_status or ("known" if version is not None else "missing")
        basis = (common, vendor, product, version, source, status, system, [_stamp(db, name, cache) for name in (*cpes, *([package] if package else []))])
        key = hashlib.sha256(repr(basis).encode()).hexdigest()[:32]
        if key == checked_key:
            continue
        if key not in judged:
            data = ProductData(db, vendor, product, version, cache)
            exactness[key] = data.exactness()
            judged[key] = [{"cve_id": cve_id, "label": result.label, "reason": result.reason, "version": version, "product": cpe,
                            "name_match": f"\"{product}\" recognised as {found.vendor} {found.product} ({found.method})",
                            "ranges": json.dumps([describe(rule) + (f"; {rule.condition}" if rule.condition else "") for rule in rules]),
                            "source": "NVD" + (" + " + result.range.record_id + " (OSV)"
                                               if getattr(result.range, "source", None) == "osv" else ""),
                            "data_date": max((rule.data_date or "" for rule in rules), default="") or None, "created_at": now}
                           for cve_id, (result, cpe, rules) in data.judge_all(
                               status, source, lambda c, s=system, f=found: advisory_rules(db, s, f, c)).items()]
        changed.append((asset_id, software_id, key))
    linked = {(asset_id, software_id) for asset_id, software_id, *_ in links}
    stored = set(db.execute(select(Finding.asset_id, Finding.software_id).where(Finding.asset_id.in_(mine)).distinct()).all())
    orphans = [tuple(pair) for pair in stored if tuple(pair) not in linked]
    lost = db.scalar(select(Finding.id).where(Finding.asset_id.not_in(select(Asset.id))).limit(1)) is not None
    # from here on only writing
    for asset_id, software_id in [*orphans, *((a, s) for a, s, _ in changed if (a, s) in stored)]:
        db.execute(delete(Finding).where(Finding.asset_id == asset_id, Finding.software_id == software_id)
                   .execution_options(synchronize_session=False))
    if lost:
        db.execute(delete(Finding).where(Finding.asset_id.not_in(select(Asset.id))).execution_options(synchronize_session=False))
    rows = []
    for asset_id, software_id, key in changed:
        rows += [{"asset_id": asset_id, "software_id": software_id, **row} for row in judged[key]]
        keys.append({"a": asset_id, "s": software_id, "k": key, "e": exactness[key]})
        if len(rows) >= INSERT_ROWS:
            db.execute(insert(Finding), rows)
            rows = []
    if rows:
        db.execute(insert(Finding), rows)
    if keys:
        db.connection().execute(update(asset_software).where(
            asset_software.c.asset_id == bindparam("a"), asset_software.c.software_id == bindparam("s"))
            .values(checked_key=bindparam("k"), exactness=bindparam("e")), keys)
    db.commit()
    db.expire_all()
    return statuses


def finding_view(finding, asset_name=None, software=None):
    return {"id": finding.id, "asset_id": finding.asset_id, "asset_name": asset_name,
            "software_id": finding.software_id, "software": software, "cve_id": finding.cve_id,
            "label": finding.label, "evidence": {
                "reason": finding.reason, "version": finding.version, "product": finding.product,
                "name_match": finding.name_match, "ranges": json.loads(finding.ranges), "source": finding.source,
                "data_date": finding.data_date, "checked_at": finding.created_at}}


def add_lambda(db, rows, org_id):
    """S4-T1: each counted finding (affected / possibly affected) gets its λ and the sentence that builds it."""
    assets = {asset.id: asset for asset in db.scalars(select(Asset).where(Asset.org_id == org_id))}
    intel = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel))})
    from app.services.assessment import load_controls   # here: assessment imports this module
    controls = load_controls(db, org_id).get("cve")
    for row in rows:
        model = mlscore.score(row["cve_id"])   # S6-T7: second opinion next to EPSS (None when switched off)
        if model is not None:
            row["evidence"]["crq_model"] = model
        asset, known = assets.get(row["asset_id"]), intel.get(row["cve_id"])
        if row["label"] not in ("affected", "possibly_affected"):
            row["evidence"]["lambda"] = {"lambda": None, "text": "not counted in λ: only affected and possibly affected findings count"}
        elif asset is None or known is None:
            row["evidence"]["lambda"] = {"lambda": None, "text": "no EPSS/KEV data downloaded yet for this CVE, so its λ can't be built"}
        else:
            row["evidence"]["lambda"] = finding_lambda(asset, row["label"], known, controls)
    return rows


def list_findings(db, org_id, asset_id=None, include_not_affected=False):
    """One organisation's findings with their evidence, worst label first."""
    query = (select(Finding, Asset.name, Software.vendor, Software.product)
             .join(Asset, Asset.id == Finding.asset_id).join(Software, Software.id == Finding.software_id)
             .where(Asset.org_id == org_id))
    if asset_id:
        query = query.where(Finding.asset_id == asset_id)
    if not include_not_affected:
        query = query.where(Finding.label != NOT_AFFECTED)
    rows = [finding_view(f, name, " ".join(part for part in (vendor, product) if part)) for f, name, vendor, product in db.execute(query)]
    rows.sort(key=lambda r: (LABEL_ORDER[r["label"]], r["asset_name"] or "", r["cve_id"]))
    return add_lambda(db, rows, org_id)


def get_finding(db, org_id, finding_id):
    row = db.execute(select(Finding, Asset.name, Software.vendor, Software.product)
                     .join(Asset, Asset.id == Finding.asset_id).join(Software, Software.id == Finding.software_id)
                     .where(Finding.id == finding_id, Asset.org_id == org_id)).first()
    if row is None:
        return None
    finding, name, vendor, product = row
    return add_lambda(db, [finding_view(finding, name, " ".join(part for part in (vendor, product) if part))], org_id)[0]


def label_counts(db, org_id):
    counts = dict(db.execute(select(Finding.label, func.count()).join(Asset, Asset.id == Finding.asset_id)
                             .where(Asset.org_id == org_id).group_by(Finding.label)).all())
    return {label: counts.get(label, 0) for label in LABEL_ORDER}


def org_software(db, org_id):
    """The software rows used on at least one asset of this org (S7-T2: never other orgs' software)."""
    used = (select(asset_software.c.software_id).join(Asset, Asset.id == asset_software.c.asset_id)
            .where(Asset.org_id == org_id))
    return db.scalars(select(Software).where(Software.id.in_(used)).order_by(Software.product))


def software_statuses(db, org_id):
    """Per software row of this org: its check status (for the findings screen and the quality panel)."""
    from app.intel import lookup
    rows = []
    for software in org_software(db, org_id):
        found = match_name(software.vendor, software.product)
        cpes = editions.cpes(found, software.product, software.version)
        has = lookup.has_all(db, cpes) if cpes else None
        row = {"software_id": software.id, "software": " ".join(p for p in (software.vendor, software.product) if p),
               "version": software.version, "status": check_status(found, has), "suggestion": None}
        if found is None:   # S8-T6: "did you mean …?" (character n-grams); never an automatic match
            from app.intel.nlp_names import suggest
            hint = suggest(software.vendor, software.product)
            if hint:
                row["suggestion"] = {"entry_id": hint.entry_id, "product": hint.product, "confidence": hint.confidence}
        rows.append(row)
    return rows
