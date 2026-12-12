import pytest

from automation.discovery import parse_feed, ranking_score
from automation.discovery import canonical_url, engagement_adjustment


def test_feed_only_returns_video_enclosures_and_tracks_attribution():
    entries = parse_feed('''<rss><channel><item><title>AI business</title><link>https://example.com/episode</link>
        <pubDate>Fri, 27 Nov 2026 12:00:00 GMT</pubDate>
        <enclosure url="https://example.com/episode.mp4" type="video/mp4"/></item>
        <item><title>audio</title><enclosure url="https://example.com/episode.mp3" type="audio/mpeg"/></item>
        </channel></rss>''')
    assert len(entries) == 1
    assert entries[0]['url'] == 'https://example.com/episode.mp4'
    assert entries[0]['published_at'] == '2026-11-27T12:00:00+00:00'


def test_youtube_channel_feed_is_parsed_as_feed_not_sent_to_ytdlp(monkeypatch):
    import httpx
    from automation import discovery
    atom = '''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
        <entry><yt:videoId>p3fzPL49-rk</yt:videoId><title>Talk</title><published>2026-12-01T00:00:00+00:00</published></entry>
        </feed>'''
    monkeypatch.setattr(discovery, 'public_https', lambda url: url)
    monkeypatch.setattr(discovery.subprocess, 'run', lambda *a, **k: pytest.fail('yt-dlp must not be used for feeds'))
    monkeypatch.setattr(httpx.Client, 'get', lambda self, url: httpx.Response(200, text=atom, request=httpx.Request('GET', url)))
    entries = discovery.discover({'kind': 'youtube', 'creator': '',
                                  'url': 'https://www.youtube.com/feeds/videos.xml?channel_id=UCAuUUnT6oDeKwE6v1NGQxug'})
    assert [e['url'] for e in entries] == ['https://www.youtube.com/watch?v=p3fzPL49-rk']


def test_feedback_requires_sufficient_samples():
    assert ranking_score(80, [1000000] * 2, 100) == 80
    assert 80 < ranking_score(80, [1000] * 10, 100) <= 90


def test_feed_rejects_entities():
    with pytest.raises(ValueError):
        parse_feed('<!DOCTYPE x [<!ENTITY test "unsafe">]><rss/>')


def test_youtube_aliases_and_tracking_parameters_share_one_identity():
    expected = 'https://www.youtube.com/watch?v=p3fzPL49-rk'
    assert canonical_url('https://youtu.be/p3fzPL49-rk?si=tracking') == expected
    assert canonical_url('https://m.youtube.com/watch?v=p3fzPL49-rk&t=30&utm_source=feed') == expected
    assert canonical_url('https://www.youtube.com/shorts/p3fzPL49-rk') == expected


def test_engagement_unknown_does_not_become_a_zero_performance_penalty():
    assert engagement_adjustment({}) == 0
    assert 0 < engagement_adjustment({'views': 100000, 'likes': 3000}) <= 5
