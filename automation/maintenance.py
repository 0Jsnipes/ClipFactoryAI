import os
import time
from pathlib import Path


def cleanup_temporary_files(store, output):
    """Remove only worker-owned temporary files after all jobs in that directory settle.

    Originals, editor sources, final clips and upload inputs are never retention targets.
    """
    output = Path(output).resolve()
    cutoff = time.time() - store.settings()['retention_days'] * 86400
    protected = set()
    for job in store.list('jobs'):
        if job['state'] in {'queued', 'running'}:
            candidate = job['data'].get('candidate_id')
            if candidate:
                protected.add('auto-' + candidate)
    removed = 0
    for directory in output.glob('auto-*'):
        if directory.name in protected or not directory.is_dir():
            continue
        for path in directory.glob('temp_*'):
            resolved = path.resolve()
            if resolved.is_relative_to(output) and path.is_file() and not path.is_symlink() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
    return removed
