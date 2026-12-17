-- Admin account directory and owner-controlled support diagnostics.
ALTER TABLE business_connections
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS owner_first_name TEXT,
    ADD COLUMN IF NOT EXISTS owner_last_name TEXT,
    ADD COLUMN IF NOT EXISTS owner_username TEXT,
    ADD COLUMN IF NOT EXISTS admin_diagnostics_enabled BOOLEAN NOT NULL DEFAULT FALSE;

-- Existing rows have no reliable first-connected timestamp; updated_at is the best
-- available historical approximation and is intentionally not presented as exact.
UPDATE business_connections SET created_at = updated_at WHERE created_at IS NULL;
ALTER TABLE business_connections ALTER COLUMN created_at SET DEFAULT NOW();
ALTER TABLE business_connections ALTER COLUMN created_at SET NOT NULL;
