"""Build a deterministic edit decision list for the existing Remotion composition."""
import copy
import re
from pathlib import Path
from urllib.parse import quote

from .presets import configured_presets


def select_preset(text, preferred='auto'):
    if preferred != 'auto':
        if preferred not in configured_presets():
            raise ValueError('Unknown editing preset')
        return preferred
    text = text.lower()
    # Fallback when the AI review doesn't name a preset. Terms match at the start of a word,
    # so "date" matches "dates"/"dating" but never "update".
    topics = {'technology': ('artificial intelligence', 'software', 'technology', 'coding', 'machine learning'),
              'comedy': ('hilarious', 'joke', 'laugh', 'funny', 'comedy'),
              'motivational': ('discipline', 'mindset', 'motivation', 'resilience', 'never give up'),
              'business': ('business', 'company', 'revenue', 'entrepreneur', 'startup', 'sales'),
              'gaming': ('gameplay', 'gaming', 'gamer', 'boss fight', 'speedrun', 'fortnite', 'minecraft',
                         'call of duty', 'warzone', 'valorant', 'headshot', 'clutch', 'respawn'),
              'streaming': ('stream', 'twitch', 'chat', 'subscriber', 'donation', 'raid', 'viewers'),
              'drama': ('drama', 'beef', 'exposed', 'called out', 'betrayal', 'cheated', 'lawsuit'),
              'dating': ('dating', 'date', 'girlfriend', 'boyfriend', 'crush', 'relationship', 'first kiss', 'tinder'),
              'music': ('song', 'album', 'lyrics', 'rapper', 'producer', 'concert', 'mixtape'),
              'podcasts': ('podcast', 'episode', 'our guest', 'on the show'),
              'vlogs': ('vlog', 'today we', 'day in my life', 'come with me'),
              'lifestyle': ('routine', 'skincare', 'workout', 'outfit', 'self care', 'apartment'),
              'entertainment': ('celebrity', 'movie', 'reality show', 'viral', 'red carpet', 'premiere')}
    scores = {name: sum(len(re.findall(r'\b' + re.escape(term), text)) for term in terms) for name, terms in topics.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else 'interviews'


def choose_preset(text, settings, review):
    """The preset for a clip: the fixed setting, else the AI review's pick, else keyword matching."""
    chosen = settings.get('editing_preset', 'auto')
    if chosen == 'auto' and review.get('editing_preset') in configured_presets():
        chosen = review['editing_preset']
    return select_preset(text, chosen)


def silence_cuts(words, *, fps, origin, threshold_ms=650, margin_ms=100):
    cuts = []
    for before, after in zip(words, words[1:]):
        if after['startMs'] - before['endMs'] > threshold_ms:
            start = origin + round((before['endMs'] + margin_ms) * fps / 1000)
            end = origin + round((after['startMs'] - margin_ms) * fps / 1000)
            if end > start:
                cuts.append({'startFrame': start, 'endFrame': end})
    return cuts


def remap_words(words, cuts, *, fps, origin):
    def mapped(ms):
        frame = origin + round(ms * fps / 1000)
        removed = sum(max(0, min(frame, cut['endFrame']) - cut['startFrame']) for cut in cuts)
        return round((frame - origin - removed) * 1000 / fps)
    return [{**word, 'startMs': mapped(word['startMs']), 'endMs': mapped(word['endMs'])} for word in words]


def timeline_clips(framing, cuts):
    original = framing.get('clips')
    if not original:
        original = [{**s, 'sourceStart': max(framing['clipInFrame'], s['startFrame']),
                     'sourceEnd': min(framing['clipOutFrame'], s['endFrame'])}
                    for s in framing.get('segments', [])]
    result = []
    for item in original:
        ranges = [(item['sourceStart'], item['sourceEnd'])]
        for cut in sorted(cuts, key=lambda c: c['startFrame']):
            remaining = []
            for start, end in ranges:
                if cut['endFrame'] <= start or cut['startFrame'] >= end:
                    remaining.append((start, end))
                else:
                    if start < cut['startFrame']:
                        remaining.append((start, cut['startFrame']))
                    if cut['endFrame'] < end:
                        remaining.append((cut['endFrame'], end))
            ranges = remaining
        for index, (start, end) in enumerate(ranges):
            if end > start:
                result.append({**{k: v for k, v in item.items() if k not in {'startFrame', 'endFrame'}},
                    'id': str(item.get('id', 'clip')) + f'-keep-{index}', 'sourceStart': start, 'sourceEnd': end})
    return result


def timeline_words(words, clips, *, fps, origin):
    result = []
    cursor = 0
    for clip in clips:
        start, end = clip['sourceStart'], clip['sourceEnd']
        for word in words:
            a = origin + round(word['startMs'] * fps / 1000)
            b = origin + round(word['endMs'] * fps / 1000)
            if start <= (a + b) / 2 < end:
                result.append({**word, 'startMs': round((cursor + max(start, a) - start) / fps * 1000),
                               'endMs': round((cursor + min(end, b) - start) / fps * 1000)})
        cursor += end - start
    return result


def asset_url(asset):
    path = Path(asset['path']).resolve()
    output = Path('output').resolve()
    if not path.is_relative_to(output):
        raise ValueError('Licensed render assets must be copied into output/assets')
    return '/videos/' + quote(path.relative_to(output).as_posix(), safe='/')


def build_plan(framing, words, review, settings, *, assets=()):
    text = ' '.join(word['text'] for word in words)
    name = choose_preset(text, settings, review)
    preset = configured_presets(settings.get('editing_presets'))[name]
    framing = copy.deepcopy(framing)
    fps = float(framing['source']['fps'])
    origin = framing.get('captionsOriginFrame', framing.get('clipInFrame', 0))
    clip_in, clip_out = framing['clipInFrame'], framing['clipOutFrame']
    new_cuts = silence_cuts(words, fps=fps, origin=origin, threshold_ms=preset['pause_ms']) if settings.get('remove_silence', True) else []
    existing_cuts = list(framing.get('cuts', []))
    # Never let cleanup push a legitimate source clip below the configured duration minimum.
    cuts = existing_cuts + new_cuts
    clips = timeline_clips(framing, cuts)
    while new_cuts and sum(c['sourceEnd'] - c['sourceStart'] for c in clips) / fps < settings.get('min_duration', 20):
        new_cuts.pop()
        cuts = existing_cuts + new_cuts
        clips = timeline_clips(framing, cuts)
    framing['cuts'] = cuts
    framing['clips'] = clips
    framing['version'] = 3
    duration_frames = sum(c['sourceEnd'] - c['sourceStart'] for c in clips)
    mapped = timeline_words(words, clips, fps=fps, origin=origin)
    keywords = {str(k).lower().strip('.,!?') for k in review.get('keywords', []) if isinstance(k, str)}
    if not keywords:
        keywords = {w['text'].lower().strip('.,!?') for w in words if len(w['text']) >= 7}
    # Speech timestamps remain untouched for cuts, context review and ducking.
    # Keep each visual word on screen for at least two frames / 80 ms.
    hold_ms = max(80, 2000 / fps)
    limit_ms = (clip_out - origin) / fps * 1000
    captions = [{**word, 'startMs': min(word['startMs'], max(0, limit_ms - hold_ms)),
                 'endMs': min(limit_ms, max(word['endMs'], word['startMs'] + hold_ms)),
                 'highlight': bool(re.sub(r'\W', '', word['text'].lower()) in keywords)} for word in words]
    style = {'fontFamily': 'Montserrat', 'fontSize': preset['font_size'], 'fontColor': '#FFFFFF',
             'highlightColor': preset['highlight'], 'borderColor': '#000000', 'borderWidth': 3,
             'bgColor': '#000000', 'bgOpacity': 0, 'animation': 'word-highlight',
             'template': preset['template'], 'maxWords': preset['max_words']}
    subtitles = {'captions': captions, 'position': 'bottom', 'x': 0.46, 'y': 0.70, 'maxWidthPct': 0.76, 'style': style}
    framing['subtitles'] = subtitles
    seconds = duration_frames / fps
    effects = {'segments': [{'startSec': at, 'endSec': min(seconds, at + preset['zoom_interval'] / 2),
                'zoom': preset['zoom'], 'zoomCenterX': 0.5, 'zoomCenterY': 0.48,
                'brightness': 1, 'contrast': 1, 'saturate': 1}
               for at in range(0, max(1, int(seconds)), int(preset['zoom_interval']))]}
    tokens = set(re.findall(r'[a-z0-9]+', text.lower()))
    eligible = [a for a in assets if a.get('license_status') in {'owned', 'licensed', 'authorized'} and a.get('license_note')]
    used = []
    if settings.get('broll_enabled', False):
        ranked = sorted([a for a in eligible if a['kind'] == 'broll'],
                        key=lambda a: len(tokens & {str(t).lower() for t in a.get('topics', [])}), reverse=True)
        relevant = [a for a in ranked if tokens & {str(t).lower() for t in a.get('topics', [])}]
        overlays = [{'id': a['id'], 'kind': 'image' if Path(a['path']).suffix.lower() in {'.png', '.jpg', '.jpeg'} else 'video', 'url': asset_url(a), 'anchor': 'output',
               'startFrame': round((5 + i * 10) * fps), 'endFrame': min(duration_frames, round((8 + i * 10) * fps)),
               'volume': 0, 'z': 1} for i, a in enumerate(relevant[:2]) if seconds > 8 + i * 10]
        framing['overlays'] = list(framing.get('overlays', [])) + overlays
        used.extend(relevant[:len(overlays)])
    music = next((a for a in eligible if a['kind'] == 'music'), None)
    music_config = None
    has_music = bool(framing.get('music')) or any(a.get('role') == 'music' for a in framing.get('audio', []))
    if settings.get('music_enabled', False) and music and not has_music:
        music_config = {'url': asset_url(music), 'volume': settings.get('music_volume', 0.16),
                        'duckedVolume': settings.get('music_ducked_volume', 0.035),
                        'speech': [{'startMs': w['startMs'], 'endMs': w['endMs']} for w in mapped]}
        used.append(music)
    commentary = settings.get('commentary_text', '').strip()
    commentary_config = None
    if commentary and review.get('commentary_accurate') is True:
        commentary_config = {'text': commentary, 'label': 'Original commentary', 'fromSec': 3, 'untilSec': min(seconds, 12)}
    return {'preset': name, 'profile': preset, 'framing': framing, 'subtitles': subtitles, 'output_words': mapped,
            'output_captions': timeline_words(captions, clips, fps=fps, origin=origin),
            'effects': effects, 'music': music_config, 'commentary': commentary_config,
            'duration_frames': duration_frames, 'silence_removed_seconds': sum(c['endFrame'] - c['startFrame'] for c in cuts) / fps,
            'licensed_assets': [{'id': a['id'], 'license_note': a['license_note'], 'attribution': a.get('attribution', '')} for a in used]}
