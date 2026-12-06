from __future__ import annotations

import secrets
import time
from pathlib import Path
from typing import Any, Sequence

import aiosqlite

from utils.crypto import Cipher

PUBLIC_ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ENCRYPTED_MESSAGE_FIELDS = ("text", "chat_title", "sender_name", "sender_username", "file_id")


def new_public_id() -> str:
    return "VSP-" + "".join(secrets.choice(PUBLIC_ID_ALPHABET) for _ in range(6))


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id      INTEGER PRIMARY KEY,
    username     TEXT,
    full_name    TEXT NOT NULL DEFAULT '',
    public_id    TEXT,
    created_at   INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS connections (
    connection_id TEXT PRIMARY KEY,
    user_id       INTEGER NOT NULL,
    is_enabled    INTEGER NOT NULL DEFAULT 0,
    connected_at  INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_connections_user ON connections (user_id);

CREATE TABLE IF NOT EXISTS messages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    connection_id TEXT NOT NULL,
    chat_id       INTEGER NOT NULL,
    chat_title    TEXT NOT NULL DEFAULT '',
    message_id    INTEGER NOT NULL,
    sender_id     INTEGER NOT NULL,
    sender_name   TEXT NOT NULL DEFAULT '',
    sender_username TEXT,
    text          TEXT,
    content_type  TEXT NOT NULL DEFAULT 'text',
    file_id       TEXT,
    timestamp     INTEGER NOT NULL,
    edited_at     INTEGER,
    UNIQUE (connection_id, chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_messages_lookup
    ON messages (connection_id, chat_id, message_id);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id        INTEGER PRIMARY KEY,
    notify_deleted INTEGER NOT NULL DEFAULT 1,
    notify_edited  INTEGER NOT NULL DEFAULT 1,
    log_own        INTEGER NOT NULL DEFAULT 0,
    save_command   TEXT NOT NULL DEFAULT 'keep'
);

CREATE TABLE IF NOT EXISTS stats (
    user_id          INTEGER PRIMARY KEY,
    deletions_caught INTEGER NOT NULL DEFAULT 0,
    edits_caught     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS subscriptions (
    user_id          INTEGER PRIMARY KEY,
    trial_started_at INTEGER,
    expires_at       INTEGER NOT NULL DEFAULT 0,
    promo_used       INTEGER NOT NULL DEFAULT 0,
    plan             TEXT NOT NULL DEFAULT 'trial'
);

CREATE TABLE IF NOT EXISTS payments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    charge_id  TEXT,
    stars      INTEGER NOT NULL,
    days       INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id   TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    days       INTEGER NOT NULL,
    amount     REAL NOT NULL,
    currency   TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'new',
    payment_id TEXT,
    link       TEXT,
    created_at INTEGER NOT NULL,
    paid_at    INTEGER
);

CREATE TABLE IF NOT EXISTS referrals (
    invited_id  INTEGER PRIMARY KEY,
    referrer_id INTEGER NOT NULL,
    bonus_days  INTEGER NOT NULL,
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals (referrer_id);

CREATE TABLE IF NOT EXISTS referral_pending (
    invited_id  INTEGER PRIMARY KEY,
    referrer_id INTEGER NOT NULL,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS subscription_reminders (
    user_id    INTEGER NOT NULL,
    kind       TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    sent_at    INTEGER NOT NULL,
    UNIQUE (user_id, kind, expires_at)
);

CREATE TABLE IF NOT EXISTS promo_uses (
    code    TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    used_at INTEGER NOT NULL,
    UNIQUE (code, user_id)
);

CREATE TABLE IF NOT EXISTS bot_meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS promo_codes (
    code       TEXT PRIMARY KEY,
    days       INTEGER NOT NULL,
    max_uses   INTEGER NOT NULL DEFAULT 1,
    uses       INTEGER NOT NULL DEFAULT 0,
    active     INTEGER NOT NULL DEFAULT 1,
    created_by INTEGER,
    created_at INTEGER NOT NULL,
    expires_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_promo_active ON promo_codes (active);
"""

SETTING_COLUMNS = ("notify_deleted", "notify_edited", "log_own")
STAT_COLUMNS = ("deletions_caught", "edits_caught")


class Database:
    def __init__(self, path: Path | str, cipher: Cipher | None = None) -> None:
        self._path = Path(path)
        self._conn: aiosqlite.Connection | None = None
        self._cipher = cipher

    def _enc(self, value: str | None) -> str | None:
        return self._cipher.encrypt(value) if self._cipher else value

    def _dec(self, value: str | None) -> str | None:
        return self._cipher.decrypt(value) if self._cipher else value

    def _dec_message(self, row: aiosqlite.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        for field in ENCRYPTED_MESSAGE_FIELDS:
            if field in data:
                data[field] = self._dec(data[field])
        return data

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных не инициализирована: вызовите connect()")
        return self._conn

    async def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(SCHEMA)
        await self._migrate()
        await self._conn.commit()

    async def _migrate(self) -> None:
        cursor = await self.conn.execute("PRAGMA table_info(users)")
        try:
            columns = {row["name"] for row in await cursor.fetchall()}
        finally:
            await cursor.close()
        cursor = await self.conn.execute("PRAGMA table_info(orders)")
        try:
            order_columns = {row["name"] for row in await cursor.fetchall()}
        finally:
            await cursor.close()
        if "payment_id" not in order_columns:
            await self.conn.execute("ALTER TABLE orders ADD COLUMN payment_id TEXT")

        cursor = await self.conn.execute("PRAGMA table_info(messages)")
        try:
            message_columns = {row["name"] for row in await cursor.fetchall()}
        finally:
            await cursor.close()
        if "saved_at" not in message_columns:
            await self.conn.execute("ALTER TABLE messages ADD COLUMN saved_at INTEGER")
        if "media_file" not in message_columns:
            await self.conn.execute("ALTER TABLE messages ADD COLUMN media_file TEXT")

        cursor = await self.conn.execute("PRAGMA table_info(user_settings)")
        try:
            setting_columns = {row["name"] for row in await cursor.fetchall()}
        finally:
            await cursor.close()
        if "save_command" not in setting_columns:
            await self.conn.execute(
                "ALTER TABLE user_settings ADD COLUMN save_command TEXT NOT NULL DEFAULT 'keep'"
            )

        if "public_id" not in columns:
            await self.conn.execute("ALTER TABLE users ADD COLUMN public_id TEXT")
        await self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_public_id ON users (public_id)"
        )
        rows = await self._fetchall(
            "SELECT user_id FROM users WHERE public_id IS NULL OR public_id = ''"
        )
        for row in rows:
            await self._assign_public_id(int(row["user_id"]))

    async def _assign_public_id(self, user_id: int) -> str:
        while True:
            public_id = new_public_id()
            taken = await self._fetchone(
                "SELECT 1 FROM users WHERE public_id = ?", (public_id,)
            )
            if taken is None:
                await self._execute(
                    "UPDATE users SET public_id = ? WHERE user_id = ?",
                    (public_id, user_id),
                )
                return public_id

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def _execute(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Cursor:
        cursor = await self.conn.execute(sql, params)
        await self.conn.commit()
        return cursor

    async def _fetchone(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Row | None:
        cursor = await self.conn.execute(sql, params)
        try:
            return await cursor.fetchone()
        finally:
            await cursor.close()

    async def _fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        cursor = await self.conn.execute(sql, params)
        try:
            return list(await cursor.fetchall())
        finally:
            await cursor.close()

    async def touch_user(self, user_id: int, username: str | None, full_name: str) -> None:
        now = int(time.time())
        await self._execute(
            """
            INSERT INTO users (user_id, username, full_name, created_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET
                username     = excluded.username,
                full_name    = excluded.full_name,
                last_seen_at = excluded.last_seen_at
            """,
            (user_id, username, full_name, now, now),
        )
        await self._execute(
            "INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)", (user_id,)
        )
        await self._execute("INSERT OR IGNORE INTO stats (user_id) VALUES (?)", (user_id,))
        await self.ensure_public_id(user_id)

    async def ensure_public_id(self, user_id: int) -> str:
        row = await self._fetchone(
            "SELECT public_id FROM users WHERE user_id = ?", (user_id,)
        )
        if row is None:
            now = int(time.time())
            await self._execute(
                """
                INSERT OR IGNORE INTO users
                    (user_id, username, full_name, created_at, last_seen_at)
                VALUES (?, NULL, '', ?, ?)
                """,
                (user_id, now, now),
            )
        elif row["public_id"]:
            return str(row["public_id"])
        return await self._assign_public_id(user_id)

    async def user_by_public_id(self, public_id: str) -> aiosqlite.Row | None:
        return await self._fetchone(
            "SELECT * FROM users WHERE public_id = ?", (public_id.strip().upper(),)
        )

    async def users_summary(self) -> dict[str, int]:
        now = int(time.time())
        row = await self._fetchone(
            """
            SELECT
                (SELECT COUNT(*) FROM users) AS total,
                (SELECT COUNT(*) FROM subscriptions
                  WHERE expires_at > ?) AS active,
                (SELECT COUNT(*) FROM subscriptions
                  WHERE expires_at > 0 AND expires_at <= ?) AS expired,
                (SELECT COUNT(*) FROM connections WHERE is_enabled = 1) AS connections
            """,
            (now, now),
        )
        return {key: int(row[key]) for key in row.keys()} if row else {}

    async def get_user(self, user_id: int) -> aiosqlite.Row | None:
        return await self._fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))

    async def set_connection(self, connection_id: str, user_id: int, is_enabled: bool) -> None:
        now = int(time.time())
        await self._execute(
            """
            INSERT INTO connections
                (connection_id, user_id, is_enabled, connected_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (connection_id) DO UPDATE SET
                user_id    = excluded.user_id,
                is_enabled = excluded.is_enabled,
                updated_at = excluded.updated_at
            """,
            (connection_id, user_id, int(is_enabled), now, now),
        )

    async def all_connection_ids(self) -> list[str]:
        rows = await self._fetchall("SELECT connection_id FROM connections")
        return [row["connection_id"] for row in rows]

    async def get_connection(self, connection_id: str) -> aiosqlite.Row | None:
        return await self._fetchone(
            "SELECT * FROM connections WHERE connection_id = ?", (connection_id,)
        )

    async def is_enabled(self, connection_id: str) -> bool:
        row = await self._fetchone(
            "SELECT is_enabled FROM connections WHERE connection_id = ?", (connection_id,)
        )
        return bool(row and row["is_enabled"])

    async def active_connections(self, user_id: int) -> int:
        row = await self._fetchone(
            "SELECT COUNT(*) AS total FROM connections WHERE user_id = ? AND is_enabled = 1",
            (user_id,),
        )
        return int(row["total"]) if row else 0

    async def save_message(
        self,
        *,
        connection_id: str,
        chat_id: int,
        chat_title: str,
        message_id: int,
        sender_id: int,
        sender_name: str,
        sender_username: str | None,
        text: str | None,
        content_type: str,
        file_id: str | None,
        timestamp: int,
        media_file: str | None = None,
    ) -> None:
        await self._execute(
            """
            INSERT INTO messages (
                connection_id, chat_id, chat_title, message_id, sender_id,
                sender_name, sender_username, text, content_type, file_id, timestamp,
                media_file
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (connection_id, chat_id, message_id) DO UPDATE SET
                chat_title      = excluded.chat_title,
                sender_id       = excluded.sender_id,
                sender_name     = excluded.sender_name,
                sender_username = excluded.sender_username,
                text            = excluded.text,
                content_type    = excluded.content_type,
                file_id         = excluded.file_id,
                timestamp       = excluded.timestamp,
                media_file      = COALESCE(excluded.media_file, messages.media_file)
            """,
            (
                connection_id,
                chat_id,
                self._enc(chat_title),
                message_id,
                sender_id,
                self._enc(sender_name),
                self._enc(sender_username),
                self._enc(text),
                content_type,
                self._enc(file_id),
                timestamp,
                media_file,
            ),
        )

    async def get_message(
        self, connection_id: str, chat_id: int, message_id: int
    ) -> dict[str, Any] | None:
        row = await self._fetchone(
            """
            SELECT * FROM messages
            WHERE connection_id = ? AND chat_id = ? AND message_id = ?
            """,
            (connection_id, chat_id, message_id),
        )
        return self._dec_message(row)

    async def get_messages(
        self, connection_id: str, chat_id: int, message_ids: Sequence[int]
    ) -> list[dict[str, Any]]:
        if not message_ids:
            return []
        placeholders = ", ".join("?" for _ in message_ids)
        rows = await self._fetchall(
            f"""
            SELECT * FROM messages
            WHERE connection_id = ? AND chat_id = ? AND message_id IN ({placeholders})
            ORDER BY message_id
            """,
            (connection_id, chat_id, *message_ids),
        )
        return [msg for row in rows if (msg := self._dec_message(row)) is not None]

    async def update_message(
        self,
        connection_id: str,
        chat_id: int,
        message_id: int,
        *,
        text: str | None,
        content_type: str | None = None,
        file_id: str | None = None,
        edited_at: int | None = None,
    ) -> None:
        await self._execute(
            """
            UPDATE messages SET
                text         = ?,
                content_type = COALESCE(?, content_type),
                file_id      = COALESCE(?, file_id),
                edited_at    = ?
            WHERE connection_id = ? AND chat_id = ? AND message_id = ?
            """,
            (
                self._enc(text),
                content_type,
                self._enc(file_id),
                edited_at,
                connection_id,
                chat_id,
                message_id,
            ),
        )

    async def count_messages(self, user_id: int) -> int:
        row = await self._fetchone(
            """
            SELECT COUNT(*) AS total FROM messages m
            JOIN connections c ON c.connection_id = m.connection_id
            WHERE c.user_id = ?
            """,
            (user_id,),
        )
        return int(row["total"]) if row else 0

    async def get_flag(self, key: str) -> bool:
        row = await self._fetchone("SELECT value FROM bot_meta WHERE key = ?", (key,))
        return bool(row and row["value"])

    async def set_flag(self, key: str, value: str = "1") -> None:
        await self._execute(
            "INSERT INTO bot_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    async def get_settings(self, user_id: int) -> aiosqlite.Row:
        await self._execute(
            "INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)", (user_id,)
        )
        row = await self._fetchone(
            "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
        )
        if row is None:
            raise RuntimeError("Не удалось создать настройки пользователя")
        return row

    async def set_save_command(self, user_id: int, command: str) -> None:
        await self.get_settings(user_id)
        await self._execute(
            "UPDATE user_settings SET save_command = ? WHERE user_id = ?",
            (command, user_id),
        )

    async def toggle_setting(self, user_id: int, column: str) -> bool:
        if column not in SETTING_COLUMNS:
            raise ValueError(f"Неизвестная настройка: {column}")
        await self.get_settings(user_id)
        await self._execute(
            f"UPDATE user_settings SET {column} = 1 - {column} WHERE user_id = ?",
            (user_id,),
        )
        row = await self._fetchone(
            f"SELECT {column} AS value FROM user_settings WHERE user_id = ?", (user_id,)
        )
        return bool(row and row["value"])

    async def increment_stat(self, user_id: int, column: str, amount: int = 1) -> None:
        if column not in STAT_COLUMNS:
            raise ValueError(f"Неизвестный счётчик: {column}")
        await self._execute("INSERT OR IGNORE INTO stats (user_id) VALUES (?)", (user_id,))
        await self._execute(
            f"UPDATE stats SET {column} = {column} + ? WHERE user_id = ?",
            (amount, user_id),
        )

    async def get_stats(self, user_id: int) -> dict[str, int]:
        row = await self._fetchone("SELECT * FROM stats WHERE user_id = ?", (user_id,))
        return {
            "saved": await self.count_messages(user_id),
            "deleted": int(row["deletions_caught"]) if row else 0,
            "edited": int(row["edits_caught"]) if row else 0,
            "connections": await self.active_connections(user_id),
        }

    async def clear_history(self, user_id: int) -> int:
        cursor = await self._execute(
            """
            DELETE FROM messages
            WHERE connection_id IN (
                SELECT connection_id FROM connections WHERE user_id = ?
            )
            """,
            (user_id,),
        )
        removed = cursor.rowcount
        await cursor.close()
        await self._execute(
            "UPDATE stats SET deletions_caught = 0, edits_caught = 0 WHERE user_id = ?",
            (user_id,),
        )
        return max(removed, 0)

    async def ensure_subscription(self, user_id: int, trial_days: int) -> None:
        now = int(time.time())
        await self._execute(
            """
            INSERT OR IGNORE INTO subscriptions (user_id, trial_started_at, expires_at)
            VALUES (?, ?, ?)
            """,
            (user_id, now, now + trial_days * 86400),
        )

    async def subscription_info(self, user_id: int) -> dict[str, int | bool]:
        row = await self._fetchone(
            "SELECT * FROM subscriptions WHERE user_id = ?", (user_id,)
        )
        now = int(time.time())
        expires_at = int(row["expires_at"]) if row else 0
        return {
            "active": expires_at > now,
            "expires_at": expires_at,
            "promo_used": bool(row and row["promo_used"]),
            "plan": str(row["plan"]) if row else "trial",
            "days_left": max(0, (expires_at - now + 86399) // 86400),
        }

    async def has_active_subscription(self, user_id: int) -> bool:
        row = await self._fetchone(
            "SELECT expires_at FROM subscriptions WHERE user_id = ?", (user_id,)
        )
        return bool(row and int(row["expires_at"]) > time.time())

    async def extend_subscription(
        self, user_id: int, days: int, plan: str = "paid"
    ) -> int:
        row = await self._fetchone(
            "SELECT expires_at FROM subscriptions WHERE user_id = ?", (user_id,)
        )
        now = int(time.time())
        base = max(now, int(row["expires_at"]) if row else 0)
        expires_at = base + days * 86400
        await self._execute(
            """
            INSERT INTO subscriptions (user_id, expires_at, plan) VALUES (?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET
                expires_at = excluded.expires_at,
                plan       = CASE
                    WHEN subscriptions.plan = 'paid' AND excluded.plan = 'promo'
                        THEN subscriptions.plan
                    ELSE excluded.plan
                END
            """,
            (user_id, expires_at, plan),
        )
        return expires_at

    async def encrypt_legacy(self) -> int:
        if self._cipher is None:
            return 0
        rows = await self._fetchall("SELECT * FROM messages")
        migrated = 0
        for row in rows:
            data = dict(row)
            changes = {}
            for field in ENCRYPTED_MESSAGE_FIELDS:
                value = data.get(field)
                if isinstance(value, str) and value and not value.startswith("enc:"):
                    changes[field] = self._enc(value)
            if not changes:
                continue
            sets = ", ".join(f"{field} = ?" for field in changes)
            await self._execute(
                f"UPDATE messages SET {sets} WHERE connection_id = ? AND chat_id = ? AND message_id = ?",
                (*changes.values(), data["connection_id"], data["chat_id"], data["message_id"]),
            )
            migrated += 1
        return migrated

    async def reencrypt_legacy(self) -> int:
        if self._cipher is None or not self._cipher.has_legacy:
            return 0
        rows = await self._fetchall("SELECT * FROM messages")
        migrated = 0
        for row in rows:
            data = dict(row)
            changes = {}
            for field in ENCRYPTED_MESSAGE_FIELDS:
                value = data.get(field)
                if self._cipher.is_legacy(value):
                    changes[field] = self._cipher.encrypt(self._cipher.decrypt(value))
            if not changes:
                continue
            sets = ", ".join(f"{field} = ?" for field in changes)
            await self._execute(
                f"UPDATE messages SET {sets} WHERE connection_id = ? AND chat_id = ? AND message_id = ?",
                (*changes.values(), data["connection_id"], data["chat_id"], data["message_id"]),
            )
            migrated += 1
        return migrated

    async def mark_saved(
        self, connection_id: str, chat_id: int, message_id: int
    ) -> None:
        await self._execute(
            "UPDATE messages SET saved_at = ? "
            "WHERE connection_id = ? AND chat_id = ? AND message_id = ?",
            (int(time.time()), connection_id, chat_id, message_id),
        )

    async def create_promo(
        self,
        code: str,
        days: int,
        max_uses: int,
        created_by: int | None = None,
    ) -> None:
        await self._execute(
            """
            INSERT INTO promo_codes (code, days, max_uses, created_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (code, days, max_uses, created_by, int(time.time())),
        )

    async def list_promos(self, active_only: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM promo_codes"
        params: tuple[Any, ...] = ()
        if active_only:
            query += (
                " WHERE active = 1 AND uses < max_uses"
                " AND (expires_at IS NULL OR expires_at > ?)"
            )
            params = (int(time.time()),)
        query += " ORDER BY created_at DESC LIMIT 50"
        rows = await self._fetchall(query, params)
        return [dict(row) for row in rows]

    async def disable_promo(self, code: str) -> bool:
        cursor = await self._execute(
            "UPDATE promo_codes SET active = 0 WHERE code = ? AND active = 1", (code,)
        )
        return cursor.rowcount > 0

    async def redeem_promo(self, user_id: int, code: str) -> tuple[str, int | None]:
        now = int(time.time())
        row = await self._fetchone(
            """
            SELECT * FROM promo_codes
            WHERE code = ? AND active = 1
              AND uses < max_uses
              AND (expires_at IS NULL OR expires_at > ?)
            """,
            (code, now),
        )
        if row is None:
            return "invalid", None
        used = await self._fetchone(
            "SELECT 1 FROM promo_uses WHERE code = ? AND user_id = ?", (code, user_id)
        )
        if used:
            return "used", None
        cursor = await self._execute(
            """
            UPDATE promo_codes SET uses = uses + 1
            WHERE code = ? AND active = 1 AND uses < max_uses
            """,
            (code,),
        )
        if cursor.rowcount == 0:
            return "exhausted", None
        await self._execute(
            "INSERT OR IGNORE INTO promo_uses (code, user_id, used_at) VALUES (?, ?, ?)",
            (code, user_id, now),
        )
        await self._execute(
            "INSERT OR IGNORE INTO subscriptions (user_id) VALUES (?)", (user_id,)
        )
        await self._execute(
            "UPDATE subscriptions SET promo_used = 1 WHERE user_id = ?", (user_id,)
        )
        expires_at = await self.extend_subscription(
            user_id, int(row["days"]), plan="promo"
        )
        return "ok", expires_at

    async def add_days(self, user_id: int, days: int) -> int:
        row = await self._fetchone(
            "SELECT expires_at FROM subscriptions WHERE user_id = ?", (user_id,)
        )
        now = int(time.time())
        base = max(now, int(row["expires_at"]) if row else 0)
        expires_at = base + days * 86400
        await self._execute(
            "INSERT OR IGNORE INTO subscriptions (user_id) VALUES (?)", (user_id,)
        )
        await self._execute(
            "UPDATE subscriptions SET expires_at = ? WHERE user_id = ?",
            (expires_at, user_id),
        )
        return expires_at

    async def register_referral(
        self, invited_id: int, referrer_id: int, bonus_days: int
    ) -> bool:
        cursor = await self._execute(
            """
            INSERT OR IGNORE INTO referrals (invited_id, referrer_id, bonus_days, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (invited_id, referrer_id, bonus_days, int(time.time())),
        )
        created = cursor.rowcount > 0
        await cursor.close()
        return created

    async def save_pending_referral(self, invited_id: int, referrer_id: int) -> bool:
        cursor = await self._execute(
            """
            INSERT OR IGNORE INTO referral_pending (invited_id, referrer_id, created_at)
            VALUES (?, ?, ?)
            """,
            (invited_id, referrer_id, int(time.time())),
        )
        created = cursor.rowcount > 0
        await cursor.close()
        return created

    async def pop_pending_referral(self, invited_id: int) -> int | None:
        row = await self._fetchone(
            "SELECT referrer_id FROM referral_pending WHERE invited_id = ?",
            (invited_id,),
        )
        if row is None:
            return None
        await self._execute(
            "DELETE FROM referral_pending WHERE invited_id = ?", (invited_id,)
        )
        return int(row["referrer_id"])

    async def count_referrals(self, user_id: int) -> int:
        row = await self._fetchone(
            "SELECT COUNT(*) AS total FROM referrals WHERE referrer_id = ?", (user_id,)
        )
        return int(row["total"]) if row else 0

    async def add_payment(
        self, user_id: int, charge_id: str | None, stars: int, days: int
    ) -> None:
        await self._execute(
            """
            INSERT INTO payments (user_id, charge_id, stars, days, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, charge_id, stars, days, int(time.time())),
        )

    async def expiring_subscriptions(self, within_days: int) -> list[aiosqlite.Row]:
        now = int(time.time())
        return await self._fetchall(
            """
            SELECT s.user_id, s.expires_at
            FROM subscriptions s
            WHERE s.expires_at > ?
              AND s.expires_at <= ?
              AND EXISTS (SELECT 1 FROM connections c WHERE c.user_id = s.user_id)
              AND NOT EXISTS (
                  SELECT 1 FROM subscription_reminders r
                  WHERE r.user_id = s.user_id
                    AND r.kind = 'expiring'
                    AND r.expires_at = s.expires_at
              )
            ORDER BY s.expires_at
            """,
            (now, now + within_days * 86400),
        )

    async def expired_subscriptions(self) -> list[aiosqlite.Row]:
        now = int(time.time())
        return await self._fetchall(
            """
            SELECT s.user_id, s.expires_at
            FROM subscriptions s
            WHERE s.expires_at > 0
              AND s.expires_at <= ?
              AND EXISTS (SELECT 1 FROM connections c WHERE c.user_id = s.user_id)
              AND NOT EXISTS (
                  SELECT 1 FROM subscription_reminders r
                  WHERE r.user_id = s.user_id
                    AND r.kind = 'expired'
                    AND r.expires_at = s.expires_at
              )
            ORDER BY s.expires_at
            """,
            (now,),
        )

    async def mark_reminder(self, user_id: int, kind: str, expires_at: int) -> None:
        await self._execute(
            """
            INSERT OR IGNORE INTO subscription_reminders
                (user_id, kind, expires_at, sent_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, kind, expires_at, int(time.time())),
        )
