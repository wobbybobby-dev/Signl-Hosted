"""The seven creator screens."""
from conftest import login_as


def test_home_dashboard(client):
    login_as(client, "stagelight.sessions")
    h = client.get("/api/home").json
    assert h["profile"]["followers"] == 4200 and h["profile"]["following"] == 310
    assert {s["key"] for s in h["stats"]} == {"reach", "views", "saves", "shares"}
    cards = {c["key"]: c for c in h["insights"]}
    assert {"time", "format", "hashtag"} <= set(cards)
    assert all(c["confidence"] in ("High", "Medium", "Low") and c["why"] for c in cards.values())


def test_audience(client):
    login_as(client, "stagelight.sessions")
    a = client.get("/api/audience").json
    assert a["available"] and a["cities"][0]["label"] == "Bhubaneswar"
    assert abs(sum(x["pct"] for x in a["ages"]) - 100) <= 2
    assert a["active"]["text"].startswith("Evenings")


def test_create_suggestions(client):
    login_as(client, "stagelight.sessions")
    r = client.post("/api/create/suggest", json={"topic": "open mic night"}).json
    assert len(r["items"]) == 3 and all(i["label"] for i in r["items"])
    assert any(h["tested"] for h in r["hashtags"])
    assert r["best_time"]["text"]


def test_verdict_and_fixes(client):
    login_as(client, "stagelight.sessions")
    v = client.post("/api/verdict", json={"caption": "Open mic is back #viral", "day": 0, "hour": 3, "media_type": "REELS"}).json
    assert 1 <= v["score"] <= 99 and v["confidence"] in ("High", "Medium", "Low")
    ids = {f["id"] for f in v["fixes"]}
    assert {"time", "save", "generic"} <= ids
    # applying the fixes should not make the prediction worse
    fix = {f["id"]: f["patch"] for f in v["fixes"]}
    cap = "Open mic is back. " + fix["save"]["append"] + " #" + " #".join(fix.get("tags", {}).get("add_tags", ["livemusic"]))
    v2 = client.post("/api/verdict", json={"caption": cap, "day": fix["time"]["day"], "hour": fix["time"]["hour"], "media_type": "REELS"}).json
    assert v2["score"] >= v["score"]
    assert "time" not in {f["id"] for f in v2["fixes"]}


def test_post_analysis_uses_only_older_posts(client):
    login_as(client, "stagelight.sessions")
    post = client.get("/api/posts?limit=1").json[0]
    a = client.get(f"/api/posts/{post['id']}/analysis").json
    assert {m["metric"] for m in a["metrics"]} == {"reach", "saves", "shares"}
    assert a["status"] in ("Beat prediction", "Below prediction", "On prediction")
    assert len(a["curve"]) >= 5 and a["who"]["followers"] + a["who"]["non_followers"] == 100
    assert a["insight"]["why"]


def test_plan_learns_from_skips(client):
    login_as(client, "stagelight.sessions")
    first = client.get("/api/plan/next").json
    assert 1 <= len(first) <= 3 and all(p["why"] for p in first)
    top = first[0]
    for _ in range(3):
        client.post("/api/feedback", json={"kind": "plan", "key": top["key"], "action": "skip"})
    after = client.get("/api/plan/next").json
    assert after[0]["key"] != top["key"]
    before = len(client.get("/api/plan").json)
    r = client.post("/api/plan", json={**after[0]})
    assert r.status_code == 201 and r.json["date"]  # placed on the next matching weekday
    assert len(client.get("/api/plan").json) == before + 1


def test_chat_intents(client):
    login_as(client, "stagelight.sessions")
    for q, intent in [("Why did my last Reel get fewer saves?", "why_last"), ("What should I post Friday?", "what_to_post"),
                      ("Best time this week", "best_time"), ("Rewrite my caption", "rewrite"),
                      ("Compare to last month", "compare")]:
        r = client.post("/api/chat", json={"message": q}).json
        assert r["intent"] == intent and r["answer"], q
    assert "Friday" in client.post("/api/chat", json={"message": "What should I post Friday?"}).json["answer"]


def test_model_info(client):
    login_as(client, "stagelight.sessions")
    m = client.get("/api/model").json
    assert m["predictor"]["kind"] == "personal"
    assert set(m["predictor"]["eval"]) == {"reach", "saves", "shares"}


def test_plan_calendar(client):
    login_as(client, "stagelight.sessions")
    cal = client.get("/api/plan/calendar").json
    assert len(cal["planned"]) >= 1 and cal["best_days"]
    assert all(p["date"].startswith(cal["month"]) for p in cal["planned"] + cal["posted"])
    r = client.post("/api/plan", json={"title": "Gig poster", "date": cal["today"], "hour": 19})
    assert r.status_code == 201 and r.json["date"] == cal["today"]
    moved = client.patch(f"/api/plan/{r.json['id']}", json={"date": "2030-01-07"}).json
    assert moved["date"] == "2030-01-07" and moved["day"] == 0
    assert client.post("/api/plan", json={"title": ""}).status_code == 400
