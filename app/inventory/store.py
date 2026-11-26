"""Saving inventory rows (S2): shared by the seed data, the CSV import, the screens and the questionnaire."""
import json
import secrets

from sqlalchemy import select

from app.db.models import Software


def clean_version(version):
    """Empty or blank versions are stored as None, meaning "not known"."""
    version = (version or "").strip()
    return version or None


def get_or_create_software(db, vendor, product, version, cve_ids=()):
    """The one software row for vendor + product + version, created if new. CVE lists are merged."""
    vendor, product, version = (vendor or "").strip(), product.strip(), clean_version(version)
    query = select(Software).where(Software.vendor == vendor, Software.product == product)
    query = query.where(Software.version.is_(None) if version is None else Software.version == version)
    software = db.scalars(query).first()
    if software is None:
        software = Software(vendor=vendor, product=product, version=version, known_cves="[]")
        db.add(software)
    if cve_ids:
        software.known_cves = json.dumps(sorted(set(software.cve_list) | set(cve_ids)))
    return software


def new_asset_id():
    """A short unique ID for an asset created in CRQ, e.g. "A-3f9c2b1d"."""
    return f"A-{secrets.token_hex(4)}"
