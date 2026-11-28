import pytest

from automation.store import Store


def test_revision_requires_reapproval_and_reupload(tmp_path):
    store = Store(tmp_path / 'state.db')
    source = store.save_source({'name': 'Mine', 'kind': 'url', 'url': 'https://example.com/v',
                                'permission': 'owned', 'permission_note': 'Creator'})
    candidate = store.add_candidate(source['id'], {'url': source['url']})
    clip = store.add_clip({'candidate_id': candidate, 'path': 'old.mp4', 'source_start': 1, 'source_end': 31,
                          'sha256': 'oldhash', 'title': 'old', 'description': 'old', 'score': 90,
                          'qa': {'passed': True}, 'state': 'ready', 'approved': 1, 'media_url': 'https://example.com/old.mp4'})
    store.revise_clip(clip, {'path': 'new.mp4', 'sha256': 'newhash', 'qa': {'passed': True}})
    row = store.get('clips', clip)
    assert row['approved'] == 0
    assert row['media_url'] is None
    assert row['state'] == 'awaiting_upload'
    assert row['sha256'] == 'newhash'
