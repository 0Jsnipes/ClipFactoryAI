from gemini_models import GEMINI_PRICING, get_gemini_pricing


def enforce_call_budget(model, prompt, output_tokens, maximum_usd):
    """Conservative token bound: UTF-8 bytes exceed text token count.

    Uses the repository's configured price schedule, not a billing guarantee.
    Unknown prices cannot silently bypass the spending limit.
    """
    if model not in GEMINI_PRICING:
        raise ValueError('AI model price must be configured before automation')
    input_rate, output_rate = get_gemini_pricing(model)
    upper = (len(prompt.encode('utf-8')) * input_rate + output_tokens * output_rate) / 1_000_000
    if upper > maximum_usd:
        raise ValueError('AI operation exceeds its reserved budget')
    return upper
