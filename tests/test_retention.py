import os
import time

from automation.maintenance import cleanup_temporary_files
from automation.store import Store


def test_retention_preserves_originals_finals_and_active_jobs(tmp_path):
    store = Store(tmp_path / 'state.db')
    store.configure({'retention_days': 1})
    output = tmp_path / 'output'
    idle = output / 'auto-idle'
    active = output / 'auto-active'
    for directory in (idle, active):
        directory.mkdir(parents=True)
        for name in ('temp_cut.mp4', 'original.mp4', 'final.mp4'):
            path = directory / name
            path.write_bytes(b'media')
            os.utime(path, (time.time() - 172800, time.time() - 172800))
    store.enqueue('produce', {'candidate_id': 'active'}, 'active')
    assert cleanup_temporary_files(store, output) == 1
    assert not (idle / 'temp_cut.mp4').exists()
    assert (idle / 'original.mp4').exists()
    assert (idle / 'final.mp4').exists()
    assert (active / 'temp_cut.mp4').exists()
