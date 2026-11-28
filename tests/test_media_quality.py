import subprocess

import pytest

from automation.media import validate_media, caption_words, validate_captions


@pytest.fixture
def video(tmp_path):
    path = tmp_path / 'video.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=360x640:rate=15',
                    '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '2', '-c:v', 'libx264',
                    '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', str(path)], check=True)
    return path


def test_quality_accepts_decodable_vertical_video_with_audio(video):
    result = validate_media(video, min_duration=1, max_duration=3, min_width=360)
    assert result['passed']
    assert result['audio']
    assert result['sha256']


def test_quality_rejects_corruption_and_wrong_duration(video, tmp_path):
    assert 'duration' in validate_media(video)['reasons']
    corrupt = tmp_path / 'bad.mp4'
    corrupt.write_bytes(b'invalid')
    assert 'unreadable' in validate_media(corrupt)['reasons']


def test_captions_use_relative_timestamps_and_exclude_cut_words():
    transcript = {'segments': [{'words': [{'word': 'before', 'start': 1, 'end': 2},
                                         {'word': 'hello', 'start': 10, 'end': 10.5},
                                         {'word': 'world', 'start': 10.6, 'end': 11}]}]}
    assert caption_words(transcript, 10, 11) == [
        {'text': 'hello', 'startMs': 0, 'endMs': 500},
        {'text': 'world', 'startMs': 600, 'endMs': 1000}]


def test_caption_readability_rejects_offscreen_and_oversized_words():
    assert validate_captions([{'text': 'Hello', 'startMs': 0, 'endMs': 500}])['passed']
    assert not validate_captions([{'text': 'a' * 200, 'startMs': 0, 'endMs': 500}])['passed']
    assert not validate_captions([{'text': 'Hello', 'startMs': 0, 'endMs': 500}], y=0.99)['passed']
