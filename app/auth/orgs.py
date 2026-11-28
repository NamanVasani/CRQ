"""Organisations, roles and invites (S7-T2).

- An org is one customer company. Each asset, risk setting and snapshot belongs to exactly one org,
  and every query reads only the org the user is looking at (app.auth.scope.need gives it).
- Roles: owner (everything, incl. people, invites and backups) > analyst (edit data) > viewer (read).
- One person can be in several orgs (a CA firm with many clients) and switch between them.
- An invite is a one-time code for one org and one role, valid INVITE_DAYS days. Only its SHA-256
  is stored, so the code is shown once, to the owner who made it.
- An org always keeps at least one owner: the last owner can't be removed or demoted.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.db.models import ROLES, Invite, Membership, Org, User

INVITE_DAYS = 7
MAX_ORG_NAME = 120


def now():
    return datetime.now(timezone.utc)


def code_hash(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


def role_at_least(role, needed):
    return role in ROLES and ROLES.index(role) >= ROLES.index(needed)


def role_of(db, user_id, org_id):
    if org_id is None:
        return None
    return db.scalar(select(Membership.role).where(Membership.user_id == user_id, Membership.org_id == org_id))


def user_orgs(db, user_id):
    rows = db.execute(select(Org.id, Org.name, Membership.role).join(Membership, Membership.org_id == Org.id)
                      .where(Membership.user_id == user_id).order_by(Org.id)).all()
    return [{"id": org_id, "name": name, "role": role} for org_id, name, role in rows]


def check_name(name):
    name = str(name or "").strip()
    if not name or len(name) > MAX_ORG_NAME:
        return None, [f"organisation name must be 1 to {MAX_ORG_NAME} characters"]
    return name, []


def add_member(db, user_id, org_id, role):
    db.add(Membership(user_id=user_id, org_id=org_id, role=role, created_at=now().isoformat()))


def create_org(db, user_id, name):
    """A new org with this user as its owner. Returns (org or None, errors). Commits."""
    name, errors = check_name(name)
    if errors:
        return None, errors
    org = Org(name=name, created_at=now().isoformat())
    db.add(org)
    db.flush()
    add_member(db, user_id, org.id, "owner")
    db.commit()
    return org, []


def place_new_user(db, user, invite_code=None):
    """Where a new account goes. Returns errors (empty = placed). Commits.

    - with an invite code: the invite's org and role;
    - the very first account of the installation: owner of org 1 (the data that already exists);
    - otherwise (CRQ_SIGNUP=open): owner of a new, empty org of their own.
    """
    if invite_code:
        return accept_invite(db, user.id, invite_code)
    first = db.get(Org, 1)
    if first is not None and not db.scalar(select(func.count()).select_from(Membership)):
        add_member(db, user.id, 1, "owner")
        db.commit()
        return []
    _, errors = create_org(db, user.id, f"{user.email}'s organisation")
    return errors


def valid_invite(db, code):
    if not isinstance(code, str) or not code.strip() or len(code) > 200:
        return None
    invite = db.scalar(select(Invite).where(Invite.code_hash == code_hash(code)))
    if invite is None or invite.used_at is not None or invite.expires_at < now().isoformat():
        return None
    return invite


def create_invite(db, org_id, role, created_by):
    """A one-time code to join org_id as role. Returns (code, invite, errors). The code is never stored."""
    if role not in ROLES:
        return None, None, [f"role must be one of {', '.join(ROLES)}"]
    code = secrets.token_urlsafe(16)
    invite = Invite(org_id=org_id, role=role, code_hash=code_hash(code), created_by=created_by,
                    created_at=now().isoformat(), expires_at=(now() + timedelta(days=INVITE_DAYS)).isoformat())
    db.add(invite)
    db.commit()
    return code, invite, []


def accept_invite(db, user_id, code):
    """Join the invite's org with its role (once). Returns errors. Commits."""
    invite = valid_invite(db, code)
    if invite is None:
        return ["this invite code is wrong, used or expired; ask the owner for a new one"]
    if role_of(db, user_id, invite.org_id) is None:
        add_member(db, user_id, invite.org_id, invite.role)
    invite.used_at, invite.used_by = now().isoformat(), user_id
    db.commit()
    return []


def invite_view(invite):
    return {"id": invite.id, "role": invite.role, "created_at": invite.created_at, "expires_at": invite.expires_at,
            "used_at": invite.used_at, "status": "used" if invite.used_at else (
                "expired" if invite.expires_at < now().isoformat() else "open")}


def list_invites(db, org_id):
    return [invite_view(i) for i in db.scalars(select(Invite).where(Invite.org_id == org_id).order_by(Invite.id.desc()))]


def revoke_invite(db, org_id, invite_id):
    invite = db.scalar(select(Invite).where(Invite.id == invite_id, Invite.org_id == org_id))
    if invite is None or invite.used_at is not None:
        return False
    db.delete(invite)
    db.commit()
    return True


def members(db, org_id):
    rows = db.execute(select(User.id, User.email, Membership.role, Membership.created_at, User.totp_secret)
                      .join(Membership, Membership.user_id == User.id)
                      .where(Membership.org_id == org_id).order_by(User.email)).all()
    return [{"user_id": uid, "email": email, "role": role, "since": since, "two_factor": bool(secret)}
            for uid, email, role, since, secret in rows]


def owners(db, org_id):
    return db.scalar(select(func.count()).select_from(Membership)
                     .where(Membership.org_id == org_id, Membership.role == "owner"))


def change_role(db, org_id, user_id, role):
    """Returns errors ([] = done). The last owner keeps the owner role. Commits."""
    if role not in ROLES:
        return [f"role must be one of {', '.join(ROLES)}"]
    member = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id))
    if member is None:
        return ["member not found"]
    if member.role == "owner" and role != "owner" and owners(db, org_id) <= 1:
        return ["an organisation needs at least one owner; make someone else owner first"]
    member.role = role
    db.commit()
    return []


def remove_member(db, org_id, user_id):
    """Returns errors ([] = done). The last owner can't be removed. Commits."""
    member = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id))
    if member is None:
        return ["member not found"]
    if member.role == "owner" and owners(db, org_id) <= 1:
        return ["an organisation needs at least one owner; make someone else owner first"]
    db.delete(member)
    db.commit()
    return []
