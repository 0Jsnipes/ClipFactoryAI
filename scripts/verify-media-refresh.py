"""Verify renewed private media on the retained GHL drafts, never schedule."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.storage import refresh_clip_url, verify_signed_access
from automation.publishing import queue_post, submit_next, sync_post
from ghl_autopilot import GHLClient


def main():
    store = Store()
    if store.settings()['auto_publish']:
        raise RuntimeError('Draft-only verification requires automatic publishing disabled')
    rows = [p for p in store.list('publishing') if p['state'] == 'draft']
    results = []
    client = GHLClient()
    try:
        for clip_id in {p['clip_id'] for p in rows}:
            clip = refresh_clip_url(store, clip_id, force=True)
            verify_signed_access(clip['media_url'])
            for row in [p for p in rows if p['clip_id'] == clip_id]:
                queued = queue_post(store, client, clip_id, row['platform'])
                assert queued['id'] == row['id']
                submit_next(store, client)
                saved = store.get('publishing', row['id'])
                assert saved['remote_id'] == row['remote_id']
                assert sync_post(store, client, saved) == 'draft'
                results.append({'platform': row['platform'], 'same_remote_id': True, 'state': 'draft'})
    finally:
        client.close()
    Path('data/media-refresh-verification.json').write_text(json.dumps(results, indent=2))
    print(json.dumps(results))


if __name__ == '__main__':
    main()
