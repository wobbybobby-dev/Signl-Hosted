"""Growth forecast and the thumbnail CNN."""
import io
import random

import numpy as np
import pytest
from PIL import Image

from conftest import login_as


def test_forecast_models_compete(client):
    login_as(client, "stagelight.sessions")
    f = client.get("/api/forecast").json
    assert f["available"] and f["days_of_history"] >= 100
    fl = f["followers"]
    assert set(fl["backtest_mae"]) >= {"naive", "trend"}
    assert fl["winner"] in fl["backtest_mae"]
    assert len(fl["forecast"]) == 30
    assert all(p["low"] <= p["value"] <= p["high"] for p in fl["forecast"])
    assert "reach" in f and len(f["reach"]["forecast"]) == 30


def _cover(rng, good):
    """Synthetic covers: 'good' ones are bright and warm, others dark and blue."""
    a = np.zeros((96, 96, 3), dtype=np.uint8)
    base = (230, 150, 60) if good else (30, 40, 110)
    a[:] = base
    for _ in range(6):
        x, y, s = rng.randint(0, 80), rng.randint(0, 80), rng.randint(5, 16)
        a[y:y + s, x:x + s] = [max(0, min(255, c + rng.randint(-40, 40))) for c in base]
    return Image.fromarray(a)


@pytest.fixture()
def covers(app, tmp_path, monkeypatch):
    pytest.importorskip("torch")
    import signl.media as media
    import signl.thumbnails as th
    from signl.models import Post, User, db

    monkeypatch.setattr(media, "MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(th, "EMB_DIR", str(tmp_path / "emb"))
    app.extensions["signl_cfg"].THUMB_PRETRAINED = False  # no download in tests
    rng = random.Random(3)
    with app.app_context():
        u = User.query.filter_by(username="stagelight.sessions").first()
        from signl.services import user_df
        df = user_df(u)
        med = df.lift.median()
        for r in df.itertuples():
            p = db.session.get(Post, int(r.post_id))
            p.image_url = "https://example.invalid/x.jpg"
            _cover(rng, r.lift > med).save(media.path_for("posts", p.id))
        db.session.commit()
    th._cache.clear()
    return rng


def test_thumbnail_scorer_ranks_and_explains(client, covers):
    login_as(client, "stagelight.sessions")
    st = client.get("/api/thumbnails/status").json
    assert st["torch"] and st["available"] and st["images"] >= 20
    files = []
    for i, good in enumerate([False, True]):
        buf = io.BytesIO()
        _cover(covers, good).save(buf, format="PNG")
        buf.seek(0)
        files.append((buf, f"cover{i}.png"))
    r = client.post("/api/thumbnails/score", data={"images": files}, content_type="multipart/form-data").json
    res = r["results"]
    assert [x["rank"] for x in res] == [1, 2]
    assert res[0]["name"] == "cover1.png"  # the bright warm one, like the posts that did well
    assert res[0]["heatmap"].startswith("data:image/png;base64,")
    assert res[0]["look_alikes"] and res[0]["why"]


def test_thumbnail_needs_images(client, app):
    pytest.importorskip("torch")
    import signl.thumbnails as th
    th._cache.clear()
    login_as(client, "spiceroute.kitchen")
    st = client.get("/api/thumbnails/status").json
    assert st["torch"] and not st["available"] and "at least" in st["message"]
