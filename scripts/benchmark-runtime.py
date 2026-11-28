"""Real CPU/GPU ASR and encoding measurements, with bounded utilization sampling."""
import argparse
import json
import os
import resource
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.media import probe


def sample_system(stop, samples):
    last = None
    while not stop.is_set():
        cpu = [int(v) for v in Path('/proc/stat').read_text().splitlines()[0].split()[1:]]
        total, idle = sum(cpu), cpu[3] + cpu[4]
        row = {'timestamp': time.time(), 'cpu_percent': None, 'gpu_percent': None, 'vram_mb': None}
        if last and total > last[0]:
            row['cpu_percent'] = round(100 * (1 - (idle-last[1]) / (total-last[0])), 1)
        last = total, idle
        try:
            out = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used',
                    '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5)
            if out.returncode == 0:
                gpu, vram = out.stdout.strip().splitlines()[0].split(',')
                row.update(gpu_percent=float(gpu), vram_mb=float(vram))
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
        samples.append(row)
        stop.wait(0.5)


def run(device):
    import ctranslate2
    import torch
    from faster_whisper import WhisperModel
    videos = [{'path': str(Path('uploads/smoke/authorized-excerpt.mp4').resolve()), 'url': 'https://www.youtube.com/watch?v=gPuefi-UpaQ'}]
    videos += json.loads(Path('data/benchmark-videos.json').read_text())
    report = {'device': device, 'torch': torch.__version__, 'torch_cuda': torch.version.cuda,
              'cuda_available': torch.cuda.is_available(), 'ctranslate_cuda_devices': ctranslate2.get_cuda_device_count(),
              'model': 'base', 'compute_type': 'int8_float16' if device == 'cuda' else 'int8', 'clips': []}
    if device == 'cuda':
        if not torch.cuda.is_available():
            raise RuntimeError('GPU benchmark requires real CUDA access')
        tensor = torch.rand((1024, 1024), device='cuda')
        (tensor @ tensor).sum().item()
        torch.cuda.synchronize()
        del tensor
        torch.cuda.empty_cache()
    load_start = time.perf_counter()
    model = WhisperModel('base', device=device, compute_type=report['compute_type'], cpu_threads=4)
    report['model_load_seconds'] = time.perf_counter() - load_start
    for index, item in enumerate(videos):
        samples = []; stop = threading.Event()
        sampler = threading.Thread(target=sample_system, args=(stop, samples), daemon=True)
        sampler.start()
        begin = time.perf_counter()
        segments, info = model.transcribe(item['path'], beam_size=5, word_timestamps=True, vad_filter=True)
        segments = [{'start': s.start, 'end': s.end, 'text': s.text,
                     'words': [{'word': w.word, 'start': w.start, 'end': w.end} for w in (s.words or [])]} for s in segments]
        seconds = time.perf_counter() - begin
        stop.set(); sampler.join(timeout=10)
        transcript = {'segments': segments, 'text': ' '.join(s['text'] for s in segments), 'language': info.language}
        target = Path(f'data/benchmark-transcripts/{device}-{index}.json')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(transcript))
        duration = float(probe(item['path'])['format']['duration'])
        cpu = [s['cpu_percent'] for s in samples if s['cpu_percent'] is not None]
        gpu = [s['gpu_percent'] for s in samples if s['gpu_percent'] is not None]
        vram = [s['vram_mb'] for s in samples if s['vram_mb'] is not None]
        row = {'video': index, 'duration_seconds': duration, 'transcribe_seconds': seconds,
               'realtime_factor': seconds / duration, 'word_count': sum(len(s['words']) for s in segments),
               'mean_cpu_percent': sum(cpu)/len(cpu) if cpu else None,
               'mean_gpu_percent': sum(gpu)/len(gpu) if gpu else None, 'peak_vram_mb': max(vram) if vram else None,
               'peak_process_ram_mb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
               'input_bytes': Path(item['path']).stat().st_size, 'transcript_path': str(target.resolve())}
        report['clips'].append(row)
        print(json.dumps({k: row[k] for k in ('video', 'transcribe_seconds', 'realtime_factor', 'mean_cpu_percent', 'mean_gpu_percent', 'peak_vram_mb')}), flush=True)
    encoding = []
    for encoder, options in [('libx264', ['-preset', 'veryfast', '-crf', '19']), ('h264_nvenc', ['-preset', 'p4', '-cq', '19'])]:
        begin = time.perf_counter()
        process = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1080x1920:rate=30',
                    '-t', '10', '-c:v', encoder, *options, '-f', 'null', '-'], capture_output=True)
        encoding.append({'encoder': encoder, 'success': process.returncode == 0,
                         'wall_seconds': time.perf_counter()-begin, 'input_seconds': 10})
    report['encoding'] = encoding
    target = Path(f'data/benchmark-{device}.json')
    target.write_text(json.dumps(report, indent=2))
    print('Benchmark saved:', target, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--device', choices=['cpu', 'cuda'], required=True)
    run(parser.parse_args().device)
