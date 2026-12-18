from datetime import datetime, timezone

import pytest

from automation.store import Store, due_day


def test_permission_and_discovery_deduplication(tmp_path):
    store = Store(tmp_path / 'state.db')
    source = store.save_source({'name': 'Owned', 'kind': 'url', 'url': 'https://example.com/video',
                                'permission': 'pending'})
    with pytest.raises(ValueError, match='permission'):
        store.add_candidate(source['id'], {'url': source['url'], 'title': 'AI'})
    source = store.save_source({**source, 'permission': 'owned', 'permission_note': 'Created by me'})
    first = store.add_candidate(source['id'], {'url': source['url'], 'title': 'AI'})
    second = store.add_candidate(source['id'], {'url': source['url'], 'title': 'AI'})
    assert first == second
    assert len(store.list('candidates')) == 1


def test_daily_run_and_job_claim_are_persistent_and_exclusive(tmp_path):
    path = tmp_path / 'state.db'
    store = Store(path)
    run = store.start_run('2030-01-01', manual=False)
    assert Store(path).start_run('2030-01-01', manual=False)['id'] == run['id']
    first = store.claim('worker-a', now=100, lease_seconds=10)
    assert first['kind'] == 'discover'
    assert Store(path).claim('worker-b', now=101) is None
    recovered = Store(path).claim('worker-b', now=111)
    assert recovered['id'] == first['id']
    assert recovered['attempts'] == 2


def test_dst_daily_time_and_pause():
    settings = {'enabled': True, 'time': '03:00', 'timezone': 'America/New_York'}
    assert due_day(datetime(2026, 3, 8, 6, 59, tzinfo=timezone.utc), settings) is None
    assert due_day(datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc), settings) == '2026-03-08'
    assert due_day(datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc), settings) == '2026-11-01'
    assert due_day(datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc), {**settings, 'enabled': False}) is None


def test_backup_and_spending_reservation(tmp_path):
    store = Store(tmp_path / 'state.db')
    store.reserve_cost('2030-01-01', 'job-a', 0.6, 1)
    with pytest.raises(ValueError, match='budget'):
        store.reserve_cost('2030-01-01', 'job-b', 0.6, 1)
    backup = store.backup(tmp_path / 'backups')
    assert len(Store(backup).list('costs')) == 1


def test_settings_reject_unsafe_or_invalid_configuration(tmp_path):
    store = Store(tmp_path / 'state.db')
    with pytest.raises(ValueError):
        store.configure({'time': '25:00'})
    with pytest.raises(ValueError):
        store.configure({'enable_instagram': True})
    with pytest.raises(ValueError):
        store.configure({'auto_publish': True})


def test_concurrent_first_start_applies_migrations_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    path = tmp_path / 'state.db'
    with ThreadPoolExecutor(max_workers=4) as pool:
        stores = list(pool.map(lambda _: Store(path), range(4)))
    assert all(s.settings()['daily_target'] == 100 for s in stores)


@pytest.mark.parametrize('change,attempted,moves', [
    ({'enabled': 0}, False, True),
    ({'enabled': 0}, True, False),
    ({}, False, False),
    ({'enabled': 0, 'permission': 'rejected'}, False, False),
])
def test_unused_video_moves_from_disabled_source_to_enabled_channel(tmp_path, change, attempted, moves):
    store = Store(tmp_path / 'state.db')
    base = {'permission': 'authorized', 'permission_note': 'test'}
    video = {'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa', 'title': 'episode'}
    old = store.save_source({'name': 'single', 'kind': 'url', 'url': video['url'], **base})
    channel = store.save_source({'name': 'channel', 'kind': 'youtube', 'url': 'https://www.youtube.com/@show/videos', **base})
    candidate = store.add_candidate(old['id'], video)
    if attempted:
        store.enqueue('produce', {'candidate_id': candidate}, 'produce:' + candidate)
    store.save_source({**old, **change})
    assert store.add_candidate(channel['id'], video) == candidate
    assert store.get('candidates', candidate)['source_id'] == (channel if moves else old)['id']
