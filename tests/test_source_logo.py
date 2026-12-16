import base64
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from automation.api import router
from automation.branding import logo_props
from automation.store import Store


def png_data_url(size=(64, 32), fmt='PNG'):
    buffer = io.BytesIO()
    Image.new('RGBA' if fmt == 'PNG' else 'RGB', size, (255, 0, 0, 255) if fmt == 'PNG' else (255, 0, 0)).save(buffer, format=fmt)
    mime = {'PNG': 'png', 'JPEG': 'jpeg', 'GIF': 'gif'}[fmt]
    return f'data:image/{mime};base64,' + base64.b64encode(buffer.getvalue()).decode()


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('AUTOMATION_DB_PATH', str(tmp_path / 'state.db'))
    monkeypatch.setenv('OPENSHORTS_OUTPUT_DIR', str(tmp_path / 'output'))
    monkeypatch.delenv('AUTOMATION_ADMIN_TOKEN', raising=False)
    (tmp_path / 'output').mkdir()
    app = FastAPI()
    app.include_router(router)
    store = Store()
    source = store.save_source({'name': 'Campaign', 'kind': 'url', 'url': 'https://example.com/feed'})
    return TestClient(app), store, source['id'], tmp_path / 'output'


def logo_url_for(api, source_id):
    sources = api.get('/api/automation/state').json()['sources']
    return next(s for s in sources if s['id'] == source_id)['logo_url']


def test_new_sources_default_to_centered_logo_without_image(env):
    api, store, source_id, _ = env
    source = store.get('sources', source_id)
    assert (source['logo_path'], source['logo_position'], source['logo_size'], source['logo_opacity']) == ('', 'center', 0.25, 0.8)
    assert logo_props(source) is None
    assert logo_url_for(api, source_id) is None


def test_upload_stores_normalized_png_and_feeds_renderer(env):
    api, store, source_id, output = env
    response = api.put(f'/api/automation/sources/{source_id}/logo',
                       json={'image': png_data_url(fmt='JPEG'), 'position': 'top-right', 'size': 0.3, 'opacity': 0.6})
    assert response.status_code == 200, response.text
    url = response.json()['logo_url']
    assert url.startswith('/videos/_brand/' + source_id + '-') and url.endswith('.png')
    stored = output / '_brand' / url.rsplit('/', 1)[1]
    with Image.open(stored) as image:
        assert image.format == 'PNG' and image.mode == 'RGBA'
    assert logo_props(store.get('sources', source_id)) == {'url': url, 'position': 'top-right', 'size': 0.3, 'opacity': 0.6}
    assert logo_url_for(api, source_id) == url


def test_placement_only_update_keeps_image_and_replacement_removes_old_file(env):
    api, store, source_id, output = env
    first = api.put(f'/api/automation/sources/{source_id}/logo', json={'image': png_data_url((10, 10))}).json()['logo_url']
    moved = api.put(f'/api/automation/sources/{source_id}/logo', json={'position': 'bottom-center'}).json()
    assert moved['logo_url'] == first and moved['logo_position'] == 'bottom-center'
    second = api.put(f'/api/automation/sources/{source_id}/logo', json={'image': png_data_url((20, 10))}).json()['logo_url']
    assert second != first
    assert sorted(p.name for p in (output / '_brand').iterdir()) == [second.rsplit('/', 1)[1]]


def test_editing_source_details_keeps_logo(env):
    api, store, source_id, _ = env
    url = api.put(f'/api/automation/sources/{source_id}/logo', json={'image': png_data_url()}).json()['logo_url']
    assert api.put('/api/automation/sources', json={'id': source_id, 'name': 'Renamed', 'kind': 'url',
                                                    'url': 'https://example.com/feed'}).status_code == 200
    assert store.get('sources', source_id)['name'] == 'Renamed'
    assert logo_url_for(api, source_id) == url


def test_remove_logo_deletes_file_and_falls_back_to_text(env):
    api, store, source_id, output = env
    api.put(f'/api/automation/sources/{source_id}/logo', json={'image': png_data_url()})
    response = api.delete(f'/api/automation/sources/{source_id}/logo', headers={'Content-Type': 'application/json'})
    assert response.status_code == 200 and response.json()['logo_url'] is None
    assert list((output / '_brand').iterdir()) == []
    assert logo_props(store.get('sources', source_id)) is None


@pytest.mark.parametrize('body, message', [
    ({'image': png_data_url(fmt='GIF')}, 'PNG, JPEG or WebP'),
    ({'image': 'data:image/svg+xml;base64,' + base64.b64encode(b'<svg onload="x()"/>').decode()}, 'PNG, JPEG or WebP'),
    ({'image': 'not base64!!'}, 'base64'),
    ({'image': png_data_url(), 'position': 'off-screen'}, 'position'),
    ({'image': png_data_url(), 'size': 0.9}, 'size'),
    ({'image': png_data_url(), 'opacity': 0}, 'opacity'),
    ({'position': 'center'}, 'Upload a logo image first'),
])
def test_rejects_bad_uploads_and_placements(env, body, message):
    api, _, source_id, _ = env
    response = api.put(f'/api/automation/sources/{source_id}/logo', json=body)
    assert response.status_code == 400 and message in response.json()['detail']


def test_unknown_source_is_404(env):
    api, *_ = env
    assert api.put('/api/automation/sources/missing/logo', json={'image': png_data_url()}).status_code == 404
    assert api.delete('/api/automation/sources/missing/logo', headers={'Content-Type': 'application/json'}).status_code == 404


def test_logo_file_outside_brand_folder_is_never_served(env):
    _, store, source_id, output = env
    stray = output / 'elsewhere.png'
    stray.write_bytes(b'x')
    store.update('sources', source_id, logo_path=str(stray))
    assert logo_props(store.get('sources', source_id)) is None
