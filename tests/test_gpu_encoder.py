from ffmpeg_utils import video_codec_args


def test_auto_encoder_falls_back_to_cpu_when_nvenc_unavailable(monkeypatch):
    monkeypatch.setenv('OPENSHORTS_ENCODER', 'auto')
    monkeypatch.setattr('ffmpeg_utils.nvenc_available', lambda: False)
    assert 'libx264' in video_codec_args()


def test_verified_nvenc_is_selected_with_keyframe_interval(monkeypatch):
    monkeypatch.setenv('OPENSHORTS_ENCODER', 'auto')
    monkeypatch.setattr('ffmpeg_utils.nvenc_available', lambda: True)
    args = video_codec_args(keyframe_interval=15)
    assert 'h264_nvenc' in args
    assert args[args.index('-g') + 1] == '15'
