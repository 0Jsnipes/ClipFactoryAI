"""Durable outbox: persist intent before sending, reconcile uncertainty explicitly."""
import json
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ghl_autopilot import GHLError, payload
from .store import ident
from .storage import StorageError
from .delivery import ensure_ghl_media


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
    clip = ensure_ghl_media(store, clip_id, client)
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
            scheduled = db.execute("SELECT schedule_at FROM publishing WHERE account_id=? AND clip_id!=? AND schedule_at IS NOT NULL "
                                   "AND state NOT IN ('cancelled','rejected')", (account, clip_id)).fetchall()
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


def retry_existing_post(store, client, row_id, scheduled_at, *, verification=False):
    """Retry a confirmed failed/draft post by PUT; never create another post.

    A controlled verification may run while autopublishing is stopped. It requires
    both automatic publishing disabled and the stop switch on; API callers do not
    expose this internal mode.
    """
    settings = store.settings()
    if verification:
        if settings['auto_publish'] or not settings['publishing_stopped']:
            raise ValueError('Controlled verification requires automatic publishing stopped')
    elif settings['publishing_stopped'] or not settings['e2e_verified']:
        raise ValueError('Publishing is stopped or unverified')
    row = store.get('publishing', row_id)
    if not row or not row['remote_id']:
        raise ValueError('Existing remote post required')
    status = sync_post(store, client, row)
    row = store.get('publishing', row_id)
    if status not in {'failed', 'draft'}:
        return row  # Published, pending or ambiguous posts can never be retried blindly.
    if scheduled_at.tzinfo is None or scheduled_at.timestamp() < time.time() + 60:
        raise ValueError('Retry requires a schedule at least one minute in the future')
    if (not settings[f"enable_{row['platform']}"] or settings['accounts'].get(row['platform']) != row['account_id']):
        raise ValueError('Account or platform configuration changed')
    clip = store.get('clips', row['clip_id'])
    if not clip['approved'] or clip['state'] != 'ready':
        raise ValueError('Approved uploaded clip required')
    clip = ensure_ghl_media(store, clip['id'], client)
    day = scheduled_at.astimezone(ZoneInfo(settings['timezone'])).date()
    count = sum(p['id'] != row_id and p['account_id'] == row['account_id'] and p['schedule_at']
                and p['state'] not in {'cancelled', 'rejected'}
                and datetime.fromisoformat(p['schedule_at']).astimezone(ZoneInfo(settings['timezone'])).date() == day
                for p in store.list('publishing'))
    if count >= settings['account_limits'].get(row['account_id'], settings['post_limit']):
        raise ValueError('Daily account publishing limit reached')
    description = clip['qa'].get('descriptions', {}).get(row['platform'], clip['description'])
    body = payload(row['platform'], row['account_id'], client.user, clip['media_url'], description, clip['title'], scheduled_at)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current = db.execute('SELECT state,remote_id FROM publishing WHERE id=?', (row_id,)).fetchone()
        if current['state'] not in {'failed', 'draft'} or current['remote_id'] != row['remote_id']:
            return store.get('publishing', row_id)
        db.execute("UPDATE publishing SET state='submitting',request=?,schedule_at=?,attempts=attempts+1,"
                   "media_expires_at=NULL,error=NULL WHERE id=?", (json.dumps(body), scheduled_at.isoformat(), row_id))
    try:
        response = client.update_post(row['remote_id'], body)
        remote = response.get('results', {}).get('post', {})
        returned_id = remote.get('_id') or remote.get('id')
        if returned_id and returned_id != row['remote_id']:
            raise GHLError('ghl_retry_post_id_changed', ambiguous=True)
        store.update('publishing', row_id, state='confirming')
        sync_post(store, client, store.get('publishing', row_id))
    except GHLError as exc:
        store.update('publishing', row_id, state='confirming', error=str(exc))
        raise
    return store.get('publishing', row_id)


def sync_post(store, client, row):
    if not row['remote_id']:
        raise ValueError('Remote post ID required for reconciliation')
    data = client.post(row['remote_id'])
    post = data.get('results', {}).get('post', {})
    remote_id = post.get('_id') or post.get('id')
    if remote_id != row['remote_id']:
        raise GHLError('ghl_post_id_mismatch')
    # GHL soft-deletes the composer parent when it creates per-platform children.
    # Reading only the parent would report "scheduled" forever, even after failure.
    for _ in range(8):
        if not post.get('deleted'):
            break
        children = [p for p in client.posts() if p.get('parentPostId') == remote_id
                    and p.get('platform') == row['platform']
                    and row['account_id'] in p.get('accountIds', [])]
        if len(children) != 1:
            store.update('publishing', row['id'], state='confirming', error='ghl_platform_child_unresolved')
            return 'confirming'
        post = children[0]
        parent = remote_id
        remote_id = post['_id']
        store.update('publishing', row['id'], remote_id=remote_id,
                     remote_parent_id=row.get('remote_parent_id') or parent)
    else:
        raise GHLError('ghl_platform_child_depth_limit')
    status = post.get('status')
    if status not in {'draft', 'scheduled', 'published', 'failed', 'in_progress', 'in_review', 'pending', 'deleted', 'notification_sent'}:
        raise GHLError('ghl_unknown_post_status')
    import re
    message = re.sub(r'https?://\S+', '[media reference omitted]', str(post.get('error') or ''))[:1000] or None
    store.update('publishing', row['id'], state=status, error=message if status == 'failed' else None, remote_error=message)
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
        clip = ensure_ghl_media(store, row['clip_id'], client)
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
        if row['remote_id'] and row['state'] in {'confirming', 'scheduled', 'in_progress', 'in_review', 'pending'}:
            try:
                sync_post(store, client, row)
            except (GHLError, StorageError) as exc:
                store.update('publishing', row['id'], error=str(exc))


# Automatic posts go out only between 4pm and 7pm in the configured timezone.
PUBLISH_WINDOW_START = 16
PUBLISH_WINDOW_END = 19
LOOKAHEAD_DAYS = 7  # clips finished after the window are booked into the next free day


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
        # Evenly distribute posts across each day's posting window (local time), respecting a
        # 10-minute lead and the per-day limit. Clips that miss today's window roll to the next
        # day that still has room, so nothing that finishes after hours is dropped.
        span = PUBLISH_WINDOW_END - PUBLISH_WINDOW_START
        slots = []
        for offset in range(LOOKAHEAD_DAYS):
            day = (local + timedelta(days=offset)).date()
            taken = [v for v in existing if v.date() == day]
            start = datetime(day.year, day.month, day.day, PUBLISH_WINDOW_START, tzinfo=zone)
            free = [start + timedelta(hours=span * i / max(1, limit)) for i in range(limit)]
            free = [s for s in free if s > local + timedelta(minutes=10)
                    and not any(abs((s - v).total_seconds()) < 300 for v in taken)]
            slots += free[:max(0, limit - len(taken))]
        for clip in sorted(store.list('clips'), key=lambda c: c['score'], reverse=True):
            if not slots:
                break
            if clip['id'] in used or clip['state'] != 'ready' or not clip['qa']['passed'] or clip['score'] < settings['min_score']:
                continue
            try:
                candidate = store.get('candidates', clip['candidate_id'])
                store.authorized_source(candidate['source_id'])
                store.update('clips', clip['id'], approved=1)
                queue_post(store, client, clip['id'], platform, slots.pop(0))
            except ValueError:
                continue
