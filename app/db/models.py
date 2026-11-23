"""Database tables (SQLAlchemy models) and small helpers for reading them."""
import json

from sqlalchemy import Boolean, Float, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    asset_type: Mapped[str] = mapped_column(String)
    criticality_tier: Mapped[str] = mapped_column(String)
    business_impact_usd: Mapped[float] = mapped_column(Float)
    internet_facing: Mapped[bool] = mapped_column(Boolean)
    software_stack: Mapped[str] = mapped_column(Text)
    ale: Mapped[float] = mapped_column(Float, default=0)
    p50: Mapped[float] = mapped_column(Float, default=0)
    p95: Mapped[float] = mapped_column(Float, default=0)
    tef: Mapped[float] = mapped_column(Float, default=0)
    vulnerability: Mapped[float] = mapped_column(Float, default=0)
    lef: Mapped[float] = mapped_column(Float, default=0)
    exceedance_curve: Mapped[str] = mapped_column(Text, default="[]")
    flags: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[str] = mapped_column(String, default="")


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


def asset_cves(asset):
    """The distinct CVE IDs in an asset's software stack, sorted.

    A CVE listed under two software entries is one weakness, not two, and the order of the list
    must not change any result (R01, fixed in S1-T6).
    """
    return sorted({cve for software in json.loads(asset.software_stack) for cve in software["cve_ids"]})
