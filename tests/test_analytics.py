from automation.analytics import sync_analytics
from automation.store import Store


def test_aggregate_impressions_are_not_mislabeled_as_video_views(tmp_path):
    store = Store(tmp_path / 'state.db')
    store.configure({'accounts': {'youtube': 'account'}})
    class Client:
        def accounts(self):
            return [{'id': 'account', 'platform': 'youtube', 'profile_id': 'profile'}]
        def statistics(self, profiles, platforms):
            assert profiles == ['profile']
            assert platforms == ['youtube']
            return {'results': {'totals': {'impressions': 123, 'likes': 4}, 'secret': 'not-stored'}}
    rows = sync_analytics(store, Client())
    assert rows[0]['data']['totals']['impressions'] == 123
    assert 'views' not in rows[0]['data']['totals']
    assert 'secret' not in rows[0]['data']


def test_missing_profile_id_leaves_analytics_unavailable(tmp_path):
    store = Store(tmp_path / 'state.db')
    class Client:
        def accounts(self):
            return [{'id': 'account', 'platform': 'youtube', 'profile_id': None}]
    assert sync_analytics(store, Client()) == []
