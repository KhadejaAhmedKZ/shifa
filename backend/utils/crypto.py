"""Field-level encryption for the most sensitive columns (security plan item 18).

* AES-256-GCM (library ``cryptography``), a fresh random 96-bit nonce per value.
* Keys live outside the database, in the ``DATA_KEYS`` environment variable:
  ``DATA_KEYS="k2:<secret>,k1:<older secret>"``. The FIRST key encrypts new
  values; every listed key can still decrypt. Each secret (32+ random
  characters) is stretched into a 256-bit key with HKDF-SHA256.
* Stored form: ``enc:<key id>:<base64url(nonce + ciphertext + tag)>``. The key
  id makes rotation possible: add a new key first in the list, run
  ``python -m backend.migrations reencrypt``, then drop the old key.
* The column name ("table.column") is bound in as associated data, so a value
  copied into a different column will not decrypt.
* Values written before encryption (no ``enc:`` prefix) are still read, so
  turning this on never breaks old rows; the migration step encrypts them.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

PREFIX = "enc:"
_KEY_ID = re.compile(r"^[A-Za-z0-9_-]{1,16}$")
# Development only: a fixed, publicly known key so local demo data survives
# restarts. Production refuses to start without DATA_KEYS (config.check_secrets).
DEV_KEYS = "dev:sanadi-development-only-key-not-secret-0000"


class DecryptionError(ValueError):
    """A stored value could not be decrypted (wrong/missing key, or tampered)."""


def parse_keys(raw: str) -> list[tuple[str, str]]:
    """``"k2:secret,k1:secret"`` → ``[("k2", "secret"), ("k1", "secret")]``."""
    out = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        key_id, sep, secret = part.partition(":")
        if not sep or not _KEY_ID.match(key_id) or not secret:
            raise ValueError("DATA_KEYS entries must look like id:secret (id = letters/digits, max 16)")
        out.append((key_id, secret))
    if len({k for k, _ in out}) != len(out):
        raise ValueError("DATA_KEYS has the same key id twice")
    return out


def _derive(secret: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"sanadi-field-encryption",
                info=b"aes-256-gcm v1").derive(secret.encode("utf-8"))


@lru_cache(maxsize=8)
def _keyring(raw: str) -> tuple[str, dict[str, AESGCM]]:
    keys = parse_keys(raw)
    if not keys:
        raise DecryptionError("No data encryption key is configured (DATA_KEYS).")
    return keys[0][0], {kid: AESGCM(_derive(secret)) for kid, secret in keys}


def _raw_keys() -> str:
    from backend.config import settings

    return settings.data_keys or (DEV_KEYS if settings.is_development else "")


def encrypt(value: str, context: str) -> str:
    active, ring = _keyring(_raw_keys())
    nonce = os.urandom(12)
    sealed = ring[active].encrypt(nonce, value.encode("utf-8"), context.encode("utf-8"))
    return f"{PREFIX}{active}:{base64.urlsafe_b64encode(nonce + sealed).decode('ascii')}"


def decrypt(stored: str, context: str) -> str:
    if not is_encrypted(stored):
        return stored  # written before encryption was turned on
    _, key_id, blob = stored.split(":", 2)
    _, ring = _keyring(_raw_keys())
    aes = ring.get(key_id)
    if aes is None:
        raise DecryptionError(f"Data key '{key_id}' is not in DATA_KEYS.")
    try:
        data = base64.urlsafe_b64decode(blob.encode("ascii"))
        return aes.decrypt(data[:12], data[12:], context.encode("utf-8")).decode("utf-8")
    except Exception as exc:  # InvalidTag, bad base64…: never echo the value
        raise DecryptionError(f"Could not decrypt a {context} value.") from exc


def is_encrypted(stored) -> bool:
    return isinstance(stored, str) and stored.startswith(PREFIX) and stored.count(":") >= 2


def key_id_of(stored: str) -> str | None:
    return stored.split(":", 2)[1] if is_encrypted(stored) else None


def active_key_id() -> str:
    return _keyring(_raw_keys())[0]


def fingerprint(secret: str) -> str:
    """Short, non-reversible id of a key, safe to show in logs."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:8]


class EncryptedText(TypeDecorator):
    """A text column stored encrypted. ``context`` is "table.column"."""

    impl = Text
    cache_ok = True

    def __init__(self, context: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt(str(value), self.context)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt(value, self.context)


class EncryptedFloat(TypeDecorator):
    """A number stored encrypted (e.g. a vital reading). Comes back as float."""

    impl = Text
    cache_ok = True

    def __init__(self, context: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt(json.dumps(float(value)), self.context)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return float(value)  # an old plaintext REAL value
        return float(json.loads(decrypt(value, self.context)))
