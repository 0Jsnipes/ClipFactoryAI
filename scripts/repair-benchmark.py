"""Rerender failed QA candidates and retain the initial benchmark evidence."""
import json
import argparse
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
from automation.store import Store
from automation.worker import Producer, execute, finish_runs
from automation.api import regenerate
from importlib.util import module_from_spec, spec_from_file_location


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--all', action='store_true', help='Rerender every clip after a renderer repair')
    args = parser.parse_args()
    store = Store()
    if store.settings()['auto_publish']:
        raise RuntimeError('Disable automatic publishing before benchmarking')
    path = Path('data/production-benchmark.json')
    original = json.loads(path.read_text())
    initial = Path('data/production-benchmark-initial.json')
    if not initial.exists():
        initial.write_text(json.dumps(original, indent=2))
    run_id = original['run_id']
    spec = spec_from_file_location('runtime', Path(__file__).with_name('benchmark-runtime.py'))
    runtime = module_from_spec(spec); spec.loader.exec_module(runtime)
    stop = threading.Event(); samples = []
    sampler = threading.Thread(target=runtime.sample_system, args=(stop, samples), daemon=True)
    sampler.start()
    before_disk = sum(p.stat().st_size for p in Path('output').rglob('*') if p.is_file())
    begin = time.perf_counter()
    for clip in store.list('clips'):
        if clip['run_id'] == run_id and (args.all or not clip['qa']['passed']):
            regenerate(clip['id'])
    producer = Producer(store)
    try:
        while time.perf_counter() - begin < 2400:
            active = [j for j in store.list('jobs') if j['run_id'] == run_id and j['state'] in {'queued', 'running'}]
            if not active:
                break
            job = store.claim('benchmark-repair', run_id=run_id)
            if not job:
                time.sleep(1); continue
            print('Starting', job['kind'], job['id'][:8], flush=True)
            execute(store, producer, job)
            saved = store.get('jobs', job['id'])
            print('Finished', job['kind'], saved['state'], saved['error'], flush=True)
    finally:
        stop.set(); sampler.join(timeout=10)
    elapsed = time.perf_counter() - begin
    finish_runs(store)
    clips = [c for c in store.list('clips') if c['run_id'] == run_id]
    passed = [c for c in clips if c['qa']['passed']]
    after_disk = sum(p.stat().st_size for p in Path('output').rglob('*') if p.is_file())
    cumulative = original.get('total_including_repair_seconds', original['wall_seconds']) + elapsed
    report = {**original, 'repair_wall_seconds': original.get('repair_wall_seconds', 0) + elapsed,
              'total_including_repair_seconds': cumulative,
              'quality_passed': len(passed), 'uploaded': sum(c['state'] == 'ready' for c in passed),
              'rejected': len(clips) - len(passed),
              'quality_clips_per_hour': len(passed) * 3600 / cumulative,
              'output_disk_growth_bytes': original['output_disk_growth_bytes'] + after_disk - before_disk,
              'repair_peak_vram_mb': max((s['vram_mb'] or 0 for s in samples), default=0),
              'clips': [{'id': c['id'], 'title': c['title'], 'state': c['state'], 'qa': c['qa']} for c in clips]}
    job_ids = {j['id'] for j in store.list('jobs') if j['run_id'] == run_id}
    costs = [c for c in store.list('costs') if any(c['job_id'].startswith(j) for j in job_ids)]
    report['estimated_known_ai_usd'] = sum(c['actual_usd'] or 0 for c in costs)
    report['unknown_reservations_usd'] = sum(c['reserved_usd'] for c in costs if c['actual_usd'] is None)
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k != 'clips'}), flush=True)


if __name__ == '__main__':
    main()
