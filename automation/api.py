import hmac
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ghl_autopilot import GHLClient, GHLError, public_https, select_accounts
from .store import Store
from .publishing import queue_post, sync_post, retry_existing_post
from .storage import StorageError


def local_admin(request: Request):
    token = os.getenv('AUTOMATION_ADMIN_TOKEN')
    if token:
        if not hmac.compare_digest(request.headers.get('X-Automation-Token', ''), token):
            raise HTTPException(401, 'Automation token required')
    else:
        host = urlparse('http://' + request.headers.get('host', '')).hostname
        origin = urlparse(request.headers.get('origin', '')).hostname
        if host not in {'localhost', '127.0.0.1', '::1', 'testserver'} or (origin and origin not in {'localhost', '127.0.0.1', '::1'}):
            raise HTTPException(403, 'Local access required')
        if request.headers.get('sec-fetch-site') == 'cross-site':
            raise HTTPException(403, 'Cross-site automation access rejected')
    if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'} and 'application/json' not in request.headers.get('content-type', ''):
        raise HTTPException(415, 'JSON content type required')


router = APIRouter(prefix='/api/automation', tags=['ClipFactory automation'], dependencies=[Depends(local_admin)])


def store():
    return Store()


class Source(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str | None = None
    name: str = Field(min_length=1, max_length=200)
    kind: str
    url: str = Field(min_length=1, max_length=2048)
    creator: str = Field(default='', max_length=200)
    topic: str = Field(default='', max_length=200)
    permission: str = 'pending'
    permission_note: str = Field(default='', max_length=2000)
    enabled: bool = True


class SourceLogo(BaseModel):
    model_config = ConfigDict(extra='forbid')
    # Browser data URL (data:image/png;base64,...). Omit to change only placement.
    image: str | None = Field(default=None, max_length=7_200_000)
    position: str = 'center'
    size: float = 0.25
    opacity: float = 0.8


class Approval(BaseModel):
    approved: bool


class Schedule(BaseModel):
    platform: str
    scheduled_at: datetime | None = None


class RetryPost(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scheduled_at: datetime


class ClipText(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=100)
    youtube_description: str = Field(max_length=4500)
    tiktok_description: str = Field(max_length=1700)


class Research(BaseModel):
    topic: str = Field(min_length=1, max_length=300)


class LicensedAsset(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=200)
    kind: str
    path: str = Field(min_length=1, max_length=2048)
    license_status: str = 'pending'
    license_note: str = Field(default='', max_length=2000)
    attribution: str = Field(default='', max_length=1000)
    topics: list[str] = Field(default_factory=list, max_length=20)


@router.put('/assets')
def save_asset(body: LicensedAsset):
    from .assets import register_asset
    try:
        return register_asset(store(), body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


class Reconcile(BaseModel):
    remote_id: str = Field(min_length=1, max_length=200)


@router.post('/verify-launch')
def verify_launch():
    db = store()
    settings = db.settings()
    platforms = [p for p in ('youtube', 'tiktok') if settings[f'enable_{p}']]
    if not platforms:
        raise HTTPException(400, 'Enable at least one platform')
    posts = db.list('publishing')
    shared = None
    client = GHLClient()
    try:
        for platform in platforms:
            matching = [p for p in posts if p['platform'] == platform and p['account_id'] == settings['accounts'].get(platform)
                        and p['remote_id'] and p['state'] == 'published']
            verified = set()
            for row in matching:
                if sync_post(db, client, row) == 'published':
                    clip = db.get('clips', row['clip_id'])
                    if (clip['qa']['passed'] and clip['approved'] and clip['media_url']
                            and clip.get('storage_provider') == 'ghl_media' and clip.get('media_checked_at')):
                        remote = client.post(db.get('publishing', row['id'])['remote_id'])['results']['post']
                        if not any(m.get('url') == clip['media_url'] for m in remote.get('media', [])):
                            continue
                        from .delivery import ensure_ghl_media
                        ensure_ghl_media(db, clip['id'], client)
                        candidate = db.get('candidates', clip['candidate_id'])
                        db.authorized_source(candidate['source_id'])
                        verified.add(row['clip_id'])
            shared = verified if shared is None else shared & verified
        if not shared:
            raise ValueError('The same approved GHL-hosted clip needs confirmed published status for each enabled platform')
        with db.connect() as conn:
            conn.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
        return {'verified': True, 'clip_ids': sorted(shared), 'auto_publish': False}
    except (ValueError, GHLError, StorageError) as exc:
        raise HTTPException(400, str(exc)) from None
    finally:
        client.close()


@router.get('/state')
def state():
    db = store()
    settings = db.settings()
    from zoneinfo import ZoneInfo
    day = datetime.now(timezone.utc).astimezone(ZoneInfo(settings['timezone'])).date()
    clips = db.list('clips')
    output = Path(os.getenv('OPENSHORTS_OUTPUT_DIR', 'output')).resolve()
    for clip in clips:
        clip['media_available'] = bool(clip.get('media_url'))
        clip.pop('media_url', None)
        path = Path(clip['path']).resolve()
        clip['video_url'] = '/videos/' + quote(path.relative_to(output).as_posix(), safe='/') if path.is_relative_to(output) else None
        candidate = db.get('candidates', clip['candidate_id'])
        clip['editor_job'] = path.parent.name
        clip['editor_index'] = clip['qa'].get('editor_index')
    publishing = [{k: v for k, v in p.items() if k != 'request'} for p in db.list('publishing')]
    for post in publishing:
        post['deferred_until'] = datetime.fromtimestamp(post['available_at'], timezone.utc).isoformat() if post['available_at'] > time.time() else None
    from .health import system_health
    generated = sum(datetime.fromtimestamp(c['created_at'], ZoneInfo(settings['timezone'])).date() == day and c['state'] != 'rejected' for c in clips)
    costs = [c for c in db.list('costs') if c['day'] == str(day)]
    from .presets import PRESETS
    return {'settings': settings, 'editing_preset_names': list(PRESETS), 'sources': [_with_logo_url(s) for s in db.list('sources')], 'candidates': db.list('candidates'),
            'clips': clips, 'jobs': db.list('jobs'), 'runs': db.list('runs'), 'publishing': publishing,
            'metrics': db.list('metrics'), 'account_analytics': db.list('account_analytics'),
            'licensed_assets': db.list('licensed_assets'),
            'costs': costs, 'worker': db.get('worker_status', 'automation'),
            'worker_online': bool((db.get('worker_status', 'automation') or {}).get('heartbeat', 0) > time.time() - 30),
            'overview': {'generated_today': generated, 'target': settings['daily_target'],
                         'scheduled': sum(p['state'] == 'scheduled' for p in publishing),
                         'published': sum(p['state'] == 'published' for p in publishing),
                         'failed_jobs': sum(j['state'] == 'failed' for j in db.list('jobs')),
                         'estimated_or_reserved_usd': sum(c['actual_usd'] if c['actual_usd'] is not None else c['reserved_usd'] for c in costs),
                         'free_disk_gb': round(shutil.disk_usage(output).free / 1024 ** 3, 1)},
            'system_health': system_health(output),
            'configured': {key: bool(os.getenv(key)) for key in ('GHL_ACCESS_TOKEN', 'GHL_LOCATION_ID', 'GHL_USER_ID',
                            'GEMINI_API_KEY', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_S3_BUCKET', 'S3_PUBLIC_BASE_URL')},
            'analytics_availability': {'views': None, 'likes': None, 'comments': None, 'shares': None, 'retention': None}}


@router.patch('/settings')
def configure(patch: dict):
    try:
        return store().configure(patch)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from None


@router.post('/run')
def run_now():
    db = store()
    from zoneinfo import ZoneInfo
    day = datetime.now(ZoneInfo(db.settings()['timezone'])).date().isoformat()
    return db.start_run(day, manual=True)


@router.post('/stop-publishing')
def stop_publishing():
    return store().configure({'publishing_stopped': True, 'auto_publish': False})


@router.post('/backup')
def backup():
    db = store()
    return {'filename': db.backup(db.path.parent / 'backups').name}


@router.put('/sources')
def save_source(source: Source):
    try:
        if source.kind != 'local':
            public_https(source.url)
        else:
            from .discovery import local_path
            local_path(source.url)
        return store().save_source(source.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.delete('/sources/{source_id}')
def remove_source(source_id: str):
    db = store()
    if not db.get('sources', source_id):
        raise HTTPException(404, 'Source not found')
    db.update('sources', source_id, enabled=0)
    return {'removed': True, 'history_preserved': True}


def _with_logo_url(source):
    from .branding import logo_url
    return {**source, 'logo_url': logo_url(source)}


@router.put('/sources/{source_id}/logo')
def save_source_logo(source_id: str, body: SourceLogo):
    from .branding import save_logo
    try:
        return _with_logo_url(save_logo(store(), source_id, body.image, body.position, body.size, body.opacity))
    except LookupError:
        raise HTTPException(404, 'Source not found') from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.delete('/sources/{source_id}/logo')
def delete_source_logo(source_id: str):
    from .branding import remove_logo
    try:
        return _with_logo_url(remove_logo(store(), source_id))
    except LookupError:
        raise HTTPException(404, 'Source not found') from None


@router.post('/research')
def research(body: Research):
    from .ai import ask_json
    db = store()
    try:
        result = ask_json(db, 'research:' + str(time.time_ns()),
            'Suggest public YouTube channels or video RSS feeds for educational short clips about ' + body.topic +
            '. Return JSON {"sources":[{"name":"...","url":"https://...","creator":"..."}]}. '
            'Do not assert licensing permission. Suggestions require human verification.', research=True)
        added = []
        for source in result.get('sources', [])[:10]:
            public_https(source['url'])
            added.append(db.save_source({'name': source['name'], 'kind': 'youtube', 'url': source['url'],
                         'creator': source.get('creator', ''), 'topic': body.topic, 'permission': 'pending'}))
        return {'sources': added, 'permission': 'pending'}
    except Exception:
        raise HTTPException(502, 'Research failed; inspect provider configuration and budget') from None


@router.get('/ghl/accounts')
def accounts():
    client = GHLClient()
    try:
        found = client.accounts()
        return {'connected': True, 'accounts': found}
    except GHLError as exc:
        raise HTTPException(502, str(exc)) from None
    finally:
        client.close()


@router.post('/analytics/sync')
def sync_analytics():
    from .analytics import sync_analytics as sync
    client = GHLClient()
    try:
        return {'accounts': sync(store(), client)}
    except GHLError as exc:
        raise HTTPException(502, str(exc)) from None
    finally:
        client.close()


@router.post('/clips/{clip_id}/approve')
def approve(clip_id: str, body: Approval):
    db = store()
    clip = db.get('clips', clip_id)
    if not clip:
        raise HTTPException(404, 'Clip not found')
    if body.approved and not clip['qa']['passed']:
        raise HTTPException(400, 'Clip failed quality checks')
    db.update('clips', clip_id, approved=int(body.approved))
    result = db.get('clips', clip_id)
    result['media_available'] = bool(result.pop('media_url', None))
    return result


@router.patch('/clips/{clip_id}')
def edit_clip_text(clip_id: str, body: ClipText):
    db = store()
    clip = db.get('clips', clip_id)
    if not clip:
        raise HTTPException(404, 'Clip not found')
    if any(p['clip_id'] == clip_id and p['state'] not in {'draft', 'failed', 'blocked'} for p in db.list('publishing')):
        raise HTTPException(400, 'Resolve active publishing before editing metadata')
    candidate = db.get('candidates', clip['candidate_id'])
    source = db.authorized_source(candidate['source_id'])
    attribution = f"\nSource: {source['creator'] or source['name']} — {candidate['url']}"
    descriptions = {'youtube': body.youtube_description + attribution, 'tiktok': body.tiktok_description + attribution}
    db.update('clips', clip_id, title=body.title, description=descriptions['youtube'], approved=0,
              qa={**clip['qa'], 'descriptions': descriptions})
    return {'saved': True, 'requires_approval': True}


@router.post('/clips/{clip_id}/regenerate')
def regenerate(clip_id: str):
    import json
    db = store()
    active = next((j for j in db.list('jobs') if j['data'].get('replacement_clip') == clip_id and j['state'] in {'queued', 'running'}), None)
    if active:
        return {'job_id': active['id'], 'queued': True}
    clip = db.get('clips', clip_id)
    if not clip or not clip['qa'].get('metadata_path'):
        raise HTTPException(404, 'Clip editor metadata not found')
    if any(p['clip_id'] == clip_id and p['state'] not in {'draft', 'failed', 'blocked'} for p in db.list('publishing')):
        raise HTTPException(400, 'Resolve active publishing before regenerating')
    candidate = db.get('candidates', clip['candidate_id'])
    db.authorized_source(candidate['source_id'])
    metadata = Path(clip['qa']['metadata_path'])
    index = clip['qa']['editor_index']
    moment = json.loads(metadata.read_text())['shorts'][index]
    db.update('clips', clip_id, approved=0)
    row_id = db.enqueue('finalize', {'candidate_id': candidate['id'], 'metadata': str(metadata), 'index': index,
              'replacement_clip': clip_id, 'source_offset': clip['source_start'] - moment['start']},
              'regenerate:' + clip_id + ':' + str(time.time_ns()), clip['run_id'])
    return {'job_id': row_id, 'queued': True}


@router.post('/clips/{clip_id}/publish')
def publish(clip_id: str, body: Schedule):
    client = GHLClient()
    try:
        db = store()
        selected = select_accounts(client.accounts(), db.settings()['accounts'])
        if selected.get(body.platform) != db.settings()['accounts'].get(body.platform):
            raise ValueError('Selected account must be connected')
        result = queue_post(db, client, clip_id, body.platform, body.scheduled_at)
        result.pop('request', None)
        return result
    except (ValueError, GHLError, StorageError) as exc:
        raise HTTPException(400, str(exc)) from None
    finally:
        client.close()


@router.post('/jobs/{job_id}/retry')
def retry(job_id: str):
    db = store()
    job = db.get('jobs', job_id)
    if not job or job['state'] != 'failed':
        raise HTTPException(400, 'Only failed production jobs may be retried')
    db.update('jobs', job_id, state='queued', available_at=0, attempts=0, error=None)
    return {'queued': True}


@router.post('/publishing/{row_id}/sync')
def sync(row_id: str):
    db = store()
    row = db.get('publishing', row_id)
    if not row:
        raise HTTPException(404, 'Post not found')
    client = GHLClient()
    try:
        return {'status': sync_post(db, client, row)}
    except (ValueError, GHLError) as exc:
        raise HTTPException(400, str(exc)) from None
    finally:
        client.close()


@router.post('/publishing/{row_id}/retry')
def retry_failed_post(row_id: str, body: RetryPost):
    client = GHLClient()
    try:
        result = retry_existing_post(store(), client, row_id, body.scheduled_at)
        result.pop('request', None)
        return result
    except (ValueError, GHLError, StorageError) as exc:
        raise HTTPException(400, str(exc)) from None
    finally:
        client.close()


@router.post('/publishing/{row_id}/reconcile')
def reconcile_unknown(row_id: str, body: Reconcile):
    db = store()
    row = db.get('publishing', row_id)
    if not row or row['state'] != 'unknown':
        raise HTTPException(400, 'Only ambiguous submissions need manual reconciliation')
    client = GHLClient()
    try:
        response = client.post(body.remote_id)
        post = response.get('results', {}).get('post', {})
        expected = row['request']
        if post.get('accountIds') != expected['accountIds'] or post.get('summary') != expected['summary']:
            raise ValueError('Remote post does not match the queued request')
        db.update('publishing', row_id, remote_id=body.remote_id, state='confirming')
        return {'status': sync_post(db, client, db.get('publishing', row_id))}
    except (ValueError, GHLError) as exc:
        raise HTTPException(400, str(exc)) from None
    finally:
        client.close()
