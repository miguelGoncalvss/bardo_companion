"""Optional encryption of the database while Bardo is closed.

AES-256-GCM (``cryptography``) with a random key that Windows protects with DPAPI: only
this Windows account on this computer can unwrap it. Bardo decrypts the database when it
starts and encrypts it again when it closes; the plain file is deleted only after the
encrypted copy has been read back and checked.

Not covered: the database while Bardo is running, and the automatic backups made before
upgrades (``bardo.backup-v*.db``), which stay as they are.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import sys
from ctypes import wintypes
from pathlib import Path

logger = logging.getLogger(__name__)

MAGIC = b"BARDOENC1"
KEY_FILE = "db.key"
ENCRYPTED_SUFFIX = ".enc"
SIDE_FILES = ("-wal", "-shm", "-journal")


class CryptoUnavailable(RuntimeError):
    """Encryption cannot be used here (not Windows, or the key cannot be unwrapped)."""


# ----- DPAPI --------------------------------------------------------------------------


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise CryptoUnavailable("DPAPI only exists on Windows")
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    crypt32 = ctypes.windll.crypt32
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = function(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise CryptoUnavailable("Windows could not protect/unprotect the key")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def load_or_create_key(folder: Path) -> bytes:
    path = folder / KEY_FILE
    if path.is_file():
        return _dpapi(path.read_bytes(), protect=False)
    key = os.urandom(32)
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_dpapi(key, protect=True))
    return key


# ----- files ------------------------------------------------------------------------------


def encrypted_path(db_path: Path) -> Path:
    return db_path.with_name(db_path.name + ENCRYPTED_SUFFIX)


def encrypt_database(db_path: Path, key: bytes) -> bool:
    """Encrypt the closed database; delete the plain file once the copy checks out."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not db_path.is_file():
        return False
    plain = db_path.read_bytes()
    nonce = os.urandom(12)
    sealed = MAGIC + nonce + AESGCM(key).encrypt(nonce, plain, MAGIC)
    target = encrypted_path(db_path)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(sealed)
    if hashlib.sha256(_open(temporary.read_bytes(), key)).digest() != hashlib.sha256(plain).digest():
        temporary.unlink()
        raise CryptoUnavailable("the encrypted copy did not match; the database was left as it is")
    os.replace(temporary, target)
    db_path.unlink()
    for suffix in SIDE_FILES:
        side = db_path.with_name(db_path.name + suffix)
        if side.exists():
            side.unlink()
    return True


def _open(sealed: bytes, key: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not sealed.startswith(MAGIC):
        raise CryptoUnavailable("not a Bardo encrypted database")
    nonce = sealed[len(MAGIC) : len(MAGIC) + 12]
    return AESGCM(key).decrypt(nonce, sealed[len(MAGIC) + 12 :], MAGIC)


def decrypt_database(db_path: Path, key: bytes) -> bool:
    """Restore the plain database for this session (a newer plain file always wins)."""
    source = encrypted_path(db_path)
    if not source.is_file():
        return False
    if db_path.is_file():
        # Bardo closed without encrypting (crash, power loss): the plain file is newer.
        logger.warning("Both plain and encrypted databases exist; keeping the plain one")
        return False
    temporary = db_path.with_name(db_path.name + ".tmp")
    temporary.write_bytes(_open(source.read_bytes(), key))
    os.replace(temporary, db_path)
    return True
