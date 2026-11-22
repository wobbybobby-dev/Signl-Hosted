"""Instagram API with Instagram Login (Business Login for Instagram).

This login type does NOT need a Facebook Page linked to the account — the creator
just logs in with their Instagram professional (Creator/Business) account.

Docs: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login
"""
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests

from .cache import get_cache

AUTH_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH = "https://graph.instagram.com"
SCOPES = "instagram_business_basic,instagram_business_manage_insights"

HASHTAG_RE = re.compile(r"#([\wऀ-ॿ]+)", re.UNICODE)

# Metrics differ per media type; we ask for the richest set and fall back if Meta rejects it.
METRICS_FEED = "reach,likes,comments,saved,shares,views"
METRICS_REELS = "reach,likes,comments,saved,shares,views"
METRICS_NO_VIEWS = "reach,likes,comments,saved,shares"
METRICS_FALLBACK = "reach,saved"


class InstagramError(Exception):
    pass


class RateLimited(InstagramError):
    pass


def parse_hashtags(caption):
    seen, out = set(), []
    for tag in HASHTAG_RE.findall(caption or ""):
        t = tag.lower()
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def new_state():
    return secrets.token_urlsafe(24)


class InstagramClient:
    def __init__(self, config, session=None):
        self.cfg = config
        self.http = session or requests.Session()
        self.cache = get_cache(config.REDIS_URL)
        self.calls_made = 0

    # ---------- OAuth ----------
    def authorize_url(self, state):
        q = {
            "client_id": self.cfg.IG_APP_ID,
            "redirect_uri": self.cfg.IG_REDIRECT_URI,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
        }
        return f"{AUTH_URL}?{urlencode(q)}"

    def exchange_code(self, code):
        """code -> short-lived token -> long-lived (60 day) token."""
        r = self.http.post(
            TOKEN_URL,
            data={
                "client_id": self.cfg.IG_APP_ID,
                "client_secret": self.cfg.IG_APP_SECRET,
                "grant_type": "authorization_code",
                "redirect_uri": self.cfg.IG_REDIRECT_URI,
                "code": code,
            },
            timeout=20,
        )
        body = self._json(r)
        short = body["access_token"]
        long_lived = self._raw_get(
            f"{GRAPH}/access_token",
            {"grant_type": "ig_exchange_token", "client_secret": self.cfg.IG_APP_SECRET, "access_token": short},
        )
        return {
            "access_token": long_lived["access_token"],
            "expires_at": _expiry(long_lived.get("expires_in", 5184000)),
            "user_id": str(body.get("user_id", "")),
        }

    def refresh_token(self, token):
        body = self._raw_get(f"{GRAPH}/refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": token})
        return {"access_token": body["access_token"], "expires_at": _expiry(body.get("expires_in", 5184000))}

    # ---------- Data ----------
    def profile(self, token, user_key):
        return self.get(
            "me",
            {"fields": "user_id,username,name,account_type,followers_count,follows_count,media_count,biography,profile_picture_url"},
            token,
            user_key,
            ttl=900,
        )

    def media(self, token, user_key, limit=100):
        fields = "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count,media_url,thumbnail_url"
        items, after = [], None
        while len(items) < limit:
            params = {"fields": fields, "limit": min(50, limit - len(items))}
            if after:
                params["after"] = after
            page = self.get("me/media", params, token, user_key, ttl=900)
            items.extend(page.get("data", []))
            after = page.get("paging", {}).get("cursors", {}).get("after")
            if not after or not page.get("paging", {}).get("next"):
                break
        return items

    def media_insights(self, token, user_key, media_id, is_reel, ttl=6 * 3600):
        metrics = METRICS_REELS if is_reel else METRICS_FEED
        for m in (metrics, METRICS_NO_VIEWS, METRICS_FALLBACK):
            try:
                body = self.get(f"{media_id}/insights", {"metric": m}, token, user_key, ttl=ttl)
                return {row["name"]: (row.get("values") or [{}])[0].get("value", 0) for row in body.get("data", [])}
            except RateLimited:
                raise
            except InstagramError:
                continue
        return {}

    def follower_demographics(self, token, user_key, ig_id):
        """Age / gender / city of followers. Instagram only returns this for 100+ followers."""
        out = {}
        for dim in ("age", "gender", "city"):
            try:
                body = self.get(f"{ig_id}/insights", {"metric": "follower_demographics", "period": "lifetime",
                                                      "metric_type": "total_value", "breakdown": dim},
                                token, user_key, ttl=12 * 3600)
                results = body["data"][0]["total_value"]["breakdowns"][0]["results"]
                out[dim] = {r["dimension_values"][0]: r["value"] for r in results}
            except (InstagramError, KeyError, IndexError):
                continue
        try:
            body = self.get(f"{ig_id}/insights", {"metric": "online_followers", "period": "lifetime"}, token, user_key, ttl=12 * 3600)
            vals = body["data"][0]["values"]
            out["online"] = (vals[-1] or {}).get("value", {}) if vals else {}
        except (InstagramError, KeyError, IndexError):
            pass
        return out

    def account_daily(self, token, user_key, ig_id, days=30):
        """Daily new followers and daily reach for the last `days` (Instagram's maximum is 30)."""
        import time
        until = int(time.time())
        since = until - days * 86400
        out = {}
        for metric in ("follower_count", "reach"):
            try:
                body = self.get(f"{ig_id}/insights", {"metric": metric, "period": "day", "since": since, "until": until},
                                token, user_key, ttl=6 * 3600)
                for row in body.get("data", []):
                    out[row["name"]] = [(v["end_time"][:10], v.get("value", 0)) for v in row.get("values", [])]
            except (InstagramError, KeyError):
                continue
        return out

    # ---------- plumbing ----------
    def get(self, path, params, token, user_key, ttl=600):
        cache_key = f"ig:{user_key}:{path}:{sorted(params.items())}"
        hit = self.cache.get(cache_key) if ttl else None
        if hit is not None:
            return hit
        self._spend(user_key)
        body = self._raw_get(f"{GRAPH}/{self.cfg.IG_API_VERSION}/{path}", {**params, "access_token": token})
        if ttl:
            self.cache.set(cache_key, body, ttl)
        return body

    def _spend(self, user_key):
        hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
        used = self.cache.incr(f"rl:{user_key}:{hour}", 3600)
        if used > self.cfg.IG_CALLS_PER_HOUR:
            raise RateLimited(f"Hourly budget of {self.cfg.IG_CALLS_PER_HOUR} Instagram calls used; try again later")
        self.calls_made += 1

    def _raw_get(self, url, params):
        r = self.http.get(url, params=params, timeout=20)
        return self._json(r)

    @staticmethod
    def _json(r):
        try:
            body = r.json()
        except ValueError:
            raise InstagramError(f"Instagram returned non-JSON ({r.status_code})")
        if r.status_code >= 400 or "error" in body:
            err = body.get("error", {})
            msg = err.get("message") if isinstance(err, dict) else str(err)
            if r.status_code == 429 or (isinstance(err, dict) and err.get("code") in (4, 17, 32, 613)):
                raise RateLimited(msg or "Rate limited by Instagram")
            raise InstagramError(msg or body.get("error_message") or f"HTTP {r.status_code}")
        return body


def _expiry(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=int(seconds))).replace(tzinfo=None)


def sync_user(client, user, db, Post, max_posts=100):
    """Pull profile + media + insights for one connected user into the DB."""
    key = user.ig_user_id or user.id
    prof = client.profile(user.access_token, key)
    user.username = prof.get("username", user.username)
    user.display_name = prof.get("name") or user.display_name
    user.followers = prof.get("followers_count", user.followers) or 0
    user.following = prof.get("follows_count", user.following) or 0
    if prof.get("profile_picture_url"):
        from .media import download
        user.avatar_url = prof["profile_picture_url"]
        download(user.avatar_url, "avatars", user.id, overwrite=True)
    user.media_count = prof.get("media_count", user.media_count) or 0
    if prof.get("biography") and user.role == "creator" and not user.bio:
        user.bio = prof["biography"]

    media = client.media(user.access_token, key, limit=max_posts)
    existing = {p.ig_media_id: p for p in Post.query.filter_by(user_id=user.id).all()}
    new_count = 0
    for i, m in enumerate(media):
        post = existing.get(m["id"])
        if post is None:
            post = Post(user_id=user.id, ig_media_id=m["id"])
            db.session.add(post)
            new_count += 1
        cap = m.get("caption") or ""
        post.caption = cap
        post.hashtags = " ".join(parse_hashtags(cap))
        is_reel = m.get("media_product_type") == "REELS"
        post.media_type = "REELS" if is_reel else m.get("media_type", "IMAGE")
        post.permalink = m.get("permalink")
        # cover image: thumbnail for videos/Reels, the image itself otherwise (carousels return the first image)
        cover = m.get("thumbnail_url") or (m.get("media_url") if m.get("media_type") != "VIDEO" else None)
        if cover:
            post.image_url = cover
        post.timestamp = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(timezone.utc).replace(tzinfo=None)
        post.likes = m.get("like_count", 0) or 0
        post.comments = m.get("comments_count", 0) or 0
        # insights cost one call each, so only the newest N posts
        if i < client.cfg.IG_INSIGHTS_POSTS:
            ins = client.media_insights(user.access_token, key, m["id"], is_reel)
            if ins:
                post.reach = ins.get("reach") or post.reach
                post.saves = ins.get("saved", post.saves) or 0
                post.shares = ins.get("shares", post.shares) or 0
                post.views = ins.get("views", post.views)
    db.session.flush()
    from .media import download
    for p in Post.query.filter_by(user_id=user.id).all():
        if p.image_url:
            download(p.image_url, "posts", p.id)
    from .content import classify_posts
    all_caps = [c for (c,) in db.session.query(Post.caption).all()]
    classify_posts(Post.query.filter_by(user_id=user.id).all(), client.cfg, all_caps)
    user.last_synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return {"posts": len(media), "new": new_count, "api_calls": client.calls_made}


def snapshot_recent(client, user, db, Post, PostSnapshot, max_age_hours=48):
    """Record a snapshot of each post younger than 48h. Run hourly (see jobs.py)."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    key = user.ig_user_id or user.id
    posts = Post.query.filter(Post.user_id == user.id, Post.timestamp >= now - timedelta(hours=max_age_hours)).all()
    for p in posts:
        ins = client.media_insights(user.access_token, key, p.ig_media_id, p.media_type == "REELS", ttl=0)
        if ins:
            db.session.add(PostSnapshot(post_id=p.id, hours=round((now - p.timestamp).total_seconds() / 3600, 2),
                                        reach=ins.get("reach"), saves=ins.get("saved"), shares=ins.get("shares"),
                                        views=ins.get("views")))
    db.session.commit()
    return len(posts)


def store_daily(client, user, db, AccountSnapshot):
    """Rebuild the daily follower series from Instagram's 'new followers per day' and today's total,
    and store daily reach. Safe to run repeatedly (upserts by day)."""
    from datetime import date as _date
    data = client.account_daily(user.access_token, user.ig_user_id or user.id, user.ig_user_id)
    rows = {}
    new = sorted(data.get("follower_count", []))
    level = user.followers or 0
    rows[_date.today()] = {"followers": level}
    for day, n in reversed(new):  # walk back from today's total
        d = _date.fromisoformat(day)
        rows.setdefault(d, {})["followers"] = level
        level -= int(n or 0)
    for day, r in data.get("reach", []):
        rows.setdefault(_date.fromisoformat(day), {})["reach"] = int(r or 0)
    for d, vals in rows.items():
        snap = AccountSnapshot.query.filter_by(user_id=user.id, day=d).first()
        if snap is None:
            snap = AccountSnapshot(user_id=user.id, day=d)
            db.session.add(snap)
        for k, v in vals.items():
            setattr(snap, k, v)
    db.session.commit()
    return len(rows)
