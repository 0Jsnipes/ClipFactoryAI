import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from automation.store import Store
from automation.publishing import queue_post, submit_next, recover_submissions, reconcile
from ghl_autopilot import GHLError


@pytest.fixture
def ready(tmp_path, monkeypatch):
    store = Store(tmp_path / 'state.db')
    source = store.save_source({'name': 'Mine', 'kind': 'url', 'url': 'https://example.com/video',
                                'permission': 'owned', 'permission_note': 'Creator approval'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    clip = store.add_clip({'candidate_id': candidate, 'path': 'output/test.mp4', 'source_start': 0,
                           'source_end': 30, 'sha256': 'hash', 'title': 'Title', 'description': 'Description',
                           'score': 90, 'qa': {'passed': True}, 'state': 'ready', 'approved': 1,
                           'media_url': 'https://example.com/test.mp4', 'storage_provider': 'ghl_media', 'media_file_id': 'file'})
    monkeypatch.setattr('automation.publishing.ensure_ghl_media', lambda s, i, client: s.get('clips', i))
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


def test_ghl_hosted_media_supports_distant_schedule_without_presigning(ready):
    store, clip = ready
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube', datetime.now(timezone.utc) + timedelta(days=20))
    assert row['available_at'] <= time.time()
    submit_next(store, client)
    assert client.calls == 1
    assert store.get('publishing', row['id'])['media_expires_at'] is None


def test_accessibility_failure_blocks_submission_before_remote_request(ready, monkeypatch):
    store, clip = ready
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    store.update('publishing', row['id'], state='queued')
    from automation.storage import StorageError
    def inaccessible(*args):
        raise StorageError('media_head_http_403')
    monkeypatch.setattr('automation.publishing.ensure_ghl_media', inaccessible)
    submit_next(store, client)
    saved = store.get('publishing', row['id'])
    assert saved['remote_id'] == 'remote'
    assert saved['state'] == 'queued'
    assert saved['error'] == 'media_head_http_403'
    assert client.calls == 1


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
    # 4 clips, 3/day limit: 3 go out today, the 4th rolls to tomorrow — once each, even when run twice.
    assert len(rows) == 8
    from zoneinfo import ZoneInfo
    zone = ZoneInfo(store.settings()['timezone'])
    for p in ('youtube', 'tiktok'):
        days = [datetime.fromisoformat(r['schedule_at']).astimezone(zone).day for r in rows if r['platform'] == p]
        assert sorted(days) == [1, 1, 1, 2]
    assert client.calls == 0  # durable intent only; submission is separately claimed
    local = [datetime.fromisoformat(r['schedule_at']).astimezone(zone) for r in rows]
    assert all(16 <= t.hour < 19 for t in local), local


def test_clip_finished_after_window_rolls_to_next_days_window(ready):
    from zoneinfo import ZoneInfo
    from automation.publishing import schedule_automatic
    store, clip = ready
    store.configure({'accounts': {'youtube': 'account'}})
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    store.configure({'auto_publish': True})
    now = datetime(2030, 1, 2, 0, 30, tzinfo=timezone.utc)  # 19:30 Eastern Jan 1, after the window
    schedule_automatic(store, FakeGHL(), now)
    rows = store.list('publishing')
    assert len(rows) == 1
    when = datetime.fromisoformat(rows[0]['schedule_at']).astimezone(ZoneInfo(store.settings()['timezone']))
    assert when.date().isoformat() == '2030-01-02' and 16 <= when.hour < 19


def test_full_day_overflows_into_next_day(ready):
    from zoneinfo import ZoneInfo
    from automation.publishing import schedule_automatic
    store, clip = ready
    store.configure({'accounts': {'youtube': 'account'}, 'post_limit': 2})
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
    store.configure({'auto_publish': True})
    original = store.get('clips', clip)
    fields = {k: v for k, v in original.items() if k not in {'id', 'created_at'}}
    for index in range(2):
        store.add_clip({**fields, 'sha256': 'overflow-' + str(index),
                        'source_start': (index+1)*40, 'source_end': (index+1)*40+30})
    now = datetime(2030, 1, 1, 14, tzinfo=timezone.utc)  # 09:00 Eastern
    schedule_automatic(store, FakeGHL(), now)
    zone = ZoneInfo(store.settings()['timezone'])
    local = sorted(datetime.fromisoformat(r['schedule_at']).astimezone(zone) for r in store.list('publishing'))
    assert [t.day for t in local] == [1, 1, 2]
    assert all(16 <= t.hour < 19 for t in local)


def test_deleted_scheduled_parent_resolves_actual_failed_child(ready):
    from automation.publishing import sync_post
    store, clip = ready
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    client.post = lambda post_id: {'results': {'post': {'_id': post_id, 'status': 'scheduled', 'deleted': True}}}
    client.posts = lambda: [{'_id': 'child', 'parentPostId': 'remote', 'platform': 'youtube',
                             'accountIds': ['account'], 'status': 'failed', 'error': 'Cannot fetch https://secret.example/signed?token=x'}]
    assert sync_post(store, client, store.get('publishing', row['id'])) == 'failed'
    saved = store.get('publishing', row['id'])
    assert saved['remote_id'] == 'child'
    assert saved['remote_parent_id'] == 'remote'
    assert 'token=x' not in saved['remote_error']


def test_child_resolution_never_guesses_between_multiple_posts(ready):
    from automation.publishing import sync_post
    store, clip = ready
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    client.post = lambda post_id: {'results': {'post': {'_id': post_id, 'status': 'scheduled', 'deleted': True}}}
    child = {'parentPostId': 'remote', 'platform': 'youtube', 'accountIds': ['account'], 'status': 'published'}
    client.posts = lambda: [{**child, '_id': 'one'}, {**child, '_id': 'two'}]
    assert sync_post(store, client, store.get('publishing', row['id'])) == 'confirming'
    assert client.calls == 1


def test_failed_retry_updates_existing_post_and_cannot_duplicate_accepted_retry(ready):
    from automation.publishing import retry_existing_post
    store, clip = ready
    client = FakeGHL()
    row = queue_post(store, client, clip, 'youtube')
    submit_next(store, client)
    client.status = 'failed'
    store.configure({'auto_publish': False, 'publishing_stopped': True})
    retried = retry_existing_post(store, client, row['id'], datetime.now(timezone.utc)+timedelta(minutes=3), verification=True)
    assert retried['remote_id'] == 'remote' and retried['state'] == 'scheduled'
    retry_existing_post(store, client, row['id'], datetime.now(timezone.utc)+timedelta(minutes=4), verification=True)
    assert client.calls == 2  # one create, exactly one PUT, no second create or retry
    assert len(store.list('publishing')) == 1
