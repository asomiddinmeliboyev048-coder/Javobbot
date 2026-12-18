import asyncpg
from pathlib import Path
from config import DATABASE_URL
import os

pool: asyncpg.Pool | None = None


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


async def init_db() -> None:
    global pool
    ssl_mode = os.getenv("DATABASE_SSL", "require").strip().lower()
    ssl_value = None if ssl_mode in {"disable", "false", "0", "off"} else ssl_mode
    pool = await asyncpg.create_pool(
        normalize_database_url(DATABASE_URL),
        min_size=1,
        max_size=5,
        command_timeout=30,
        ssl=ssl_value,
    )
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS business_connections (
                connection_id TEXT PRIMARY KEY,
                owner_user_id BIGINT NOT NULL,
                is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                can_reply BOOLEAN NOT NULL DEFAULT FALSE,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id BIGSERIAL PRIMARY KEY,
                connection_id TEXT NOT NULL,
                chat_id BIGINT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_chat_messages_memory
                ON chat_messages(connection_id, chat_id, id DESC);

            CREATE TABLE IF NOT EXISTS chat_disclosures (
                connection_id TEXT NOT NULL,
                chat_id BIGINT NOT NULL,
                disclosed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY(connection_id, chat_id)
            );

            CREATE TABLE IF NOT EXISTS pending_replies (
                id BIGSERIAL PRIMARY KEY,
                connection_id TEXT NOT NULL,
                chat_id BIGINT NOT NULL,
                sender_user_id BIGINT,
                sender_name TEXT,
                sender_username TEXT,
                original_text TEXT NOT NULL,
                suggested_reply TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected')),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                resolved_at TIMESTAMPTZ
            );
        """)
        # Old database installations are upgraded safely without deleting existing records.
        await conn.execute("ALTER TABLE pending_replies ADD COLUMN IF NOT EXISTS sender_name TEXT")
        await conn.execute("ALTER TABLE pending_replies ADD COLUMN IF NOT EXISTS sender_username TEXT")
        migrations_dir = Path(__file__).parent / "migrations"
        for migration_path in sorted(migrations_dir.glob("*.sql")):
            await conn.execute(migration_path.read_text(encoding="utf-8"))


def get_pool() -> asyncpg.Pool:
    if pool is None:
        raise RuntimeError("Database pool ishga tushmagan")
    return pool


async def save_message(connection_id: str, chat_id: int, role: str, content: str) -> None:
    async with get_pool().acquire() as conn:
        await conn.execute(
            """INSERT INTO chat_messages(connection_id, chat_id, role, content)
               VALUES($1, $2, $3, $4)""",
            connection_id, chat_id, role, content[:12000]
        )


async def get_history(connection_id: str, chat_id: int, limit: int = 12) -> list[dict]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT role, content FROM (
                   SELECT id, role, content FROM chat_messages
                   WHERE connection_id=$1 AND chat_id=$2
                   ORDER BY id DESC LIMIT $3
               ) recent ORDER BY id ASC""",
            connection_id, chat_id, limit
        )
    return [{"role": row["role"], "content": row["content"]} for row in rows]


async def create_pending(connection_id: str, chat_id: int, sender_user_id: int | None,
                         sender_name: str | None, sender_username: str | None,
                         original_text: str, suggested_reply: str) -> int:
    async with get_pool().acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO pending_replies
               (connection_id, chat_id, sender_user_id, sender_name, sender_username,
                original_text, suggested_reply)
               VALUES($1, $2, $3, $4, $5, $6, $7) RETURNING id""",
            connection_id, chat_id, sender_user_id, sender_name, sender_username,
            original_text[:12000], suggested_reply[:4000]
        )


async def get_pending(pending_id: int):
    async with get_pool().acquire() as conn:
        return await conn.fetchrow("SELECT * FROM pending_replies WHERE id=$1", pending_id)


async def resolve_pending(pending_id: int, status: str) -> bool:
    if status not in {"approved", "rejected"}:
        raise ValueError("Noto'g'ri pending status")
    async with get_pool().acquire() as conn:
        result = await conn.execute(
            """UPDATE pending_replies SET status=$2, resolved_at=NOW()
               WHERE id=$1 AND status='pending'""",
            pending_id, status
        )
    return result == "UPDATE 1"


async def save_connection(connection_id: str, owner_user_id: int, enabled: bool,
                          can_reply: bool, first_name: str | None = None,
                          last_name: str | None = None, username: str | None = None) -> None:
    async with get_pool().acquire() as conn:
        await conn.execute(
            """INSERT INTO business_connections
               (connection_id, owner_user_id, is_enabled, can_reply, owner_first_name,
                owner_last_name, owner_username, updated_at)
               VALUES($1, $2, $3, $4, $5, $6, $7, NOW())
               ON CONFLICT(connection_id) DO UPDATE SET
                 owner_user_id=EXCLUDED.owner_user_id,
                 is_enabled=EXCLUDED.is_enabled,
                 can_reply=EXCLUDED.can_reply,
                 owner_first_name=COALESCE(EXCLUDED.owner_first_name, business_connections.owner_first_name),
                 owner_last_name=COALESCE(EXCLUDED.owner_last_name, business_connections.owner_last_name),
                 owner_username=COALESCE(EXCLUDED.owner_username, business_connections.owner_username),
                 updated_at=NOW()""",
            connection_id, owner_user_id, enabled, can_reply, first_name, last_name, username
        )


async def get_stats() -> dict:
    async with get_pool().acquire() as conn:
        messages = await conn.fetchval("SELECT COUNT(*) FROM chat_messages")
        chats = await conn.fetchval(
            "SELECT COUNT(DISTINCT (connection_id, chat_id)) FROM chat_messages"
        )
        pending = await conn.fetchval(
            "SELECT COUNT(*) FROM pending_replies WHERE status='pending'"
        )
        return {"messages": messages, "chats": chats, "pending": pending}


async def close_db() -> None:
    global pool
    if pool:
        await pool.close()
        pool = None


async def mark_disclosure_once(connection_id: str, chat_id: int) -> bool:
    """True only for the first incoming message in this Business chat."""
    async with get_pool().acquire() as conn:
        inserted = await conn.fetchval(
            """INSERT INTO chat_disclosures(connection_id, chat_id)
               VALUES($1, $2) ON CONFLICT DO NOTHING RETURNING TRUE""",
            connection_id, chat_id
        )
    return bool(inserted)


async def get_connection_owner(connection_id: str) -> int | None:
    async with get_pool().acquire() as conn:
        return await conn.fetchval(
            "SELECT owner_user_id FROM business_connections WHERE connection_id=$1 ",
            connection_id,
        )


async def ensure_connection_settings(connection_id: str, owner_user_id: int) -> dict:
    async with get_pool().acquire() as conn:
        await conn.execute(
            """INSERT INTO connection_settings(connection_id, owner_user_id)
               VALUES($1, $2) ON CONFLICT(connection_id) DO NOTHING""",
            connection_id, owner_user_id,
        )
        row = await conn.fetchrow(
            "SELECT * FROM connection_settings WHERE connection_id=$1 AND owner_user_id=$2",
            connection_id, owner_user_id,
        )
    return dict(row) if row else {}


async def get_connection_settings(connection_id: str) -> dict:
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM connection_settings WHERE connection_id=$1", connection_id
        )
    return dict(row) if row else {}


async def set_connection_auto_reply(connection_id: str, owner_user_id: int, enabled: bool) -> bool:
    async with get_pool().acquire() as conn:
        result = await conn.fetchval(
            """INSERT INTO connection_settings
                   (connection_id, owner_user_id, auto_reply_enabled)
               SELECT $1, $2, $3
               WHERE EXISTS (
                   SELECT 1 FROM business_connections
                   WHERE connection_id=$1 AND owner_user_id=$2 
               )
               ON CONFLICT(connection_id) DO UPDATE SET
                   auto_reply_enabled=EXCLUDED.auto_reply_enabled, updated_at=NOW()
               RETURNING TRUE""",
            connection_id, owner_user_id, enabled,
        )
    return bool(result)


async def set_first_reply_text(connection_id: str, owner_user_id: int, value: str) -> bool:
    async with get_pool().acquire() as conn:
        result = await conn.fetchval(
            """INSERT INTO connection_settings
                   (connection_id, owner_user_id, first_reply_text)
               SELECT $1, $2, $3
               WHERE EXISTS (
                   SELECT 1 FROM business_connections
                   WHERE connection_id=$1 AND owner_user_id=$2 
               )
               ON CONFLICT(connection_id) DO UPDATE SET
                   first_reply_text=EXCLUDED.first_reply_text, updated_at=NOW()
               RETURNING TRUE""",
            connection_id, owner_user_id, value[:1500],
        )
    return bool(result)


async def get_connection_faq(connection_id: str, owner_user_id: int) -> list[dict]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT question, answer, is_active FROM knowledge_faq
               WHERE connection_id=$1 AND owner_user_id=$2 AND is_active=TRUE
               ORDER BY id DESC LIMIT 100""",
            connection_id, owner_user_id,
        )
    return [dict(row) for row in rows]


async def archive_business_message(connection_id: str, chat_id: int, message_id: int,
                                    sender_user_id: int | None, sender_name: str | None,
                                    sender_username: str | None, content_type: str,
                                    content: str, file_id: str | None = None,
                                    caption: str | None = None) -> int:
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO chat_messages
               (connection_id, chat_id, role, content, telegram_message_id, sender_user_id,
                sender_name, sender_username, content_type, file_id, caption)
               VALUES($1,$2,'user',$3,$4,$5,$6,$7,$8,$9,$10)
               ON CONFLICT(connection_id, chat_id, telegram_message_id)
               WHERE telegram_message_id IS NOT NULL DO UPDATE SET content=EXCLUDED.content
               RETURNING id""",
            connection_id, chat_id, content[:12000], message_id, sender_user_id,
            sender_name, sender_username, content_type, file_id, (caption or "")[:1000],
        )
        await conn.execute(
            """INSERT INTO daily_analytics(connection_id, day, incoming_messages)
               VALUES($1, CURRENT_DATE, 1)
               ON CONFLICT(connection_id, day) DO UPDATE
               SET incoming_messages=daily_analytics.incoming_messages+1""",
            connection_id,
        )
    return int(row["id"])


async def get_archived_message(connection_id: str, chat_id: int, message_id: int):
    async with get_pool().acquire() as conn:
        return await conn.fetchrow(
            """SELECT * FROM chat_messages
               WHERE connection_id=$1 AND chat_id=$2 AND telegram_message_id=$3
               ORDER BY id DESC LIMIT 1""",
            connection_id, chat_id, message_id,
        )


async def mark_message_deleted(connection_id: str, chat_id: int, message_id: int,
                                owner_user_id: int) -> dict | None:
    async with get_pool().acquire() as conn:
        archived = await conn.fetchrow(
            """UPDATE chat_messages SET is_deleted=TRUE
               WHERE connection_id=$1 AND chat_id=$2 AND telegram_message_id=$3
               RETURNING id, content, content_type, file_id, caption, sender_name, sender_username""",
            connection_id, chat_id, message_id,
        )
        await conn.execute(
            """INSERT INTO message_deletion_events
               (connection_id, chat_id, telegram_message_id, owner_user_id, archived_message_id)
               VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING""",
            connection_id, chat_id, message_id, owner_user_id,
            archived["id"] if archived else None,
        )
        await conn.execute(
            """INSERT INTO daily_analytics(connection_id, day, deleted_messages)
               VALUES($1, CURRENT_DATE, 1)
               ON CONFLICT(connection_id, day) DO UPDATE
               SET deleted_messages=daily_analytics.deleted_messages+1""",
            connection_id,
        )
    return dict(archived) if archived else None


async def get_owner_connections(owner_user_id: int) -> list[dict]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT bc.connection_id, bc.is_enabled, bc.can_reply,
                      cs.auto_reply_enabled, cs.first_reply_text
               FROM business_connections bc
               LEFT JOIN connection_settings cs USING(connection_id)
               WHERE bc.owner_user_id=$1 ORDER BY bc.updated_at DESC""",
            owner_user_id,
        )
    return [dict(row) for row in rows]


async def get_connection_stats(connection_id: str) -> dict:
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            """SELECT
                 COUNT(*) FILTER (WHERE role='user') AS incoming,
                 COUNT(*) FILTER (WHERE role='assistant') AS outgoing,
                 COUNT(DISTINCT chat_id) AS chats,
                 COUNT(*) FILTER (WHERE is_deleted=TRUE) AS deleted
               FROM chat_messages WHERE connection_id=$1""",
            connection_id,
        )
        pending = await conn.fetchval(
            "SELECT COUNT(*) FROM pending_replies WHERE connection_id=$1 AND status='pending'",
            connection_id,
        )
        today = await conn.fetchrow(
            """SELECT incoming_messages, outgoing_messages, unique_chats, deleted_messages
               FROM daily_analytics WHERE connection_id=$1 AND day=CURRENT_DATE""",
            connection_id,
        )
    result = dict(row) if row else {}
    result["pending"] = int(pending or 0)
    result["today"] = dict(today) if today else {}
    return result


async def set_owner_panel_connection(owner_user_id: int, connection_id: str,
                                     awaiting_action: str | None = None) -> bool:
    async with get_pool().acquire() as conn:
        owns = await conn.fetchval(
            "SELECT 1 FROM business_connections WHERE owner_user_id=$1 AND connection_id=$2",
            owner_user_id, connection_id,
        )
        if not owns:
            return False
        await conn.execute(
            """INSERT INTO owner_panel_state(owner_user_id, connection_id, awaiting_action)
               VALUES($1,$2,$3) ON CONFLICT(owner_user_id) DO UPDATE SET
               connection_id=EXCLUDED.connection_id, awaiting_action=EXCLUDED.awaiting_action,
               updated_at=NOW()""",
            owner_user_id, connection_id, awaiting_action,
        )
    return True


async def get_owner_panel_state(owner_user_id: int):
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM owner_panel_state WHERE owner_user_id=$1", owner_user_id
        )
    return dict(row) if row else None


async def set_owner_panel_action(owner_user_id: int, action: str | None) -> None:
    async with get_pool().acquire() as conn:
        await conn.execute(
            "UPDATE owner_panel_state SET awaiting_action=$2, updated_at=NOW() WHERE owner_user_id=$1",
            owner_user_id, action,
        )


async def add_connection_faq(connection_id: str, owner_user_id: int,
                             question: str, answer: str) -> int:
    async with get_pool().acquire() as conn:
        return int(await conn.fetchval(
            """INSERT INTO knowledge_faq(connection_id, owner_user_id, question, answer)
               SELECT $1,$2,$3,$4
               WHERE EXISTS (SELECT 1 FROM business_connections
                             WHERE connection_id=$1 AND owner_user_id=$2)
               RETURNING id""",
            connection_id, owner_user_id, question[:500], answer[:3000],
        ) or 0)


async def list_connection_faq(connection_id: str, owner_user_id: int) -> list[dict]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, question, answer, is_active FROM knowledge_faq
               WHERE connection_id=$1 AND owner_user_id=$2 ORDER BY id DESC LIMIT 30""",
            connection_id, owner_user_id,
        )
    return [dict(row) for row in rows]

async def get_admin_connections() -> list[dict]:
    """Global account directory; caller must enforce ADMIN_ID authorization."""
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT bc.connection_id, bc.owner_user_id, bc.owner_first_name,
                      bc.owner_last_name, bc.owner_username, bc.created_at,
                      bc.is_enabled, bc.can_reply, bc.admin_diagnostics_enabled,
                      COALESCE(cs.auto_reply_enabled, FALSE) AS auto_reply_enabled,
                      COUNT(cm.id)::BIGINT AS messages_count,
                      COUNT(DISTINCT cm.chat_id)::BIGINT AS chats_count
               FROM business_connections bc
               LEFT JOIN connection_settings cs USING(connection_id)
               LEFT JOIN chat_messages cm USING(connection_id)
               GROUP BY bc.connection_id, cs.auto_reply_enabled
               ORDER BY bc.created_at DESC"""
        )
    return [dict(row) for row in rows]


async def get_admin_connection_by_id(connection_id: str) -> dict | None:
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            """SELECT bc.connection_id, bc.owner_user_id, bc.owner_first_name,
                      bc.owner_last_name, bc.owner_username, bc.created_at,
                      bc.is_enabled, bc.can_reply, bc.admin_diagnostics_enabled,
                      COALESCE(cs.auto_reply_enabled, FALSE) AS auto_reply_enabled,
                      COUNT(cm.id)::BIGINT AS messages_count,
                      COUNT(DISTINCT cm.chat_id)::BIGINT AS chats_count
               FROM business_connections bc
               LEFT JOIN connection_settings cs USING(connection_id)
               LEFT JOIN chat_messages cm USING(connection_id)
               WHERE bc.connection_id=$1
               GROUP BY bc.connection_id, cs.auto_reply_enabled""",
            connection_id,
        )
    return dict(row) if row else None


async def get_admin_recent_bot_messages(connection_id: str, limit: int = 5) -> list[dict]:
    """Return the latest replies sent by the bot for the selected Business account."""
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT chat_id, content, created_at
               FROM chat_messages
               WHERE connection_id=$1 AND role='assistant'
               ORDER BY id DESC LIMIT $2""",
            connection_id, min(max(limit, 1), 10),
        )
    return [dict(row) for row in rows]


async def get_admin_connection(owner_user_id: int) -> list[dict]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT bc.connection_id, bc.owner_user_id, bc.owner_first_name,
                      bc.owner_last_name, bc.owner_username, bc.created_at,
                      bc.is_enabled, bc.can_reply, bc.admin_diagnostics_enabled,
                      COALESCE(cs.auto_reply_enabled, FALSE) AS auto_reply_enabled,
                      COUNT(cm.id)::BIGINT AS messages_count,
                      COUNT(DISTINCT cm.chat_id)::BIGINT AS chats_count
               FROM business_connections bc
               LEFT JOIN connection_settings cs USING(connection_id)
               LEFT JOIN chat_messages cm USING(connection_id)
               WHERE bc.owner_user_id=$1
               GROUP BY bc.connection_id, cs.auto_reply_enabled
               ORDER BY bc.created_at DESC""",
            owner_user_id,
        )
    return [dict(row) for row in rows]


async def get_admin_recent_chats(connection_id: str, limit: int = 10) -> list[dict]:
    """Return message excerpts only for explicitly consented support diagnostics."""
    async with get_pool().acquire() as conn:
        allowed = await conn.fetchval(
            "SELECT admin_diagnostics_enabled FROM business_connections WHERE connection_id=$1",
            connection_id,
        )
        if not allowed:
            return []
        rows = await conn.fetch(
            """SELECT chat_id, role, content, created_at, is_deleted
               FROM chat_messages WHERE connection_id=$1
               ORDER BY id DESC LIMIT $2""",
            connection_id, min(max(limit, 1), 20),
        )
    return [dict(row) for row in rows]

async def set_admin_diagnostics(connection_id: str, owner_user_id: int, enabled: bool) -> bool:
    async with get_pool().acquire() as conn:
        result = await conn.fetchval(
            """UPDATE business_connections SET admin_diagnostics_enabled=$3
               WHERE connection_id=$1 AND owner_user_id=$2 RETURNING TRUE""",
            connection_id, owner_user_id, enabled,
        )
    return bool(result)
