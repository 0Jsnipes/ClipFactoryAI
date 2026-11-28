import os
import platform
import subprocess
from functools import lru_cache


@lru_cache(maxsize=1)
def nvenc_available():
    try:
        # Some NVIDIA encoder/driver combinations reject 128px test frames.
        # Probe a normal SD frame so a supported encoder is not misclassified.
        result = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=10',
                    '-t', '0.1', '-c:v', 'h264_nvenc', '-f', 'null', '-'], capture_output=True, timeout=15)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def video_codec_args(quality='intermediate', keyframe_interval=None):
    """ffmpeg video-encoder args, HW-accelerated on macOS.

    Uses VideoToolbox (h264_videotoolbox) on Darwin for a 3-10x speedup over
    libx264, unless OPENSHORTS_HWACCEL=0. Falls back to libx264 elsewhere.

    quality: 'final' (delivery) or 'intermediate' (cuts/edits, default).
    keyframe_interval: force a GOP size for dense keyframes (editor seek).
    """
    encoder = os.getenv('OPENSHORTS_ENCODER', 'cpu')
    if encoder in {'auto', 'nvenc'} and nvenc_available():
        args = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-rc', 'vbr', '-cq',
                '19' if quality == 'final' else '17', '-b:v', '0', '-pix_fmt', 'yuv420p']
        if keyframe_interval:
            args += ['-g', str(keyframe_interval)]
        return args
    if encoder == 'nvenc':
        raise RuntimeError('NVENC was requested but the runtime encoder probe failed')
    use_hw = platform.system() == 'Darwin' and os.environ.get('OPENSHORTS_HWACCEL', '1') != '0'
    # yuv420p keeps output universally playable (browsers/QuickTime). Encoding
    # from bgr24 rawvideo, ffmpeg can otherwise pick yuv444p → black/unplayable.
    if use_hw:
        # VideoToolbox is bitrate-driven, not CRF; these track the old CRF quality.
        args = ['-c:v', 'h264_videotoolbox', '-b:v', '12M' if quality == 'final' else '8M',
                '-pix_fmt', 'yuv420p']
        if keyframe_interval:
            args += ['-g', str(keyframe_interval)]
        return args
    # ponytail: CPU fallback. veryfast/crf16 replaces the old ultrafast/crf12
    # intermediates (huge files) and medium/crf18 finals.
    if quality == 'final':
        args = ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p']
    else:
        args = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p']
    if keyframe_interval:
        args += ['-g', str(keyframe_interval), '-keyint_min', str(keyframe_interval), '-sc_threshold', '0']
    return args
