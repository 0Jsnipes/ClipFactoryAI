import os
import shutil
from pathlib import Path


def system_health(output):
    result = {'cpu_count': os.cpu_count(), 'load_average': None, 'ram_available_gb': None,
              'gpu': {'available': False, 'reason': 'GPU runtime has not been verified in this container'},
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
