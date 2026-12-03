from __future__ import annotations

import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "enc:v1:"
NONCE_SIZE = 12


class Cipher:
    """AES-GCM для полей базы: ключ выводится из секрета в окружении."""

    def __init__(self, secret: str, legacy: str | None = None) -> None:
        if not secret:
            raise ValueError("Для шифрования нужен непустой секрет")
        self._key = hashlib.sha256(f"vantaspy-data:{secret}".encode()).digest()
        self._legacy_key = (
            hashlib.sha256(f"vantaspy-data:{legacy}".encode()).digest()
            if legacy and legacy != secret
            else None
        )

    def encrypt(self, value: str | None) -> str | None:
        if value is None or value == "":
            return value
        if value.startswith(PREFIX):
            return value
        nonce = os.urandom(NONCE_SIZE)
        sealed = AESGCM(self._key).encrypt(nonce, value.encode(), None)
        return PREFIX + base64.b64encode(nonce + sealed).decode()

    def encrypt_bytes(self, data: bytes) -> bytes:
        nonce = os.urandom(NONCE_SIZE)
        return nonce + AESGCM(self._key).encrypt(nonce, data, None)

    def decrypt_bytes(self, blob: bytes) -> bytes:
        nonce, sealed = blob[:NONCE_SIZE], blob[NONCE_SIZE:]
        if self._legacy_key is not None:
            try:
                return AESGCM(self._legacy_key).decrypt(nonce, sealed, None)
            except Exception:
                pass
        return AESGCM(self._key).decrypt(nonce, sealed, None)


    def decrypt(self, value: str | None) -> str | None:
        if value is None or not value.startswith(PREFIX):
            return value
        raw = base64.b64decode(value[len(PREFIX):])
        nonce, sealed = raw[:NONCE_SIZE], raw[NONCE_SIZE:]
        if self._legacy_key is not None:
            try:
                return AESGCM(self._legacy_key).decrypt(nonce, sealed, None).decode()
            except Exception:
                pass
        return AESGCM(self._key).decrypt(nonce, sealed, None).decode()

    @property
    def has_legacy(self) -> bool:
        return self._legacy_key is not None

    def is_legacy(self, value: str | None) -> bool:
        if self._legacy_key is None or not value or not value.startswith(PREFIX):
            return False
        raw = base64.b64decode(value[len(PREFIX):])
        nonce, sealed = raw[:NONCE_SIZE], raw[NONCE_SIZE:]
        try:
            AESGCM(self._legacy_key).decrypt(nonce, sealed, None)
            return True
        except Exception:
            return False



def encrypt_file(path, target, secret: str) -> None:
    cipher = Cipher(secret)
    data = path.read_bytes()
    nonce = os.urandom(NONCE_SIZE)
    sealed = AESGCM(cipher._key).encrypt(nonce, data, None)
    target.write_bytes(nonce + sealed)
