"""Encryption at rest for 2FA secrets (S7-T9).

A TOTP secret must be readable again (to check codes), so it can't be a one-way fingerprint like a
password. Instead it is encrypted with Fernet (AES-128-CBC + HMAC-SHA256, from the free `cryptography`
library) before it goes into the database. A copy of evergreen.db, or a backup, is then useless
for making codes without the key.

The key: CRQ_SECRET_KEY, from the environment or the .env file in the CRQ folder. When neither has
one, a random key is generated and ADDED to .env on first use (file readable by you only).
.env is never committed (.gitignore). Keep .env with your backups, separately from the database:

  LOSING THE KEY = every authenticator app stops working for CRQ. People can still log in with a
  recovery code (those are argon2 fingerprints, not encrypted) or an owner resets their 2FA;
  then they set 2FA up again.
"""
import base64
import hashlib
import os
import secrets
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.config import ROOT

KEY_NAME = "CRQ_SECRET_KEY"
PREFIX = "fernet1:"
_lock = threading.Lock()


class SecretKeyError(Exception):
    """The stored secret can't be decrypted with this key (wrong or lost CRQ_SECRET_KEY)."""


def env_file():
    """The .env file (CRQ_ENV_FILE points tests at a temporary one)."""
    return Path(os.getenv("CRQ_ENV_FILE") or ROOT / ".env")


def _from_file(path, wanted=KEY_NAME):
    if not path.is_file():
        return ""
    for line in path.read_text().splitlines():
        name, _, value = line.partition("=")
        if name.strip() == wanted and value.strip():
            return value.strip().strip('"').strip("'")
    return ""


def env_setting(name):
    """A setting (e.g. a bot token, S8-T2) from the environment, else from .env, else "". Read each time,
    never stored in the database or logged."""
    return os.getenv(name, "").strip() or _from_file(env_file(), name)


def secret_key():
    """CRQ_SECRET_KEY from the environment, else from .env, else a new one written into .env."""
    value = os.getenv(KEY_NAME, "").strip()
    if value:
        return value
    path = env_file()
    with _lock:
        value = _from_file(path)
        if value:
            return value
        value = secrets.token_urlsafe(32)
        new_line = "" if not path.is_file() or path.read_text().endswith("\n") or not path.read_text() else "\n"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, "a") as handle:
            handle.write(f"{new_line}# S7-T9: encrypts 2FA secrets. Keep it safe; losing it means everyone's 2FA must be reset.\n"
                         f"{KEY_NAME}={value}\n")
        return value


def _box():
    # Any key text works: it is turned into the 32-byte key Fernet needs.
    digest = hashlib.sha256(b"crq-2fa-secret-v1|" + secret_key().encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(text):
    return PREFIX + _box().encrypt(text.encode()).decode()


def decrypt(stored):
    if not stored or not stored.startswith(PREFIX):
        raise SecretKeyError("not an encrypted value")
    try:
        return _box().decrypt(stored[len(PREFIX):].encode()).decode()
    except InvalidToken as problem:
        raise SecretKeyError("CRQ_SECRET_KEY can't open this 2FA secret (key changed or lost)") from problem
