"""Read GHL failure evidence without printing media capabilities or credentials."""
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.publishing import sync_post
from ghl_autopilot import GHLClient


def reference(url):
    p = urlsplit(url)
    query = parse_qs(p.query)
    return {'host': p.hostname, 'reference_sha256': hashlib.sha256(url.encode()).hexdigest()[:16],
            'signed': any(k.lower() in {'x-amz-signature', 'signature', 'token'} for k in query),
            'signing_time': query.get('X-Amz-Date', [None])[0],
            'expiration_seconds': query.get('X-Amz-Expires', [None])[0]}


def probe(url):
    result = {}
    with httpx.Client(timeout=45, follow_redirects=False) as client:
        for label, method, headers in [('head', 'HEAD', {}), ('get', 'GET', {}),
                                        ('range', 'GET', {'Range': 'bytes=0-1023'})]:
            try:
                with client.stream(method, url, headers=headers) as response:
                    row = {'status': response.status_code,
                           **{k: response.headers.get(k) for k in
                              ('content-type', 'content-length', 'content-range', 'accept-ranges', 'content-encoding')}}
                    if method == 'GET':
                        chunk = next(response.iter_bytes(1024), b'')
                        row['bytes_sampled'] = len(chunk)
                        if response.status_code >= 400:
                            from xml.etree import ElementTree
                            try:
                                row['storage_error_code'] = ElementTree.fromstring(chunk).findtext('Code')
                            except ElementTree.ParseError:
                                pass
                    result[label] = row
            except httpx.HTTPError:
                result[label] = {'transport_error': True}
    return result


def main():
    store = Store()
    store.backup(store.path.parent / 'backups')
    client = GHLClient()
    reports = []
    try:
        for row in store.list('publishing'):
            sync_post(store, client, row)
            row = store.get('publishing', row['id'])
            post = client.post(row['remote_id'])['results']['post']
            media = post.get('media') or []
            report = {'remote_id': row['remote_id'], 'platform': row['platform'], 'status': post.get('status'),
                      'scheduleDate': post.get('scheduleDate'), 'post_keys': sorted(post.keys()),
                      'media': [{**reference(m['url']), 'keys': sorted(m.keys()), 'type': m.get('type')}
                                for m in media if m.get('url')],
                      'platform_status_fields': {k: v for k, v in post.items()
                          if k.lower() in {'error', 'errorcode', 'errormessage', 'failuremessage', 'status'}
                          and isinstance(v, (str, int, type(None)))}}
            # Detailed account statuses may include media URLs; record shape, not arbitrary values.
            for key in ('accounts', 'accountDetails', 'postStatuses', 'postDetails'):
                value = post.get(key)
                if isinstance(value, list):
                    report[key + '_shape'] = [sorted(v.keys()) for v in value if isinstance(v, dict)]
            if post.get('status') == 'failed' and media:
                report['access'] = probe(media[0]['url'])
            reports.append(report)
            print(json.dumps(report), flush=True)
        Path('data/media-failure-diagnosis.json').write_text(json.dumps({'measured_at': time.time(), 'posts': reports}, indent=2))
    finally:
        client.close()


if __name__ == '__main__':
    main()
