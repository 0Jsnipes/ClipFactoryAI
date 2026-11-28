"""Prepare the two additional URLs explicitly supplied for this session's benchmark."""
import concurrent.futures
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
import yt_dlp
from yt_dlp.utils import download_range_func
from automation.store import Store
from automation.media import probe

URLS = ['https://www.youtube.com/watch?v=p3fzPL49-rk', 'https://www.youtube.com/watch?v=sAhSn-r97LU']


class Quiet:
    def debug(self, _message): pass
    def warning(self, _message): pass
    def error(self, _message): pass


def prepare(url):
    video_id = url.split('v=')[1]
    target = Path('uploads/benchmark') / video_id / 'excerpt.mp4'
    target.parent.mkdir(parents=True, exist_ok=True)
    options = {'quiet': True, 'no_warnings': True, 'logger': Quiet(),
               'format': 'bestvideo[height<=720][vcodec^=avc]+bestaudio/bestvideo[height<=720]+bestaudio/best[height<=720]',
               'merge_output_format': 'mp4', 'outtmpl': str(target.with_suffix('.%(ext)s')),
               'download_ranges': download_range_func(None, [(60, 240)]), 'force_keyframes_at_cuts': True}
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=not target.exists())
    store = Store()
    source = next((s for s in store.list('sources') if s['url'] == url), None)
    source = store.save_source({'id': source['id'] if source else __import__('uuid').uuid4().hex,
            'name': info['title'], 'kind': 'url', 'url': url, 'creator': info.get('channel', ''), 'topic': 'podcast',
            'permission': 'authorized', 'permission_note': 'User supplied this URL in response to an explicit request for owned or authorized benchmark videos, 2026-11-28.'})
    candidate = store.add_candidate(source['id'], {'url': url, 'title': info['title'], 'duration': info.get('duration'),
                          'creator': info.get('channel'), 'engagement': {'views': info.get('view_count')}})
    return {'candidate_id': candidate, 'path': str(target.resolve()), 'url': url, 'offset': 60,
            'duration': float(probe(target)['format']['duration'])}


if __name__ == '__main__':
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for item in pool.map(prepare, URLS):
            results.append(item)
            print('Authorized benchmark excerpt ready:', item['url'].split('v=')[1], item['duration'], flush=True)
    Path('data/benchmark-videos.json').write_text(json.dumps(results, indent=2))
