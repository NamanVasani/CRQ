"""The public online demo (S9-T3): anyone on the internet may look around, with demo data only.

Switch: CRQ_PUBLIC_DEMO=on. It is allowed ONLY together with DATA_MODE=demo, so the database is the
separate demo database (app.config refuses to start otherwise). Real customer data never goes online.

In the public demo:
- visitors share one demo log-in (role "analyst" in the fictional Evergreen company), shown on the log-in page;
- anything that sends messages out, locks the shared log-in, or creates accounts / organisations / backups
  is switched off (403), see BLOCKED below;
- every night the demo database is thrown away and made again from the fictional data
  (python -m app.demo.reset, run by deploy/demo/reset-demo.sh), so visitors can't break it for long.
"""
import os
import secrets

from sqlalchemy import select

DEMO_EMAIL = "demo@crq.example"
OWNER_EMAIL = "owner@crq.example"           # owns the demo org; its password is random and never shown
DEFAULT_PASSWORD = "try-the-crq-demo"       # public on purpose: it opens only fictional demo data
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

# (path, or path prefix ending in "/") whose changes are switched off in the public demo, and why.
BLOCKED = (
    ("/api/auth/signup", "new accounts"),
    ("/api/auth/password", "changing the password (it would lock the shared demo log-in)"),
    ("/api/auth/2fa", "two-factor log-in (it would lock the shared demo log-in)"),
    ("/api/auth/2fa/", "two-factor log-in (it would lock the shared demo log-in)"),
    ("/api/alerts/channels", "sending alerts by Telegram or e-mail"),
    ("/api/alerts/channels/", "sending alerts by Telegram or e-mail"),
    ("/api/backups", "backups"),
    ("/api/backups/", "backups"),
    ("/api/orgs", "new organisations"),
    ("/api/orgs/current/invites", "invitations"),
    ("/api/orgs/current/invites/", "invitations"),
    ("/api/orgs/current/members/", "changing members"),
    ("/api/invites/accept", "invitations"),
)


def enabled():
    return os.getenv("CRQ_PUBLIC_DEMO", "off").strip().lower() in ("on", "1", "true", "yes")


def demo_password():
    value = os.getenv("CRQ_DEMO_PASSWORD", "").strip()
    return value if len(value) >= 10 else DEFAULT_PASSWORD


def blocked(method, path):
    """Why this request is switched off in the public demo, or None when it is allowed."""
    if method not in UNSAFE:
        return None
    for rule, why in BLOCKED:
        if path == rule or (rule.endswith("/") and path.startswith(rule)):
            return why
    return None


def login_hint():
    """For the log-in page: the shared demo log-in (only when the public demo is on)."""
    return {"email": DEMO_EMAIL, "password": demo_password()} if enabled() else None


def ensure_accounts(engine):
    """The demo owner and the shared visitor log-in exist (safe to run again). Demo database only."""
    from sqlalchemy.orm import Session

    from app.auth import accounts, orgs
    from app.db.models import Membership, Org, User

    with Session(engine) as db:
        if db.get(Org, 1) is None:
            raise RuntimeError("the demo database has no fictional company yet (seed it first)")
        owner = db.scalar(select(User).where(User.email == OWNER_EMAIL))
        if owner is None:
            owner, errors = accounts.create_user(db, OWNER_EMAIL, secrets.token_urlsafe(32))
            assert not errors, errors
        if not db.scalar(select(Membership.user_id).where(Membership.user_id == owner.id, Membership.org_id == 1)):
            orgs.add_member(db, owner.id, 1, "owner")
            db.commit()
        visitor = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if visitor is None:
            visitor, errors = accounts.create_user(db, DEMO_EMAIL, demo_password())
            assert not errors, errors
        else:   # the password may have been changed in the settings
            visitor.password_hash = accounts.hasher.hash(demo_password())
            db.commit()
        if not db.scalar(select(Membership.user_id).where(Membership.user_id == visitor.id, Membership.org_id == 1)):
            orgs.add_member(db, visitor.id, 1, "analyst")
            db.commit()
