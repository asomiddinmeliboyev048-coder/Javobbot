-- Idempotent schema for multi-tenant Telegram Business owner panel.
-- database.init_db() applies every *.sql file in migrations/ on startup.

CREATE TABLE IF NOT EXISTS connection_settings (
    connection_id TEXT PRIMARY KEY,
    owner_user_id BIGINT NOT NULL,
    auto_reply_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    first_reply_text TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS owner_panel_state (
    owner_user_id BIGINT PRIMARY KEY,
    connection_id TEXT NOT NULL,
    awaiting_action TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS knowledge_faq (
    id BIGSERIAL PRIMARY KEY,
    connection_id TEXT NOT NULL,
    owner_user_id BIGINT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_knowledge_faq_owner_connection
    ON knowledge_faq(owner_user_id, connection_id, is_active);

ALTER TABLE chat_messages
    ADD COLUMN IF NOT EXISTS telegram_message_id BIGINT,
    ADD COLUMN IF NOT EXISTS sender_user_id BIGINT,
    ADD COLUMN IF NOT EXISTS sender_name TEXT,
    ADD COLUMN IF NOT EXISTS sender_username TEXT,
    ADD COLUMN IF NOT EXISTS content_type TEXT,
    ADD COLUMN IF NOT EXISTS file_id TEXT,
    ADD COLUMN IF NOT EXISTS caption TEXT,
    ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN NOT NULL DEFAULT FALSE;

CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_messages_business_message
    ON chat_messages(connection_id, chat_id, telegram_message_id)
    WHERE telegram_message_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS daily_analytics (
    connection_id TEXT NOT NULL,
    day DATE NOT NULL,
    incoming_messages BIGINT NOT NULL DEFAULT 0,
    outgoing_messages BIGINT NOT NULL DEFAULT 0,
    unique_chats BIGINT NOT NULL DEFAULT 0,
    deleted_messages BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY(connection_id, day)
);

CREATE TABLE IF NOT EXISTS message_deletion_events (
    id BIGSERIAL PRIMARY KEY,
    connection_id TEXT NOT NULL,
    chat_id BIGINT NOT NULL,
    telegram_message_id BIGINT NOT NULL,
    owner_user_id BIGINT NOT NULL,
    archived_message_id BIGINT,
    deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(connection_id, chat_id, telegram_message_id)
);
