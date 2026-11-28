import json
import math
import os
import subprocess
import sys
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

import httpx

from ghl_autopilot import public_https


def parse_feed(text):
    if len(text) > 2_000_000 or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise ValueError('Unsafe or oversized feed')
    root = ElementTree.fromstring(text)
    entries = []
    for item in root.findall('.//item'):
        for enclosure in item.findall('enclosure'):
            if not enclosure.get('type', '').startswith('video/'):
                continue
            published = item.findtext('pubDate')
            try:
                published = parsedate_to_datetime(published).isoformat() if published else None
            except (TypeError, ValueError):
                published = None
            entries.append({'url': public_https(enclosure.get('url', '')), 'title': item.findtext('title', ''),
                            'published_at': published})
    ns = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015'}
    for entry in root.findall('a:entry', ns):
        video_id = entry.findtext('yt:videoId', namespaces=ns)
        if video_id:
            entries.append({'url': f'https://www.youtube.com/watch?v={video_id}',
                            'title': entry.findtext('a:title', '', ns),
                            'published_at': entry.findtext('a:published', None, ns)})
    return entries[:50]


def ranking_score(base, historical_views, global_average):
    # Small samples cannot move ranking; cap evidence-based adjustment at 10 points.
    if len(historical_views) < 10 or global_average <= 0:
        return base
    mean = sum(historical_views) / len(historical_views)
    delta = max(-10, min(10, 5 * math.log2(max(1, mean) / global_average)))
    return max(0, min(100, base + delta))


def local_path(value):
    path = Path(value).resolve()
    roots = [Path(p).resolve() for p in os.getenv('CONTENT_LOCAL_ROOTS', 'uploads').split(os.pathsep)]
    if not any(path.is_relative_to(root) for root in roots):
        raise ValueError('Local content must be under CONTENT_LOCAL_ROOTS')
    return path


def discover(source):
    if source['kind'] == 'local':
        directory = local_path(source['url'])
        return [{'url': str(p.resolve()), 'title': p.stem, 'published_at': datetime.fromtimestamp(p.stat().st_mtime).isoformat()}
                for p in sorted(directory.glob('*')) if p.suffix.lower() in {'.mp4', '.mkv', '.mov', '.webm'}][:50]
    url = public_https(source['url'])
    if source['kind'] in {'rss', 'podcast'}:
        with httpx.Client(timeout=30, follow_redirects=False) as client:
            response = client.get(url)
            response.raise_for_status()
            return parse_feed(response.text)
    if source['kind'] == 'url':
        return [{'url': url, 'title': source['name']}]
    # Only public, authorized channels. No cookies, access-control workarounds or login.
    result = subprocess.run([sys.executable, '-m', 'yt_dlp', '--flat-playlist', '--playlist-end', '30',
                             '--dump-single-json', '--skip-download', '--no-warnings', url],
                            capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise ValueError('Channel discovery failed')
    data = json.loads(result.stdout)
    return [{'url': public_https(e.get('webpage_url') or e.get('url', '')), 'title': e.get('title', ''),
             'duration': e.get('duration'), 'creator': e.get('channel') or source['creator'],
             'engagement': {'views': e.get('view_count')}} for e in data.get('entries', []) if e]
