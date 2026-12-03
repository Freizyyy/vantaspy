from __future__ import annotations

import secrets
from pathlib import Path

from utils.crypto import Cipher


class MediaStore:
    """Файлы вложений: лежат на диске в зашифрованном виде."""

    def __init__(self, root: Path | str, cipher: Cipher, max_bytes: int = 20 * 1024 * 1024) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._cipher = cipher
        self.max_bytes = max_bytes

    def allows(self, size: int | None) -> bool:
        return size is not None and 0 < size <= self.max_bytes

    def save(self, data: bytes) -> str:
        name = f"{secrets.token_hex(12)}.bin"
        (self.root / name).write_bytes(self._cipher.encrypt_bytes(data))
        return name

    def load(self, name: str | None) -> bytes | None:
        if not name:
            return None
        path = self.root / name
        if not path.exists():
            return None
        return self._cipher.decrypt_bytes(path.read_bytes())

    def remove(self, name: str | None) -> None:
        if name:
            (self.root / name).unlink(missing_ok=True)
