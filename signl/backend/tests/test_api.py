from conftest import login_as


def test_requires_login(client):
    assert client.get("/api/account/overview").status_code == 401


def test_overview_and_best_times(client):
    login_as(client, "spiceroute.kitchen")
    o = client.get("/api/account/overview").json
    assert o["kpis"]["posts"] == 80
    assert o["best_times"]["status"] == "personalized"
    bt = client.get("/api/account/best-times").json
    assert len(bt["grid"]) == 56 and len(bt["top"]) == 3


def test_cold_start_account_still_gets_recommendations(client):
    login_as(client, "notes.by.aarav")
    bt = client.get("/api/account/best-times").json
    assert bt["status"] == "cold_start"
    assert bt["confidence"] < 0.5
    assert bt["top"][0]["score"] > 0
    o = client.get("/api/account/overview").json
    assert o["model"]["kind"] == "pooled"  # falls back to the platform-wide model


def test_review_flags_generic_and_too_many_tags(client):
    login_as(client, "spiceroute.kitchen")
    cap = "Paneer tikka #explore #viral #foodie #instagood #reels #indianfood #mealprep #streetfood #desikhana"
    r = client.post("/api/account/review", json={"caption": cap, "day": 1, "hour": 3}).json
    assert r["predicted_lift"] is not None
    assert any("generic" in t.lower() for t in r["tips"])
    assert {"explore", "viral"} <= {h["tag"] for h in r["hashtags"] if h["verdict"] == "generic"}


def test_captions_fallback_without_llm(client):
    login_as(client, "bytesized.dev")
    r = client.post("/api/account/captions", json={"topic": "my desk setup", "tone": "informative"}).json
    assert r["source"] == "template" and len(r["captions"]) == 3
    assert all("#" in c for c in r["captions"])
    assert client.post("/api/account/captions", json={"topic": ""}).status_code == 400


def test_brand_search_ranks_by_content_not_followers(client):
    login_as(client, "kettleandcrumb")
    res = client.post("/api/brand/search", json={}).json["results"]
    assert {res[0]["creator"]["niche"], res[1]["creator"]["niche"]} == {"food"}
    # tiffin.tales has ~4x fewer followers than offbeat.trails but fits a snack brand far better
    names = [r["creator"]["username"] for r in res]
    assert names.index("tiffin.tales") < names.index("offbeat.trails")


def test_brand_only_endpoint(client):
    login_as(client, "spiceroute.kitchen")
    assert client.post("/api/brand/search", json={"brief": "food"}).status_code == 403


def test_trends_detect_rising_tags_and_manual(client):
    login_as(client, "thrift.and.thread")
    t = client.get("/api/trends").json
    detected = {x["tag"] for x in t["detected"]}
    assert "winterfashion" in detected
    assert all(x["source"] == "detected" for x in t["detected"])
    r = client.post("/api/trends", json={"tag": "#Lehengalook", "niche": "fashion", "note": "seen on explore"})
    assert r.status_code == 201 and r.json["tag"] == "lehengalook"
    assert client.delete(f"/api/trends/{r.json['id']}").status_code == 200


def test_agent_logs_actions(client):
    login_as(client, "liftwith.meera")
    first = client.post("/api/agent/run").json
    kinds = {e["kind"] for e in first}
    assert "adjust" in kinds and "model" in kinds
    log = client.get("/api/agent/log").json
    assert len(log) >= len(first)


def test_instagram_login_disabled_without_keys(client):
    assert client.get("/api/config").json["instagram_enabled"] is False
    assert client.get("/api/auth/instagram/login").status_code == 503
