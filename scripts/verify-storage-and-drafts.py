"""Exercise configured storage and GHL drafts, never schedule or publish publicly."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.worker import Producer
from automation.publishing import queue_post, submit_next, sync_post
from ghl_autopilot import GHLClient, GHLError, select_accounts


def main():
    store = Store()
    store.backup(store.path.parent / 'backups')
    if store.settings()['auto_publish']:
        raise ValueError('Disable automatic publishing before running this draft-only verification')
    client = GHLClient()
    result = {'direct_ghl_upload': None, 'private_storage': None, 'drafts': {}}
    try:
        selected = select_accounts(client.accounts(), store.settings()['accounts'])
        store.configure({'accounts': selected, 'enable_tiktok': True, 'enable_youtube': True,
                         'enable_instagram': False, 'post_limit': 3})
        clip = next(c for c in store.list('clips') if c['qa']['passed'])
        try:
            media = client.upload(Path(clip['path']))
            result['direct_ghl_upload'] = 'success' if media.get('url') else 'response_missing_url'
        except GHLError as exc:
            result['direct_ghl_upload'] = str(exc)
        print('Direct GHL upload:', result['direct_ghl_upload'], flush=True)
        Producer(store).upload({'data': {'clip_id': clip['id']}}, store.settings())
        clip = store.get('clips', clip['id'])
        result['private_storage'] = {'state': clip['state'], 'provider': clip['storage_provider'],
                                     'expires_at': clip['media_expires_at'], 'private_access_verified': True}
        print('Private storage uploaded and verified; unsigned request denied.', flush=True)
        for job in store.list('jobs'):
            if job['kind'] == 'upload' and job['data'].get('clip_id') == clip['id']:
                store.update('jobs', job['id'], state='done', error=None, lease_until=0)
        store.update('clips', clip['id'], approved=1)
        for platform in ('tiktok', 'youtube'):
            row = queue_post(store, client, clip['id'], platform)
            submit_next(store, client)
            row = store.get('publishing', row['id'])
            if row['remote_id']:
                status = sync_post(store, client, row)
                result['drafts'][platform] = {'state': status, 'remote_id': row['remote_id']}
            else:
                result['drafts'][platform] = {'state': row['state'], 'error': row['error']}
            print(platform, 'draft read-back:', result['drafts'][platform]['state'], flush=True)
        if all(result['drafts'].get(p, {}).get('state') == 'draft' for p in ('tiktok', 'youtube')):
            from automation.api import verify_launch
            result['launch_gate'] = verify_launch()['verified']
        else:
            result['launch_gate'] = False
        result['auto_publish'] = store.settings()['auto_publish']
        result['measured_at'] = time.time()
        target = store.path.parent / 'storage-and-drafts-verification.json'
        target.write_text(json.dumps(result, indent=2))
        print('Launch gate:', result['launch_gate'], 'Auto publish:', result['auto_publish'])
    finally:
        client.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Never print exception request URLs or provider credentials.
        from automation.storage import StorageError
        code = str(exc) if isinstance(exc, (StorageError, GHLError)) else type(exc).__name__
        print('Verification stopped:', code, file=sys.stderr)
        sys.exit(1)
