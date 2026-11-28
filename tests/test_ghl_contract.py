import httpx
import pytest

from ghl_autopilot import GHLClient, GHLError, payload


def configured(monkeypatch, handler):
    monkeypatch.setenv('GHL_ACCESS_TOKEN', 'test-secret')
    monkeypatch.setenv('GHL_LOCATION_ID', 'location')
    return GHLClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)


def test_accounts_use_official_route_and_scrub_oauth_credentials(monkeypatch):
    def handler(request):
        assert request.url.path == '/social-media-posting/location/accounts'
        assert request.headers['Version'] == '2021-07-28'
        assert request.headers['Authorization'] == 'Bearer test-secret'
        return httpx.Response(200, json={'results': {'accounts': [{'_id': 'a', 'platform': 'youtube',
                                                                'accessToken': 'never-return-this'}]}})
    client = configured(monkeypatch, handler)
    accounts = client.accounts()
    assert accounts[0]['id'] == 'a'
    assert 'accessToken' not in accounts[0]
    client.close()


def test_ambiguous_post_is_not_retried(monkeypatch):
    calls = []
    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout('may have been accepted', request=request)
    client = configured(monkeypatch, handler)
    with pytest.raises(GHLError) as exc:
        client.create(payload('youtube', 'a', 'u', 'https://example.com/v.mp4', 'desc', 'title'))
    assert exc.value.ambiguous
    assert len(calls) == 1
    assert 'test-secret' not in str(exc.value)
    client.close()


def test_read_rate_limit_uses_bounded_retry(monkeypatch):
    calls = []
    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(429, headers={'Retry-After': '1'})
        return httpx.Response(200, json={'results': {'accounts': []}})
    client = configured(monkeypatch, handler)
    assert client.accounts() == []
    assert len(calls) == 3
    client.close()


def test_post_rate_limit_is_safe_to_retry_later(monkeypatch):
    client = configured(monkeypatch, lambda _: httpx.Response(429, headers={'Retry-After': '30'}))
    with pytest.raises(GHLError) as exc:
        client.create({})
    assert not exc.value.ambiguous
    assert exc.value.retry_after == 30
    client.close()
