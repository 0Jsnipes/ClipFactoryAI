from automation.store import Store
from automation.worker import finish_runs
from automation.publishing import schedule_automatic


def test_finished_run_reports_real_shortfall(tmp_path):
    store = Store(tmp_path / 'state.db')
    run = store.start_run('2030-01-01')
    job = store.claim('worker')
    store.update('jobs', job['id'], state='done')
    finish_runs(store)
    report = store.get('runs', run['id'])
    assert report['state'] == 'shortfall'
    assert report['report']['generated'] == 0
    assert report['report']['shortfall'] == 100


def test_source_discovery_failures_are_counted_not_hidden(tmp_path, monkeypatch):
    import httpx
    from automation import worker
    store = Store(tmp_path / 'state.db')
    bad = store.save_source({'name': 'missing', 'kind': 'youtube', 'url': 'https://www.youtube.com/feeds/videos.xml?channel_id=x',
                             'permission': 'authorized', 'permission_note': 'test'})
    gone = store.save_source({'name': 'gone', 'kind': 'youtube', 'url': 'https://www.youtube.com/@gone',
                              'permission': 'authorized', 'permission_note': 'test'})
    def fake_discover(source):
        if source['id'] == bad['id']:
            request = httpx.Request('GET', source['url'])
            raise httpx.HTTPStatusError('404', request=request, response=httpx.Response(404, request=request))
        raise ValueError('channel_not_found')
    monkeypatch.setattr(worker, 'discover', fake_discover)
    run = store.start_run('2030-01-01')
    job = store.claim('worker')
    worker.Producer(store).discover(job, store.settings())
    store.update('jobs', job['id'], state='done')
    finish_runs(store)
    report = store.get('runs', run['id'])['report']
    assert report['sources_checked'] == 2 and report['sources_failed'] == 2 and report['candidates_found'] == 0
    assert sorted(e['code'] for e in report['discovery_errors']) == ['channel_not_found', 'http_404']
    assert report['failed_jobs'] == 0


def test_ranking_skips_disabled_sources_and_queues_enabled_ones(tmp_path, monkeypatch):
    from automation import worker
    store = Store(tmp_path / 'state.db')
    old = store.save_source({'name': 'old', 'kind': 'url', 'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa',
                             'permission': 'authorized', 'permission_note': 'test'})
    live = store.save_source({'name': 'live', 'kind': 'url', 'url': 'https://www.youtube.com/watch?v=bbbbbbbbbbb',
                              'permission': 'authorized', 'permission_note': 'test'})
    stale = [store.add_candidate(old['id'], {'url': f'https://www.youtube.com/watch?v=old{i:08d}', 'title': f'old {i}'})
             for i in range(60)]
    fresh = store.add_candidate(live['id'], {'url': 'https://www.youtube.com/watch?v=bbbbbbbbbbb', 'title': 'fresh vlog'})
    store.save_source({**old, 'enabled': False})
    monkeypatch.setattr(worker, 'discover', lambda source: [])
    prompts = []
    def fake_ask(_store, _key, prompt, **_kw):
        prompts.append(prompt)
        return {'candidates': [{'id': fresh, 'score': 80, 'reason': 'funny', 'topic': 'vlogs'}]}
    monkeypatch.setattr(worker, 'ask_json', fake_ask)
    run = store.start_run('2030-01-01')
    job = store.claim('worker')
    worker.Producer(store).discover(job, store.settings())
    assert len(prompts) == 1
    assert fresh in prompts[0] and not any(c in prompts[0] for c in stale)
    assert 'educational' not in prompts[0]
    assert store.get('runs', run['id'])['report']['eligible_sources'] == 1
    assert any(j['kind'] == 'produce' and j['data']['candidate_id'] == fresh for j in store.list('jobs'))


def test_previously_failed_candidates_do_not_block_new_produce_jobs(tmp_path, monkeypatch):
    from automation import worker
    store = Store(tmp_path / 'state.db')
    store.configure({'daily_target': 10})  # two produce slots per run
    source = store.save_source({'name': 'src', 'kind': 'url', 'url': 'https://www.youtube.com/watch?v=ccccccccccc',
                                'permission': 'authorized', 'permission_note': 'test'})
    dead = [store.add_candidate(source['id'], {'url': f'https://www.youtube.com/watch?v=dead{i:07d}', 'title': f'dead {i}'})
            for i in range(2)]
    fresh = [store.add_candidate(source['id'], {'url': f'https://www.youtube.com/watch?v=new{i:08d}', 'title': f'new {i}'})
             for i in range(2)]
    # An earlier run already tried (and terminally failed) the top-scoring candidates.
    old_run = store.start_run('2030-01-01')
    for cid in dead:
        failed = store.enqueue('produce', {'candidate_id': cid}, 'produce:' + cid, old_run['id'])
        store.update('jobs', failed, state='failed')
    store.update('jobs', store.claim('worker')['id'], state='done')
    monkeypatch.setattr(worker, 'discover', lambda source: [])
    prompts = []
    def fake_ask(_store, _key, prompt, **_kw):
        prompts.append(prompt)
        scores = {**{c: 99 for c in dead}, **{c: 70 for c in fresh}}
        return {'candidates': [{'id': c, 'score': s, 'reason': 'r', 'topic': 't'} for c, s in scores.items()]}
    monkeypatch.setattr(worker, 'ask_json', fake_ask)
    run = store.start_run('2030-01-02')
    job = store.claim('worker', run_id=run['id'])
    worker.Producer(store).discover(job, store.settings())
    assert not any(c in prompts[0] for c in dead)
    queued = [j['data']['candidate_id'] for j in store.list('jobs') if j['kind'] == 'produce' and j['run_id'] == run['id']]
    assert sorted(queued) == sorted(fresh)
    assert store.get('runs', run['id'])['report']['eligible_sources'] == 2


def test_auto_scheduling_is_disabled_before_verification(tmp_path):
    store = Store(tmp_path / 'state.db')
    class NeverCalled:
        def create(self, _body):
            raise AssertionError('No unverified publishing')
    schedule_automatic(store, NeverCalled())
    assert store.list('publishing') == []


def test_account_change_revokes_launch_verification(tmp_path):
    store = Store(tmp_path / 'state.db')
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('e2e_verified', 'true'))
        db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('auto_publish', 'true'))
    store.configure({'accounts': {'youtube': 'new-account'}})
    assert store.settings()['e2e_verified'] is False
    assert store.settings()['auto_publish'] is False


def test_failed_upload_survives_restart_and_retries_once(tmp_path):
    from automation.worker import execute
    path = tmp_path / 'state.db'
    store = Store(path)
    row_id = store.enqueue('upload', {'clip_id': 'retained'}, 'upload:retained')
    class Upload:
        calls = 0
        def handle(self, job):
            self.calls += 1
            if self.calls == 1:
                raise OSError('temporary network failure')
    producer = Upload()
    execute(store, producer, store.claim('before-restart'))
    saved = store.get('jobs', row_id)
    assert saved['state'] == 'queued'
    restarted = Store(path)
    assert restarted.claim('after-restart', now=saved['available_at'] - 1) is None
    execute(restarted, producer, restarted.claim('after-restart', now=saved['available_at'] + 1))
    assert restarted.get('jobs', row_id)['state'] == 'done'
    assert producer.calls == 2
