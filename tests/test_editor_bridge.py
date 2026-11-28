import json

from automation.editor_bridge import write_editor_snapshot


def test_automatic_project_opens_through_existing_editor_contract(tmp_path):
    metadata = tmp_path / 'video_metadata.json'
    metadata.write_text(json.dumps({'shorts': [{'start': 10, 'end': 40}], 'cost_analysis': None}))
    write_editor_snapshot(metadata)
    snapshot = json.loads((tmp_path / 'result.json').read_text())
    clip = snapshot['result']['clips'][0]
    assert clip['source_url'].endswith('/video_clip_1_source.mp4')
    assert clip['framing_url'].endswith('/video_clip_1.framing.json')
    assert snapshot['status'] == 'completed'
