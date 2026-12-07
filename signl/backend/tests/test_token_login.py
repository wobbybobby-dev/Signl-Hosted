"""Logging in with an access token from the Meta dashboard, against a fake Instagram API."""
from datetime import datetime, timedelta, timezone

import pytest
import requests

from signl.app import create_app
from signl.cache import get_cache


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body


def fake_get(self, url, params=None, timeout=None):
    params = params or {}
    if params.get("access_token") != "tokA":
        return Resp({"error": {"message": "Invalid OAuth access token", "code": 190}}, 400)
    if url.endswith("/me"):
        return Resp({"user_id": "1789", "username": "real.band", "followers_count": 900, "follows_count": 120,
                     "media_count": 30, "account_type": "MEDIA_CREATOR"})
    if url.endswith("/me/media"):
        now = datetime.now(timezone.utc)
        data = [{"id": f"m{i}", "caption": f"Behind the scenes of gig {i}? Save this for later #livemusic #openmic",
                 "media_type": "VIDEO", "media_product_type": "REELS" if i % 2 else "FEED", "permalink": "https://x",
                 "timestamp": (now - timedelta(days=3 * i, hours=i % 5)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                 "like_count": 40 + i, "comments_count": 3} for i in range(30)]
        return Resp({"data": data})
    if "/insights" in url and url.split("/")[-2].startswith("m"):
        i = int(url.split("/")[-2][1:])
        return Resp({"data": [{"name": n, "values": [{"value": v}]} for n, v in
                              [("reach", 400 + 10 * i), ("saved", 10 + i % 7), ("shares", 4 + i % 3), ("views", 900)]]})
    if "/insights" in url:
        bd = params.get("breakdown")
        if params.get("metric") == "follower_demographics" and bd:
            vals = {"age": [("18-24", 400), ("25-34", 300)], "gender": [("F", 450), ("M", 420)],
                    "city": [("Bhubaneswar, Odisha", 500), ("Cuttack, Odisha", 100)]}[bd]
            return Resp({"data": [{"total_value": {"breakdowns": [{"results": [
                {"dimension_values": [k], "value": v} for k, v in vals]}]}}]})
        return Resp({"error": {"message": "unsupported", "code": 100}}, 400)
    return Resp({"error": {"message": "not faked: " + url, "code": 100}}, 400)


@pytest.fixture()
def client(monkeypatch):
    get_cache().clear()
    monkeypatch.setattr(requests.Session, "get", fake_get)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "DEMO_MODE": True,
                      "LLM_PROVIDER": "none", "IG_ACCESS_TOKENS": ["tokA", "badtoken"]})
    return app.test_client()


def test_token_accounts_list_never_leaks_token(client):
    assert client.get("/api/config").json["token_login"] is True
    accts = client.get("/api/auth/token-accounts").json
    assert accts[0]["username"] == "real.band" and "error" in accts[1]
    assert "tokA" not in str(accts)


def test_token_login_pulls_real_posts_and_everything_works(client):
    r = client.post("/api/auth/token-login", json={"index": 0, "niche": "music"}).json
    assert r["user"]["username"] == "real.band" and r["user"]["connected"]
    assert r["posts"] == 30
    assert r["user"]["categories"] == ["music"]
    home = client.get("/api/home").json
    assert home["profile"]["followers"] == 900 and home["insights"]
    aud = client.get("/api/audience").json
    assert aud["available"] and aud["cities"][0]["label"] == "Bhubaneswar"
    v = client.post("/api/verdict", json={"caption": "New gig #livemusic", "day": 4, "hour": 19, "media_type": "REELS"}).json
    assert 1 <= v["score"] <= 99
    assert client.get("/api/memory").json["groups"]
    pid = client.get("/api/posts?limit=1").json[0]["id"]
    assert client.get(f"/api/posts/{pid}/analysis").status_code == 200


def test_bad_token_rejected(client):
    assert client.post("/api/auth/token-login", json={"index": 1}).status_code == 400
    assert client.post("/api/auth/token-login", json={"index": 9}).status_code == 404
