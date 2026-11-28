CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sources (id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
 url TEXT NOT NULL, creator TEXT NOT NULL DEFAULT '', topic TEXT NOT NULL DEFAULT '',
 permission TEXT NOT NULL DEFAULT 'pending', permission_note TEXT NOT NULL DEFAULT '',
 enabled INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL);
CREATE TABLE candidates (id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
 url TEXT NOT NULL UNIQUE, title TEXT NOT NULL DEFAULT '', creator TEXT NOT NULL DEFAULT '',
 published_at TEXT, duration REAL, topic TEXT NOT NULL DEFAULT '', engagement TEXT NOT NULL DEFAULT '{}',
 score REAL NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'discovered',
 created_at REAL NOT NULL);
CREATE TABLE runs (id TEXT PRIMARY KEY, day TEXT NOT NULL, daily_key TEXT UNIQUE,
 state TEXT NOT NULL DEFAULT 'queued', target INTEGER NOT NULL, report TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE TABLE jobs (id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id), kind TEXT NOT NULL,
 dedupe_key TEXT UNIQUE NOT NULL, data TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
 attempts INTEGER NOT NULL DEFAULT 0, available_at REAL NOT NULL DEFAULT 0,
 lease_until REAL NOT NULL DEFAULT 0, owner TEXT, error TEXT, created_at REAL NOT NULL);
CREATE INDEX jobs_ready ON jobs(state, available_at, lease_until);
CREATE TABLE clips (id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id), candidate_id TEXT NOT NULL REFERENCES candidates(id),
 path TEXT NOT NULL, source_start REAL NOT NULL, source_end REAL NOT NULL, sha256 TEXT UNIQUE NOT NULL,
 title TEXT NOT NULL, description TEXT NOT NULL, score REAL NOT NULL, reason TEXT NOT NULL DEFAULT '',
 qa TEXT NOT NULL, state TEXT NOT NULL, media_url TEXT, approved INTEGER NOT NULL DEFAULT 0,
 created_at REAL NOT NULL, UNIQUE(candidate_id, source_start, source_end));
CREATE TABLE publishing (id TEXT PRIMARY KEY, clip_id TEXT NOT NULL REFERENCES clips(id),
 platform TEXT NOT NULL, account_id TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
 schedule_at TEXT, remote_id TEXT, error TEXT, request TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 available_at REAL NOT NULL DEFAULT 0, created_at REAL NOT NULL, UNIQUE(clip_id, account_id));
CREATE TABLE metrics (id TEXT PRIMARY KEY, publishing_id TEXT NOT NULL REFERENCES publishing(id),
 views INTEGER, likes INTEGER, comments INTEGER, shares INTEGER, retention REAL,
 measured_at REAL NOT NULL);
CREATE TABLE costs (id TEXT PRIMARY KEY, day TEXT NOT NULL, job_id TEXT UNIQUE NOT NULL,
 reserved_usd REAL NOT NULL, actual_usd REAL, created_at REAL NOT NULL);
CREATE TABLE worker_status (id TEXT PRIMARY KEY, heartbeat REAL NOT NULL, detail TEXT NOT NULL);
