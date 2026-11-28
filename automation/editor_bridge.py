"""Expose generated projects through the application's existing editor contract."""
import json
import os
import time
from pathlib import Path
from urllib.parse import quote


def write_editor_snapshot(metadata):
    metadata = Path(metadata)
    data = json.loads(metadata.read_text())
    job_id = metadata.parent.name
    base = metadata.name.removesuffix('_metadata.json')
    clips = []
    for index, moment in enumerate(data.get('shorts', [])):
        stem = f'{base}_clip_{index+1}'
        clip = {**moment, 'video_url': f'/videos/{job_id}/{quote(stem)}.mp4',
                'source_url': f'/videos/{job_id}/{quote(stem)}_source.mp4',
                'framing_url': f'/videos/{job_id}/{quote(stem)}.framing.json'}
        clips.append(clip)
    snapshot = {'status': 'completed', 'source_type': 'automation', 'created_at': time.time(),
                'result': {'clips': clips, 'cost_analysis': data.get('cost_analysis')}}
    temporary = metadata.parent / 'result.json.tmp'
    temporary.write_text(json.dumps(snapshot))
    os.replace(temporary, metadata.parent / 'result.json')
