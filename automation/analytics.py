import json
import time

from .store import ident


def sync_analytics(store, client):
    selected = store.settings()['accounts']
    for account in client.accounts():
        platform = account['platform']
        if selected.get(platform) != account['id'] or not account.get('profile_id'):
            continue
        response = client.statistics([account['profile_id']], [platform])
        data = response.get('results', {})
        # Keep documented aggregate fields only. Impressions are not video views.
        safe = {key: data.get(key) for key in ('dayRange', 'totals', 'breakdowns', 'platformTotals', 'postPerformance')}
        with store.connect() as db:
            db.execute('INSERT INTO account_analytics VALUES (?,?,?,?,?) ON CONFLICT(profile_id,platform) '
                       'DO UPDATE SET data=excluded.data,measured_at=excluded.measured_at',
                       (ident(), account['profile_id'], platform, json.dumps(safe), time.time()))
    return store.list('account_analytics')


def source_feedback(store, source_id):
    """Use only actual per-publication video views; aggregate impressions cannot be attributed."""
    with store.connect() as db:
        rows = db.execute('SELECT m.views,c.source_id FROM metrics m JOIN publishing p ON p.id=m.publishing_id '
            'JOIN clips cl ON cl.id=p.clip_id JOIN candidates c ON c.id=cl.candidate_id '
            'WHERE m.views IS NOT NULL AND m.measured_at=(SELECT MAX(m2.measured_at) FROM metrics m2 '
            'WHERE m2.publishing_id=m.publishing_id)').fetchall()
    all_views = [r['views'] for r in rows]
    source_views = [r['views'] for r in rows if r['source_id'] == source_id]
    return source_views, (sum(all_views) / len(all_views) if all_views else 0)
