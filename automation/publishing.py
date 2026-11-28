"""Durable outbox: persist intent before sending, reconcile uncertainty explicitly."""
import json
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ghl_autopilot import GHLError, payload
from .store import ident
from .storage import publication_grace, refresh_clip_url, scheduling_window, StorageError


def queue_post(store, client, clip_id, platform, scheduled_at=None):
    settings = store.settings()
    if platform not in {'youtube', 'tiktok'} or not settings[f'enable_{platform}']:
        raise ValueError('Platform is disabled')
    if settings['publishing_stopped']:
        raise ValueError('Publishing is stopped')
    clip = store.get('clips', clip_id)
    if not clip or not clip['approved'] or not clip['qa']['passed'] or clip['state'] != 'ready' or not clip['media_url']:
        raise ValueError('Clip must be approved, uploaded and pass quality checks')
    candidate = store.get('candidates', clip['candidate_id'])
    store.authorized_source(candidate['source_id'])
    account = settings['accounts'].get(platform)
    if not account:
        raise ValueError('Select an account first')
    if scheduled_at:
        if not settings['e2e_verified']:
            raise ValueError('End-to-end path must be verified before scheduling')
        if scheduled_at.tzinfo is None or scheduled_at <= datetime.now(timezone.utc):
            raise ValueError('Schedule must be a future time with timezone')
    now = time.time()
    available = now
    if clip.get('storage_provider') == 's3_private':
        import os
        ttl = int(os.getenv('MEDIA_URL_TTL_SECONDS', '604800'))
        available = scheduling_window(scheduled_at, now, ttl=ttl)
        if available <= now:
            clip = refresh_clip_url(store, clip_id,
                    needed_until=scheduled_at.timestamp() + publication_grace() if scheduled_at else None)
    description = clip['qa'].get('descriptions', {}).get(platform, clip['description'])
    body = payload(platform, account, client.user, clip['media_url'], description, clip['title'], scheduled_at)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT * FROM publishing WHERE clip_id=? AND account_id=?', (clip_id, account)).fetchone()
        if existing and not (existing['state'] == 'draft' and (scheduled_at or json.loads(existing['request']) != body)):
            return store.get('publishing', existing['id'])
        if scheduled_at:
            zone = ZoneInfo(settings['timezone'])
            day = scheduled_at.astimezone(zone).date()
            scheduled = db.execute("SELECT schedule_at FROM publishing WHERE account_id=? AND schedule_at IS NOT NULL "
                                   "AND state NOT IN ('cancelled','rejected')", (account,)).fetchall()
            count = sum(datetime.fromisoformat(r[0]).astimezone(zone).date() == day for r in scheduled)
            if count >= settings['account_limits'].get(account, settings['post_limit']):
                raise ValueError('Daily account publishing limit reached')
        row_id = existing['id'] if existing else ident()
        if existing:
            db.execute("UPDATE publishing SET state='queued',schedule_at=?,request=?,error=NULL,available_at=?,media_expires_at=? WHERE id=?",
                       (scheduled_at.isoformat() if scheduled_at else None, json.dumps(body), available, clip.get('media_expires_at'), row_id))
        else:
            db.execute('INSERT INTO publishing (id,clip_id,platform,account_id,schedule_at,request,created_at,available_at,media_expires_at) VALUES (?,?,?,?,?,?,?,?,?)',
                   (row_id, clip_id, platform, account, scheduled_at.isoformat() if scheduled_at else None,
                    json.dumps(body), now, available, clip.get('media_expires_at')))
    return store.get('publishing', row_id)


def recover_submissions(store):
    # A request may have reached HighLevel before the worker died. Never assume it failed.
    with store.connect() as db:
        db.execute("UPDATE publishing SET state='unknown',error='restart_during_submission' WHERE state='submitting'")


def sync_post(store, client, row):
    if not row['remote_id']:
        raise ValueError('Remote post ID required for reconciliation')
    data = client.post(row['remote_id'])
    post = data.get('results', {}).get('post', {})
    remote_id = post.get('_id') or post.get('id')
    if remote_id != row['remote_id']:
        raise GHLError('ghl_post_id_mismatch')
    status = post.get('status')
    if status not in {'draft', 'scheduled', 'published', 'failed', 'in_progress', 'in_review', 'deleted', 'notification_sent'}:
        raise GHLError('ghl_unknown_post_status')
    store.update('publishing', row['id'], state=status, error=None)
    return status


def submit_next(store, client):
    settings = store.settings()
    if settings['publishing_stopped']:
        return
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT id FROM publishing WHERE state='queued' AND available_at<=? ORDER BY created_at LIMIT 1",
                         (time.time(),)).fetchone()
        if row is None:
            return
        row_id = row['id']
        db.execute("UPDATE publishing SET state='submitting',attempts=attempts+1 WHERE id=?", (row_id,))
    row = store.get('publishing', row_id)
    try:
        clip = store.get('clips', row['clip_id'])
        candidate = store.get('candidates', clip['candidate_id'])
        store.authorized_source(candidate['source_id'])
        settings = store.settings()
        if settings['publishing_stopped'] or not settings[f"enable_{row['platform']}"]:
            store.update('publishing', row_id, state='queued')
            return
        if settings['accounts'].get(row['platform']) != row['account_id'] or not clip['approved']:
            raise ValueError('Account or clip approval changed')
        needed = datetime.fromisoformat(row['schedule_at']).timestamp() + publication_grace() if row['schedule_at'] else None
        clip = refresh_clip_url(store, row['clip_id'], needed_until=needed)
        if row['request']['media'][0]['url'] != clip['media_url']:
            row['request']['media'][0]['url'] = clip['media_url']
            store.update('publishing', row_id, request=row['request'], media_expires_at=clip.get('media_expires_at'))
        response = client.update_post(row['remote_id'], row['request']) if row['remote_id'] else client.create(row['request'])
        post = response.get('results', {}).get('post', {})
        remote_id = post.get('_id') or post.get('id')
        if not remote_id:
            raise GHLError('ghl_missing_post_id', ambiguous=True)
        # Save remote ID before read-back so a read timeout can never trigger another create.
        store.update('publishing', row_id, remote_id=remote_id, state='confirming')
        sync_post(store, client, store.get('publishing', row_id))
    except StorageError as exc:
        store.update('publishing', row_id, state='queued', error=str(exc), available_at=time.time() + 300)
    except ValueError:
        store.update('publishing', row_id, state='blocked', error='approval_or_configuration_changed')
    except GHLError as exc:
        current = store.get('publishing', row_id)
        if current['remote_id']:
            store.update('publishing', row_id, state='confirming', error=str(exc))
        elif exc.ambiguous:
            store.update('publishing', row_id, state='unknown', error=str(exc))
        elif exc.retry_after and row['attempts'] < 5:
            store.update('publishing', row_id, state='queued', error=str(exc),
                         available_at=time.time() + max(exc.retry_after, 2 ** row['attempts']))
        else:
            store.update('publishing', row_id, state='failed', error=str(exc))


def reconcile(store, client):
    for row in store.list('publishing'):
        if row['remote_id'] and row['state'] in {'confirming', 'scheduled', 'in_progress', 'in_review'}:
            try:
                status = sync_post(store, client, row)
                if status == 'scheduled' and row.get('media_expires_at'):
                    target = datetime.fromisoformat(row['schedule_at']).timestamp() + publication_grace()
                    if row['media_expires_at'] < max(time.time() + publication_grace(), target):
                        clip = refresh_clip_url(store, row['clip_id'], needed_until=target, force=True)
                        body = {**row['request'], 'media': [{'url': clip['media_url'], 'type': 'video/mp4'}]}
                        client.update_post(row['remote_id'], body)
                        store.update('publishing', row['id'], request=body, media_expires_at=clip['media_expires_at'])
                        sync_post(store, client, store.get('publishing', row['id']))
            except (GHLError, StorageError) as exc:
                store.update('publishing', row['id'], error=str(exc))


def schedule_automatic(store, client, now=None):
    settings = store.settings()
    if not settings['auto_publish'] or not settings['e2e_verified'] or settings['publishing_stopped']:
        return
    now = now or datetime.now(timezone.utc)
    zone = ZoneInfo(settings['timezone'])
    from datetime import timedelta
    local = now.astimezone(zone)
    for platform in ('youtube', 'tiktok'):
        if not settings[f'enable_{platform}'] or not settings['accounts'].get(platform):
            continue
        account = settings['accounts'][platform]
        limit = settings['account_limits'].get(account, settings['post_limit'])
        posts = store.list('publishing')
        used = {p['clip_id'] for p in posts if p['account_id'] == account and p['schedule_at']}
        existing = [datetime.fromisoformat(p['schedule_at']).astimezone(zone) for p in posts
                    if p['account_id'] == account and p['schedule_at'] and p['state'] not in {'cancelled', 'rejected'}]
        today = [v for v in existing if v.date() == local.date()]
        remaining = max(0, limit - len(today))
        if not remaining:
            continue
        # Evenly distribute posts across 10:00–20:00 local time and respect a 10-minute lead.
        slots = [local.replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(hours=10 * i / max(1, limit))
                 for i in range(limit)]
        slots = [s for s in slots if s > local + timedelta(minutes=10) and not any(abs((s - v).total_seconds()) < 300 for v in today)]
        for clip in sorted(store.list('clips'), key=lambda c: c['score'], reverse=True):
            if not remaining or not slots:
                break
            if clip['id'] in used or clip['state'] != 'ready' or not clip['qa']['passed'] or clip['score'] < settings['min_score']:
                continue
            try:
                candidate = store.get('candidates', clip['candidate_id'])
                store.authorized_source(candidate['source_id'])
                store.update('clips', clip['id'], approved=1)
                queue_post(store, client, clip['id'], platform, slots.pop(0))
                remaining -= 1
            except ValueError:
                continue
