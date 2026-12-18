import json
import math
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

AUTHORIZED = {'owned', 'licensed', 'partner', 'authorized'}
TABLES = {'sources', 'candidates', 'runs', 'jobs', 'clips', 'publishing', 'metrics', 'costs', 'worker_status'}
TABLES.add('account_analytics')
TABLES.add('licensed_assets')
JSON_FIELDS = {'data', 'qa', 'report', 'engagement', 'request', 'detail'}
JSON_FIELDS.add('topics')
JSON_FIELDS.add('media_check')


def ident():
    return uuid.uuid4().hex


def defaults():
    return {'enabled': os.getenv('AUTOMATION_ENABLED', 'true').lower() == 'true',
            'time': os.getenv('AUTOMATION_TIME', '03:00'),
            'timezone': os.getenv('AUTOMATION_TIMEZONE', 'America/New_York'),
            'daily_target': int(os.getenv('DAILY_CLIP_TARGET', '100')),
            'post_limit': int(os.getenv('DAILY_POST_LIMIT_PER_ACCOUNT', '3')),
            'auto_publish': False, 'publishing_stopped': False, 'e2e_verified': False,
            'enable_tiktok': os.getenv('ENABLE_TIKTOK', 'true').lower() == 'true',
            'enable_youtube': os.getenv('ENABLE_YOUTUBE', 'true').lower() == 'true', 'enable_instagram': False,
            'accounts': {}, 'account_limits': {}, 'concurrency': 1,
            'daily_budget_usd': 5.0, 'ai_reservation_usd': 0.5,
            'min_free_gb': 10.0, 'job_timeout_seconds': 7200,
            'min_score': 70, 'min_duration': 20, 'max_duration': 60,
            'max_black_ratio': 0.1, 'max_silence_ratio': 0.3,
            'niches': ['business', 'entrepreneurship', 'AI', 'technology', 'motivation', 'podcast'],
            'branding': 'ClipFactory AI', 'caption_template': 'classic', 'retention_days': 30,
            'editing_preset': 'auto', 'editing_presets': {}, 'remove_silence': True,
            'active_speaker': True, 'music_enabled': False, 'broll_enabled': False,
            'music_volume': 0.16, 'music_ducked_volume': 0.035, 'commentary_text': ''}


def due_day(now, settings):
    if not settings['enabled']:
        return None
    local = now.astimezone(ZoneInfo(settings['timezone']))
    hour, minute = map(int, settings['time'].split(':'))
    return local.date().isoformat() if (local.hour, local.minute) >= (hour, minute) else None


def decode(row):
    if row is None:
        return None
    row = dict(row)
    for key in JSON_FIELDS & row.keys():
        row[key] = json.loads(row[key])
    return row


class Store:
    def __init__(self, path=None):
        self.path = Path(path or os.getenv('AUTOMATION_DB_PATH', 'data/clipfactory.sqlite3'))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            for attempt in range(100):
                try:
                    db.execute('PRAGMA journal_mode=WAL')
                    break
                except sqlite3.OperationalError as exc:
                    if 'locked' not in str(exc).lower() or attempt == 99:
                        raise
                    time.sleep(0.05)
            db.execute('BEGIN IMMEDIATE')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            for migration in sorted((Path(__file__).parent / 'migrations').glob('*.sql')):
                number = int(migration.name.split('_')[0])
                if number > version:
                    # These migrations contain plain DDL, not triggers. Keep the version read,
                    # DDL and version write in the same lock across API/worker startup.
                    for statement in migration.read_text().split(';'):
                        if statement.strip():
                            db.execute(statement)
                    db.execute(f'PRAGMA user_version={number}')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def settings(self):
        with self.connect() as db:
            return {**defaults(), **{r['key']: json.loads(r['value']) for r in db.execute('SELECT * FROM settings')}}

    def configure(self, patch):
        current = self.settings()
        if set(patch) - current.keys() or 'e2e_verified' in patch:
            raise ValueError('Unknown or protected setting')
        new = {**current, **patch}
        datetime.strptime(new['time'], '%H:%M')
        ZoneInfo(new['timezone'])
        for key in ('enabled', 'auto_publish', 'publishing_stopped', 'enable_tiktok', 'enable_youtube', 'enable_instagram'):
            if type(new[key]) is not bool:
                raise ValueError(f'{key} must be boolean')
        if new['enable_instagram']:
            raise ValueError('Instagram is not supported by automation')
        if new['auto_publish'] and not current['e2e_verified']:
            raise ValueError('End-to-end verification is required before auto publishing')
        for key, low, high in [('daily_target', 1, 1000), ('post_limit', 1, 100), ('concurrency', 1, 4),
                               ('job_timeout_seconds', 60, 86400), ('min_score', 0, 100),
                               ('min_duration', 20, 60), ('max_duration', 20, 60), ('retention_days', 1, 3650)]:
            if type(new[key]) is not int or not low <= new[key] <= high:
                raise ValueError(f'Invalid {key}')
        if new['min_duration'] > new['max_duration']:
            raise ValueError('Minimum duration exceeds maximum')
        for key in ('daily_budget_usd', 'ai_reservation_usd', 'min_free_gb', 'max_black_ratio', 'max_silence_ratio'):
            if not isinstance(new[key], (int, float)) or not math.isfinite(new[key]) or new[key] <= 0:
                raise ValueError(f'Invalid {key}')
        if not isinstance(new['accounts'], dict) or set(new['accounts']) - {'youtube', 'tiktok'}:
            raise ValueError('Invalid selected accounts')
        if not isinstance(new['account_limits'], dict) or any(type(v) is not int or not 1 <= v <= 100 for v in new['account_limits'].values()):
            raise ValueError('Invalid account limits')
        if not isinstance(new['niches'], list) or not all(isinstance(v, str) for v in new['niches']):
            raise ValueError('Invalid niches')
        from .presets import configured_presets
        profiles = configured_presets(new['editing_presets'])
        if new['editing_preset'] not in {'auto', *profiles}:
            raise ValueError('Unknown editing preset')
        for key in ('remove_silence', 'active_speaker', 'music_enabled', 'broll_enabled'):
            if type(new[key]) is not bool:
                raise ValueError('Invalid editing toggle')
        for key in ('music_volume', 'music_ducked_volume'):
            if not isinstance(new[key], (int, float)) or not 0 <= new[key] <= 0.5:
                raise ValueError('Invalid music volume')
        if not isinstance(new['commentary_text'], str) or len(new['commentary_text']) > 240:
            raise ValueError('Commentary must be at most 240 characters')
        with self.connect() as db:
            if any(key in patch and patch[key] != current[key] for key in ('accounts', 'enable_tiktok', 'enable_youtube')):
                patch = {**patch, 'e2e_verified': False, 'auto_publish': False}
            for key, value in patch.items():
                db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, json.dumps(value)))
        return self.settings()

    def list(self, table, limit=500):
        if table not in TABLES:
            raise ValueError('Unknown table')
        with self.connect() as db:
            return [decode(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY rowid DESC LIMIT ?', (limit,))]

    def get(self, table, row_id):
        if table not in TABLES:
            raise ValueError('Unknown table')
        with self.connect() as db:
            return decode(db.execute(f'SELECT * FROM {table} WHERE id=?', (row_id,)).fetchone())

    def update(self, table, row_id, **fields):
        if table not in TABLES:
            raise ValueError('Unknown table')
        with self.connect() as db:
            columns = {r[1] for r in db.execute(f'PRAGMA table_info({table})')}
            if set(fields) - columns or 'id' in fields:
                raise ValueError('Unknown field')
            values = [json.dumps(v) if k in JSON_FIELDS else v for k, v in fields.items()]
            db.execute(f'UPDATE {table} SET ' + ','.join(f'{k}=?' for k in fields) + ' WHERE id=?', (*values, row_id))

    def save_source(self, data):
        if data['kind'] not in {'url', 'youtube', 'rss', 'podcast', 'local'}:
            raise ValueError('Unsupported source kind')
        if data.get('permission', 'pending') not in AUTHORIZED | {'pending', 'rejected'}:
            raise ValueError('Invalid permission')
        if data.get('permission') in AUTHORIZED and not data.get('permission_note', '').strip():
            raise ValueError('A permission note is required')
        row = {'id': data.get('id') or ident(), 'creator': '', 'topic': '', 'permission': 'pending',
               'permission_note': '', 'enabled': 1, 'created_at': time.time(), **data}
        keys = ('id', 'name', 'kind', 'url', 'creator', 'topic', 'permission', 'permission_note', 'enabled', 'created_at')
        with self.connect() as db:
            db.execute('INSERT INTO sources (' + ','.join(keys) + ') VALUES (' + ','.join('?' for _ in keys) +
                       ') ON CONFLICT(id) DO UPDATE SET ' + ','.join(f'{k}=excluded.{k}' for k in keys[1:]),
                       tuple(row[k] for k in keys))
        return self.get('sources', row['id'])

    def authorized_source(self, source_id):
        source = self.get('sources', source_id)
        if not source or not source['enabled'] or source['permission'] not in AUTHORIZED or not source['permission_note']:
            raise ValueError('Source permission is not approved')
        return source

    def add_candidate(self, source_id, candidate):
        source = self.authorized_source(source_id)
        from .discovery import canonical_url
        candidate = {**candidate, 'url': canonical_url(candidate['url'])}
        with self.connect() as db:
            row_id = ident()
            db.execute('INSERT OR IGNORE INTO candidates '
                       '(id,source_id,url,title,creator,published_at,duration,topic,engagement,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (row_id, source_id, candidate['url'], candidate.get('title', ''), candidate.get('creator') or source['creator'],
                        candidate.get('published_at'), candidate.get('duration'), source['topic'],
                        json.dumps(candidate.get('engagement', {})), time.time()))
            # URLs are unique, so a video first added under a since-disabled source stayed tied to it and
            # was skipped even when an enabled channel lists it. Move it over if it was never attempted;
            # never override a source whose permission is pending or rejected.
            marks = ','.join('?' for _ in AUTHORIZED)
            db.execute("UPDATE candidates SET source_id=? WHERE url=? AND source_id!=? AND state='discovered' "
                       f'AND source_id IN (SELECT id FROM sources WHERE enabled=0 AND permission IN ({marks})) '
                       "AND NOT EXISTS (SELECT 1 FROM jobs WHERE kind='produce' "
                       "AND dedupe_key IN ('produce:' || candidates.id, 'produce:' || candidates.id || ':full'))",
                       (source_id, candidate['url'], source_id, *sorted(AUTHORIZED)))
            return db.execute('SELECT id FROM candidates WHERE url=?', (candidate['url'],)).fetchone()[0]

    def enqueue(self, kind, data, dedupe_key, run_id=None, db=None):
        if db is None:
            with self.connect() as conn:
                return self.enqueue(kind, data, dedupe_key, run_id, conn)
        db.execute('INSERT OR IGNORE INTO jobs (id,run_id,kind,dedupe_key,data,created_at) VALUES (?,?,?,?,?,?)',
                   (ident(), run_id, kind, dedupe_key, json.dumps(data), time.time()))
        return db.execute('SELECT id FROM jobs WHERE dedupe_key=?', (dedupe_key,)).fetchone()[0]

    def start_run(self, day, manual=True):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            run_id = ident()
            key = None if manual else day
            db.execute('INSERT OR IGNORE INTO runs (id,day,daily_key,target,created_at) VALUES (?,?,?,?,?)',
                       (run_id, day, key, self.settings()['daily_target'], time.time()))
            if not manual:
                run_id = db.execute('SELECT id FROM runs WHERE daily_key=?', (day,)).fetchone()[0]
            self.enqueue('discover', {}, 'discover:' + run_id, run_id, db)
        return self.get('runs', run_id)

    def claim(self, owner, now=None, lease_seconds=120, run_id=None):
        now = time.time() if now is None else now
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            sql = "SELECT * FROM jobs WHERE ((state='queued' AND available_at<=?) OR (state='running' AND lease_until<?))"
            params = [now, now]
            if run_id:
                sql += ' AND run_id=?'
                params.append(run_id)
            row = db.execute(sql + ' ORDER BY created_at LIMIT 1', params).fetchone()
            if row is None:
                return None
            db.execute("UPDATE jobs SET state='running',owner=?,lease_until=?,attempts=attempts+1 WHERE id=?",
                       (owner, now + lease_seconds, row['id']))
            return decode(db.execute('SELECT * FROM jobs WHERE id=?', (row['id'],)).fetchone())

    def reserve_cost(self, day, job_id, amount, limit):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM costs WHERE job_id=?', (job_id,)).fetchone():
                return
            used = db.execute('SELECT COALESCE(SUM(COALESCE(actual_usd,reserved_usd)),0) FROM costs WHERE day=?', (day,)).fetchone()[0]
            if used + amount > limit:
                raise ValueError('Daily AI budget exhausted')
            db.execute('INSERT INTO costs VALUES (?,?,?,?,?,?)', (ident(), day, job_id, amount, None, time.time()))

    def add_clip(self, row):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if row.get('run_id'):
                target = db.execute('SELECT target FROM runs WHERE id=?', (row['run_id'],)).fetchone()[0]
                count = db.execute("SELECT COUNT(*) FROM clips WHERE run_id=? AND state!='rejected'", (row['run_id'],)).fetchone()[0]
                if count >= target:
                    return None
            overlap = db.execute('SELECT 1 FROM clips WHERE candidate_id=? AND source_start<? AND source_end>?',
                                 (row['candidate_id'], row['source_end'], row['source_start'])).fetchone()
            if overlap:
                return None
            row = {'id': ident(), 'created_at': time.time(), **row}
            keys = tuple(row)
            values = [json.dumps(row[k]) if k in JSON_FIELDS else row[k] for k in keys]
            db.execute('INSERT OR IGNORE INTO clips (' + ','.join(keys) + ') VALUES (' + ','.join('?' for _ in keys) + ')', values)
            result = db.execute('SELECT id FROM clips WHERE sha256=?', (row['sha256'],)).fetchone()
            return result[0] if result else None

    def backup(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f'clipfactory-{time.time_ns()}.sqlite3'
        with self.connect() as db, sqlite3.connect(target) as backup:
            db.backup(backup)
        return target

    def revise_clip(self, clip_id, fields):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            published = db.execute("SELECT 1 FROM publishing WHERE clip_id=? AND state NOT IN ('draft','failed','blocked') LIMIT 1", (clip_id,)).fetchone()
            if published:
                raise ValueError('Resolve active publishing before replacing media')
            allowed = {'path', 'sha256', 'qa', 'title', 'description', 'score', 'reason'}
            if set(fields) - allowed:
                raise ValueError('Unknown revision fields')
            fields = {**fields, 'approved': 0, 'media_url': None, 'media_expires_at': None, 'storage_provider': None, 'storage_key': None,
                      'media_file_id': None, 'media_checked_at': None, 'media_check': {},
                      'state': 'awaiting_upload' if fields['qa']['passed'] else 'rejected'}
            values = [json.dumps(v) if k in JSON_FIELDS else v for k, v in fields.items()]
            db.execute('UPDATE clips SET ' + ','.join(f'{k}=?' for k in fields) + ' WHERE id=?', (*values, clip_id))
