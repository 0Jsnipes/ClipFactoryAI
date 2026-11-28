ALTER TABLE clips ADD COLUMN backup_provider TEXT;
ALTER TABLE clips ADD COLUMN backup_key TEXT;
ALTER TABLE clips ADD COLUMN media_file_id TEXT;
ALTER TABLE clips ADD COLUMN media_checked_at REAL;
ALTER TABLE clips ADD COLUMN media_check TEXT NOT NULL DEFAULT '{}';
ALTER TABLE publishing ADD COLUMN remote_parent_id TEXT;
ALTER TABLE publishing ADD COLUMN remote_error TEXT;
UPDATE clips SET backup_provider=storage_provider,backup_key=storage_key
WHERE storage_provider='s3_private';
