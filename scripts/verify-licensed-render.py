"""Render owned synthetic fixtures and measure actual B-roll and audio ducking.

Does not register fixtures as production assets or upload/publish anything.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automation.editing import build_plan


def ffmpeg(*args):
    return subprocess.check_output(['ffmpeg', '-v', 'error', '-y', *map(str, args)], stderr=subprocess.PIPE)


def main():
    root = Path('output/owned-render-verification')
    root.mkdir(exist_ok=True)
    ffmpeg('-f', 'lavfi', '-i', 'color=c=blue:s=360x640:r=24:d=10',
           '-f', 'lavfi', '-i', 'sine=frequency=220:duration=10', '-shortest',
           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', root / 'source.mp4')
    ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=1000:duration=10', root / 'music.wav')
    ffmpeg('-f', 'lavfi', '-i', 'color=c=green:s=360x640', '-frames:v', '1', root / 'broll.png')
    framing = {'version': 2, 'source': {'file': 'source.mp4', 'fps': 24, 'width': 360, 'height': 640,
               'durationFrames': 240}, 'clipInFrame': 0, 'clipOutFrame': 240, 'captionsOriginFrame': 0,
               'cuts': [], 'faceTracks': [], 'segments': [{'id': 'base', 'startFrame': 0, 'endFrame': 240,
               'layout': 'fit', 'trackedFaceIds': [], 'cameraKeyframes': [], 'manualCrop': None}]}
    assets = [{'id': kind, 'kind': kind, 'path': str(root / file), 'topics': ['business'],
               'license_status': 'owned', 'license_note': 'Generated color/tone verification fixture',
               'attribution': 'ClipFactory synthetic verification'}
              for kind, file in [('music', 'music.wav'), ('broll', 'broll.png')]]
    plan = build_plan(framing, [{'text': 'business', 'startMs': 4000, 'endMs': 6000}],
                      {'title': 'Fixture', 'keywords': ['business']},
                      {'remove_silence': False, 'broll_enabled': True, 'music_enabled': True}, assets=assets)
    props = {'videoUrl': '/videos/owned-render-verification/source.mp4',
             'sourceVideoUrl': '/videos/owned-render-verification/source.mp4', 'fps': 24,
             'width': 360, 'height': 640, 'durationInFrames': 240, 'framing': plan['framing'],
             'productionMusic': plan['music']}
    with httpx.Client(timeout=60) as client:
        response = client.post('http://renderer:3100/render', json={
            'jobId': 'owned-render-verification', 'clipIndex': 0, 'props': props})
        response.raise_for_status()
        render_id = response.json()['renderId']
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            status = client.get('http://renderer:3100/render/' + render_id).json()
            if status['status'] == 'error':
                raise RuntimeError('Synthetic licensed render failed')
            if status['status'] == 'done':
                break
            time.sleep(2)
        else:
            raise TimeoutError('Synthetic render timed out')
    output = Path('output') / status['outputUrl'].split('/output/', 1)[-1]
    def music_amplitude(at):
        data = ffmpeg('-ss', at, '-i', output, '-t', '0.4', '-vn', '-af',
                      'highpass=f=850,lowpass=f=1150', '-ac', '1', '-ar', '48000', '-f', 'f32le', 'pipe:1')
        samples = np.frombuffer(data, dtype='<f4')
        # Isolate the owned 1 kHz music tone from the separate 220 Hz source audio.
        spectrum = abs(np.fft.rfft(samples * np.hanning(len(samples))))
        frequencies = np.fft.rfftfreq(len(samples), 1 / 48000)
        return float(max(spectrum[(frequencies > 990) & (frequencies < 1010)]))
    loud, quiet = music_amplitude(1), music_amplitude(4.5)
    pixel = ffmpeg('-ss', 6, '-i', output, '-frames:v', 1, '-vf', 'scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1')
    report = {'rendered': True, 'ducked_to_normal_rms_ratio': quiet/loud,
              'broll_frame_rgb': list(pixel[:3]), 'licensed_asset_count': len(plan['licensed_assets']),
              'no_upload_or_publication': True}
    assert quiet/loud < 0.4, report
    assert pixel[1] > pixel[0] + 50 and pixel[1] > pixel[2] + 50, report
    Path('data/licensed-render-verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == '__main__':
    main()
