"""Decode-based media QA and caption assembly, independent of the AI provider."""
import hashlib
import json
import re
import subprocess
from pathlib import Path


def caption_words(transcript, start, end):
    words = transcript.get('words') or [w for s in transcript.get('segments', []) for w in s.get('words', [])]
    return [{'text': w.get('word', w.get('text', '')).strip(),
             'startMs': round((w['start'] - start) * 1000), 'endMs': round((w['end'] - start) * 1000)}
            for w in words if w['start'] >= start and w['end'] <= end and w['end'] > w['start']]


def probe(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
                            capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise ValueError('unreadable')
    return json.loads(result.stdout)


def validate_captions(words, *, width=1080, height=1920, font_size=48, x=0.46, y=0.70, max_width=0.76, max_words=3):
    from PIL import ImageFont
    font_path = Path('remotion/public/fonts/Montserrat-Variable.ttf')
    font = ImageFont.truetype(str(font_path), font_size) if font_path.exists() else ImageFont.load_default(size=font_size)
    reasons = []
    if not words:
        reasons.append('captions_missing')
    if x - max_width / 2 < 0.05 or x + max_width / 2 > 0.90 or not 0.10 <= y <= 0.80:
        reasons.append('captions_outside_safe_area')
    for offset in range(0, len(words), max_words):
        block = [str(word['text']) for word in words[offset:offset+max_words]]
        lines, line = 1, ''
        too_wide = False
        for word in block:
            box = font.getbbox(word)
            if box[2] - box[0] > width * max_width:
                too_wide = True
            candidate = (line + ' ' + word).strip()
            box = font.getbbox(candidate)
            if box[2] - box[0] > width * max_width:
                lines += 1; line = word
            else:
                line = candidate
        if too_wide or lines > 2:
            reasons.append('caption_block_too_wide')
            break
    if any(w['endMs'] - w['startMs'] < 40 or w['startMs'] < 0 for w in words):
        reasons.append('caption_timing_unreadable')
    return {'passed': not reasons, 'reasons': reasons, 'font_size': font_size,
            'safe_area': {'x': x, 'y': y, 'max_width': max_width}, 'method': 'font_metrics_and_timestamps'}


def validate_media(path, *, min_duration=20, max_duration=60, min_width=720,
                   max_black_ratio=0.1, max_silence_ratio=0.3):
    result = {'passed': False, 'reasons': [], 'audio': False, 'sha256': None}
    try:
        info = probe(path)
        videos = [s for s in info['streams'] if s['codec_type'] == 'video']
        if not videos:
            raise ValueError('unreadable')
        video = videos[0]
        result['audio'] = any(s['codec_type'] == 'audio' for s in info['streams'])
        duration = float(info['format']['duration'])
        width, height = video['width'], video['height']
        result.update(duration=duration, width=width, height=height)
        if Path(path).stat().st_size > 500 * 1024 * 1024:
            result['reasons'].append('platform_media_size_limit')
        if not min_duration - 0.1 <= duration <= max_duration + 0.1:
            result['reasons'].append('duration')
        if width < min_width or height < min_width * 16 / 9 or abs(width / height - 9 / 16) > 0.01:
            result['reasons'].append('resolution_or_aspect')
        if not result['audio']:
            result['reasons'].append('missing_audio')
        command = ['ffmpeg', '-hide_banner', '-nostdin', '-v', 'info', '-xerror', '-i', str(path),
                   '-vf', 'blackdetect=d=0.1:pix_th=0.10']
        if result['audio']:
            command += ['-af', 'silencedetect=noise=-40dB:d=0.5']
        command += ['-f', 'null', '-']
        decoded = subprocess.run(command, capture_output=True, text=True, timeout=300)
        if decoded.returncode:
            result['reasons'].append('decode_error')
        black = sum(float(v) for v in re.findall(r'black_duration:([\d.]+)', decoded.stderr))
        silence = sum(float(v) for v in re.findall(r'silence_duration: ([\d.]+)', decoded.stderr))
        result.update(black_ratio=black / max(duration, 0.001), silence_ratio=silence / max(duration, 0.001))
        if result['black_ratio'] > max_black_ratio:
            result['reasons'].append('black_frames')
        if result['silence_ratio'] > max_silence_ratio:
            result['reasons'].append('excessive_silence')
        digest = hashlib.sha256()
        with Path(path).open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        result['sha256'] = digest.hexdigest()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        result['reasons'].append('unreadable')
    result['passed'] = not result['reasons']
    return result
