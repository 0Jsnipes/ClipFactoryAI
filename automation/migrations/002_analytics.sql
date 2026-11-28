CREATE TABLE account_analytics (id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, platform TEXT NOT NULL,
 data TEXT NOT NULL, measured_at REAL NOT NULL, UNIQUE(profile_id, platform));
