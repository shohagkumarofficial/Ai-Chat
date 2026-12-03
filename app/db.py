import os

import aiosqlite

from . import config, security

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    user_id INTEGER PRIMARY KEY,
    active_provider INTEGER
);
CREATE TABLE IF NOT EXISTS providers(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    base_url TEXT NOT NULL,
    api_key TEXT NOT NULL,
    model TEXT,
    emoji TEXT DEFAULT '🔷'
);
CREATE INDEX IF NOT EXISTS idx_prov_user ON providers(user_id);
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_user ON messages(user_id, id);
"""


def _connect():
    return aiosqlite.connect(config.DB_PATH)


def _row(row, decrypt: bool):
    if row is None:
        return None
    d = dict(row)
    if decrypt:
        d["api_key"] = security.decrypt(d["api_key"])
    else:
        d.pop("api_key", None)
    return d


async def init():
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    async with _connect() as db:
        await db.executescript(SCHEMA)
        await db.commit()


async def add_provider(uid, name, kind, base_url, api_key, emoji="🔷") -> int:
    async with _connect() as db:
        cur = await db.execute(
            "INSERT INTO providers(user_id,name,kind,base_url,api_key,emoji) VALUES(?,?,?,?,?,?)",
            (uid, name, kind, base_url, security.encrypt(api_key), emoji),
        )
        await db.commit()
        return cur.lastrowid


async def get_provider(uid, pid, decrypt=False):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM providers WHERE id=? AND user_id=?", (pid, uid)
        )
        return _row(await cur.fetchone(), decrypt)


async def list_providers(uid):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM providers WHERE user_id=? ORDER BY id", (uid,))
        return [_row(r, False) for r in await cur.fetchall()]


async def get_active_id(uid):
    async with _connect() as db:
        cur = await db.execute("SELECT active_provider FROM users WHERE user_id=?", (uid,))
        row = await cur.fetchone()
        return row[0] if row else None


async def get_active(uid, decrypt=True):
    pid = await get_active_id(uid)
    return await get_provider(uid, pid, decrypt) if pid else None


async def set_active(uid, pid):
    async with _connect() as db:
        await db.execute(
            "INSERT INTO users(user_id,active_provider) VALUES(?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET active_provider=excluded.active_provider",
            (uid, pid),
        )
        await db.commit()


async def set_model(uid, pid, model):
    async with _connect() as db:
        await db.execute(
            "UPDATE providers SET model=? WHERE id=? AND user_id=?", (model, pid, uid)
        )
        await db.commit()


async def update_base_url(uid, pid, base_url):
    async with _connect() as db:
        await db.execute(
            "UPDATE providers SET base_url=? WHERE id=? AND user_id=?", (base_url, pid, uid)
        )
        await db.commit()


async def delete_provider(uid, pid):
    active = await get_active_id(uid)
    async with _connect() as db:
        await db.execute("DELETE FROM providers WHERE id=? AND user_id=?", (pid, uid))
        if active == pid:
            cur = await db.execute(
                "SELECT id FROM providers WHERE user_id=? ORDER BY id LIMIT 1", (uid,)
            )
            row = await cur.fetchone()
            await db.execute(
                "UPDATE users SET active_provider=? WHERE user_id=?",
                (row[0] if row else None, uid),
            )
        await db.commit()


async def add_message(uid, role, content):
    async with _connect() as db:
        await db.execute(
            "INSERT INTO messages(user_id,role,content) VALUES(?,?,?)", (uid, role, content)
        )
        await db.execute(
            "DELETE FROM messages WHERE user_id=? AND id NOT IN "
            "(SELECT id FROM messages WHERE user_id=? ORDER BY id DESC LIMIT 100)",
            (uid, uid),
        )
        await db.commit()


async def get_history(uid, limit):
    async with _connect() as db:
        cur = await db.execute(
            "SELECT role,content FROM messages WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (uid, limit),
        )
        rows = await cur.fetchall()
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]


async def pop_last_user_message(uid):
    async with _connect() as db:
        cur = await db.execute(
            "SELECT id,role FROM messages WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)
        )
        row = await cur.fetchone()
        if row and row[1] == "user":
            await db.execute("DELETE FROM messages WHERE id=?", (row[0],))
            await db.commit()


async def clear_history(uid):
    async with _connect() as db:
        await db.execute("DELETE FROM messages WHERE user_id=?", (uid,))
        await db.commit()
