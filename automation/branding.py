"""Per-source logo watermarks burned into automated clips.

Uploaded images are decoded and re-encoded as PNG with Pillow, so whatever the
browser sent (PNG, JPEG, WebP) is stored as a plain raster image the renderer
can load. SVG is refused: it can carry scripts and external references.
"""
import base64
import binascii
import hashlib
import io
import math
import os
from pathlib import Path

from PIL import Image, UnidentifiedImageError

POSITIONS = ('center', 'top-left', 'top-center', 'top-right', 'middle-left', 'middle-right',
             'bottom-left', 'bottom-center', 'bottom-right')
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
ALLOWED_FORMATS = {'PNG', 'JPEG', 'WEBP'}
LOGO_DIR = '_brand'


def output_dir():
    return Path(os.getenv('OPENSHORTS_OUTPUT_DIR', 'output')).resolve()


def validate_placement(position, size, opacity):
    if position not in POSITIONS:
        raise ValueError('Unknown logo position')
    for name, value, low, high in (('size', size, 0.05, 0.6), ('opacity', opacity, 0.1, 1.0)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f'Logo {name} must be between {low} and {high}')


def decode_image(data_url):
    """Turn a browser data URL (or bare base64) into normalized PNG bytes."""
    if not isinstance(data_url, str) or not data_url:
        raise ValueError('Logo image is required')
    payload = data_url.split(',', 1)[1] if data_url.startswith('data:') else data_url
    if len(payload) > MAX_UPLOAD_BYTES * 4 // 3 + 4:
        raise ValueError('Logo image must be 5 MB or smaller')
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError('Logo image is not valid base64') from None
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError('Logo image must be 5 MB or smaller')
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise ValueError('Logo must be a PNG, JPEG or WebP image')
            if probe.width * probe.height > MAX_PIXELS:
                raise ValueError('Logo image is too large (max 4096 x 4096)')
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            converted = image.convert('RGBA')
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError('Logo must be a PNG, JPEG or WebP image') from None
    buffer = io.BytesIO()
    converted.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


def save_logo(store, source_id, image=None, position='center', size=0.25, opacity=0.8):
    """Store (or re-place) a source's logo. Without image, only placement changes."""
    source = store.get('sources', source_id)
    if not source:
        raise LookupError('Source not found')
    validate_placement(position, size, opacity)
    fields = {'logo_position': position, 'logo_size': float(size), 'logo_opacity': float(opacity)}
    old = source.get('logo_path') or ''
    if image is not None:
        png = decode_image(image)
        folder = output_dir() / LOGO_DIR
        folder.mkdir(parents=True, exist_ok=True)
        # The content hash in the name means a replaced logo gets a new URL, so no stale cache.
        target = folder / f'{source_id}-{hashlib.sha256(png).hexdigest()[:12]}.png'
        target.write_bytes(png)
        fields['logo_path'] = str(target)
    elif not old:
        raise ValueError('Upload a logo image first')
    store.update('sources', source_id, **fields)
    if image is not None and old and old != fields['logo_path']:
        _remove_file(old)
    return store.get('sources', source_id)


def remove_logo(store, source_id):
    source = store.get('sources', source_id)
    if not source:
        raise LookupError('Source not found')
    old = source.get('logo_path') or ''
    store.update('sources', source_id, logo_path='')
    if old:
        _remove_file(old)
    return store.get('sources', source_id)


def _remove_file(path):
    path = Path(path).resolve()
    if path.is_relative_to(output_dir() / LOGO_DIR) and path.is_file():
        path.unlink()


def logo_url(source):
    """The /videos/... URL for a source's logo, or None when it has none on disk."""
    path = Path(source.get('logo_path') or '')
    if not source.get('logo_path') or not path.is_file():
        return None
    path = path.resolve()
    folder = output_dir() / LOGO_DIR
    if not path.is_relative_to(folder):
        return None
    return f'/videos/{LOGO_DIR}/{path.name}'


def logo_props(source):
    """The renderer's `logo` prop for a source, or None."""
    url = logo_url(source)
    if not url:
        return None
    return {'url': url, 'position': source.get('logo_position') or 'center',
            'size': float(source.get('logo_size') or 0.25), 'opacity': float(source.get('logo_opacity') or 0.8)}
