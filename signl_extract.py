"""
Signl - Instagram data extraction (Instagram API with Instagram Login)

What it does
  1. Reads one account's posts (caption, type, time, likes, comments).
  2. Reads per-post insights (reach, saved, shares, views, total_interactions,
     plus Reels watch-time metrics where available).
  3. Stores everything in a local SQLite database, tagged data_source = 'real'.

Setup
  pip install requests python-dotenv
  Put your token in a .env file (never commit it):
      IG_ACCESS_TOKEN_ARUSHI=your_long_lived_token
  Run:
      python signl_extract.py --label ARUSHI --db data/raw/signl.db

Notes
  - Uses graph.instagram.com (Instagram Login), not the Facebook Login host.
  - 'impressions' is deprecated by Meta; use 'views'.
  - Metric availability varies by media type and login type. Anything the API
    refuses is skipped and logged, it does not stop the run.
  - Check Meta's current Instagram Media Insights reference before relying on
    a specific metric name.
"""
import argparse
import os
import re
import sqlite3
import time
from datetime import datetime, timezone, timedelta

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # python-dotenv is optional if variables are already set
    pass

BASE = "https://graph.instagram.com"
MEDIA_FIELDS = ("id,caption,media_type,media_product_type,timestamp,"
                "like_count,comments_count,permalink")
COMMON_METRICS = ["reach", "saved", "shares", "views", "total_interactions"]
REEL_METRICS = ["ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]
REFRESH_DAYS = 14          # re-fetch metrics only for posts newer than this
PAUSE_SECONDS = 0.4        # be gentle with the hourly call limit
RATE_LIMIT_CODES = {4, 17, 32, 613}


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(f"HTTP {status} code={code}: {message}")
        self.status, self.code, self.message = status, code, message


def redact(text, token):
    """Never let a token appear in logs or error messages."""
    if token:
        text = text.replace(token, "***")
    return re.sub(r"access_token=[^&\s]+", "access_token=***", text)


def api_get(url, params, token, retries=3):
    params = dict(params or {})
    params["access_token"] = token
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, params=params, timeout=30)
        except requests.RequestException as e:
            if attempt == retries:
                raise ApiError(0, None, redact(str(e), token))
            time.sleep(2 * attempt)
            continue
        if r.status_code == 200:
            return r.json()
        try:
            err = r.json().get("error", {})
        except ValueError:
            err = {}
        code, msg = err.get("code"), err.get("message", r.text[:200])
        if (r.status_code == 429 or code in RATE_LIMIT_CODES) and attempt < retries:
            print(f"  rate limit hit, waiting 60s (attempt {attempt})")
            time.sleep(60)
            continue
        raise ApiError(r.status_code, code, redact(msg, token))
    raise ApiError(0, None, "retries exhausted")


def get_profile(token):
    fields = "user_id,username,account_type,followers_count,media_count"
    return api_get(f"{BASE}/me", {"fields": fields}, token)


def get_posts(token, max_posts=200):
    posts, url, params = [], f"{BASE}/me/media", {"fields": MEDIA_FIELDS, "limit": 50}
    while url and len(posts) < max_posts:
        data = api_get(url, params, token)
        posts += data.get("data", [])
        nxt = data.get("paging", {}).get("next")
        # the next-page URL already carries every parameter, including the token,
        # so strip the token and let api_get add it back (avoids duplicates in logs)
        url = re.sub(r"([?&])access_token=[^&]+&?", r"\1", nxt).rstrip("?&") if nxt else None
        params = {}
        time.sleep(PAUSE_SECONDS)
    return posts[:max_posts]


def _value(item):
    """Insights come as values[0].value or total_value.value."""
    if item.get("values"):
        return item["values"][0].get("value")
    return item.get("total_value", {}).get("value")


def get_post_insights(media_id, product_type, token):
    metrics = COMMON_METRICS + (REEL_METRICS if product_type == "REELS" else [])
    out, skipped = {}, {}
    try:  # fast path: ask for everything at once
        data = api_get(f"{BASE}/{media_id}/insights", {"metric": ",".join(metrics)}, token)
        for item in data.get("data", []):
            out[item["name"]] = _value(item)
        return out, skipped
    except ApiError as e:
        if e.status not in (400, 403):
            raise
        skipped["_all"] = e.message
    # slow path: one metric at a time so one bad metric does not block the rest
    for m in metrics:
        try:
            data = api_get(f"{BASE}/{media_id}/insights", {"metric": m}, token)
            for item in data.get("data", []):
                out[item["name"]] = _value(item)
        except ApiError as e:
            skipped[m] = e.message
        time.sleep(PAUSE_SECONDS)
    return out, skipped


SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
  ig_user_id TEXT PRIMARY KEY, username TEXT, account_type TEXT,
  followers_count INTEGER, media_count INTEGER, owner_label TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS posts (
  ig_media_id TEXT PRIMARY KEY, ig_user_id TEXT, media_type TEXT, product_type TEXT,
  caption TEXT, hashtags TEXT, posted_at_utc TEXT, permalink TEXT,
  likes INTEGER, comments INTEGER, data_source TEXT DEFAULT 'real');
CREATE TABLE IF NOT EXISTS post_metrics (
  ig_media_id TEXT PRIMARY KEY, reach INTEGER, saved INTEGER, shares INTEGER,
  views INTEGER, total_interactions INTEGER, avg_watch_time_ms REAL,
  total_watch_time_ms REAL, fetched_at TEXT, missing TEXT, data_source TEXT DEFAULT 'real');
"""


def extract_hashtags(caption):
    return " ".join(sorted(set(t.lower() for t in re.findall(r"#\w+", caption or ""))))


def save_account(db, prof, label):
    db.execute("INSERT OR REPLACE INTO accounts VALUES (?,?,?,?,?,?,?)", (
        str(prof.get("user_id") or prof.get("id")), prof.get("username"), prof.get("account_type"),
        prof.get("followers_count"), prof.get("media_count"), label,
        datetime.now(timezone.utc).isoformat()))


def save_post(db, ig_user_id, p):
    db.execute("INSERT OR REPLACE INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,'real')", (
        p["id"], ig_user_id, p.get("media_type"), p.get("media_product_type"),
        p.get("caption"), extract_hashtags(p.get("caption")), p.get("timestamp"),
        p.get("permalink"), p.get("like_count"), p.get("comments_count")))


def save_metrics(db, media_id, m, skipped):
    db.execute("INSERT OR REPLACE INTO post_metrics VALUES (?,?,?,?,?,?,?,?,?,?,'real')", (
        media_id, m.get("reach"), m.get("saved"), m.get("shares"), m.get("views"),
        m.get("total_interactions"), m.get("ig_reels_avg_watch_time"),
        m.get("ig_reels_video_view_total_time"),
        datetime.now(timezone.utc).isoformat(),
        "; ".join(f"{k}: {v}"[:120] for k, v in skipped.items() if k != "_all") or None))


def needs_metrics(db, media_id, timestamp):
    """Skip posts already fetched and older than REFRESH_DAYS (saves API calls)."""
    row = db.execute("SELECT fetched_at FROM post_metrics WHERE ig_media_id=?", (media_id,)).fetchone()
    if row is None:
        return True
    try:
        posted = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S%z")
    except (TypeError, ValueError):
        return True
    return datetime.now(timezone.utc) - posted < timedelta(days=REFRESH_DAYS)


def run(label, db_path, max_posts):
    token = os.environ.get(f"IG_ACCESS_TOKEN_{label.upper()}")
    if not token:
        raise SystemExit(f"Set IG_ACCESS_TOKEN_{label.upper()} in your .env file first.")
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)

    prof = get_profile(token)
    print(f"Connected: @{prof.get('username')} ({prof.get('account_type')}), "
          f"{prof.get('media_count')} media")
    save_account(db, prof, label)
    uid = str(prof.get("user_id") or prof.get("id"))

    posts = get_posts(token, max_posts)
    print(f"Fetched {len(posts)} posts")
    fetched = no_metrics = 0
    for p in posts:
        save_post(db, uid, p)
        if not needs_metrics(db, p["id"], p.get("timestamp")):
            continue
        try:
            m, skipped = get_post_insights(p["id"], p.get("media_product_type"), token)
        except ApiError as e:
            print(f"  insights failed for {p['id']}: {e}")
            continue
        if m:
            save_metrics(db, p["id"], m, skipped)
            fetched += 1
        else:
            no_metrics += 1
            save_metrics(db, p["id"], {}, skipped)
        time.sleep(PAUSE_SECONDS)
    db.commit()
    db.close()
    print(f"Metrics stored for {fetched} posts, {no_metrics} had none "
          f"(new/low-view posts often return empty or 'Not enough viewers').")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Extract Instagram posts and insights into SQLite")
    ap.add_argument("--label", required=True, help="account label, e.g. ARUSHI (token var IG_ACCESS_TOKEN_ARUSHI)")
    ap.add_argument("--db", default="data/raw/signl.db")
    ap.add_argument("--max-posts", type=int, default=200)
    a = ap.parse_args()
    run(a.label, a.db, a.max_posts)
