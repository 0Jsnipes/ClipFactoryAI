"""Private S3/R2 media delivery. Signed URLs are capabilities; never log them."""
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

from ghl_autopilot import public_https

MAX_TTL = 604800
PUBLISH_GRACE = 21600


def publication_grace(ttl=None):
    ttl = int(ttl if ttl is not None else os.getenv('MEDIA_URL_TTL_SECONDS', str(MAX_TTL)))
    return min(PUBLISH_GRACE, ttl // 4)


class StorageError(Exception):
    pass


class PrivateStorage:
    def __init__(self, client, *, bucket=None, ttl=None, now=time.time):
        self.client = client
        self.bucket = bucket or os.getenv('AWS_S3_BUCKET')
        self.ttl = int(ttl if ttl is not None else os.getenv('MEDIA_URL_TTL_SECONDS', str(MAX_TTL)))
        self.now = now
        if not 3600 <= self.ttl <= MAX_TTL:
            raise ValueError('Signed media URL expiration must be 3600–604800 seconds')
        if not self.bucket or self.client is None:
            raise StorageError('private_storage_not_configured')

    def sign(self, key):
        url = self.client.generate_presigned_url('get_object',
                Params={'Bucket': self.bucket, 'Key': key}, ExpiresIn=self.ttl, HttpMethod='GET')
        public_https(url)
        return {'media_url': url, 'media_expires_at': self.now() + self.ttl,
                'storage_provider': 's3_private', 'storage_key': key}

    def upload(self, path, digest):
        path = Path(path)
        key = f'clips/{digest}.mp4'
        self.client.upload_file(str(path), self.bucket, key, ExtraArgs={'ContentType': 'video/mp4'})
        head = self.client.head_object(Bucket=self.bucket, Key=key)
        if head['ContentLength'] != path.stat().st_size:
            raise StorageError('stored_media_length_mismatch')
        return self.sign(key)


def private_storage():
    from s3_uploader import get_s3_client
    return PrivateStorage(get_s3_client())


def verify_signed_access(url, *, require_private=True):
    public_https(url)
    # A GET signature cannot be verified with HEAD. Read a bounded range instead.
    try:
        with httpx.Client(timeout=45, follow_redirects=False) as client:
            with client.stream('GET', url, headers={'Range': 'bytes=0-1023'}) as response:
                if response.status_code not in (200, 206):
                    raise StorageError(f'media_get_http_{response.status_code}')
                iterator = response.iter_bytes(1024)
                if not next(iterator, b''):
                    raise StorageError('media_empty')
            if require_private:
                parts = urlsplit(url)
                unsigned = urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))
                with client.stream('GET', unsigned, headers={'Range': 'bytes=0-1'}) as response:
                    auth_required = response.status_code in (401, 403)
                    if response.status_code == 400:
                        from xml.etree import ElementTree
                        try:
                            error = ElementTree.fromstring(response.read()[:16384])
                            message = (error.findtext('Message') or '').lower()
                            auth_required = error.findtext('Code') == 'InvalidArgument' and any(
                                term in message for term in ('authorization', 'credential', 'signature'))
                        except ElementTree.ParseError:
                            pass
                    if not auth_required:
                        raise StorageError('bucket_is_not_verified_private')
        return True
    except httpx.HTTPError:
        raise StorageError('media_access_transport_error') from None


def scheduling_window(scheduled_at, now, *, ttl=MAX_TTL, grace=None):
    if scheduled_at is None:
        return now
    grace = publication_grace(ttl) if grace is None else grace
    return max(now, scheduled_at.timestamp() + grace + 600 - ttl)


def refresh_clip_url(store, clip_id, *, needed_until=None, force=False, storage=None, now=None):
    now = time.time() if now is None else now
    clip = store.get('clips', clip_id)
    if not clip:
        raise StorageError('clip_not_found')
    if clip.get('storage_provider') != 's3_private':
        return clip
    storage = storage or private_storage()
    required = max(now + publication_grace(storage.ttl), needed_until or now)
    if not force and clip.get('media_expires_at', 0) and clip['media_expires_at'] > required:
        return clip
    if required + 60 > now + storage.ttl:
        raise StorageError('schedule_outside_signed_media_window')
    media = storage.sign(clip['storage_key'])
    store.update('clips', clip_id, **media)
    return store.get('clips', clip_id)
