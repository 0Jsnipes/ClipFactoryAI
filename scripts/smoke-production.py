"""Queue a bounded, explicitly authorized excerpt through the real producer.

No public posts are created. Follow with the dashboard's Approve / Draft controls.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yt_dlp
from yt_dlp.utils import download_range_func

from automation.media import probe
from automation.store import Store
from ghl_autopilot import GHLClient, select_accounts


class QuietLogger:
    def debug(self, _message):
        pass
    def warning(self, _message):
        pass
    def error(self, _message):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', required=True)
    parser.add_argument('--permission-note', required=True)
    parser.add_argument('--start', type=int, default=60)
    parser.add_argument('--seconds', type=int, default=180)
    args = parser.parse_args()
    directory = Path('uploads/smoke')
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / 'authorized-excerpt.mp4'
    info = None
    if not target.exists():
        options = {'quiet': True, 'no_warnings': True, 'logger': QuietLogger(),
                   'format': 'bestvideo[height<=720]+bestaudio/best[height<=720]',
                   'merge_output_format': 'mp4', 'outtmpl': str(target.with_suffix('.%(ext)s')),
                   'download_ranges': download_range_func(None, [(args.start, args.start + args.seconds)]),
                   'force_keyframes_at_cuts': True}
        print('Downloading authorized excerpt…', flush=True)
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(args.url, download=True)
    details = probe(target)
    print('Excerpt duration:', details['format']['duration'], flush=True)
    store = Store()
    existing = next((s for s in store.list('sources') if s['url'] == args.url), None)
    source = store.save_source({'id': existing['id'] if existing else __import__('uuid').uuid4().hex,
                'name': (info or {}).get('title', 'Authorized smoke source'), 'kind': 'url', 'url': args.url,
                'creator': (info or {}).get('channel', ''), 'topic': 'podcast',
                'permission': 'authorized', 'permission_note': args.permission_note})
    candidate = store.add_candidate(source['id'], {'url': args.url, 'title': source['name']})
    client = GHLClient()
    try:
        found = select_accounts(client.accounts(), store.settings()['accounts'])
        store.configure({'accounts': found})
        print('GHL account selection verified:', sorted(found), flush=True)
    finally:
        client.close()
    day = datetime.now(ZoneInfo(store.settings()['timezone'])).date().isoformat()
    run = store.start_run(day, manual=True)
    store.update('runs', run['id'], target=1, state='processing', report={'smoke': True})
    # The excerpt already has its source selected; skip a separate discovery pass for this run.
    with store.connect() as db:
        db.execute("UPDATE jobs SET state='done' WHERE run_id=? AND kind='discover'", (run['id'],))
    job = store.enqueue('produce', {'candidate_id': candidate, 'local_input': str(target.resolve()),
                                   'source_offset': args.start}, 'produce:' + candidate, run['id'])
    print(json.dumps({'run_id': run['id'], 'job_id': job, 'auto_publish': False}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Smoke setup failed:', type(error).__name__, file=sys.stderr)
        sys.exit(1)
