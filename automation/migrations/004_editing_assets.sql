CREATE TABLE licensed_assets (id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
 path TEXT NOT NULL, license_status TEXT NOT NULL, license_note TEXT NOT NULL,
 attribution TEXT NOT NULL DEFAULT '', topics TEXT NOT NULL DEFAULT '[]', created_at REAL NOT NULL);
