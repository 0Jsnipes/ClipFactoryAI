import hashlib
import shutil
import time
from pathlib import Path

from .discovery import local_path
from .store import ident


def register_asset(store, data):
    if data['kind'] not in {'broll', 'music'} or data['license_status'] not in {'owned', 'licensed', 'authorized', 'pending', 'rejected'}:
        raise ValueError('Invalid asset type or license')
    if data['license_status'] in {'owned', 'licensed', 'authorized'} and not data['license_note'].strip():
        raise ValueError('License evidence is required')
    path = local_path(data['path'])
    allowed = {'.mp4', '.mov', '.webm', '.png', '.jpg', '.jpeg'} if data['kind'] == 'broll' else {'.mp3', '.wav', '.m4a', '.ogg'}
    if not path.is_file() or path.suffix.lower() not in allowed or path.stat().st_size > 500 * 1024 ** 2:
        raise ValueError('Invalid licensed asset file')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    target = Path('output/assets') / (digest + path.suffix.lower())
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(path, target)
    row_id = ident()
    with store.connect() as db:
        import json
        db.execute('INSERT INTO licensed_assets VALUES (?,?,?,?,?,?,?,?,?)',
             (row_id, data['name'], data['kind'], str(target.resolve()), data['license_status'],
              data['license_note'], data.get('attribution', ''), json.dumps(data.get('topics', [])), time.time()))
    return store.get('licensed_assets', row_id)
