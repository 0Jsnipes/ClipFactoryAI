import pytest

from automation.editing import select_preset, silence_cuts, remap_words, build_plan
from automation.editing import timeline_words


def test_content_presets_select_business_comedy_and_tech():
    assert select_preset('We built a company and grew our revenue') == 'business'
    assert select_preset('This hilarious joke made everyone laugh') == 'comedy'
    assert select_preset('A new artificial intelligence software model') == 'technology'


@pytest.mark.parametrize('text, expected', [
    ('That clutch headshot in Fortnite was insane', 'gaming'),
    ('Chat went crazy when the raid hit the stream', 'streaming'),
    ('He got exposed and the beef is real', 'drama'),
    ('My first date with my crush was awkward', 'dating'),
    ('We dropped the song from the new album', 'music'),
    ('Welcome back to the podcast, our guest today', 'podcasts'),
    ('Today we are going to the beach, come with me', 'vlogs'),
    ('My morning skincare routine and workout', 'lifestyle'),
    ('The celebrity premiere on the red carpet went viral', 'entertainment'),
    ('Nothing special was said here', 'interviews'),
])
def test_niche_presets_selected_from_speech(text, expected):
    assert select_preset(text) == expected


def test_keywords_match_word_starts_only():
    # "update" must not count as "date"; "dates" still does.
    assert select_preset('Quick update on the software') == 'technology'
    assert select_preset('Two dates this week, both great') == 'dating'


def test_ai_review_can_pick_any_niche_preset_and_overrides_still_apply():
    from automation.editing import choose_preset
    from automation.presets import PRESETS, configured_presets
    for name in PRESETS:
        assert choose_preset('plain words', {'editing_preset': 'auto'}, {'editing_preset': name}) == name
    assert choose_preset('plain words', {'editing_preset': 'drama'}, {'editing_preset': 'gaming'}) == 'drama'
    assert choose_preset('plain words', {'editing_preset': 'auto'}, {'editing_preset': 'not-a-preset'}) == 'interviews'
    custom = configured_presets({'gaming': {'highlight': '#123456', 'font_size': 62}})
    assert custom['gaming']['highlight'] == '#123456' and custom['streaming'] == PRESETS['streaming']


def test_every_niche_preset_passes_caption_readability():
    from automation.media import validate_captions
    from automation.presets import PRESETS, configured_presets
    configured_presets({name: dict(values) for name, values in PRESETS.items()})  # all within allowed ranges
    words = [{'text': t, 'startMs': i * 300, 'endMs': i * 300 + 250}
             for i, t in enumerate('absolutely UNBELIEVABLE headshot!!! speedrunning championship collaboration'.split())]
    for name, preset in PRESETS.items():
        assert validate_captions(words, font_size=preset['font_size'], max_words=preset['max_words'])['reasons'] == [], name


def test_silence_cuts_preserve_words_and_remap_exact_source_frames():
    words = [{'text': 'Hello', 'startMs': 0, 'endMs': 500},
             {'text': 'world', 'startMs': 2000, 'endMs': 2500}]
    cuts = silence_cuts(words, fps=30, origin=90, threshold_ms=500, margin_ms=100)
    assert cuts == [{'startFrame': 108, 'endFrame': 147}]
    mapped = remap_words(words, cuts, fps=30, origin=90)
    assert mapped[0]['startMs'] == 0
    assert mapped[1]['startMs'] == 700
    assert mapped[1]['endMs'] == 1200


def test_plan_adds_zoom_keywords_and_keeps_unlicensed_assets_out():
    framing = {'version': 2, 'source': {'file': 'source.mp4', 'fps': 30, 'width': 1280, 'height': 720, 'durationFrames': 1200},
               'clipInFrame': 90, 'clipOutFrame': 990, 'captionsOriginFrame': 90, 'cuts': [], 'faceTracks': [],
               'segments': [{'id': 'one', 'startFrame': 90, 'endFrame': 990, 'layout': 'fit',
                             'trackedFaceIds': [], 'cameraKeyframes': [], 'manualCrop': None}]}
    words = [{'text': 'Business', 'startMs': 0, 'endMs': 700}, {'text': 'revenue', 'startMs': 800, 'endMs': 1500}]
    review = {'title': 'Build a business', 'keywords': ['revenue'], 'editing_preset': 'business'}
    plan = build_plan(framing, words, review, {'editing_preset': 'auto', 'branding': 'Mine',
                       'editing_presets': {}, 'music_enabled': True, 'broll_enabled': True},
                       assets=[{'kind': 'broll', 'license_status': 'pending', 'topics': ['business'], 'path': 'unlicensed.mp4'}])
    assert plan['preset'] == 'business'
    assert plan['effects']['segments']
    assert plan['subtitles']['captions'][1]['highlight'] is True
    assert not plan['framing'].get('overlays')
    assert plan['duration_frames'] == 900


def test_short_visual_caption_holds_without_changing_speech_timestamps():
    framing = {'version': 2, 'source': {'fps': 30}, 'clipInFrame': 0, 'clipOutFrame': 900,
               'segments': [{'id': 'base', 'startFrame': 0, 'endFrame': 900}]}
    words = [{'text': 'the', 'startMs': 1000, 'endMs': 1030}]
    plan = build_plan(framing, words, {'title': 'Test'}, {'remove_silence': False})
    assert plan['output_words'][0]['endMs'] == 1033
    assert plan['output_captions'][0]['endMs'] - plan['output_captions'][0]['startMs'] >= 66
    assert words[0]['endMs'] == 1030


def test_reordered_user_edits_keep_caption_and_audio_coordinates_synchronized():
    words = [{'text': 'first', 'startMs': 0, 'endMs': 500}, {'text': 'second', 'startMs': 2000, 'endMs': 2500}]
    clips = [{'sourceStart': 60, 'sourceEnd': 90}, {'sourceStart': 0, 'sourceEnd': 30}]
    mapped = timeline_words(words, clips, fps=30, origin=0)
    assert [w['text'] for w in mapped] == ['second', 'first']
    assert [w['startMs'] for w in mapped] == [0, 1000]
