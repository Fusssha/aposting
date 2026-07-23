"""Слой доступа к SQLite (aiosqlite). Хранит аккаунты, чаты, шаблоны, настройки."""
from __future__ import annotations

from typing import Any, Optional

import aiosqlite

from config import DB_PATH, DEFAULT_DELAY_MAX, DEFAULT_DELAY_MIN

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id   INTEGER NOT NULL DEFAULT 0,  -- Telegram id пользователя-владельца
    name       TEXT NOT NULL,
    phone      TEXT NOT NULL,
    session    TEXT NOT NULL,
    broadcast_template_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_accounts_owner ON accounts(owner_id);

CREATE TABLE IF NOT EXISTS chats (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    ref        TEXT NOT NULL,          -- @username, ссылка t.me/... или числовой id
    title      TEXT,
    enabled    INTEGER NOT NULL DEFAULT 1,
    UNIQUE(account_id, ref)
);

CREATE TABLE IF NOT EXISTS templates (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    html       TEXT NOT NULL DEFAULT '',
    media_path TEXT,
    media_type TEXT                    -- 'photo' | 'document' | NULL
);

CREATE TABLE IF NOT EXISTS settings (
    account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    delay_min  REAL NOT NULL,
    delay_max  REAL NOT NULL,
    link_preview INTEGER NOT NULL DEFAULT 1
);

-- Журнал каждой отправки: аудит + возобновление прерванной рассылки.
CREATE TABLE IF NOT EXISTS send_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id     TEXT NOT NULL,
    account_id INTEGER,
    chat_ref   TEXT,
    status     TEXT NOT NULL,          -- ok | failed | skipped
    error      TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_send_log_job ON send_log(job_id);
"""


async def init() -> None:
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.executescript(_SCHEMA)
        await _migrate(conn)
        await conn.commit()


async def _migrate(conn: aiosqlite.Connection) -> None:
    """Лёгкие миграции для баз, созданных ранней версией схемы."""
    cur = await conn.execute("PRAGMA table_info(accounts)")
    cols = {row[1] for row in await cur.fetchall()}
    if "broadcast_template_id" not in cols:
        # Сообщение, которое аккаунт использует в «рассылке со всех аккаунтов».
        await conn.execute(
            "ALTER TABLE accounts ADD COLUMN broadcast_template_id INTEGER"
        )
    if "owner_id" not in cols:
        # Владелец аккаунта (для мультипользовательского режима).
        await conn.execute(
            "ALTER TABLE accounts ADD COLUMN owner_id INTEGER NOT NULL DEFAULT 0"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_accounts_owner ON accounts(owner_id)"
        )


def _connect() -> aiosqlite.Connection:
    conn = aiosqlite.connect(DB_PATH)
    return conn


async def _run(sql: str, params: tuple = ()) -> None:
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.execute(sql, params)
        await conn.commit()


async def _fetchall(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute(sql, params)
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def _fetchone(sql: str, params: tuple = ()) -> Optional[dict[str, Any]]:
    rows = await _fetchall(sql, params)
    return rows[0] if rows else None


# ---------------------------------------------------------------- accounts ---
async def add_account(owner_id: int, name: str, phone: str, session: str) -> int:
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute("PRAGMA foreign_keys = ON")
        cur = await conn.execute(
            "INSERT INTO accounts (owner_id, name, phone, session) VALUES (?, ?, ?, ?)",
            (owner_id, name, phone, session),
        )
        account_id = cur.lastrowid
        await conn.execute(
            "INSERT INTO settings (account_id, delay_min, delay_max) VALUES (?, ?, ?)",
            (account_id, DEFAULT_DELAY_MIN, DEFAULT_DELAY_MAX),
        )
        await conn.commit()
        return account_id


async def list_accounts(owner_id: int) -> list[dict[str, Any]]:
    return await _fetchall(
        "SELECT * FROM accounts WHERE owner_id = ? ORDER BY id", (owner_id,)
    )


async def get_account(account_id: int, owner_id: Optional[int] = None) -> Optional[dict[str, Any]]:
    """Возвращает аккаунт. Если задан owner_id — только если он владелец."""
    if owner_id is None:
        return await _fetchone("SELECT * FROM accounts WHERE id = ?", (account_id,))
    return await _fetchone(
        "SELECT * FROM accounts WHERE id = ? AND owner_id = ?", (account_id, owner_id)
    )


async def delete_account(account_id: int, owner_id: int) -> None:
    await _run(
        "DELETE FROM accounts WHERE id = ? AND owner_id = ?", (account_id, owner_id)
    )


# ------------------------------------------------------------------- chats ---
async def add_chat(account_id: int, ref: str, title: Optional[str] = None) -> None:
    await _run(
        "INSERT OR IGNORE INTO chats (account_id, ref, title) VALUES (?, ?, ?)",
        (account_id, ref, title),
    )


async def list_chats(account_id: int, only_enabled: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM chats WHERE account_id = ?"
    if only_enabled:
        sql += " AND enabled = 1"
    sql += " ORDER BY id"
    return await _fetchall(sql, (account_id,))


async def get_chat(chat_id: int, owner_id: Optional[int] = None) -> Optional[dict[str, Any]]:
    if owner_id is None:
        return await _fetchone("SELECT * FROM chats WHERE id = ?", (chat_id,))
    return await _fetchone(
        "SELECT c.* FROM chats c JOIN accounts a ON a.id = c.account_id "
        "WHERE c.id = ? AND a.owner_id = ?",
        (chat_id, owner_id),
    )


async def toggle_chat(chat_id: int, owner_id: int) -> None:
    # Меняем только если чат принадлежит аккаунту этого владельца.
    await _run(
        "UPDATE chats SET enabled = 1 - enabled WHERE id = ? AND account_id IN "
        "(SELECT id FROM accounts WHERE owner_id = ?)",
        (chat_id, owner_id),
    )


async def delete_chat(chat_id: int, owner_id: int) -> None:
    await _run(
        "DELETE FROM chats WHERE id = ? AND account_id IN "
        "(SELECT id FROM accounts WHERE owner_id = ?)",
        (chat_id, owner_id),
    )


# --------------------------------------------------------------- templates ---
async def add_template(
    account_id: int,
    name: str,
    html: str,
    media_path: Optional[str],
    media_type: Optional[str],
) -> int:
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute("PRAGMA foreign_keys = ON")
        cur = await conn.execute(
            "INSERT INTO templates (account_id, name, html, media_path, media_type) "
            "VALUES (?, ?, ?, ?, ?)",
            (account_id, name, html, media_path, media_type),
        )
        await conn.commit()
        return cur.lastrowid


async def list_templates(account_id: int) -> list[dict[str, Any]]:
    return await _fetchall(
        "SELECT * FROM templates WHERE account_id = ? ORDER BY id", (account_id,)
    )


async def get_template(template_id: int, owner_id: Optional[int] = None) -> Optional[dict[str, Any]]:
    if owner_id is None:
        return await _fetchone("SELECT * FROM templates WHERE id = ?", (template_id,))
    return await _fetchone(
        "SELECT t.* FROM templates t JOIN accounts a ON a.id = t.account_id "
        "WHERE t.id = ? AND a.owner_id = ?",
        (template_id, owner_id),
    )


async def delete_template(template_id: int, owner_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute("PRAGMA foreign_keys = ON")
        # Только если шаблон принадлежит аккаунту этого владельца.
        cur = await conn.execute(
            "SELECT 1 FROM templates t JOIN accounts a ON a.id = t.account_id "
            "WHERE t.id = ? AND a.owner_id = ?",
            (template_id, owner_id),
        )
        if await cur.fetchone() is None:
            return
        # Снимаем ссылку «сообщение по умолчанию», если удаляем именно его.
        await conn.execute(
            "UPDATE accounts SET broadcast_template_id = NULL "
            "WHERE broadcast_template_id = ?",
            (template_id,),
        )
        await conn.execute("DELETE FROM templates WHERE id = ?", (template_id,))
        await conn.commit()


async def set_broadcast_template(account_id: int, template_id: int, owner_id: int) -> None:
    await _run(
        "UPDATE accounts SET broadcast_template_id = ? WHERE id = ? AND owner_id = ?",
        (template_id, account_id, owner_id),
    )


# ---------------------------------------------------------------- settings ---
async def get_settings(account_id: int) -> dict[str, Any]:
    row = await _fetchone("SELECT * FROM settings WHERE account_id = ?", (account_id,))
    if row is None:
        await _run(
            "INSERT INTO settings (account_id, delay_min, delay_max) VALUES (?, ?, ?)",
            (account_id, DEFAULT_DELAY_MIN, DEFAULT_DELAY_MAX),
        )
        row = await _fetchone(
            "SELECT * FROM settings WHERE account_id = ?", (account_id,)
        )
    return row


async def set_delay(account_id: int, delay_min: float, delay_max: float) -> None:
    await _run(
        "UPDATE settings SET delay_min = ?, delay_max = ? WHERE account_id = ?",
        (delay_min, delay_max, account_id),
    )


async def toggle_link_preview(account_id: int) -> None:
    await _run(
        "UPDATE settings SET link_preview = 1 - link_preview WHERE account_id = ?",
        (account_id,),
    )


# ---------------------------------------------------------------- send_log ---
async def record_send(
    job_id: str,
    account_id: int,
    chat_ref: str,
    status: str,
    error: Optional[str] = None,
) -> None:
    await _run(
        "INSERT INTO send_log (job_id, account_id, chat_ref, status, error) "
        "VALUES (?, ?, ?, ?, ?)",
        (job_id, account_id, chat_ref, status, (error or "")[:500]),
    )


async def already_sent(job_id: str, account_id: int, chat_ref: str) -> bool:
    """Успешно ли уже уходило в этот чат в рамках задания (для возобновления)."""
    row = await _fetchone(
        "SELECT 1 FROM send_log WHERE job_id = ? AND account_id = ? "
        "AND chat_ref = ? AND status = 'ok' LIMIT 1",
        (job_id, account_id, chat_ref),
    )
    return row is not None


async def job_stats(job_id: str) -> dict[str, int]:
    rows = await _fetchall(
        "SELECT status, COUNT(*) AS n FROM send_log WHERE job_id = ? GROUP BY status",
        (job_id,),
    )
    stats = {"ok": 0, "failed": 0, "skipped": 0}
    for r in rows:
        stats[r["status"]] = r["n"]
    return stats
