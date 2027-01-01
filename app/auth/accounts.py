"""Accounts (S7-T1): sign up, log in, log out, and who is logged in.

- Passwords are never stored. argon2id (argon2-cffi, free and open source) keeps a slow, salted,
  one-way fingerprint; logging in re-computes it and compares.
- A login creates a random session token (secrets.token_urlsafe). The browser keeps it in an
  HttpOnly cookie; the database keeps only its SHA-256 fingerprint, so a copy of the database can't
  be used to log in. Sessions end after SESSION_HOURS or at log-out.
- Every session also has a CSRF token: forms and API calls that change data must send it back
  (app.auth.middleware), so another website can't make your browser act on CRQ.
- Wrong e-mail and wrong password give the same message, and take about the same time, so nobody
  can test which e-mail addresses have an account.

Sign-up rule (secure default): the FIRST account of a new installation can always be created (it
becomes the owner). After that, sign-up is closed unless CRQ_SIGNUP=open is set in .env.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.db.models import User, UserSession

SESSION_HOURS = 12
# S7-T9: after a correct password, a user with 2FA has this long to type the 6-digit code.
PENDING_MINUTES = 5
MIN_PASSWORD = 10
MAX_PASSWORD = 256
MAX_EMAIL = 254
EMAIL_TAKEN = "this e-mail address can't be used; log in instead"
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# argon2id with argon2-cffi's defaults (RFC 9106 "low memory" profile: 64 MiB, 3 passes, 4 lanes).
hasher = PasswordHasher()
# Used when the e-mail is unknown, so a wrong e-mail takes as long as a wrong password.
_DUMMY_HASH = hasher.hash("crq-dummy-password-never-valid")


def now():
    return datetime.now(timezone.utc)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def normal_email(email):
    return str(email or "").strip().lower()


def signup_open(db):
    """Sign-up is allowed for the very first account, or when CRQ_SIGNUP=open. Never in the public demo (S9-T3)."""
    from app.auth.secretbox import env_setting   # the environment, else the .env file (the app does not load .env)
    if (env_setting("CRQ_PUBLIC_DEMO") or "off").lower() in ("on", "1", "true", "yes"):
        return False
    if (env_setting("CRQ_SIGNUP") or "closed").lower() == "open":
        return True
    return not db.scalar(select(func.count()).select_from(User))


def check_new_account(email, password):
    errors = []
    if not isinstance(email, str) or len(email) > MAX_EMAIL or not EMAIL_PATTERN.match(email):
        errors.append("enter a valid e-mail address")
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        errors.append(f"password must be {MIN_PASSWORD} to {MAX_PASSWORD} characters long")
    elif password.strip().lower() == (email or "").lower():
        errors.append("password must not be your e-mail address")
    return errors


def create_user(db, email, password):
    """A new account. Returns (user or None, errors). Commits."""
    email = normal_email(email)
    errors = check_new_account(email, password)
    if errors:
        return None, errors
    if db.scalar(select(User.id).where(User.email == email)):
        return None, [EMAIL_TAKEN]
    user = User(email=email, password_hash=hasher.hash(password), created_at=now().isoformat())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:   # "Create account" pressed twice: the other request made this account a moment ago
        db.rollback()
        return None, [EMAIL_TAKEN]
    return user, []


def authenticate(db, email, password):
    """The user when e-mail and password match, else None (same time either way)."""
    user = db.scalar(select(User).where(User.email == normal_email(email)))
    if not isinstance(password, str) or len(password) > MAX_PASSWORD:
        password = ""
    try:
        hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return None
    if user is None:
        return None
    if hasher.check_needs_rehash(user.password_hash):   # stronger settings in a later version
        user.password_hash = hasher.hash(password)
    user.last_login_at = now().isoformat()
    db.commit()
    return user


def start_session(db, user, pending=False):
    """Log a user in. Returns (cookie token, csrf token, expiry). Old expired sessions are cleaned up.

    pending=True (S7-T9): the password is right but the 2FA code is still missing. That session opens
    nothing (session_user refuses it) and ends after PENDING_MINUTES."""
    db.execute(delete(UserSession).where(UserSession.expires_at < now().isoformat()))
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    expires = now() + (timedelta(minutes=PENDING_MINUTES) if pending else timedelta(hours=SESSION_HOURS))
    db.add(UserSession(token_hash=token_hash(token), user_id=user.id, csrf_token=csrf, mfa_pending=bool(pending),
                       created_at=now().isoformat(), expires_at=expires.isoformat()))
    db.commit()
    return token, csrf, expires


def session_user(db, token):
    """{"id", "email", "csrf"} for a valid, unexpired session cookie, else None."""
    if not token or not isinstance(token, str) or len(token) > 200:
        return None
    row = db.get(UserSession, token_hash(token))
    if row is None or row.mfa_pending:   # S7-T9: half logged in (2FA code missing) = not logged in
        return None
    if row.expires_at < now().isoformat():
        db.delete(row)
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None:
        return None
    # S7-T2: the org this browser looks at, re-checked on every request (a removed member loses access at once).
    from app.auth.orgs import role_of, user_orgs
    role = role_of(db, user.id, row.org_id)
    if role is None:
        mine = user_orgs(db, user.id)
        row.org_id, role = (mine[0]["id"], mine[0]["role"]) if mine else (None, None)
        db.commit()
    return {"id": user.id, "email": user.email, "csrf": row.csrf_token, "session": row.token_hash,
            "org_id": row.org_id, "role": role}


def pending_user(db, token):
    """S7-T9: (user, session row) for a valid half-logged-in session (password checked, 2FA code
    missing), else (None, None). Only the 2FA step of the log-in uses this."""
    if not token or not isinstance(token, str) or len(token) > 200:
        return None, None
    row = db.get(UserSession, token_hash(token))
    if row is None or not row.mfa_pending or row.expires_at < now().isoformat():
        return None, None
    return db.get(User, row.user_id), row


def check_password(user, password):
    """S7-T9: is this the user's password? (Turning 2FA off asks for it again.)"""
    if not isinstance(password, str) or len(password) > MAX_PASSWORD:
        return False
    try:
        return hasher.verify(user.password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def end_session(db, token):
    if token:
        db.execute(delete(UserSession).where(UserSession.token_hash == token_hash(token)))
        db.commit()


def change_password(db, user, current, new):
    """SEC-T1: change your own password; the current one is required. Every session of the account ends
    (someone who knew the old password is logged out everywhere). Returns errors (empty when done). Commits."""
    if not check_password(user, current):
        return ["the current password is wrong"]
    errors = check_new_account(user.email, new)
    if errors:
        return errors
    if new == current:   # L7
        return ["the new password is the same as the one you have now; choose another one"]
    user.password_hash = hasher.hash(new)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    return []
