"""Two-factor log-in with an authenticator app (S7-T9): TOTP, RFC 6238.

Google Authenticator, Microsoft Authenticator, Authy and others all use the same rule: phone and CRQ
share a secret; every 30 seconds both turn (secret + current time) into the same 6-digit code.

- Setup: CRQ makes a random secret (pyotp, 160 bits) and shows it as a QR code drawn HERE, in Python
  (segno), plus as text. Nothing is sent to any website. 2FA switches on only after one correct code.
- Clock drift: the code of the previous and the next 30-second step is also accepted (+-1 step).
- Replays: CRQ remembers the newest step used (users.totp_last_step); a code of that step or an older
  one is refused, so a code seen over someone's shoulder can't be used again. The check-and-save is one
  UPDATE ... WHERE, so two requests with the same code at the same moment can't both pass.
- 10 one-time recovery codes for a lost phone: shown once, stored as argon2 fingerprints like passwords.
- The secret is stored encrypted (app.auth.secretbox), never as plain text.
"""
import secrets
import time

import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import delete, func, select, update

from app.auth import secretbox
from app.db.models import RecoveryCode, User

ISSUER = "CRQ"
STEP_SECONDS = 30
DRIFT_STEPS = 1
RECOVERY_CODES = 10
RECOVERY_LENGTH = 10
# No 0/o, 1/l/i: easy to read and type from paper.
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
# argon2id, OWASP's minimum profile: the codes are long and random, so this is plenty and keeps
# checking all 10 fast.
recovery_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)

clock = time.time   # tests replace this with a fixed clock


def now_iso():
    from app.auth.accounts import now
    return now().isoformat()


def current_step():
    return int(clock() // STEP_SECONDS)


def code_at(secret, step):
    return pyotp.TOTP(secret, interval=STEP_SECONDS).at(step * STEP_SECONDS)


def normal_code(code):
    return str(code or "").strip().replace(" ", "").replace("-", "").lower()[:64]


def looks_like_totp(code):
    text = normal_code(code)
    return len(text) == 6 and text.isdigit()


def matching_step(secret, code, after_step=None):
    """The 30-second step (now, or +-1) whose code this is and that is newer than after_step, else None."""
    code = normal_code(code)
    if len(code) != 6 or not code.isdigit():
        return None
    now = current_step()
    found = None
    for step in range(now - DRIFT_STEPS, now + DRIFT_STEPS + 1):
        if secrets.compare_digest(code_at(secret, step), code) and (after_step is None or step > after_step):
            found = step
    return found


def is_on(user):
    return bool(user is not None and user.totp_secret)


def recovery_left(db, user_id):
    return db.scalar(select(func.count()).select_from(RecoveryCode)
                     .where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None)))


def status(db, user):
    return {"enabled": is_on(user), "since": user.totp_enabled_at, "recovery_codes_left": recovery_left(db, user.id) if is_on(user) else 0}


def qr_svg_data_uri(text):
    """The QR code as an SVG picture (data: URI), drawn locally by segno: no QR website ever sees the secret."""
    return segno.make(text, error="m").svg_data_uri(scale=5, border=4, dark="#000", light="#fff")


def start_setup(db, user):
    """A new secret, kept (encrypted) as "pending" until a code confirms it. None when 2FA is already on."""
    if is_on(user):
        return None
    secret = pyotp.random_base32()
    user.totp_pending = secretbox.encrypt(secret)
    db.commit()
    uri = pyotp.TOTP(secret, interval=STEP_SECONDS).provisioning_uri(name=user.email, issuer_name=ISSUER)
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    return {"secret": grouped, "uri": uri, "qr": qr_svg_data_uri(uri)}


def new_recovery_codes(db, user):
    """Replace the user's recovery codes with RECOVERY_CODES new ones. Returns them (shown once). No commit."""
    db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_LENGTH))
        codes.append(f"{raw[:5]}-{raw[5:]}")
        db.add(RecoveryCode(user_id=user.id, code_hash=recovery_hasher.hash(raw), created_at=now_iso()))
    return codes


def confirm_setup(db, user, code):
    """Switch 2FA on when the code matches the pending secret. Returns the recovery codes, or None."""
    if is_on(user) or not user.totp_pending:
        return None
    try:
        secret = secretbox.decrypt(user.totp_pending)
    except secretbox.SecretKeyError:
        return None
    step = matching_step(secret, code)
    if step is None:
        return None
    user.totp_secret, user.totp_pending = user.totp_pending, None
    user.totp_enabled_at, user.totp_last_step = now_iso(), step
    codes = new_recovery_codes(db, user)
    db.commit()
    return codes


def _use_step(db, user, step):
    """Save `step` as the newest used one, only if it IS newer (one atomic UPDATE: no double use)."""
    done = db.execute(update(User).where(User.id == user.id, (User.totp_last_step.is_(None)) | (User.totp_last_step < step))
                      .values(totp_last_step=step)).rowcount == 1
    db.commit()
    db.refresh(user)
    return done


def _use_recovery_code(db, user, text):
    if len(text) != RECOVERY_LENGTH or any(ch not in RECOVERY_ALPHABET for ch in text):
        return False
    for row in db.scalars(select(RecoveryCode).where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None))).all():
        try:
            recovery_hasher.verify(row.code_hash, text)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            continue
        done = db.execute(update(RecoveryCode).where(RecoveryCode.id == row.id, RecoveryCode.used_at.is_(None))
                          .values(used_at=now_iso())).rowcount == 1
        db.commit()
        return done
    return False


def use_code(db, user, code):
    """Check a 6-digit app code or a recovery code, and use it up. Returns "app", "recovery" or None."""
    if not is_on(user):
        return None
    text = normal_code(code)
    if looks_like_totp(text):
        try:
            secret = secretbox.decrypt(user.totp_secret)
        except secretbox.SecretKeyError:
            return None   # key lost: only a recovery code (or an owner's reset) helps now
        step = matching_step(secret, text, user.totp_last_step)
        return "app" if step is not None and _use_step(db, user, step) else None
    return "recovery" if _use_recovery_code(db, user, text) else None


def switch_off(db, user):
    """2FA off: secret, pending secret and recovery codes are removed. Commits."""
    user.totp_secret = user.totp_pending = user.totp_enabled_at = user.totp_last_step = None
    db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    db.commit()
