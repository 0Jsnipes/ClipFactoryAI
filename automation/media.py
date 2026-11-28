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
