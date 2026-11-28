import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from automation.store import Store
from automation.publishing import queue_post, submit_next, recover_submissions, reconcile
from ghl_autopilot import GHLError


@pytest.fixture
def ready(tmp_path):
    store = Store(tmp_path / 'state.db')
    source = store.save_source({'name': 'Mine', 'kind': 'url', 'url': 'https://example.com/video',
                                'permission': 'owned', 'permission_note': 'Creator approval'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    clip = store.add_clip({'candidate_id': candidate, 'path': 'output/test.mp4', 'source_start': 0,
                           'source_end': 30, 'sha256': 'hash', 'title': 'Title', 'description': 'Description',
                           'score': 90, 'qa': {'passed': True}, 'state': 'ready', 'approved': 1,
                           'media_url': 'https://example.com/test.mp4'})
    store.configure({'accounts': {'youtube': 'account'}})
    return store, clip


class FakeGHL:
    user = 'user'
    calls = 0
    ambiguous = False
    status = 'draft'

    def create(self, body):
        self.calls += 1
        if self.ambiguous:
            raise GHLError('timeout', ambiguous=True)
        return {'results': {'post': {'_id': 'remote', 'status': 'draft'}}}

    def post(self, post_id):
        return {'results': {'post': {'_id': post_id, 'status': self.status}}}

    def update_post(self, post_id, body):
        self.calls += 1
        self.status = body['status']
        return {'results': {'post': {'_id': post_id, 'status': self.status}}}


def test_draft_is_persisted_once_and_remote_status_confirmed(ready):
    store, clip = ready
    client = FakeGHL()
    first = queue_post(store, client, clip, 'youtube')
    assert queue_post(store, client, clip, 'youtube')['id'] == first['id']
    submit_next(store, client)
    submit_next(store, client)
    assert client.calls == 1
    assert store.get('publishing', first['id'])['state'] == 'draft'


def test_ambiguous_submission_cannot_be_blindly_retried(ready):
    store, clip = ready
    client = FakeGHL()
    client.ambiguous = True
    row = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    submit_next(store, client)
    assert client.calls == 1
    assert store.get('publishing', row['id'])['state'] == 'unknown'


def test_stop_and_permission_revocation_block_submissions(ready):
    store, clip = ready
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube')
    store.configure({'publishing_stopped': True})
    submit_next(store, client)
    assert client.calls == 0
    store.configure({'publishing_stopped': False})
    source = store.list('sources')[0]
    store.save_source({**source, 'permission': 'rejected'})
    submit_next(store, client)
    assert client.calls == 0
    assert store.get('publishing', row['id'])['state'] == 'blocked'


def test_restart_marks_inflight_submission_unknown(ready):
    store, clip = ready
    row = queue_post(store, FakeGHL(), clip, 'youtube')
    store.update('publishing', row['id'], state='submitting')
    recover_submissions(store)
    assert store.get('publishing', row['id'])['state'] == 'unknown'


def test_schedule_requires_verified_configuration(ready):
    store, clip = ready
    with pytest.raises(ValueError, match='verified'):
        queue_post(store, FakeGHL(), clip, 'youtube', datetime.now(timezone.utc) + timedelta(days=1))


def test_verified_draft_is_updated_without_creating_duplicate_post(ready):
    store, clip = ready
    client = FakeGHL()
    first = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    scheduled = queue_post(store, client, clip, 'youtube', datetime.now(timezone.utc) + timedelta(days=1))
    assert scheduled['id'] == first['id']
    submit_next(store, client)
    assert store.get('publishing', first['id'])['state'] == 'scheduled'
    assert client.calls == 2


def test_private_media_for_distant_schedule_waits_locally(ready, monkeypatch):
    store, clip = ready
    store.update('clips', clip, storage_provider='s3_private', storage_key='clips/hash.mp4', media_expires_at=10)
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    client = FakeGHL()
    def premature(*args, **kwargs):
        pytest.fail('Distant schedules must not sign or submit prematurely')
    monkeypatch.setattr('automation.publishing.refresh_clip_url', premature)
    row = queue_post(store, client, clip, 'youtube', datetime.now(timezone.utc) + timedelta(days=20))
    assert row['available_at'] > time.time() + 12 * 86400
    submit_next(store, client)
    assert client.calls == 0
    assert store.get('publishing', row['id'])['state'] == 'queued'


def test_scheduled_media_refresh_updates_same_remote_post(ready, monkeypatch):
    store, clip = ready
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    target = datetime.now(timezone.utc) + timedelta(days=1)
    store.update('publishing', row['id'], state='scheduled', schedule_at=target.isoformat(), media_expires_at=10)
    client.status = 'scheduled'
    def refreshed(*args, **kwargs):
        assert kwargs['force'] is True
        return {'media_url': 'https://example.com/refreshed.mp4', 'media_expires_at': time.time() + 604800}
    monkeypatch.setattr('automation.publishing.refresh_clip_url', refreshed)
    reconcile(store, client)
    saved = store.get('publishing', row['id'])
    assert saved['remote_id'] == 'remote'
    assert saved['request']['media'][0]['url'].endswith('refreshed.mp4')
    assert client.calls == 2


def test_account_quota_blocks_fourth_daily_clip(ready):
    store, clip = ready
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    client = FakeGHL()
    target = datetime.now(timezone.utc) + timedelta(days=1)
    original = store.get('clips', clip)
    for index in range(3):
        fields = {k: v for k, v in original.items() if k not in {'id', 'created_at'}}
        next_clip = store.add_clip({**fields, 'sha256': 'quota-' + str(index),
                                   'source_start': (index + 1) * 40, 'source_end': (index + 1) * 40 + 30})
        queue_post(store, client, next_clip, 'youtube', target)
    with pytest.raises(ValueError, match='limit'):
        queue_post(store, client, clip, 'youtube', target)


def test_automatic_schedule_keeps_three_per_platform_and_is_repeatable(ready):
    from automation.publishing import schedule_automatic
    store, clip = ready
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    store.configure({'accounts': {'youtube': 'account', 'tiktok': 'second-account'}})
    # Selecting accounts intentionally revokes verification. Restore only as test fixture evidence.
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    store.configure({'auto_publish': True})
    original = store.get('clips', clip)
    fields = {k:v for k,v in original.items() if k not in {'id', 'created_at'}}
    for index in range(3):
        store.add_clip({**fields, 'sha256': 'automatic-' + str(index),
                        'source_start': (index+1)*40, 'source_end': (index+1)*40+30})
    now = datetime(2030, 1, 1, 14, tzinfo=timezone.utc)  # 09:00 Eastern
    client = FakeGHL()
    schedule_automatic(store, client, now)
    schedule_automatic(store, client, now)
    rows = store.list('publishing')
    assert len(rows) == 6
    assert {p: sum(r['platform'] == p for r in rows) for p in ('youtube', 'tiktok')} == {'youtube': 3, 'tiktok': 3}
    assert client.calls == 0  # durable intent only; submission is separately claimed
