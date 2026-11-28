ALTER TABLE clips ADD COLUMN storage_provider TEXT;
ALTER TABLE clips ADD COLUMN storage_key TEXT;
ALTER TABLE clips ADD COLUMN media_expires_at REAL;
ALTER TABLE publishing ADD COLUMN media_expires_at REAL;
