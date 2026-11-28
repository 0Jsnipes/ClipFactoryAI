from fastapi import FastAPI
from fastapi.testclient import TestClient

from automation.api import router


def client(monkeypatch, tmp_path):
    monkeypatch.setenv('AUTOMATION_DB_PATH', str(tmp_path / 'state.db'))
    monkeypatch.delenv('AUTOMATION_ADMIN_TOKEN', raising=False)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_control_settings_and_queue_run(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    assert api.patch('/api/automation/settings', json={'enabled': False}).status_code == 200
    run = api.post('/api/automation/run', json={})
    assert run.status_code == 200
    assert run.json()['target'] == 100
    assert api.post('/api/automation/stop-publishing', json={}).json()['publishing_stopped']
    assert api.post('/api/automation/backup', json={}).status_code == 200


def test_cross_site_requests_cannot_control_worker(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    assert api.post('/api/automation/run', json={}, headers={'Origin': 'https://untrusted.example'}).status_code == 403
    assert api.post('/api/automation/run', content='{}').status_code == 415


def test_credentials_are_boolean_and_not_returned(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    monkeypatch.setenv('GHL_ACCESS_TOKEN', 'never-return-this-secret')
    response = api.get('/api/automation/state')
    assert response.status_code == 200
    assert response.json()['configured']['GHL_ACCESS_TOKEN'] is True
    assert 'never-return-this-secret' not in response.text


def test_signed_media_capability_is_not_returned_to_dashboard(monkeypatch, tmp_path):
    from automation.store import Store
    api = client(monkeypatch, tmp_path)
    store = Store()
    source = store.save_source({'name': 'Mine', 'kind': 'url', 'url': 'https://example.com/v',
                                'permission': 'owned', 'permission_note': 'Creator'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    store.add_clip({'candidate_id': candidate, 'path': 'output/clip.mp4', 'source_start': 0, 'source_end': 30,
            'sha256': 'hash', 'title': 'Title', 'description': 'Description', 'score': 90, 'qa': {'passed': True},
            'state': 'ready', 'media_url': 'https://storage.example.com/v?X-Amz-Signature=secret-capability'})
    response = api.get('/api/automation/state')
    assert response.json()['clips'][0]['media_available'] is True
    assert 'secret-capability' not in response.text


def test_invalid_permissions_do_not_create_source(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    response = api.put('/api/automation/sources', json={'name': 'Mine', 'kind': 'url',
                    'url': 'https://example.com/video', 'permission': 'owned'})
    assert response.status_code == 400


def test_retry_api_cannot_expose_controlled_verification_override(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    response = api.post('/api/automation/publishing/unknown/retry', json={
        'scheduled_at': '2030-01-01T10:00:00Z', 'verification': True})
    assert response.status_code == 422


def test_draft_validation_cannot_open_publication_gate(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    response = api.post('/api/automation/verify-launch', json={})
    assert response.status_code == 400
    assert 'published status' in response.json()['detail']
