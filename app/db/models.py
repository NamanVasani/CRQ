"""Database tables (SQLAlchemy models) and small helpers for reading them."""
import json

from sqlalchemy import Boolean, Column, Float, ForeignKey, Integer, String, Table, Text, UniqueConstraint, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Where an asset's details came from (S2): a CSV file, the inventory screen, or the guided
# questionnaire. "self-reported" means the customer guessed, so later stages treat it as less certain.
ASSET_SOURCES = ("imported", "manual", "self-reported")
# How sure we are of a software item's version on one asset (S2-T6): "known" (a version is given),
# "owner_unknown" (the owner chose "I don't know") or "missing" (left blank, e.g. in a CSV).
VERSION_STATUSES = ("known", "owner_unknown", "missing")


class Base(DeclarativeBase):
    pass


# Which software is on which asset (many-to-many, S2-T1). Deleting an asset removes its links.
# Per link (S2-T6): where it came from (one of ASSET_SOURCES), its version status (VERSION_STATUSES)
# and whether the product is in the local catalogue. A new link starts with these empty (NULL);
# app.inventory.store.tag_links fills them in straight after saving.
asset_software = Table(
    "asset_software",
    Base.metadata,
    Column("asset_id", String, ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
    Column("software_id", Integer, ForeignKey("software.id", ondelete="CASCADE"), primary_key=True),
    Column("source", String, nullable=True),
    Column("version_status", String, nullable=True),
    Column("in_catalogue", Boolean, nullable=True),
    # C4: what the findings of this link were made from (version, threat data, rules). Same key = still right, so a save
    # only re-checks what changed. NULL = never checked. Written by app.intel.findings.
    Column("checked_key", String, nullable=True),
    # H3: "exact", "branch" (only the beginning of a longer version: "6.8" may be any 6.8.x) or "other" (counted in
    # another way than the public list, so it can't be compared). Written together with checked_key.
    Column("exactness", String, nullable=True),
)


class Software(Base):
    """One vendor + product + version, stored once and shared by every asset that runs it (S2-T1).

    version None means "not known" (a warning, not an error). known_cves is a JSON list of CVE IDs
    typed in by hand, as the original demo did; Stage 3 replaces it with automatic matching.
    """
    __tablename__ = "software"
    __table_args__ = (UniqueConstraint("vendor", "product", "version", name="uq_software_vendor_product_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vendor: Mapped[str] = mapped_column(String, default="")
    product: Mapped[str] = mapped_column(String)
    version: Mapped[str | None] = mapped_column(String, nullable=True)
    known_cves: Mapped[str] = mapped_column(Text, default="[]")

    @property
    def cve_list(self):
        return json.loads(self.known_cves or "[]")


class Finding(Base):
    """One link: this software on this asset x this CVE -> a label, with its evidence (S3-T6).

    label: affected / not_affected / possibly_affected / unknown (app.intel.versions).
    Evidence: reason (why this label), version (as compared), product (the NVD name, CPE), name_match
    (how the typed name was recognised), ranges (every affected range in words), source and data_date.
    Rebuilt from the stored ranges after every refresh and inventory change.
    """
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("asset_id", "software_id", "cve_id", name="uq_findings_asset_software_cve"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(String, ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    software_id: Mapped[int] = mapped_column(Integer, ForeignKey("software.id", ondelete="CASCADE"))
    cve_id: Mapped[str] = mapped_column(String)
    label: Mapped[str] = mapped_column(String)
    reason: Mapped[str] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(String, nullable=True)
    product: Mapped[str] = mapped_column(String)
    name_match: Mapped[str] = mapped_column(String)
    ranges: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String)
    data_date: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String)


class Asset(Base):
    """A thing worth protecting. Loss is a ₹ range (low / likely / high); all None = no estimate yet."""
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    asset_type: Mapped[str] = mapped_column(String)
    criticality_tier: Mapped[str] = mapped_column(String)
    internet_facing: Mapped[bool] = mapped_column(Boolean)
    owner: Mapped[str | None] = mapped_column(String, nullable=True)
    loss_low_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    loss_likely_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    loss_high_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String, default="imported", server_default="imported")
    # S4-T1: the user's own λ (successful attacks per year) for this asset, replacing the rule's value; None = use the rule.
    lambda_override: Mapped[float | None] = mapped_column(Float, nullable=True)
    lambda_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # S7-T2: the organisation that owns this asset. Every query reads only the user's own org.
    org_id: Mapped[int] = mapped_column(Integer, server_default="1", index=True)
    # selectin: the software list is loaded with the asset, so it stays readable after the session closes.
    software: Mapped[list[Software]] = relationship(secondary=asset_software, lazy="selectin", order_by=Software.id)
    # Read-only here; app.intel.findings writes them (S3-T6).
    findings: Mapped[list[Finding]] = relationship(lazy="selectin", viewonly=True, order_by=Finding.id)
    ale: Mapped[float] = mapped_column(Float, default=0)
    p50: Mapped[float] = mapped_column(Float, default=0)
    p95: Mapped[float] = mapped_column(Float, default=0)
    tef: Mapped[float] = mapped_column(Float, default=0)
    vulnerability: Mapped[float] = mapped_column(Float, default=0)
    lef: Mapped[float] = mapped_column(Float, default=0)
    exceedance_curve: Mapped[str] = mapped_column(Text, default="[]")
    flags: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[str] = mapped_column(String, default="")
    # fix-8: CVEs the owner marked fixed in the Action Plan ("Mark done" on an update task): they stop counting in the
    # risk until the task is put back. Entering the new version in My Business makes CRQ re-check it for real.
    fixed_cves: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")

    @property
    def fixed_list(self):
        return set(json.loads(self.fixed_cves or "[]"))


class CVEIntel(Base):
    __tablename__ = "cve_intel"

    cve_id: Mapped[str] = mapped_column(String, primary_key=True)
    epss: Mapped[float] = mapped_column(Float, default=0)
    # CVSS base score and its version ("4.0", "3.1", "3.0" or "2.0"); None means unknown, never 0 (S1-T8).
    cvss: Mapped[float | None] = mapped_column(Float, nullable=True)
    cvss_version: Mapped[str | None] = mapped_column(String, nullable=True)
    kev: Mapped[bool] = mapped_column(Boolean, default=False)
    kev_date_added: Mapped[str] = mapped_column(String, default="")
    updated_at: Mapped[str] = mapped_column(String, default="")
    # Deep test: True when the CVE only causes denial of service (CVSS C:N/I:N/A:H); None = not checked yet.
    dos_only: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # C3: when FIRST last answered for this CVE's attack score (EPSS). NULL = not known yet: epss is then only a
    # placeholder 0, and a ₹ figure built on it is shown as "still working this out", never as a low figure.
    epss_at: Mapped[str | None] = mapped_column(String, nullable=True)


class FeedStatus(Base):
    """One row per threat-data source ("epss", "kev", "nvd"), so stale data never looks fresh (S1-T9).

    status: "ok", "partial" (NVD answered for some CVEs only) or "failed"; a missing row means never tried.
    attempted_at: the last try. last_success_at: the last complete success, i.e. how old the data really is.
    """
    __tablename__ = "feed_status"

    source: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String)
    attempted_at: Mapped[str | None] = mapped_column(String, nullable=True)
    last_success_at: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Job(Base):
    """One run of a background job, e.g. the daily threat-data refresh (S3-T2).

    status: "running", "ok", "partial" (some sources failed) or "failed". error: the reason, kept
    for failed and partial runs so a problem is never silent. trigger: "schedule" or "startup".
    """
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String)
    trigger: Mapped[str] = mapped_column(String, default="schedule")
    started_at: Mapped[str] = mapped_column(String)
    finished_at: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="running")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)


class VulnRange(Base):
    """Which versions of one product one CVE affects (S3-T3). One CVE can have several rows.

    product: "cpe:2.3:a:apache:log4j" for NVD rows, "osv:<ecosystem>:<package>" for OSV rows.
    Either version_exact is set (one listed version, e.g. "2.0-beta9"), or a range:
    version_start / version_end (None = open), each including or excluding its end point.
    all_versions: the source says every version is affected (no bounds at all).
    condition: only affected together with something else (NVD "running on" rules), so a match can
    only be "possibly affected". data_date: when the source last changed the record.
    """
    __tablename__ = "vuln_ranges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cve_id: Mapped[str] = mapped_column(String, index=True)
    source: Mapped[str] = mapped_column(String)
    record_id: Mapped[str] = mapped_column(String)
    product: Mapped[str] = mapped_column(String, index=True)
    version_exact: Mapped[str | None] = mapped_column(String, nullable=True)
    version_start: Mapped[str | None] = mapped_column(String, nullable=True)
    start_including: Mapped[bool] = mapped_column(Boolean, default=True)
    version_end: Mapped[str | None] = mapped_column(String, nullable=True)
    end_including: Mapped[bool] = mapped_column(Boolean, default=False)
    all_versions: Mapped[bool] = mapped_column(Boolean, default=False)
    condition: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_date: Mapped[str | None] = mapped_column(String, nullable=True)
    loaded_at: Mapped[str] = mapped_column(String)


class ProductDownload(Base):
    """C2: one row per product (NVD name) whose OWN full list of known problems has been loaded into vuln_ranges.

    Only this row makes a product "checked". Rows in vuln_ranges alone prove nothing: one CVE names many products, so
    downloading Apache also leaves a few rows for Oracle, Debian, … whose own lists were never fetched."""
    __tablename__ = "product_downloads"

    product: Mapped[str] = mapped_column(String, primary_key=True)
    loaded_at: Mapped[str] = mapped_column(String)
    data_date: Mapped[str | None] = mapped_column(String, nullable=True)
    cves: Mapped[int] = mapped_column(Integer, default=0)
    # problems NVD lists for the product without naming any version: nobody can tell whether they apply
    unversioned: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class RiskSetting(Base):
    """One user choice for the risk engine (Stage 4), stored as JSON text under a key, per organisation (S7-T2).

    "scenario:<key>" (S4-T2): the user's own λ / ₹ loss for a non-CVE scenario. A missing row means
    "use the labelled default". updated_at: when the user last changed it.
    """
    __tablename__ = "risk_settings"

    org_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String)


class Assessment(Base):
    """A frozen snapshot of one risk run (S4-T4). Never changed or deleted after it is saved.

    inputs: every value the run used (assets, CVE data, scenario and control choices) as JSON;
    input_hash: the SHA-256 fingerprint of inputs; seed + iterations: the random-number setup;
    model_version: which rules made it; data_dates: how old the threat data was; results: the numbers.
    Re-running inputs with the same seed and iterations gives exactly the same results.
    The database refuses UPDATE and DELETE on this table (triggers in migration 0011), and so does the app.
    """
    __tablename__ = "assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String)
    input_hash: Mapped[str] = mapped_column(String, index=True)
    seed: Mapped[int] = mapped_column(Integer)
    iterations: Mapped[int] = mapped_column(Integer)
    model_version: Mapped[str] = mapped_column(String)
    data_dates: Mapped[str] = mapped_column(Text)
    inputs: Mapped[str] = mapped_column(Text)
    results: Mapped[str] = mapped_column(Text)
    # S7-T2: the organisation it belongs to (not part of the inputs, so fingerprints don't change).
    org_id: Mapped[int] = mapped_column(Integer, server_default="1", index=True)


class User(Base):
    """One person who can log in (S7-T1). password_hash is an argon2 fingerprint, never the password."""
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="uq_users_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String)
    password_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)
    last_login_at: Mapped[str | None] = mapped_column(String, nullable=True)
    # S7-T9: two-factor log-in with an authenticator app (TOTP). The secrets are stored ENCRYPTED
    # (app.auth.secretbox, key CRQ_SECRET_KEY in .env), never as plain text.
    totp_secret: Mapped[str | None] = mapped_column(String, nullable=True)      # 2FA is on when this is set
    totp_pending: Mapped[str | None] = mapped_column(String, nullable=True)     # set up but not yet confirmed
    totp_enabled_at: Mapped[str | None] = mapped_column(String, nullable=True)
    totp_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)  # newest code used (no replays)
    # S8-T5: the language of plain-words explanations: "en", "hi" (Hindi) or "gu" (Gujarati).
    language: Mapped[str] = mapped_column(String, default="en", server_default="en")


class UserSession(Base):
    """One logged-in browser (S7-T1). token_hash = SHA-256 of the cookie value (the cookie itself is
    never stored), so a stolen copy of the database can't be used to log in."""
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str] = mapped_column(String)
    # S7-T2: the organisation this browser is looking at (switchable between the user's orgs).
    org_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # S7-T9: 1 = password checked, 2FA code still missing. Such a session opens NOTHING
    # (accounts.session_user refuses it); it only lets /api/auth/login/2fa ask for the code.
    mfa_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class RecoveryCode(Base):
    """One of a user's 10 one-time 2FA recovery codes (S7-T9). Only an argon2 fingerprint is kept."""
    __tablename__ = "recovery_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)
    used_at: Mapped[str | None] = mapped_column(String, nullable=True)


# S7-T2 roles, weakest first: viewer (read only) < analyst (edit data) < owner (everything, incl. people).
ROLES = ("viewer", "analyst", "owner")


class Org(Base):
    """One customer company (S7-T2). All its assets, settings and snapshots are kept apart from other orgs."""
    __tablename__ = "orgs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)


class Membership(Base):
    """A user's role in one org (S7-T2). One user can belong to several orgs (e.g. a CA firm)."""
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "org_id", name="uq_memberships_user_org"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    org_id: Mapped[int] = mapped_column(Integer, ForeignKey("orgs.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)


class Invite(Base):
    """A one-time code to join one org with one role (S7-T2). Only the code's SHA-256 is stored."""
    __tablename__ = "invites"
    __table_args__ = (UniqueConstraint("code_hash", name="uq_invites_code_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[int] = mapped_column(Integer, ForeignKey("orgs.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String)
    code_hash: Mapped[str] = mapped_column(String)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str] = mapped_column(String)
    used_at: Mapped[str | None] = mapped_column(String, nullable=True)
    used_by: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AuditEntry(Base):
    """One line of the audit log (S7-T8): who (user), what (action + target + detail as JSON), when.

    Append-only: the database refuses UPDATE and DELETE (triggers in migration 0014), and so does the app."""
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String)
    org_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_email: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    target: Mapped[str] = mapped_column(String)
    detail: Mapped[str] = mapped_column(Text)


class KevEntry(Base):
    """One CVE on CISA's Known Exploited Vulnerabilities list, as CRQ has seen it (S8-T1).

    date_added: CISA's date. first_seen_at: when CRQ's daily diff first found it. Today's list minus
    these rows = the newly listed CVEs."""
    __tablename__ = "kev_catalog"

    cve_id: Mapped[str] = mapped_column(String, primary_key=True)
    date_added: Mapped[str] = mapped_column(String)
    first_seen_at: Mapped[str] = mapped_column(String)


class Alert(Base):
    """One alert for one organisation (S8-T1): a newly KEV-listed CVE that matches its findings.

    kind: "kev". detail: JSON {"assets": [{"id", "name", "software", "label"}], "date_added"}.
    The unique key (org_id, kind, cve_id) means an org gets each alert once, however often the job runs."""
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("org_id", "kind", "cve_id", name="uq_alerts_org_kind_cve"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String)
    cve_id: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String)


class CertInNote(Base):
    """One CERT-In (Govt. of India) vulnerability note (app.intel.certin), e.g. CIVN-2026-0612.

    affected and cves are JSON lists. It never changes the ₹ figures; it only feeds priority, alerts and labels."""
    __tablename__ = "certin_notes"

    civn_id: Mapped[str] = mapped_column(String, primary_key=True)
    issued: Mapped[str] = mapped_column(String, default="", index=True)
    title: Mapped[str] = mapped_column(String, default="")
    severity: Mapped[str] = mapped_column(String, default="")
    affected: Mapped[str] = mapped_column(Text, default="[]")
    cves: Mapped[str] = mapped_column(Text, default="[]")
    overview: Mapped[str] = mapped_column(Text, default="")
    solution: Mapped[str] = mapped_column(Text, default="")
    solution_url: Mapped[str] = mapped_column(String, default="")
    url: Mapped[str] = mapped_column(String, default="")
    fetched_at: Mapped[str] = mapped_column(String, default="")


ALERT_CHANNELS = ("telegram", "email")


class AlertChannel(Base):
    """Where one user wants one org's alerts (S8-T2): "telegram" (destination = chat id) or "email"
    (destination = their log-in address). Tokens and keys are never stored: they live in .env."""
    __tablename__ = "alert_channels"
    __table_args__ = (UniqueConstraint("user_id", "org_id", "channel", name="uq_alert_channels_user_org_channel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    org_id: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String)
    destination: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)


class AlertDelivery(Base):
    """One alert sent (or being sent) to one channel (S8-T2). Written BEFORE sending; the unique key
    (alert_id, channel_id) means no alert is ever sent twice to the same place.
    status: "sending" → "sent" or "failed" (failed ones are retried up to MAX_ATTEMPTS)."""
    __tablename__ = "alert_deliveries"
    __table_args__ = (UniqueConstraint("alert_id", "channel_id", name="uq_alert_deliveries_alert_channel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(Integer, ForeignKey("alerts.id", ondelete="CASCADE"))
    channel_id: Mapped[int] = mapped_column(Integer, ForeignKey("alert_channels.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String)
    attempts: Mapped[int] = mapped_column(Integer)
    last_try_at: Mapped[str] = mapped_column(String)
    sent_at: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Explanation(Base):
    """A cached plain-words explanation of one asset × CVE (S8-T3), for one org and language.

    key: SHA-256 of (prompt version, model, language, org, the facts). source: "ai" (local model, its
    numbers checked) or "template" (the AI text was rejected, see note). facts: the inputs with sources."""
    __tablename__ = "explanations"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    asset_id: Mapped[str] = mapped_column(String)
    cve_id: Mapped[str] = mapped_column(String)
    language: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    source: Mapped[str] = mapped_column(String)
    text: Mapped[str] = mapped_column(Text)
    facts: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String)


class FrozenSnapshotError(RuntimeError):
    """Raised when code tries to change or delete a saved assessment."""


@event.listens_for(Assessment, "before_update")
@event.listens_for(Assessment, "before_delete")
def _refuse_changes(mapper, connection, target):
    raise FrozenSnapshotError(f"assessment {target.id} is a frozen snapshot and can't be changed or deleted")


@event.listens_for(AuditEntry, "before_update")
@event.listens_for(AuditEntry, "before_delete")
def _audit_is_append_only(mapper, connection, target):
    raise FrozenSnapshotError(f"audit entry {target.id} is permanent: the audit log is append-only")


# Finding labels the risk maths counts (S3-T6). "unknown" is listed as "not assessed", never as zero risk.
COUNTED_LABELS = ("affected", "possibly_affected")


def asset_cves(asset):
    """The distinct CVE IDs that drive an asset's risk, sorted.

    Since S3-T6: for software CRQ has checked automatically (it has findings), the CVEs labelled
    affected or possibly_affected. Software not checked yet (no range data, or not recognised) keeps
    its hand-typed known_cves, as before. A CVE listed twice is one weakness, not two, and the order
    must not change any result (R01, fixed in S1-T6).
    """
    findings = getattr(asset, "findings", None) or []
    checked = {finding.software_id for finding in findings}
    cves = {finding.cve_id for finding in findings if finding.label in COUNTED_LABELS}
    cves |= {cve for software in asset.software if getattr(software, "id", None) not in checked for cve in software.cve_list}
    return sorted(cves - _fixed(asset))


def _fixed(asset):
    """fix-8: the CVEs marked fixed in the Action Plan (not counted)."""
    return set(json.loads(getattr(asset, "fixed_cves", None) or "[]"))


def asset_cve_labels(asset, include_fixed=False):
    """{cve_id: label} for the CVEs that drive an asset's risk (S4-T1): "affected" or "possibly_affected"
    from findings, or "hand-typed" for software CRQ can't check yet. The strongest label wins.
    fix-8: CVEs marked fixed in the Action Plan are left out unless include_fixed."""
    findings = [(f.software_id, f.cve_id, f.label) for f in getattr(asset, "findings", None) or []]   # read once (speed)
    checked = {software_id for software_id, _, _ in findings}
    labels = {}
    for software in asset.software:
        if getattr(software, "id", None) not in checked:
            for cve in software.cve_list:
                labels[cve] = "hand-typed"
    for _, cve, label in findings:
        if label == "affected" or (label == "possibly_affected" and labels.get(cve) is None):
            labels[cve] = label
    fixed = set() if include_fixed else _fixed(asset)
    return dict(sorted((cve, label) for cve, label in labels.items() if cve not in fixed))


def software_view(software):
    """A software row as plain data for the API and dashboard."""
    return {"id": software.id, "vendor": software.vendor, "product": software.product,
            "version": software.version, "cve_ids": software.cve_list}


@event.listens_for(Asset, "before_insert")
@event.listens_for(Assessment, "before_insert")
@event.listens_for(RiskSetting, "before_insert")
@event.listens_for(Alert, "before_insert")
@event.listens_for(Explanation, "before_insert")
def _require_org(mapper, connection, target):
    """S7-T2, fail closed: customer data is never saved without saying which organisation owns it."""
    if target.org_id is None:
        raise ValueError(f"{type(target).__name__} saved without an organisation (org_id)")
