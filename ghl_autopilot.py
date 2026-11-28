"""HighLevel Social Planner adapter. Credentials stay in the server environment.

Contract: https://marketplace.gohighlevel.com/docs/ghl/social-planner/create-post/
The older GitHub OpenAPI omits YouTube fields; use the current portal contract.
"""
import ipaddress
import os
import time
from datetime import timezone
from urllib.parse import quote, urlparse

import httpx


def public_https(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Media requires a public HTTPS URL")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Media requires a public HTTPS URL")
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ValueError("Media requires a public HTTPS URL")
    except ValueError as exc:
        if "Media requires" in str(exc):
            raise
    return url


def select_accounts(accounts, selected=None):
    selected = selected or {}
    result = {}
    for platform in ("tiktok", "youtube"):
        matches = [a for a in accounts if a.get("platform", "").lower() == platform
                   and a.get("active", True) and not a.get("deleted", False)]
        if selected.get(platform):
            matches = [a for a in matches if (a.get("id") or a.get("_id")) == selected[platform]]
            if not matches:
                raise ValueError(f"Selected {platform} account is unavailable")
        if len(matches) > 1:
            raise ValueError(f"Select one {platform} account explicitly")
        if matches:
            result[platform] = matches[0].get("id") or matches[0].get("_id")
    return result


def payload(platform, account_id, user_id, media_url, description, title, scheduled_at=None):
    if platform not in ("youtube", "tiktok") or not account_id or not user_id:
        raise ValueError("A supported platform, account and user are required")
    public_https(media_url)
    result = {"type": "post", "accountIds": [account_id], "userId": user_id,
              "summary": description[:5000 if platform == "youtube" else 2200],
              "media": [{"url": media_url, "type": "video/mp4"}], "status": "draft"}
    if scheduled_at is not None:
        if scheduled_at.tzinfo is None:
            raise ValueError("Schedule must include a timezone")
        result.update(status="scheduled", scheduleDate=scheduled_at.astimezone(timezone.utc).isoformat())
    if platform == "youtube":
        result["youtubePostDetails"] = {"type": "short", "title": title[:100], "privacyLevel": "public"}
    else:
        result["tiktokPostDetails"] = {"privacyLevel": "PUBLIC_TO_EVERYONE", "enableComment": True,
                                       "enableDuet": False, "enableStitch": False,
                                       "promoteYourBrand": False, "promoteOtherBrand": False}
    return result


class GHLError(Exception):
    def __init__(self, code, *, ambiguous=False, retry_after=None):
        super().__init__(code)
        self.ambiguous = ambiguous
        self.retry_after = retry_after


class GHLClient:
    def __init__(self, *, transport=None, sleep=time.sleep):
        self.token = os.getenv("GHL_ACCESS_TOKEN", "")
        self.location = os.getenv("GHL_LOCATION_ID", "")
        self.user = os.getenv("GHL_USER_ID", "")
        self.sleep = sleep
        self.client = httpx.Client(base_url="https://services.leadconnectorhq.com", timeout=45,
                                   transport=transport, headers={"Authorization": f"Bearer {self.token}",
                                                               "Version": "2021-07-28"})

    def close(self):
        self.client.close()

    def request(self, method, path, *, safe=False, **kwargs):
        if not self.token or not self.location:
            raise GHLError("ghl_not_configured")
        for attempt in range(3 if safe else 1):
            try:
                response = self.client.request(method, path, **kwargs)
            except httpx.RequestError:
                if safe and attempt < 2:
                    self.sleep(2 ** attempt)
                    continue
                raise GHLError("ghl_transport_error", ambiguous=not safe) from None
            if response.status_code == 429:
                try:
                    delay = max(1, min(3600, float(response.headers.get("Retry-After", "60"))))
                except ValueError:
                    delay = 60
                if safe and attempt < 2:
                    self.sleep(min(delay, 60))
                    continue
                raise GHLError("ghl_rate_limited", retry_after=delay)
            if response.status_code >= 500:
                if safe and attempt < 2:
                    self.sleep(2 ** attempt)
                    continue
                raise GHLError("ghl_server_error", ambiguous=not safe)
            if response.is_error:
                raise GHLError(f"ghl_http_{response.status_code}")
            try:
                data = response.json()
            except ValueError:
                raise GHLError("ghl_invalid_response", ambiguous=not safe) from None
            if not isinstance(data, dict) or data.get("success") is False:
                raise GHLError("ghl_unsuccessful_response", ambiguous=not safe)
            return data

    @property
    def prefix(self):
        return f"/social-media-posting/{quote(self.location, safe='')}"

    def accounts(self):
        data = self.request("GET", self.prefix + "/accounts", safe=True)
        accounts = data.get("results", {}).get("accounts", [])
        # Never return OAuth tokens or arbitrary provider account metadata.
        return [{"id": a.get("_id") or a.get("id"), "platform": a.get("platform", ""),
                 "name": a.get("name", ""), "profile_id": a.get("profileId"),
                 "active": a.get("active", not a.get("isExpired", False)),
                 "deleted": a.get("deleted", False)} for a in accounts]

    def create(self, body):
        return self.request("POST", self.prefix + "/posts", json=body)

    def statistics(self, profile_ids, platforms):
        return self.request('POST', '/social-media-posting/statistics', safe=True,
                            params={'locationId': self.location},
                            json={'profileIds': profile_ids, 'platforms': platforms})

    def post(self, post_id):
        return self.request("GET", self.prefix + "/posts/" + quote(post_id, safe=""), safe=True, headers={'Version': 'v3'})

    def posts(self, *, kind='all'):
        posts = []
        for skip in range(0, 10000, 100):
            response = self.request('POST', self.prefix + '/posts/list', safe=True,
                headers={'Version': 'v3'}, json={'type': kind, 'skip': str(skip), 'limit': '100'})
            rows = response.get('results', {}).get('posts', [])
            posts.extend(rows)
            if len(rows) < 100:
                return posts
        raise GHLError('ghl_post_pagination_limit')

    def update_post(self, post_id, body):
        return self.request('PUT', self.prefix + '/posts/' + quote(post_id, safe=''), json=body, headers={'Version': 'v3'})

    def upload(self, path):
        # Current documented media endpoint, 25 MB generic / 500 MB video maximum.
        if path.stat().st_size > 500 * 1024 * 1024:
            raise GHLError("ghl_media_too_large")
        with path.open("rb") as stream:
            return self.request("POST", "/medias/upload-file", data={"hosted": "false", "name": path.name},
                                files={"file": (path.name, stream, "video/mp4")}, headers={"Version": "v3"})
