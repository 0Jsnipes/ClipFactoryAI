"""Apply the reviewed launch plan after explicit user authorization.

Never use this to infer consent. The operator must have authorization for the
specific plan and ongoing publishing before passing --authorized.
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.publishing import queue_post, submit_next, sync_post
from ghl_autopilot import GHLClient, select_accounts, GHLError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--authorized', action='store_true')
    args = parser.parse_args()
    if not args.authorized:
        raise RuntimeError('Explicit user authorization is required')
    plan_path = Path('data/launch-plan.json')
    plan = json.loads(plan_path.read_text())
    store = Store()
    settings = store.settings()
    if not settings['e2e_verified'] or settings['publishing_stopped']:
        raise RuntimeError('Verified active publishing configuration required')
    if settings['enable_instagram']:
        raise RuntimeError('Launch requires three per account and Instagram disabled')
    store.configure({'post_limit': 3, 'account_limits': {**settings['account_limits'],
                     **{account: 3 for account in settings['accounts'].values()}}})
    # Consent is persisted before any remote request; partial results remain reviewable.
    plan.update(public_publishing_authorized=True, authorized_at=time.time())
    plan_path.write_text(json.dumps(plan, indent=2))
    client = GHLClient()
    results = []
    try:
        accounts = client.accounts()
        if select_accounts(accounts, settings['accounts']) != settings['accounts']:
            raise RuntimeError('Account selection changed')
        for item in plan['clips']:
            clip = store.get('clips', item['id'])
            if clip['state'] != 'ready' or not clip['qa']['passed']:
                raise RuntimeError('All approved launch media must be ready and pass QA')
            target = datetime.fromisoformat(item['proposed_schedule'])
            # Preserve the exact title in the user's reviewed plan across technical rerenders.
            store.update('clips', clip['id'], title=item['title'], approved=1)
            for platform in plan['platforms']:
                row = queue_post(store, client, clip['id'], platform, target)
                if row['state'] == 'queued':
                    submit_next(store, client)
                saved = store.get('publishing', row['id'])
                if not saved['remote_id']:
                    raise RuntimeError('Remote schedule ID missing; inspect durable outbox')
                if saved['remote_id'] != item['drafts'][platform]['remote_id']:
                    raise RuntimeError('Scheduling must preserve the reviewed remote draft ID')
                status = sync_post(store, client, saved)
                if status != 'scheduled':
                    raise RuntimeError('Schedule read-back did not confirm scheduled status')
                remote = client.post(saved['remote_id'])['results']['post']
                remote_date = remote.get('scheduleDate')
                if not remote_date or abs((datetime.fromisoformat(remote_date.replace('Z', '+00:00')) - target).total_seconds()) > 1:
                    raise RuntimeError('Remote schedule time differs from approved plan')
                results.append({'clip_id': clip['id'], 'platform': platform,
                                'remote_id': saved['remote_id'], 'state': status,
                                'schedule_at': target.isoformat(), 'remote_schedule_at': remote_date})
                Path('data/launch-scheduling-results.json').write_text(json.dumps(results, indent=2))
                print(platform, item['title'], status, target.isoformat(), flush=True)
        store.configure({'auto_publish': True})
        plan.update(auto_publish=True, scheduled_posts=results)
        plan_path.write_text(json.dumps(plan, indent=2))
        print('Verified schedules:', len(results), 'Ongoing automatic publishing:', store.settings()['auto_publish'])
    finally:
        client.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        code = str(exc) if isinstance(exc, (RuntimeError, GHLError)) else type(exc).__name__
        print('Launch activation stopped:', code, file=sys.stderr)
        sys.exit(1)
