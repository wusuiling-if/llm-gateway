import hashlib
import secrets
import time
from typing import Optional

import aiosqlite


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def generate_key() -> tuple[str, str]:
    """Returns (full_key, key_prefix). Full key is shown once, prefix for display."""
    suffix = secrets.token_hex(24)
    full = f"gw-{suffix}"
    prefix = full[:12]
    return full, prefix


class UsageStore:
    def __init__(self, db_path: str = "gateway.db"):
        self.db_path = db_path
        self._conn: Optional[aiosqlite.Connection] = None

    async def _get_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            self._conn = await aiosqlite.connect(self.db_path)
            self._conn.row_factory = aiosqlite.Row
            await self._migrate()
        return self._conn

    async def _migrate(self) -> None:
        conn = self._conn
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL DEFAULT 'user',
                created_at REAL NOT NULL
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                key_hash TEXT NOT NULL UNIQUE,
                key_prefix TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                model_allowlist TEXT NOT NULL DEFAULT '[]',
                rate_limit_rpm INTEGER NOT NULL DEFAULT 60,
                quota_limit INTEGER NOT NULL DEFAULT 0,
                quota_used INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at REAL NOT NULL
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS request_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL DEFAULT '',
                timestamp REAL NOT NULL,
                api_key_id INTEGER,
                user_id INTEGER,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                stream INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                latency_ms REAL DEFAULT 0,
                error TEXT
            )
        """)
        await self._ensure_column(
            "request_logs",
            "request_id",
            "TEXT NOT NULL DEFAULT ''",
        )
        await conn.commit()

    async def _ensure_column(self, table: str, column: str, definition: str) -> None:
        conn = self._conn
        cursor = await conn.execute(f"PRAGMA table_info({table})")
        columns = {row["name"] for row in await cursor.fetchall()}
        if column not in columns:
            await conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    # ---- Users ----

    async def create_user(self, username: str, role: str = "user") -> dict:
        conn = await self._get_conn()
        now = time.time()
        cursor = await conn.execute(
            "INSERT INTO users (username, role, created_at) VALUES (?, ?, ?)",
            (username, role, now),
        )
        await conn.commit()
        return {"id": cursor.lastrowid, "username": username, "role": role}

    async def get_user(self, user_id: int) -> Optional[dict]:
        conn = await self._get_conn()
        cursor = await conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def list_users(self) -> list[dict]:
        conn = await self._get_conn()
        cursor = await conn.execute("SELECT * FROM users ORDER BY id")
        return [dict(r) for r in await cursor.fetchall()]

    async def delete_user(self, user_id: int) -> bool:
        conn = await self._get_conn()
        # cascade delete keys
        await conn.execute("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
        cursor = await conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        await conn.commit()
        return cursor.rowcount > 0

    # ---- API Keys ----

    async def create_api_key(
        self,
        user_id: int,
        name: str = "",
        model_allowlist: Optional[list[str]] = None,
        rate_limit_rpm: int = 60,
        quota_limit: int = 0,
    ) -> dict:
        full_key, prefix = generate_key()
        key_hash = hash_key(full_key)
        conn = await self._get_conn()
        now = time.time()
        await conn.execute(
            """INSERT INTO api_keys
               (user_id, key_hash, key_prefix, name, model_allowlist, rate_limit_rpm, quota_limit, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id,
                key_hash,
                prefix,
                name,
                json_dumps(model_allowlist or []),
                rate_limit_rpm,
                quota_limit,
                now,
            ),
        )
        await conn.commit()
        return {"full_key": full_key, "prefix": prefix, "name": name}

    async def get_api_key_by_hash(self, key_hash: str) -> Optional[dict]:
        conn = await self._get_conn()
        cursor = await conn.execute(
            """SELECT k.*, u.username, u.role
               FROM api_keys k JOIN users u ON k.user_id = u.id
               WHERE k.key_hash = ?""",
            (key_hash,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def list_api_keys(self, user_id: Optional[int] = None) -> list[dict]:
        conn = await self._get_conn()
        if user_id is not None:
            cursor = await conn.execute(
                """SELECT k.*, u.username FROM api_keys k JOIN users u ON k.user_id = u.id
                   WHERE k.user_id = ? ORDER BY k.id""",
                (user_id,),
            )
        else:
            cursor = await conn.execute(
                """SELECT k.*, u.username FROM api_keys k JOIN users u ON k.user_id = u.id
                   ORDER BY k.id""",
            )
        rows = await cursor.fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d.pop("key_hash", None)
            d["model_allowlist"] = json_loads(d.get("model_allowlist", "[]"))
            result.append(d)
        return result

    async def update_api_key(self, key_id: int, **kwargs) -> bool:
        allowed = {"name", "model_allowlist", "rate_limit_rpm", "quota_limit", "is_active"}
        updates = {k: v for k, v in kwargs.items() if k in allowed}
        if not updates:
            return False
        if "model_allowlist" in updates:
            updates["model_allowlist"] = json_dumps(updates["model_allowlist"])
        conn = await self._get_conn()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [key_id]
        await conn.execute(f"UPDATE api_keys SET {set_clause} WHERE id = ?", values)
        await conn.commit()
        return True

    async def delete_api_key(self, key_id: int) -> bool:
        conn = await self._get_conn()
        cursor = await conn.execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
        await conn.commit()
        return cursor.rowcount > 0

    async def reset_quota(self, key_id: int) -> bool:
        conn = await self._get_conn()
        await conn.execute("UPDATE api_keys SET quota_used = 0 WHERE id = ?", (key_id,))
        await conn.commit()
        return True

    # ---- Quota ----

    async def check_quota(self, key_id: int) -> bool:
        """Returns True if quota is still available."""
        conn = await self._get_conn()
        cursor = await conn.execute(
            "SELECT quota_limit, quota_used FROM api_keys WHERE id = ?", (key_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return False
        limit = row["quota_limit"]
        used = row["quota_used"]
        if limit <= 0:
            return True  # no limit set
        return used < limit

    async def deduct_quota(self, key_id: int, tokens: int) -> None:
        conn = await self._get_conn()
        await conn.execute(
            "UPDATE api_keys SET quota_used = quota_used + ? WHERE id = ?",
            (tokens, key_id),
        )
        await conn.commit()

    # ---- Logs ----

    async def log_request(
        self,
        request_id: str,
        api_key_id: Optional[int],
        user_id: Optional[int],
        provider: str,
        model: str,
        stream: bool,
        status: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        latency_ms: float = 0,
        error: Optional[str] = None,
    ) -> None:
        conn = await self._get_conn()
        await conn.execute(
            """INSERT INTO request_logs
               (request_id, timestamp, api_key_id, user_id, provider, model, stream, status,
                prompt_tokens, completion_tokens, latency_ms, error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                request_id,
                time.time(),
                api_key_id,
                user_id,
                provider,
                model,
                int(stream),
                status,
                prompt_tokens,
                completion_tokens,
                latency_ms,
                error,
            ),
        )
        await conn.commit()

    async def get_stats(self, hours: int = 24, user_id: Optional[int] = None) -> list[dict]:
        conn = await self._get_conn()
        cutoff = time.time() - hours * 3600
        if user_id is not None:
            cursor = await conn.execute(
                """SELECT provider, model, status, COUNT(*) as cnt,
                          SUM(prompt_tokens) as total_prompt,
                          SUM(completion_tokens) as total_completion
                   FROM request_logs WHERE timestamp > ? AND user_id = ?
                   GROUP BY provider, model, status""",
                (cutoff, user_id),
            )
        else:
            cursor = await conn.execute(
                """SELECT provider, model, status, COUNT(*) as cnt,
                          SUM(prompt_tokens) as total_prompt,
                          SUM(completion_tokens) as total_completion
                   FROM request_logs WHERE timestamp > ?
                   GROUP BY provider, model, status""",
                (cutoff,),
            )
        return [dict(r) for r in await cursor.fetchall()]

    async def get_user_usage(self, user_id: int, hours: int = 24) -> list[dict]:
        conn = await self._get_conn()
        cutoff = time.time() - hours * 3600
        cursor = await conn.execute(
            """SELECT k.id as key_id, k.key_prefix, k.name, k.quota_limit, k.quota_used,
                      COUNT(l.id) as request_count,
                      COALESCE(SUM(l.prompt_tokens), 0) as total_prompt,
                      COALESCE(SUM(l.completion_tokens), 0) as total_completion
               FROM api_keys k
               LEFT JOIN request_logs l ON k.id = l.api_key_id AND l.timestamp > ?
               WHERE k.user_id = ?
               GROUP BY k.id""",
            (cutoff, user_id),
        )
        return [dict(r) for r in await cursor.fetchall()]

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None


def json_dumps(obj: list) -> str:
    import json
    return json.dumps(obj)


def json_loads(s: str) -> list:
    import json
    return json.loads(s) if s else []
