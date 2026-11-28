import pytest

from automation.discovery import parse_feed, ranking_score


def test_feed_only_returns_video_enclosures_and_tracks_attribution():
    entries = parse_feed('''<rss><channel><item><title>AI business</title><link>https://example.com/episode</link>
        <pubDate>Fri, 27 Nov 2026 12:00:00 GMT</pubDate>
        <enclosure url="https://example.com/episode.mp4" type="video/mp4"/></item>
        <item><title>audio</title><enclosure url="https://example.com/episode.mp3" type="audio/mpeg"/></item>
        </channel></rss>''')
    assert len(entries) == 1
    assert entries[0]['url'] == 'https://example.com/episode.mp4'
    assert entries[0]['published_at'] == '2026-11-27T12:00:00+00:00'


def test_feedback_requires_sufficient_samples():
    assert ranking_score(80, [1000000] * 2, 100) == 80
    assert 80 < ranking_score(80, [1000] * 10, 100) <= 90


def test_feed_rejects_entities():
    with pytest.raises(ValueError):
        parse_feed('<!DOCTYPE x [<!ENTITY test "unsafe">]><rss/>')
