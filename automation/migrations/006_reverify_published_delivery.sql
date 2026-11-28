-- Old verification proved drafts only. Require the actual published-media gate
-- once on upgrade. Never carry automatic publishing forward from that evidence.
INSERT OR REPLACE INTO settings (key,value) VALUES ('auto_publish','false');
INSERT OR REPLACE INTO settings (key,value) VALUES ('e2e_verified','false');
