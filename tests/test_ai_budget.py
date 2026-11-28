import pytest

from automation.budget import enforce_call_budget


def test_oversized_prompt_and_unpriced_models_are_blocked():
    with pytest.raises(ValueError, match='reserved budget'):
        enforce_call_budget('gemini-3.5-flash-lite', 'a' * 1000000, 4096, 0.01)
    with pytest.raises(ValueError, match='price'):
        enforce_call_budget('unpriced-model', 'hello', 10, 1)
    assert enforce_call_budget('gemini-3.5-flash-lite', 'hello', 4096, 0.5) < 0.5
