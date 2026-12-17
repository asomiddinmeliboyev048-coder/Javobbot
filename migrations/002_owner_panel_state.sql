-- Per-owner Telegram control panel state.
BEGIN;
CREATE TABLE IF NOT EXISTS owner_panel_state (
 owner_user_id BIGINT PRIMARY KEY,
 connection_id TEXT REFERENCES business_connections(connection_id) ON DELETE CASCADE,
 awaiting_action TEXT,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMIT;
