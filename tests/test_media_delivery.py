import httpx
import pytest

from automation.delivery import verify_media_access, validate_delivery_file
from automation.storage import StorageError


def transport(*, head=200, range_status=206, content_type='video/mp4', length='2048'):
    def handle(request):
        headers = {'Content-Type': content_type, 'Content-Length': length, 'Accept-Ranges': 'bytes'}
        if request.method == 'HEAD':
            return httpx.Response(head, headers=headers)
        if request.headers.get('Range'):
            headers.update({'Content-Length': '1024', 'Content-Range': 'bytes 0-1023/2048'})
            return httpx.Response(range_status, headers=headers, content=b'v' * 1024)
        return httpx.Response(200, headers=headers, content=b'v' * 2048)
    return httpx.MockTransport(handle)


def test_signed_get_success_does_not_hide_head_failure():
    with pytest.raises(StorageError, match='media_head_http_403'):
        verify_media_access('https://storage.example.com/video.mp4', 2048, transport=transport(head=403))


def test_ghl_media_must_support_head_get_range_and_correct_size():
    result = verify_media_access('https://storage.googleapis.com/media/clip.mp4', 2048, transport=transport())
    assert result['head_status'] == 200
    assert result['get_status'] == 200
    assert result['range_status'] == 206
    assert result['content_length'] == 2048


@pytest.mark.parametrize('options,code', [({'range_status': 200}, 'range'),
    ({'content_type': 'text/html'}, 'content_type'), ({'length': '2049'}, 'length')])
def test_unusable_media_is_rejected(options, code):
    with pytest.raises(StorageError, match=code):
        verify_media_access('https://storage.googleapis.com/media/clip.mp4', 2048, transport=transport(**options))


def test_redirect_to_private_or_insecure_destination_is_rejected():
    for destination in ('http://storage.example.com/video.mp4', 'https://127.0.0.1/video.mp4'):
        mock = httpx.MockTransport(lambda request: httpx.Response(302, headers={'Location': destination}))
        with pytest.raises(StorageError, match='redirect'):
            verify_media_access('https://storage.example.com/video.mp4', 2048, transport=mock)


def test_compatible_mp4_is_accepted_without_reencoding(tmp_path):
    import subprocess
    path = tmp_path / 'compatible.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=320x240:r=10',
                    '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1', '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-movflags', '+faststart', str(path)], check=True)
    result = validate_delivery_file(path)
    assert result['fast_start'] is True
    assert result['video_codec'] == 'h264' and result['audio_codec'] == 'aac'


def test_mp4_without_faststart_is_rejected_for_stream_copy_repair(tmp_path):
    import subprocess
    path = tmp_path / 'slow.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=320x240:r=10',
                    '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1', '-c:v', 'libx264',
                    '-c:a', 'aac', str(path)], check=True)
    with pytest.raises(StorageError, match='faststart'):
        validate_delivery_file(path)


def test_ghl_upload_is_persisted_before_access_check_and_retains_private_backup(tmp_path, monkeypatch):
    from automation.store import Store
    from automation.delivery import ensure_ghl_media
    store = Store(tmp_path / 'db')
    source = store.save_source({'name': 'Owned', 'kind': 'url', 'url': 'https://example.com/owned',
                               'permission': 'owned', 'permission_note': 'Creator'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    clip = store.add_clip({'candidate_id': candidate, 'path': 'finished.mp4', 'source_start': 0,
        'source_end': 30, 'sha256': 'hash', 'title': 'Original', 'description': 'Original', 'score': 90,
        'qa': {'passed': True}, 'state': 'ready', 'storage_provider': 's3_private',
        'storage_key': 'clips/hash.mp4', 'media_url': 'https://r2.example/private?signature=secret'})
    class GHL:
        calls = 0
        def upload(self, path):
            assert str(path) == 'finished.mp4'
            self.calls += 1
            return {'url': 'https://storage.googleapis.com/ghl/video.mp4', 'fileId': 'stored'}
    client = GHL()
    monkeypatch.setattr('automation.delivery.validate_delivery_file', lambda *args: {'content_length': 2048})
    checks = []
    def verify(url, size):
        checks.append(url)
        if len(checks) == 1:
            raise StorageError('media_access_transport_error')
        return {'head_status': 200, 'get_status': 200, 'range_status': 206}
    monkeypatch.setattr('automation.delivery.verify_media_access', verify)
    with pytest.raises(StorageError):
        ensure_ghl_media(store, clip, client)
    saved = ensure_ghl_media(store, clip, client)
    assert client.calls == 1
    assert saved['backup_key'] == 'clips/hash.mp4'
    assert saved['storage_provider'] == 'ghl_media'
    assert saved['media_expires_at'] is None
    assert all('r2.example' not in url for url in checks)


def test_production_upload_prefers_ghl_and_queues_private_backup(tmp_path, monkeypatch):
    from automation.store import Store
    from automation.worker import Producer
    store = Store(tmp_path / 'db')
    source = store.save_source({'name': 'Owned', 'kind': 'url', 'url': 'https://example.com/owned',
                               'permission': 'owned', 'permission_note': 'Creator'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    clip = store.add_clip({'candidate_id': candidate, 'path': 'finished.mp4', 'source_start': 0,
        'source_end': 30, 'sha256': 'hash', 'title': 'Original', 'description': 'Original', 'score': 90,
        'qa': {'passed': True}, 'state': 'awaiting_upload', 'media_url': 'https://r2.example/old'})
    calls = []
    def prepare(s, clip_id, client):
        calls.append(clip_id)
        s.update('clips', clip_id, storage_provider='ghl_media', media_url='https://storage.googleapis.com/ghl/video.mp4')
        return s.get('clips', clip_id)
    monkeypatch.setattr('automation.delivery.ensure_ghl_media', prepare)
    monkeypatch.setenv('AWS_S3_BUCKET', 'private-backup')
    Producer(store).upload({'data': {'clip_id': clip}}, store.settings())
    assert calls == [clip]
    assert store.get('clips', clip)['state'] == 'ready'
    assert store.get('clips', clip)['storage_provider'] == 'ghl_media'
    assert [j['kind'] for j in store.list('jobs')] == ['backup']
