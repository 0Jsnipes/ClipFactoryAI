"""Run real authorized videos through production, rendering, QA and private upload.

Requires auto-publishing disabled and the background automation service stopped.
"""
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.worker import Producer, execute, finish_runs
from importlib.util import module_from_spec, spec_from_file_location

spec = spec_from_file_location('benchmark_runtime', Path(__file__).with_name('benchmark-runtime.py'))
runtime = module_from_spec(spec)
spec.loader.exec_module(runtime)


def main():
    store = Store()
    if store.settings()['auto_publish']:
        raise RuntimeError('This benchmark must not enable automatic public publishing')
    heartbeat = store.get('worker_status', 'automation')
    if heartbeat and time.time() - heartbeat['heartbeat'] < 30:
        raise RuntimeError('Stop the background worker before this isolated production benchmark')
    items = json.loads(Path('data/benchmark-videos.json').read_text())
    day = datetime.now(ZoneInfo(store.settings()['timezone'])).date().isoformat()
    run = store.start_run(day)
    with store.connect() as db:
        db.execute("UPDATE jobs SET state='done' WHERE run_id=? AND kind='discover'", (run['id'],))
    store.update('runs', run['id'], state='processing', target=2 * len(items), report={'benchmark': True})
    for item in items:
        store.enqueue('produce', {'candidate_id': item['candidate_id'], 'local_input': item['path'],
                                  'source_offset': item['offset'], 'num_clips': 2},
                       'benchmark:' + run['id'] + ':' + item['candidate_id'], run['id'])
    before_disk = sum(p.stat().st_size for p in Path('output').rglob('*') if p.is_file())
    samples = []; stop = threading.Event()
    sampler = threading.Thread(target=runtime.sample_system, args=(stop, samples), daemon=True)
    sampler.start()
    begin = time.perf_counter()
    producer = Producer(store)
    try:
        while time.perf_counter() - begin < 3600:
            jobs = [j for j in store.list('jobs') if j['run_id'] == run['id']]
            active = [j for j in jobs if j['state'] in {'queued', 'running'}]
            if not active:
                break
            job = store.claim('production-benchmark', run_id=run['id'])
            if job is None:
                time.sleep(1)
                continue
            job_start = time.perf_counter()
            print('Starting', job['kind'], job['id'][:8], flush=True)
            execute(store, producer, job)
            saved = store.get('jobs', job['id'])
            print('Finished', job['kind'], saved['state'], 'seconds', round(time.perf_counter()-job_start, 2),
                  'error', saved['error'], flush=True)
    finally:
        stop.set(); sampler.join(timeout=10)
    elapsed = time.perf_counter() - begin
    finish_runs(store)
    clips = [c for c in store.list('clips') if c['run_id'] == run['id']]
    passed = [c for c in clips if c['qa']['passed']]
    uploaded = [c for c in passed if c['state'] == 'ready']
    cpu = [s['cpu_percent'] for s in samples if s['cpu_percent'] is not None]
    gpu = [s['gpu_percent'] for s in samples if s['gpu_percent'] is not None]
    vram = [s['vram_mb'] for s in samples if s['vram_mb'] is not None]
    after_disk = sum(p.stat().st_size for p in Path('output').rglob('*') if p.is_file())
    job_ids = {j['id'] for j in store.list('jobs') if j['run_id'] == run['id']}
    costs = [c for c in store.list('costs') if any(c['job_id'].startswith(j) for j in job_ids)]
    report = {'run_id': run['id'], 'authorized_videos': len(items), 'wall_seconds': elapsed,
              'quality_passed': len(passed), 'uploaded': len(uploaded), 'rejected': len(clips)-len(passed),
              'quality_clips_per_hour': len(passed) * 3600 / elapsed,
              'mean_cpu_percent': sum(cpu)/len(cpu) if cpu else None,
              'mean_gpu_percent': sum(gpu)/len(gpu) if gpu else None, 'peak_vram_mb': max(vram) if vram else None,
              'output_disk_growth_bytes': after_disk-before_disk,
              'estimated_known_ai_usd': sum(c['actual_usd'] or 0 for c in costs),
              'unknown_reservations_usd': sum(c['reserved_usd'] for c in costs if c['actual_usd'] is None),
              'clips': [{'id': c['id'], 'title': c['title'], 'state': c['state'], 'qa': c['qa'],
                         'duration': c['qa'].get('duration')} for c in clips], 'auto_publish': store.settings()['auto_publish']}
    Path('data/production-benchmark.json').write_text(json.dumps(report, indent=2))
    print('Production benchmark:', json.dumps({k: v for k, v in report.items() if k != 'clips'}), flush=True)


if __name__ == '__main__':
    main()
