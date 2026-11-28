"""GHL-hosted publishing media, with bounded, secret-safe accessibility checks."""
import hashlib
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin

import httpx

from ghl_autopilot import public_https
from .media import probe
from .storage import StorageError


def validate_delivery_file(path, expected_sha=None):
    path = Path(path)
    if not path.is_file() or path.suffix.lower() != '.mp4':
        raise StorageError('media_mp4_file_required')
    info = probe(path)
    videos = [s for s in info['streams'] if s['codec_type'] == 'video']
    audios = [s for s in info['streams'] if s['codec_type'] == 'audio']
    if (len(videos) != 1 or videos[0]['codec_name'] != 'h264' or
            videos[0].get('pix_fmt') not in {'yuv420p', 'yuvj420p'} or
            not audios or any(s['codec_name'] != 'aac' for s in audios)):
        raise StorageError('media_requires_h264_420_and_aac')
    size = path.stat().st_size
    atoms = {}
    with path.open('rb') as stream:
        while stream.tell() + 8 <= size:
            offset = stream.tell()
            header = stream.read(8)
            length = int.from_bytes(header[:4], 'big')
            kind = header[4:]
            if length == 1:
                length = int.from_bytes(stream.read(8), 'big')
            elif length == 0:
                length = size - offset
            if length < 8 or offset + length > size:
                raise StorageError('media_invalid_mp4_atom')
            atoms.setdefault(kind, offset)
            stream.seek(offset + length)
    if not {b'ftyp', b'moov', b'mdat'} <= atoms.keys() or atoms[b'moov'] > atoms[b'mdat']:
        raise StorageError('media_faststart_required')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if expected_sha and digest != expected_sha:
        raise StorageError('media_approved_file_changed')
    return {'video_codec': 'h264', 'audio_codec': 'aac', 'pixel_format': videos[0]['pix_fmt'],
            'fast_start': True, 'content_length': size, 'sha256': digest}


@contextmanager
def media_response(client, method, url, headers):
    for redirects in range(4):
        try:
            public_https(url)
        except ValueError:
            raise StorageError('media_unsafe_redirect') from None
        with client.stream(method, url, headers=headers) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                destination = response.headers.get('location')
                if not destination:
                    raise StorageError('media_invalid_redirect')
                url = urljoin(url, destination)
                continue
            yield response, redirects
            return
    raise StorageError('media_redirect_limit')


def verify_media_access(url, expected_size, *, transport=None):
    """Require unauthenticated HEAD, GET and byte-range support. Never return the URL."""
    public_https(url)
    result = {'content_length': expected_size}
    try:
        with httpx.Client(timeout=45, follow_redirects=False, transport=transport) as client:
            for name, method, headers in [('head', 'HEAD', {}), ('get', 'GET', {}),
                                          ('range', 'GET', {'Range': 'bytes=0-1023'})]:
                with media_response(client, method, url, {'Accept-Encoding': 'identity', **headers}) as (response, redirects):
                    expected_status = 206 if name == 'range' else 200
                    if response.status_code != expected_status:
                        raise StorageError(f'media_{name}_http_{response.status_code}')
                    content_type = response.headers.get('content-type', '').split(';')[0].strip().lower()
                    if content_type != 'video/mp4':
                        raise StorageError('media_content_type_mismatch')
                    length = response.headers.get('content-length')
                    count = min(1024, expected_size) if name == 'range' else expected_size
                    if length is None or not length.isdecimal() or int(length) != count:
                        raise StorageError(f'media_{name}_content_length_mismatch')
                    if name == 'range' and response.headers.get('content-range') != f'bytes 0-{count-1}/{expected_size}':
                        raise StorageError('media_content_range_mismatch')
                    if method == 'GET' and not next(response.iter_bytes(1024), b''):
                        raise StorageError('media_empty')
                    result.update({name + '_status': response.status_code, name + '_redirects': redirects})
                    result['content_type'] = content_type
        return result
    except httpx.HTTPError:
        raise StorageError('media_access_transport_error') from None


def ensure_ghl_media(store, clip_id, client):
    clip = store.get('clips', clip_id)
    if not clip or not clip['qa']['passed']:
        raise StorageError('media_quality_approval_required')
    candidate = store.get('candidates', clip['candidate_id'])
    store.authorized_source(candidate['source_id'])
    file_info = validate_delivery_file(clip['path'], clip['sha256'])
    if clip.get('storage_provider') != 'ghl_media' or not clip.get('media_file_id') or not clip.get('media_url'):
        response = client.upload(Path(clip['path']))
        url, file_id = response.get('url'), response.get('fileId')
        if not url or not file_id:
            raise StorageError('ghl_upload_missing_reference')
        public_https(url)
        # Persist the accepted upload before GET checks so transient checks never reupload.
        fields = {'storage_provider': 'ghl_media', 'storage_key': None, 'media_url': url,
                  'media_file_id': file_id, 'media_expires_at': None, 'media_checked_at': None, 'media_check': {}}
        if clip.get('storage_provider') == 's3_private':
            fields.update(backup_provider='s3_private', backup_key=clip['storage_key'])
        store.update('clips', clip_id, **fields)
        clip = store.get('clips', clip_id)
    access = verify_media_access(clip['media_url'], file_info['content_length'])
    store.update('clips', clip_id, media_checked_at=time.time(), media_check={**file_info, **access})
    return store.get('clips', clip_id)
