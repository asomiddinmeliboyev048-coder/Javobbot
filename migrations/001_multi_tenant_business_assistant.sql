-- JavobBot multi-tenant foundation. Safe to apply to the existing MVP database.
BEGIN;
CREATE TABLE IF NOT EXISTS connection_settings (
 connection_id TEXT PRIMARY KEY REFERENCES business_connections(connection_id) ON DELETE CASCADE,
 owner_user_id BIGINT NOT NULL,
 auto_reply_enabled BOOLEAN NOT NULL DEFAULT TRUE,
 first_reply_enabled BOOLEAN NOT NULL DEFAULT TRUE,
 first_reply_text TEXT NOT NULL DEFAULT 'Assalomu alaykum, {name}! Xabaringiz uchun rahmat. Sizga qanday yordam bera olaman?',
 language_mode TEXT NOT NULL DEFAULT 'auto' CHECK (language_mode IN ('auto','uz','ru','en')),
 work_hours_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 work_hours JSONB NOT NULL DEFAULT '{}'::jsonb,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS chat_settings (
 connection_id TEXT NOT NULL REFERENCES business_connections(connection_id) ON DELETE CASCADE,
 chat_id BIGINT NOT NULL,
 auto_reply_enabled BOOLEAN,
 first_reply_sent BOOLEAN NOT NULL DEFAULT FALSE,
 customer_tags TEXT[] NOT NULL DEFAULT '{}',
 notes TEXT,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY(connection_id, chat_id)
);
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS telegram_message_id BIGINT;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS sender_user_id BIGINT;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS sender_name TEXT;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS sender_username TEXT;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS content_type TEXT NOT NULL DEFAULT 'text';
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS file_id TEXT;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS caption TEXT;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb;
CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_messages_telegram_message
 ON chat_messages(connection_id, chat_id, telegram_message_id) WHERE telegram_message_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS message_deletion_events (
 id BIGSERIAL PRIMARY KEY,
 connection_id TEXT NOT NULL REFERENCES business_connections(connection_id) ON DELETE CASCADE,
 chat_id BIGINT NOT NULL, telegram_message_id BIGINT NOT NULL, owner_user_id BIGINT NOT NULL,
 archived_message_id BIGINT REFERENCES chat_messages(id) ON DELETE SET NULL,
 notified_at TIMESTAMPTZ, deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(connection_id, chat_id, telegram_message_id)
);
CREATE TABLE IF NOT EXISTS knowledge_faq (
 id BIGSERIAL PRIMARY KEY,
 connection_id TEXT NOT NULL REFERENCES business_connections(connection_id) ON DELETE CASCADE,
 owner_user_id BIGINT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
 is_active BOOLEAN NOT NULL DEFAULT TRUE,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_knowledge_faq_connection ON knowledge_faq(connection_id, is_active);
CREATE TABLE IF NOT EXISTS processed_updates (update_id BIGINT PRIMARY KEY, processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
CREATE TABLE IF NOT EXISTS daily_analytics (
 connection_id TEXT NOT NULL REFERENCES business_connections(connection_id) ON DELETE CASCADE,
 day DATE NOT NULL DEFAULT CURRENT_DATE, incoming_messages INTEGER NOT NULL DEFAULT 0,
 outgoing_messages INTEGER NOT NULL DEFAULT 0, unique_chats INTEGER NOT NULL DEFAULT 0,
 ai_replies INTEGER NOT NULL DEFAULT 0, faq_replies INTEGER NOT NULL DEFAULT 0,
 deleted_messages INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(connection_id, day)
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_owner_lookup ON chat_messages(connection_id, chat_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_pending_replies_connection_status ON pending_replies(connection_id, status, created_at DESC);
COMMIT;
