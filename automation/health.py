import os
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def gpu_health(_bucket):
    result = {'available': False, 'reason': 'CUDA is not available in this runtime'}
    try:
        import torch
        if torch.cuda.is_available():
            result = {'available': True, 'name': torch.cuda.get_device_name(0), 'cuda': torch.version.cuda,
                      'vram_total_mb': round(torch.cuda.get_device_properties(0).total_memory / 1024 ** 2),
                      'vram_used_mb': None, 'utilization_percent': None}
            measured = subprocess.run(['nvidia-smi', '--query-gpu=memory.used,utilization.gpu', '--format=csv,noheader,nounits'],
                                      capture_output=True, text=True, timeout=5)
            if measured.returncode == 0:
                memory, usage = measured.stdout.splitlines()[0].split(',')
                result.update(vram_used_mb=float(memory), utilization_percent=float(usage))
    except (ImportError, RuntimeError, OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return result


def system_health(output):
    result = {'cpu_count': os.cpu_count(), 'load_average': None, 'ram_available_gb': None,
              'gpu': gpu_health(int(time.time() // 5)),
              'free_disk_gb': round(shutil.disk_usage(output).free / 1024 ** 3, 1)}
    try:
        result['load_average'] = list(os.getloadavg())
    except (AttributeError, OSError):
        pass
    try:
        meminfo = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
        result['ram_available_gb'] = round(int(meminfo['MemAvailable'].split()[0]) / 1024 ** 2, 1)
    except (OSError, KeyError, ValueError):
        pass
    return result
