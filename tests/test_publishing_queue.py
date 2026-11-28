import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from automation.store import Store
from automation.publishing import queue_post, submit_next, recover_submissions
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
