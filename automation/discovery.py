import json
import math
import os
import subprocess
import sys
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree
from urllib.parse import urlsplit, urlunsplit, parse_qs, parse_qsl, urlencode
import re

import httpx

from ghl_autopilot import public_https


def canonical_url(value):
    if not str(value).startswith('https://'):
        return str(Path(value).resolve())
    public_https(value)
    parts = urlsplit(value)
    host = parts.hostname.lower()
    if host in {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'www.youtu.be'}:
        video_id = None
        if host.endswith('youtu.be'):
            video_id = parts.path.strip('/').split('/')[0]
        elif parts.path == '/watch':
            video_id = parse_qs(parts.query).get('v', [None])[0]
        elif parts.path.startswith(('/shorts/', '/embed/', '/live/')):
            video_id = parts.path.strip('/').split('/')[1]
        if video_id and re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
            return 'https://www.youtube.com/watch?v=' + video_id
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                              if not k.lower().startswith('utm_') and k.lower() not in {'fbclid', 'gclid'}))
    return urlunsplit(('https', parts.netloc.lower(), parts.path, query, ''))


def engagement_adjustment(indicators):
    views = indicators.get('views')
    if not isinstance(views, (int, float)) or views <= 0:
        return 0
    popularity = min(3, math.log10(max(1, views)) * 0.5)
    likes = indicators.get('likes')
    interaction = min(2, max(0, likes / views) * 40) if isinstance(likes, (int, float)) else 0
    return popularity + interaction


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
    # YouTube channel feeds (/feeds/videos.xml) are Atom feeds. yt-dlp resolves them to an
    # empty channel tab (or 404s), so they must be read as feeds like rss/podcast sources.
    is_youtube_feed = urlsplit(url).path == '/feeds/videos.xml'
    if source['kind'] in {'rss', 'podcast'} or (source['kind'] == 'youtube' and is_youtube_feed):
        with httpx.Client(timeout=30, follow_redirects=False) as client:
            response = client.get(url)
            response.raise_for_status()
            return parse_feed(response.text)
    if source['kind'] == 'url':
        import yt_dlp
        class Quiet:
            def debug(self, _message): pass
            def warning(self, _message): pass
            def error(self, _message): pass
        with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'logger': Quiet()}) as downloader:
            info = downloader.extract_info(url, download=False)
        if info.get('is_live') or info.get('availability') in {'private', 'premium_only', 'subscriber_only'}:
            return []
        stamp = info.get('timestamp')
        return [{'url': canonical_url(info.get('webpage_url') or url), 'title': info.get('title') or source['name'],
                 'creator': info.get('channel') or info.get('uploader'), 'duration': info.get('duration'),
                 'published_at': datetime.fromtimestamp(stamp).isoformat() if stamp else None,
                 'engagement': {'views': info.get('view_count'), 'likes': info.get('like_count'), 'comments': info.get('comment_count')}}]
    # Only public, authorized channels. No cookies, access-control workarounds or login.
    result = subprocess.run([sys.executable, '-m', 'yt_dlp', '--flat-playlist', '--playlist-end', '30',
                             '--dump-single-json', '--skip-download', '--no-warnings', url],
                            capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise ValueError('channel_not_found' if 'does not exist' in result.stderr else 'channel_discovery_failed')
    data = json.loads(result.stdout)
    return [{'url': public_https(e.get('webpage_url') or e.get('url', '')), 'title': e.get('title', ''),
             'duration': e.get('duration'), 'creator': e.get('channel') or source['creator'],
             'engagement': {'views': e.get('view_count')}} for e in data.get('entries', []) if e]
