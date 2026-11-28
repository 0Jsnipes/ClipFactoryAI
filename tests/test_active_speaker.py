from automation.speakers import SpeakerSelector, apply_speaker_turns


def test_switch_requires_sustained_activity_and_hold_time():
    selector = SpeakerSelector(hold_frames=30, confirm_samples=2)
    assert selector.update(0, {1: 10, 2: 0}) is None
    assert selector.update(6, {1: 10, 2: 0}) == 1
    assert selector.update(12, {1: 0, 2: 20}) == 1
    assert selector.update(18, {1: 0, 2: 20}) == 1
    assert selector.update(40, {1: 0, 2: 20}) == 2


def test_turns_split_existing_segments_without_inventing_faces():
    framing = {'segments': [{'id': 'scene', 'startFrame': 0, 'endFrame': 90, 'layout': 'split',
                             'trackedFaceIds': [1, 2], 'cameraKeyframes': [], 'manualCrop': None}],
               'faceTracks': [{'id': 1, 'samples': []}, {'id': 2, 'samples': []}]}
    updated = apply_speaker_turns(framing, [{'startFrame': 0, 'endFrame': 45, 'face_id': 1},
                                            {'startFrame': 45, 'endFrame': 90, 'face_id': 2}])
    assert [s['trackedFaceIds'] for s in updated['segments']] == [[1], [2]]
    assert all(s['layout'] == 'fill' for s in updated['segments'])
