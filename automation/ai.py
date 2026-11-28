"""Budgeted calls through the application's existing Gemini-compatible adapter."""
import json
import os
from datetime import datetime, timezone

import llm


def ask_json(store, key, prompt, *, research=False):
    settings = store.settings()
    day = datetime.now(timezone.utc).astimezone(__import__('zoneinfo').ZoneInfo(settings['timezone'])).date().isoformat()
    store.reserve_cost(day, key, settings['ai_reservation_usd'], settings['daily_budget_usd'])
    if research and os.getenv('OPENAI_API_KEY'):
        config = llm.build_settings(provider='openai', api_key=os.environ['OPENAI_API_KEY'],
                                    model=os.getenv('RESEARCH_MODEL', 'gpt-4.1-mini'))
    else:
        config = llm.build_settings(gemini_key=os.getenv('GEMINI_API_KEY'),
                                    gemini_model=os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite'))
    if not llm.has_credentials(config):
        raise ValueError('AI credentials are missing')
    from google.genai import types
    if config.provider == 'gemini':
        from google import genai
        from .budget import enforce_call_budget
        enforce_call_budget(config.model, prompt, 4096, settings['ai_reservation_usd'])
        client = genai.Client(api_key=config.api_key, http_options=types.HttpOptions(timeout=90000,
                             retry_options=types.HttpRetryOptions(attempts=1)))
    else:
        client = llm.make_client(config)
    try:
        response = client.models.generate_content(model=config.model, contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type='application/json', max_output_tokens=4096))
        data = json.loads(response.text)
        _, _, cost, _ = llm.estimate_cost(config.model, response.usage_metadata)
        if cost is not None:
            with store.connect() as db:
                db.execute('UPDATE costs SET actual_usd=? WHERE job_id=?', (cost, key))
        return data
    finally:
        close = getattr(client, 'close', None)
        if close:
            close()
