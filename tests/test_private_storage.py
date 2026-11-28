from datetime import datetime, timedelta, timezone

import pytest

from automation.storage import PrivateStorage, refresh_clip_url, scheduling_window
from automation.store import Store


class S3:
    uploads = []
    signs = []

    def upload_file(self, path, bucket, key, ExtraArgs):
        self.uploads.append((path, bucket, key, ExtraArgs))

    def head_object(self, **params):
        return {'ContentLength': 5}

    def generate_presigned_url(self, operation, Params, ExpiresIn, HttpMethod):
        self.signs.append((operation, Params, ExpiresIn, HttpMethod))
        return 'https://storage.example.com/clip.mp4?X-Amz-Signature=private'


def test_private_upload_uses_signed_get_and_no_public_acl(tmp_path):
    path = tmp_path / 'clip.mp4'
    path.write_bytes(b'video')
    s3 = S3()
    s3.uploads = []; s3.signs = []
    storage = PrivateStorage(s3, bucket='private', ttl=604800, now=lambda: 100)
    result = storage.upload(path, 'digest')
    assert result['media_expires_at'] == 604900
    assert result['storage_key'] == 'clips/digest.mp4'
    assert 'ACL' not in s3.uploads[0][3]
    assert s3.signs[0][0] == 'get_object'
    assert s3.signs[0][3] == 'GET'


def test_storage_rejects_expiry_longer_than_s3_sigv4_limit():
    with pytest.raises(ValueError, match='expiration'):
        PrivateStorage(S3(), bucket='private', ttl=604801)


def test_future_posts_wait_until_url_can_cover_publish_and_grace():
    now = datetime(2030, 1, 1, tzinfo=timezone.utc)
    target = now + timedelta(days=20)
    assert scheduling_window(target, now.timestamp(), ttl=604800, grace=21600) > now.timestamp()
    assert scheduling_window(now + timedelta(days=1), now.timestamp(), ttl=604800, grace=21600) == now.timestamp()


def test_expired_clip_url_is_refreshed_from_persisted_object_key(tmp_path):
    store = Store(tmp_path / 'state.db')
    source = store.save_source({'name': 'Owned', 'kind': 'url', 'url': 'https://example.com/v',
                                'permission': 'owned', 'permission_note': 'Creator'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    clip = store.add_clip({'candidate_id': candidate, 'path': 'clip.mp4', 'source_start': 0, 'source_end': 30,
                'sha256': 'hash', 'title': 'Title', 'description': 'Description', 'score': 90,
                'qa': {'passed': True}, 'state': 'ready', 'media_url': 'https://example.com/expired',
                'storage_provider': 's3_private', 'storage_key': 'clips/hash.mp4', 'media_expires_at': 10})
    storage = PrivateStorage(S3(), bucket='private', now=lambda: 100)
    row = refresh_clip_url(store, clip, now=100, storage=storage)
    assert row['media_expires_at'] == 604900
    assert row['media_url'].endswith('X-Amz-Signature=private')


def test_unsigned_r2_auth_error_is_accepted_without_leaking_url(monkeypatch):
    import httpx
    from automation.storage import verify_signed_access
    client_type = httpx.Client
    methods = []
    def handler(request):
        methods.append(request.method)
        if request.url.query:
            return httpx.Response(206, content=b'video')
        return httpx.Response(400, text='<Error><Code>InvalidArgument</Code><Message>Authorization query parameters missing</Message></Error>')
    monkeypatch.setattr('automation.storage.httpx.Client', lambda **kwargs: client_type(transport=httpx.MockTransport(handler), **kwargs))
    assert verify_signed_access('https://storage.example.com/clip.mp4?signature=private')
    assert methods == ['GET', 'GET']
