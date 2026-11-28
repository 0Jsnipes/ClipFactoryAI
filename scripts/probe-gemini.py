"""Print provider connectivity without printing keys or raw provider responses."""
import concurrent.futures
import os

import httpx
from dotenv import load_dotenv

load_dotenv('.env.local')
load_dotenv()


def check(model):
    try:
        response = httpx.post('https://generativelanguage.googleapis.com/v1beta/models/' + model + ':generateContent',
            headers={'x-goog-api-key': os.environ['GEMINI_API_KEY']},
            json={'contents': [{'parts': [{'text': 'Reply OK'}]}], 'generationConfig': {'maxOutputTokens': 256}}, timeout=30)
        return {'model': model, 'status': response.status_code, 'generated': bool(response.json().get('candidates'))}
    except Exception as exc:
        return {'model': model, 'error': type(exc).__name__}


if __name__ == '__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(check, ['gemini-3.1-flash-lite', 'gemini-flash-latest', 'gemini-3.5-flash-lite']):
            print(result, flush=True)
