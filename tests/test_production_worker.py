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
