import pytest

from signl.cache import get_cache
from signl.config import Config
from signl.instagram import InstagramClient, RateLimited, parse_hashtags


class FakeResp:
    def __init__(self, body, status=200):
        self._b, self.status_code = body, status

    def json(self):
        return self._b


class FakeSession:
    def __init__(self):
        self.gets = []

    def post(self, url, data=None, timeout=None):
        assert data["grant_type"] == "authorization_code"
        return FakeResp({"access_token": "short", "user_id": 123})

    def get(self, url, params=None, timeout=None):
        self.gets.append((url, params))
        if url.endswith("/access_token"):
            return FakeResp({"access_token": "long", "expires_in": 5184000})
        if url.endswith("/me"):
            return FakeResp({"user_id": "123", "username": "someone", "followers_count": 10})
        return FakeResp({"error": {"message": "bad", "code": 100}}, 400)


def cfg(**kw):
    c = Config()
    c.IG_APP_ID, c.IG_APP_SECRET, c.IG_CALLS_PER_HOUR = "id", "secret", 2
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def setup_function():
    get_cache().clear()


def test_parse_hashtags_dedupes_and_lowercases():
    assert parse_hashtags("Hi #Food #food #street_food #दिवाली") == ["food", "street_food", "दिवाली"]


def test_authorize_url_uses_instagram_login_scopes():
    url = InstagramClient(cfg(), FakeSession()).authorize_url("xyz")
    assert url.startswith("https://www.instagram.com/oauth/authorize")
    assert "instagram_business_basic" in url and "state=xyz" in url


def test_exchange_code_returns_long_lived_token():
    tok = InstagramClient(cfg(), FakeSession()).exchange_code("abc")
    assert tok["access_token"] == "long" and tok["user_id"] == "123"


def test_cache_and_rate_limit():
    s = FakeSession()
    c = InstagramClient(cfg(), s)
    c.profile("t", "u1")
    c.profile("t", "u1")  # cached: no second HTTP call
    assert len(s.gets) == 1
    c.get("me", {"fields": "username"}, "t", "u1")
    with pytest.raises(RateLimited):
        c.get("me", {"fields": "id"}, "t", "u1")
