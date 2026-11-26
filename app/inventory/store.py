"""Saving inventory rows (S2): shared by the seed data, the CSV import, the screens and the questionnaire."""
import json
import secrets

from sqlalchemy import select, update

from app.db.models import Software, asset_software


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


def tag_links(db, asset_id, source, owner_unknown=()):
    """Fill in the details of an asset's new software links (S2-T6): data source, version status
    and catalogue flag. Links that already have them keep them (editing keeps the source label).

    owner_unknown: (vendor, product) pairs, lower case, whose version the owner said they don't
    know. Any other link without a version is "missing". A version is never filled in.
    """
    from app.inventory.catalogue import find   # the catalogue module reads the software table too

    db.flush()
    rows = db.execute(
        select(asset_software.c.software_id, asset_software.c.source, asset_software.c.version_status,
               Software.vendor, Software.product, Software.version)
        .join(Software, Software.id == asset_software.c.software_id)
        .where(asset_software.c.asset_id == asset_id)
        .where(asset_software.c.source.is_(None) | asset_software.c.version_status.is_(None)
               | asset_software.c.in_catalogue.is_(None))
    ).all()
    for software_id, old_source, old_status, vendor, product, version in rows:
        if version is not None:
            status = "known"
        elif (vendor.lower(), product.lower()) in owner_unknown:
            status = "owner_unknown"
        else:
            status = old_status or "missing"
        db.execute(update(asset_software)
                   .where(asset_software.c.asset_id == asset_id, asset_software.c.software_id == software_id)
                   .values(source=old_source or source, version_status=status,
                           in_catalogue=find(vendor, product) is not None))
