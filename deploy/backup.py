from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.crypto import encrypt_file  # noqa: E402

RETENTION_DAYS = 14
MEDIA_RETENTION_DAYS = 90


def main() -> int:
    db_path = Path(os.environ.get("DB_PATH", ROOT / "data" / "sentry.db"))
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    if not db_path.exists():
        print(f"Нет файла базы: {db_path}", file=sys.stderr)
        return 1
    secret = os.environ.get("DATA_KEY") or os.environ.get("BOT_TOKEN") or ""
    if not secret:
        print("Нет DATA_KEY или BOT_TOKEN — бэкап не создан", file=sys.stderr)
        return 1
    backups = ROOT / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    target = backups / f"sentry-{time.strftime('%Y-%m-%d')}.db.enc"
    tmp = target.with_suffix(".tmp")
    encrypt_file(db_path, tmp, secret)
    tmp.replace(target)
    for old in backups.glob("sentry-*.db"):
        old.unlink(missing_ok=True)
    cutoff = time.time() - RETENTION_DAYS * 86400
    for old in backups.glob("*.enc"):
        if old.stat().st_mtime < cutoff:
            old.unlink(missing_ok=True)
    print(f"Бэкап создан: {target}")
    media_dir = ROOT / os.environ.get("MEDIA_DIR", "data/media")
    if media_dir.exists():
        media_cutoff = time.time() - MEDIA_RETENTION_DAYS * 86400
        removed = 0
        for old in media_dir.glob("*.bin"):
            if old.stat().st_mtime < media_cutoff:
                old.unlink(missing_ok=True)
                removed += 1
        if removed:
            print(f"Удалено старых вложений: {removed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
