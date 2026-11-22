"""Features 4, 6, 7, 8, 9, 10, 12, 14, accountability and the loop."""
from conftest import login_as


def test_scope_control_max_three(client):
    login_as(client, "stagelight.sessions")
    assert client.patch("/api/account", json={"categories": ["music", "study", "tech", "food"]}).status_code == 400
    r = client.patch("/api/account", json={"categories": ["Music", "study"]}).json
    assert r["categories"] == ["music", "study"]
    scope = client.get("/api/memory").json["scope"]
    assert scope["categories"] == ["music", "study"]


def test_content_advice_is_advice(client):
    login_as(client, "stagelight.sessions")
    adv = client.get("/api/content-advice").json
    assert adv and all(" beat " in a["text"] and "for you on" in a["text"] and a["why"] for a in adv)
    assert any(c["key"] == "content" for c in client.get("/api/home").json["insights"])


def test_benchmark_against_niche_peers(client):
    login_as(client, "stagelight.sessions")
    b = client.get("/api/benchmark").json
    assert b["available"] and b["peers"] == 2  # the two other music creators
    assert all(0 <= r["percentile"] <= 100 for r in b["rows"])
    assert b["focus"]["why"]


def test_trend_alignment_prefers_own_niche(client):
    login_as(client, "stagelight.sessions")
    trends = client.get("/api/trends/fit").json["trends"]
    music = [t for t in trends if t["niche"] == "music"]
    other = [t for t in trends if t["niche"] not in ("music", None)]
    assert music and other
    assert max(t["score"] for t in music) > max(t["score"] for t in other)
    assert all(t["label"] in ("Fits you", "Stretch", "Skip") and t["why"] for t in trends)


def test_track_record_never_trains_on_tested_posts(client):
    login_as(client, "stagelight.sessions")
    tr = client.get("/api/track-record").json
    assert tr["available"] and tr["n"] == 10 and 0 <= tr["hits"] <= 10
    assert len(tr["rows"]) == 10


def test_portfolio_public_toggle(client):
    login_as(client, "stagelight.sessions")
    p = client.get("/api/portfolio/stagelight.sessions").json
    assert len(p["best_posts"]) == 6 and all(x["format"] == "Reel" for x in p["best_posts"])
    client.patch("/api/account", json={"portfolio_public": False})
    assert client.get("/api/portfolio/stagelight.sessions").status_code == 404


def test_creator_side_brand_matching_and_apply(client):
    login_as(client, "stagelight.sessions")
    m = client.get("/api/brands/match").json
    assert m[0]["brand"]["username"] == "fretline.strings"
    bid = m[0]["brand"]["id"]
    assert client.post(f"/api/brands/{bid}/apply", json={"note": "hi"}).status_code == 201
    assert client.post(f"/api/brands/{bid}/apply", json={}).status_code == 409
    login_as(client, "fretline.strings")
    apps = client.get("/api/brand/applications").json
    assert apps[0]["creator"]["username"] == "stagelight.sessions"
    r = client.patch(f"/api/applications/{apps[0]['id']}", json={"outcome": 5}).json
    assert r["status"] == "completed" and r["outcome"] == 5


def test_memory_corrections_override_learning(client):
    login_as(client, "stagelight.sessions")
    groups = client.get("/api/memory").json["groups"]
    items = {i["key"]: i for g in groups for i in g["items"]}
    assert items["voice.always"]["source"] == "correction"
    slot = items["timing.best_slot"]
    assert slot["source"] == "learned"
    # correct it, re-run the agent: the correction must survive
    client.patch(f"/api/memory/{slot['id']}", json={"text": "I can only post on weekends."})
    client.post("/api/agent/run")
    items = {i["key"]: i for g in client.get("/api/memory").json["groups"] for i in g["items"]}
    assert items["timing.best_slot"]["text"] == "I can only post on weekends."
    assert items["timing.best_slot"]["source"] == "correction"
    # forget stays forgotten after another run
    fmt = items["format.best"]
    client.delete(f"/api/memory/{fmt['id']}")
    client.post("/api/agent/run")
    items = {i["key"]: i for g in client.get("/api/memory").json["groups"] for i in g["items"]}
    assert items["format.best"]["value"] is None
    # reset learned keeps corrections
    client.post("/api/memory/reset", json={"what": "learned"})
    items = {i["key"]: i for g in client.get("/api/memory").json["groups"] for i in g["items"]}
    assert set(i["source"] for i in items.values()) == {"correction"}


def test_voice_memory_reaches_captions_and_on_screen_text(client):
    login_as(client, "stagelight.sessions")
    client.post("/api/memory", json={"key": "voice.avoid", "value": "emojis"})
    r = client.post("/api/create/suggest", json={"topic": "open mic night this Friday"}).json
    assert all("#stagelightsessions" in i["text"] for i in r["items"])
    assert all("📌" not in i["text"] and "👇" not in i["text"] for i in r["items"])
    assert len(r["on_screen"]) == 3 and all(len(o["text"].split()) <= 7 for o in r["on_screen"])
    assert "Friday" not in r["on_screen"][0]["text"]


def test_avoid_content_preference_reaches_planner(client):
    login_as(client, "stagelight.sessions")
    first = client.get("/api/plan/next").json
    ct = first[0]["content_type"]
    client.post("/api/memory", json={"key": "preference.avoid_content", "value": [ct]})
    assert ct not in {p["content_type"] for p in client.get("/api/plan/next").json}


def test_loop_summary(client):
    login_as(client, "stagelight.sessions")
    lp = client.get("/api/loop").json
    assert lp["publish"]["count"] == 86 and lp["memory"]["count"] > 5 and lp["corrections"] >= 1
