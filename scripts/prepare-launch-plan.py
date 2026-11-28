"""Prepare three QA-passed clips as GHL drafts and a reviewable launch schedule.

This script never enables auto-publishing or submits scheduled/public posts.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.publishing import queue_post, submit_next, sync_post
from ghl_autopilot import GHLClient, select_accounts


def main():
    store = Store()
    settings = store.settings()
    if settings['auto_publish'] or not settings['e2e_verified']:
        raise RuntimeError('Verified draft-only launch preparation required')
    clips = sorted([c for c in store.list('clips') if c['state'] == 'ready' and c['qa']['passed']],
                   key=lambda c: c['score'], reverse=True)[:3]
    if len(clips) != 3:
        raise RuntimeError('Three uploaded QA-passed clips are required')
    now = datetime.now(ZoneInfo('America/New_York'))
    day = now.replace(hour=10, minute=0, second=0, microsecond=0)
    if day < now + timedelta(minutes=15):
        day += timedelta(days=1)
    plan = {'public_publishing_authorized': False, 'auto_publish': False, 'timezone': 'America/New_York',
            'daily_clips_per_platform': 3, 'platforms': ['tiktok', 'youtube'], 'instagram_enabled': False,
            'clips': []}
    client = GHLClient()
    try:
        accounts = client.accounts()
        assert select_accounts(accounts, settings['accounts']) == settings['accounts']
        plan['accounts'] = {p: next(a['name'] for a in accounts if a['id'] == aid)
                            for p, aid in settings['accounts'].items()}
        for index, clip in enumerate(clips):
            store.update('clips', clip['id'], approved=1)
            drafts = {}
            for platform in ('tiktok', 'youtube'):
                row = queue_post(store, client, clip['id'], platform)
                submit_next(store, client)
                row = store.get('publishing', row['id'])
                if not row['remote_id'] or sync_post(store, client, row) != 'draft':
                    raise RuntimeError('GHL draft read-back required')
                drafts[platform] = {'remote_id': row['remote_id'], 'state': 'draft'}
            plan['clips'].append({'id': clip['id'], 'title': clip['title'], 'duration': clip['qa']['duration'],
                'preview': 'http://localhost:8000/videos/' + Path(clip['path']).resolve().relative_to(Path('output').resolve()).as_posix(),
                'proposed_schedule': (day + timedelta(minutes=200 * index)).isoformat(), 'drafts': drafts})
    finally:
        client.close()
    Path('data/launch-plan.json').write_text(json.dumps(plan, indent=2))
    print(json.dumps(plan, indent=2))


if __name__ == '__main__':
    main()
