"""Validated editing profiles. Overrides change presentation, never source permission."""
import copy

PRESETS = {
    'business': {'pause_ms': 650, 'zoom': 1.07, 'zoom_interval': 8, 'font_size': 48, 'max_words': 3,
                 'template': 'classic-highlight', 'highlight': '#FFDD00', 'speaker_hold': 1.5},
    'comedy': {'pause_ms': 1000, 'zoom': 1.12, 'zoom_interval': 6, 'font_size': 54, 'max_words': 3,
               'template': 'classic-pop', 'highlight': '#FFDD00', 'speaker_hold': 2.0},
    'motivational': {'pause_ms': 550, 'zoom': 1.10, 'zoom_interval': 7, 'font_size': 54, 'max_words': 3,
                     'template': 'classic-karaoke', 'highlight': '#FFDD00', 'speaker_hold': 1.5},
    'technology': {'pause_ms': 600, 'zoom': 1.06, 'zoom_interval': 9, 'font_size': 46, 'max_words': 4,
                   'template': 'classic-highlight', 'highlight': '#00E5FF', 'speaker_hold': 1.5},
    'interviews': {'pause_ms': 850, 'zoom': 1.05, 'zoom_interval': 10, 'font_size': 48, 'max_words': 3,
                   'template': 'classic-highlight', 'highlight': '#FFFFFF', 'speaker_hold': 1.5},
    # Short-form creator niches. Fast punch-ins and big 2-word captions for high-energy content;
    # calmer pacing and 3-word captions where people are talking or telling a story.
    'gaming': {'pause_ms': 600, 'zoom': 1.10, 'zoom_interval': 5, 'font_size': 60, 'max_words': 2,
               'template': 'classic-pop', 'highlight': '#00FF66', 'speaker_hold': 1.5},
    'streaming': {'pause_ms': 650, 'zoom': 1.08, 'zoom_interval': 5, 'font_size': 60, 'max_words': 2,
                  'template': 'classic-karaoke', 'highlight': '#B983FF', 'speaker_hold': 1.5},
    'entertainment': {'pause_ms': 750, 'zoom': 1.10, 'zoom_interval': 6, 'font_size': 58, 'max_words': 2,
                      'template': 'classic-pop', 'highlight': '#FFDD00', 'speaker_hold': 1.5},
    'drama': {'pause_ms': 800, 'zoom': 1.10, 'zoom_interval': 6, 'font_size': 56, 'max_words': 3,
              'template': 'classic-karaoke', 'highlight': '#FF3B3B', 'speaker_hold': 2.0},
    'dating': {'pause_ms': 750, 'zoom': 1.08, 'zoom_interval': 6, 'font_size': 54, 'max_words': 3,
               'template': 'classic-karaoke', 'highlight': '#FF5FA2', 'speaker_hold': 2.0},
    'podcasts': {'pause_ms': 750, 'zoom': 1.05, 'zoom_interval': 9, 'font_size': 52, 'max_words': 3,
                 'template': 'classic-karaoke', 'highlight': '#FFDD00', 'speaker_hold': 2.0},
    'music': {'pause_ms': 1200, 'zoom': 1.06, 'zoom_interval': 8, 'font_size': 54, 'max_words': 3,
              'template': 'classic-pop', 'highlight': '#FFDD00', 'speaker_hold': 2.0},
    'vlogs': {'pause_ms': 700, 'zoom': 1.06, 'zoom_interval': 8, 'font_size': 52, 'max_words': 3,
              'template': 'classic-highlight', 'highlight': '#FFD166', 'speaker_hold': 1.5},
    'lifestyle': {'pause_ms': 700, 'zoom': 1.06, 'zoom_interval': 8, 'font_size': 50, 'max_words': 3,
                  'template': 'classic-highlight', 'highlight': '#FFB4A2', 'speaker_hold': 1.5},
}


def configured_presets(overrides=None):
    result = copy.deepcopy(PRESETS)
    for name, changes in (overrides or {}).items():
        if name not in result or not isinstance(changes, dict) or set(changes) - result[name].keys():
            raise ValueError('Unknown editing preset or field')
        for key, value in changes.items():
            bounds = {'pause_ms': (300, 2000), 'zoom': (1, 1.2), 'zoom_interval': (3, 20),
                      'font_size': (36, 64), 'max_words': (2, 5), 'speaker_hold': (1, 4)}
            if key in bounds:
                low, high = bounds[key]
                if not isinstance(value, (int, float)) or not low <= value <= high:
                    raise ValueError('Editing preset value is out of range')
                if key in {'pause_ms', 'zoom_interval', 'font_size', 'max_words'} and type(value) is not int:
                    raise ValueError('Editing preset requires an integer')
            elif key == 'template' and value not in {'classic-highlight', 'classic-pop', 'classic-karaoke', 'classic-clean'}:
                raise ValueError('Unsupported automation caption template')
            elif key == 'highlight':
                import re
                if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                    raise ValueError('Invalid caption highlight color')
        result[name].update(changes)
    return result
