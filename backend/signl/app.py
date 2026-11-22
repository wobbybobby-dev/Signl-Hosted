import os
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from functools import wraps

from flask import Flask, abort, jsonify, redirect, request, send_from_directory, session

import json

from . import captions as captions_mod
from . import chat as chat_mod
from . import features as feat
from . import insights
from . import memory as mem
from .content import detect_hooks, first_line
from .instagram import HASHTAG_RE
from .predictor import summary as predict_summary
from .recommender import platform_prior
from .agent import run_agent
from .config import Config
from .instagram import InstagramClient, InstagramError, new_state, parse_hashtags, sync_user
from .matching import rank_creators
from .models import AccountSnapshot, ActionLog, Application, Audience, Feedback, Memory, PlanItem, Post, PostSnapshot, Trend, User, db, utcnow
from .insights import DAY_NAMES
from .recommender import best_times, hashtag_table, model_summary, review_post
from .services import classifier, context_for, peer_df, pooled_df, predictor_for, scope_info, user_df
from .trends import detect_trends

FRONTEND_DIST = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist")


def create_app(overrides=None):
    app = Flask(__name__, static_folder=None)
    cfg = Config()
    app.config.from_object(cfg)
    if overrides:
        app.config.update(overrides)
        for k, v in overrides.items():
            setattr(cfg, k, v)
    app.extensions["signl_cfg"] = cfg
    db.init_app(app)

    with app.app_context():
        db.create_all()
        if cfg.DEMO_MODE and not User.query.filter_by(is_demo=True).first():
            from .seed import seed
            seed(reset=False)

    register_routes(app, cfg)
    return app


def err(msg, code=400):
    return jsonify({"error": msg}), code


def current_user():
    uid = session.get("uid")
    return db.session.get(User, uid) if uid else None


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        u = current_user()
        if not u:
            return err("Not logged in", 401)
        return fn(u, *a, **kw)
    return wrapper


def brand_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(u, *a, **kw):
        if u.role != "brand":
            return err("Brand accounts only", 403)
        return fn(u, *a, **kw)
    return wrapper


def register_routes(app, cfg):
    # ------------------------------------------------------------ meta / auth
    @app.get("/api/config")
    def config():
        return jsonify({
            "instagram_enabled": cfg.instagram_enabled,
            "token_login": bool(cfg.IG_ACCESS_TOKENS),
            "demo_mode": cfg.DEMO_MODE,
            "llm_provider": cfg.LLM_PROVIDER if cfg.LLM_PROVIDER in captions_mod.DEFAULT_MODELS else "template",
        })

    @app.get("/api/auth/demo-accounts")
    def demo_accounts():
        if not cfg.DEMO_MODE:
            return jsonify([])
        users = User.query.filter_by(is_demo=True).order_by(User.role.desc(), User.id).all()
        return jsonify([{**u.to_dict(), "posts": len(u.posts)} for u in users])

    @app.post("/api/auth/demo")
    def demo_login():
        if not cfg.DEMO_MODE:
            return err("Demo mode is off", 403)
        u = db.session.get(User, (request.json or {}).get("user_id"))
        if not u or not u.is_demo:
            return err("Unknown demo account", 404)
        session["uid"] = u.id
        return jsonify(u.to_dict())

    @app.get("/api/auth/me")
    def me():
        u = current_user()
        return jsonify(u.to_dict() if u else None)

    @app.post("/api/auth/logout")
    def logout():
        session.clear()
        return jsonify({"ok": True})

    @app.get("/api/auth/instagram/login")
    def ig_login():
        if not cfg.instagram_enabled:
            return err("Instagram login isn't configured. Set IG_APP_ID and IG_APP_SECRET.", 503)
        session["ig_state"] = new_state()
        session["ig_role"] = "brand" if request.args.get("role") == "brand" else "creator"
        return redirect(InstagramClient(cfg).authorize_url(session["ig_state"]))

    @app.get("/api/auth/instagram/callback")
    def ig_callback():
        if request.args.get("error"):
            return redirect(f"{cfg.FRONTEND_URL}/?error={request.args.get('error_description', 'Login cancelled')}")
        if not request.args.get("state") or request.args.get("state") != session.pop("ig_state", None):
            return err("Login expired or invalid state. Try again.", 400)
        client = InstagramClient(cfg)
        try:
            tok = client.exchange_code(request.args.get("code", ""))
            prof = client.profile(tok["access_token"], tok["user_id"] or "new")
        except InstagramError as e:
            return redirect(f"{cfg.FRONTEND_URL}/?error={e}")
        ig_id = str(prof.get("user_id") or prof.get("id") or tok["user_id"])
        u = User.query.filter_by(ig_user_id=ig_id).first()
        if not u:
            uname = prof.get("username") or f"ig_{ig_id}"
            if User.query.filter_by(username=uname).first():
                uname = f"{uname}_{ig_id[-4:]}"
            u = User(username=uname, ig_user_id=ig_id, role=session.pop("ig_role", "creator"))
            db.session.add(u)
        u.access_token, u.token_expires_at = tok["access_token"], tok["expires_at"]
        db.session.commit()
        try:
            sync_user(client, u, db, Post)
        except InstagramError:
            pass  # they can retry from the dashboard; don't block login
        session["uid"] = u.id
        return redirect(f"{cfg.FRONTEND_URL}/")

    @app.get("/api/auth/token-accounts")
    def token_accounts():
        """Accounts whose access tokens are in .env (IG_ACCESS_TOKEN). Shows username only, never the token."""
        client = InstagramClient(cfg)
        out = []
        for i, tok in enumerate(cfg.IG_ACCESS_TOKENS):
            try:
                p = client.profile(tok, f"tok{i}")
                existing = User.query.filter_by(ig_user_id=str(p.get("user_id") or p.get("id"))).first()
                out.append({"index": i, "username": p.get("username"), "followers": p.get("followers_count"),
                            "picture": p.get("profile_picture_url"),
                            "posts": p.get("media_count"), "account_type": p.get("account_type"),
                            "connected_before": bool(existing), "niche": existing.niche if existing else None})
            except InstagramError as e:
                out.append({"index": i, "error": str(e)})
        return jsonify(out)

    @app.post("/api/auth/token-login")
    def token_login():
        body = request.json or {}
        try:
            i = int(body.get("index", 0))
            tok = cfg.IG_ACCESS_TOKENS[i]
        except (ValueError, IndexError):
            return err("No such account in IG_ACCESS_TOKEN", 404)
        client = InstagramClient(cfg)
        try:
            prof = client.profile(tok, f"tok{i}")
        except InstagramError as e:
            return err(f"Instagram rejected this token: {e}", 400)
        ig_id = str(prof.get("user_id") or prof.get("id"))
        u = User.query.filter_by(ig_user_id=ig_id).first()
        if not u:
            uname = prof.get("username") or f"ig_{ig_id}"
            if User.query.filter_by(username=uname).first():
                uname = f"{uname}_{ig_id[-4:]}"
            u = User(username=uname, ig_user_id=ig_id, role="brand" if body.get("role") == "brand" else "creator")
            db.session.add(u)
        if prof.get("profile_picture_url"):
            u.avatar_url = prof["profile_picture_url"]
        niche = (body.get("niche") or "").strip().lower()
        if niche:
            u.niche = niche
            if not u.categories:
                u.categories = niche
        u.access_token = tok
        db.session.commit()
        problems = []
        try:
            sync_user(client, u, db, Post)
        except InstagramError as e:
            problems.append(f"Sync: {e}")
        try:
            from .instagram import store_daily
            store_daily(client, u, db, AccountSnapshot)
        except InstagramError as e:
            problems.append(f"Daily history: {e}")
        try:
            demo = client.follower_demographics(tok, ig_id, ig_id)
            if demo:
                db.session.add(Audience(user_id=u.id, payload=json.dumps(demo)))
                db.session.commit()
        except InstagramError as e:
            problems.append(f"Audience: {e}")
        try:
            run_agent(u, cfg, client)
        except Exception as e:  # recommendations can be re-run from Home
            problems.append(f"Recommendations: {type(e).__name__}")
        session["uid"] = u.id
        return jsonify({"user": u.to_dict(), "posts": Post.query.filter_by(user_id=u.id).count(), "problems": problems})

    @app.get("/api/media/avatar/<int:uid>")
    def avatar(uid):
        from .media import download, existing
        u = db.session.get(User, uid)
        p = existing("avatars", uid) or (download(u.avatar_url, "avatars", uid) if u and u.avatar_url else None)
        if not p and u and u.avatar_url:
            return redirect(u.avatar_url)  # couldn't save a copy: let the browser try Instagram's link
        if not p:
            abort(404)
        return send_from_directory(os.path.dirname(p), os.path.basename(p), max_age=3600)

    @app.get("/api/media/post/<int:pid>")
    @login_required
    def post_image(u, pid):
        from .media import download, existing
        post = db.session.get(Post, pid)
        if not post or post.user_id != u.id:
            abort(404)
        p = existing("posts", pid) or (download(post.image_url, "posts", pid) if post.image_url else None)
        if not p:
            abort(404)
        return send_from_directory(os.path.dirname(p), os.path.basename(p), max_age=3600)

    @app.patch("/api/account")
    @login_required
    def update_account(u):
        body = request.json or {}
        for field in ("niche", "bio", "timezone", "display_name"):
            if field in body:
                setattr(u, field, (body[field] or "").strip()[:2000])
        if "discoverable" in body:
            u.discoverable = bool(body["discoverable"])
        if "portfolio_public" in body:
            u.portfolio_public = bool(body["portfolio_public"])
        if "categories" in body:
            cats = [str(c).strip().lower() for c in (body["categories"] or []) if str(c).strip()]
            if len(cats) > 3:
                return err("Pick up to 3 categories")
            u.categories = ",".join(dict.fromkeys(cats))
        db.session.commit()
        return jsonify(u.to_dict())

    # ------------------------------------------------------------ account analytics (creators and brands)
    @app.get("/api/account/overview")
    @login_required
    def overview(u):
        df, prior, model = context_for(u)
        bt = best_times(df, prior)
        tags = hashtag_table(df)
        if df.empty:
            return jsonify({"user": u.to_dict(), "empty": True, "best_times": bt, "model": model_summary(model)})
        now = utcnow()
        weekly = (df.assign(week=df.ts.dt.to_period("W").dt.start_time)
                    .groupby("week").agg(er=("er", "median"), posts=("er", "size")).reset_index().tail(26))
        by_media = df.groupby("media_type")["lift"].agg(["mean", "size"]).reset_index()
        return jsonify({
            "user": u.to_dict(),
            "empty": False,
            "kpis": {
                "posts": int(len(df)),
                "posts_30d": int((df.ts >= now - timedelta(days=30)).sum()),
                "median_er": round(float(df.er.median()) * 100, 2),
                "er_basis": df.er_basis.iloc[0],
                "avg_reach": int(df.reach.dropna().mean()) if df.reach.notna().any() else None,
                "followers": u.followers,
                "best_slot": bt["top"][0]["label"],
                "top_tag": next((t["tag"] for t in tags if t["verdict"] == "boost"), None),
            },
            "weekly": [{"week": r.week.strftime("%d %b"), "er": round(r.er * 100, 2), "posts": int(r.posts)} for r in weekly.itertuples()],
            "by_media": [{"media_type": r.media_type, "lift": round(float(r.mean), 2), "posts": int(r.size)} for r in by_media.itertuples()],
            "best_times": {k: bt[k] for k in ("top", "status", "confidence", "message", "n_posts")},
            "model": model_summary(model),
        })

    @app.get("/api/account/best-times")
    @login_required
    def get_best_times(u):
        df, prior, _ = context_for(u)
        return jsonify(best_times(df, prior))

    @app.get("/api/account/hashtags")
    @login_required
    def get_hashtags(u):
        return jsonify(hashtag_table(user_df(u)))

    @app.get("/api/account/posts")
    @login_required
    def get_posts(u):
        df = user_df(u)
        lift = dict(zip(df.post_id, df.lift)) if not df.empty else {}
        posts = Post.query.filter_by(user_id=u.id).order_by(Post.timestamp.desc()).limit(100).all()
        return jsonify([{**p.to_dict(), "lift": round(float(lift.get(p.id, 1.0)), 2)} for p in posts])

    @app.post("/api/account/captions")
    @login_required
    def gen_captions(u):
        body = request.json or {}
        topic = (body.get("topic") or "").strip()
        if not topic:
            return err("Tell me what the post is about")
        df = user_df(u)
        strong = [t["tag"] for t in hashtag_table(df) if t["verdict"] != "drop" and not t["generic"]][:6]
        return jsonify(captions_mod.generate(cfg, u, df, topic[:300], body.get("tone", "casual"), strong))

    @app.post("/api/account/review")
    @login_required
    def review(u):
        body = request.json or {}
        caption = body.get("caption") or ""
        try:
            dow = int(body.get("day", 0)) % 7
            hour = int(body.get("hour", 19)) % 24
        except (TypeError, ValueError):
            return err("day and hour must be numbers")
        df, prior, model = context_for(u)
        bt = best_times(df, prior)
        return jsonify(review_post(df, bt, model, caption, dow, hour, body.get("media_type", "IMAGE"), parse_hashtags(caption)))

    @app.post("/api/account/sync")
    @login_required
    def sync(u):
        return jsonify(run_agent(u, cfg))

    # ------------------------------------------------------------ agent
    @app.post("/api/agent/run")
    @login_required
    def agent_run(u):
        return jsonify(run_agent(u, cfg))

    @app.get("/api/agent/log")
    @login_required
    def agent_log(u):
        rows = ActionLog.query.filter_by(user_id=u.id).order_by(ActionLog.created_at.desc(), ActionLog.id.desc()).limit(100).all()
        return jsonify([r.to_dict() for r in rows])

    # ------------------------------------------------------------ brand discovery
    @app.post("/api/brand/search")
    @brand_required
    def brand_search(u):
        body = request.json or {}
        brief = (body.get("brief") or u.bio or "").strip()
        if not brief:
            return err("Describe what you're looking for")
        q = User.query.filter_by(role="creator", discoverable=True)
        if body.get("niche"):
            q = q.filter_by(niche=body["niche"])
        min_posts = int(body.get("min_posts") or 0)
        candidates = []
        for c in q.all():
            df = user_df(c)
            if len(df) >= min_posts:
                candidates.append((c, df))
        return jsonify({"brief": brief, "results": rank_creators(brief, candidates, top=int(body.get("limit", 10)))})

    @app.get("/api/niches")
    def niches():
        rows = db.session.query(User.niche).filter(User.role == "creator", User.niche.isnot(None)).distinct().all()
        return jsonify(sorted(r[0] for r in rows if r[0]))

    # ------------------------------------------------------------ trends
    @app.get("/api/trends")
    @login_required
    def trends(u):
        detected = detect_trends(pooled_df(roles=("creator",)))
        manual = [t.to_dict() for t in Trend.query.order_by(Trend.created_at.desc()).all()]
        niche = request.args.get("niche")
        if niche:
            detected = [t for t in detected if t["niche"] in (niche, None)]
            manual = [t for t in manual if t["niche"] in (niche, None)]
        return jsonify({"detected": detected, "manual": manual})

    @app.post("/api/trends")
    @login_required
    def add_trend(u):
        body = request.json or {}
        tag = (body.get("tag") or "").strip().lstrip("#").lower()
        if not tag or not tag.replace("_", "").isalnum():
            return err("Enter a hashtag like #winterfashion")
        t = Trend(tag=tag[:80], niche=body.get("niche") or None, note=(body.get("note") or "")[:500], created_by=u.id)
        db.session.add(t)
        db.session.commit()
        return jsonify(t.to_dict()), 201

    @app.delete("/api/trends/<int:tid>")
    @login_required
    def delete_trend(u, tid):
        t = db.session.get(Trend, tid)
        if not t:
            return err("Not found", 404)
        if t.created_by not in (None, u.id):
            return err("You can only remove trends you added", 403)
        db.session.delete(t)
        db.session.commit()
        return jsonify({"ok": True})

    # ------------------------------------------------------------ creator app screens
    def _now():
        return utcnow()

    @app.get("/api/home")
    @login_required
    def home(u):
        df = user_df(u)
        bt = best_times(df, platform_prior(peer_df(u)))
        d = insights.dashboard(u, df, bt, _now())
        for adv in feat.content_advice(df, limit=1):
            d["insights"].append({"key": "content", "title": "Content-type advice", "text": adv["text"],
                                  "advice": adv["advice"], "why": adv["why"], "confidence": adv["confidence"]})
        d["recent_posts"] = _recent_posts(u, df, 6)
        return jsonify(d)

    def _recent_posts(u, df, n):
        posts = Post.query.filter_by(user_id=u.id).order_by(Post.timestamp.desc()).limit(n).all()
        lift = dict(zip(df.post_id, df.lift)) if not df.empty else {}
        return [{**p.to_dict(), "has_image": bool(p.image_url), "first_line": first_line(p.caption) or "(no caption)", "lift": round(float(lift.get(p.id, 1)), 2),
                 "format": insights.FORMAT.get(p.media_type, ("Post", ""))[0]} for p in posts]

    @app.get("/api/posts")
    @login_required
    def list_posts(u):
        return jsonify(_recent_posts(u, user_df(u), int(request.args.get("limit", 30))))

    @app.get("/api/audience")
    @login_required
    def audience(u):
        a = Audience.query.filter_by(user_id=u.id).order_by(Audience.fetched_at.desc()).first()
        return jsonify(insights.audience_view(u, json.loads(a.payload) if a else None))

    @app.post("/api/verdict")
    @login_required
    def post_verdict(u):
        body = request.json or {}
        caption = body.get("caption") or ""
        if not caption.strip():
            return err("Write a caption first")
        try:
            dow, hour = int(body.get("day", 3)) % 7, int(body.get("hour", 19)) % 24
        except (TypeError, ValueError):
            return err("day and hour must be numbers")
        df = user_df(u)
        bt = best_times(df, platform_prior(peer_df(u)))
        media = body.get("media_type", "REELS")
        return jsonify(insights.verdict(df, bt, predictor_for(u), classifier(cfg), caption, dow, hour, media))

    @app.get("/api/posts/<int:pid>/analysis")
    @login_required
    def post_analysis(u, pid):
        post = db.session.get(Post, pid)
        if not post or post.user_id != u.id:
            return err("Post not found", 404)
        snaps = PostSnapshot.query.filter_by(post_id=pid).order_by(PostSnapshot.hours).all()
        res = insights.analysis(post, user_df(u), predictor_for(u, before=post.timestamp), snaps)
        return jsonify(res) if res else err("No insights for this post yet", 404)

    def _feedback_counts(u):
        rows = db.session.query(Feedback.key, Feedback.action, db.func.count()).filter_by(user_id=u.id, kind="plan") \
            .group_by(Feedback.key, Feedback.action).all()
        return {(k, a): n for k, a, n in rows}

    def _plan(u, day=None):
        df = user_df(u)
        bt = best_times(df, platform_prior(peer_df(u)))
        if day is not None:
            bt = {**bt, "grid": [c for c in bt["grid"] if c["day"] == day]}
        return insights.plan_candidates(u, df, bt, _feedback_counts(u), exclude=mem.plan_exclusions(u))

    @app.get("/api/plan/next")
    @login_required
    def plan_next(u):
        day = request.args.get("day")
        return jsonify(_plan(u, int(day) if day not in (None, "") else None))

    @app.get("/api/plan")
    @login_required
    def plan_list(u):
        return jsonify([p.to_dict() for p in PlanItem.query.filter_by(user_id=u.id).order_by(PlanItem.created_at.desc()).all()])

    @app.post("/api/plan")
    @login_required
    def plan_add(u):
        b = request.json or {}
        title = (b.get("title") or "").strip()[:200]
        if not title:
            return err("Give the post a title")
        day, hour = b.get("day"), b.get("hour")
        when = _plan_date(u, b.get("date"), day, hour)
        if when is not None and day is None:
            day = when.weekday()
        item = PlanItem(user_id=u.id, title=title, content_type=b.get("content_type"),
                        media_type=b.get("media_type"), day=day, hour=hour, date=when, why=b.get("why"))
        db.session.add(item)
        if b.get("key"):
            db.session.add(Feedback(user_id=u.id, kind="plan", key=b["key"], action="accept"))
        db.session.commit()
        return jsonify(item.to_dict()), 201

    @app.patch("/api/plan/<int:iid>")
    @login_required
    def plan_move(u, iid):
        item = db.session.get(PlanItem, iid)
        if not item or item.user_id != u.id:
            return err("Not found", 404)
        b = request.json or {}
        if "hour" in b:
            item.hour = b["hour"]
        if b.get("date"):
            item.date = _plan_date(u, b["date"], None, None)
            item.day = item.date.weekday()
        db.session.commit()
        return jsonify(item.to_dict())

    @app.get("/api/plan/calendar")
    @login_required
    def plan_calendar(u):
        """One month: planned posts, what was actually posted (with how it did) and the best days."""
        tz = ZoneInfo(u.timezone or "UTC")
        today = datetime.now(tz).date()
        try:
            y, m = (int(x) for x in (request.args.get("month") or today.strftime("%Y-%m")).split("-"))
            first = date(y, m, 1)
        except ValueError:
            return err("month must be YYYY-MM")
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        planned = [p.to_dict() for p in PlanItem.query.filter(PlanItem.user_id == u.id, PlanItem.date >= first,
                                                             PlanItem.date < nxt).order_by(PlanItem.date, PlanItem.hour).all()]
        unscheduled = [p.to_dict() for p in PlanItem.query.filter(PlanItem.user_id == u.id, PlanItem.date.is_(None)).all()]
        df = user_df(u)
        posted = []
        if not df.empty:
            for r in df.itertuples():
                local = r.ts.replace(tzinfo=timezone.utc).astimezone(tz)
                if first <= local.date() < nxt:
                    cap = re.sub(r"\s+", " ", r.caption or "").strip()
                    posted.append({"post_id": int(r.post_id), "date": local.date().isoformat(), "hour": local.hour,
                                   "title": cap[:70] or r.media_type.title(), "lift": round(float(r.lift), 2),
                                   "media_type": r.media_type})
        bt = best_times(df, platform_prior(peer_df(u)))
        best = []
        for c in bt.get("top", []):
            if c["day"] not in [b["day"] for b in best]:
                best.append({"day": c["day"], "label": c["label"], "hour": c["bucket"] * 3})
        return jsonify({"month": first.strftime("%Y-%m"), "today": today.isoformat(), "planned": planned,
                        "unscheduled": unscheduled, "posted": posted, "best_days": best})

    def _plan_date(u, raw, day, hour):
        """A date string, or the next time this weekday (and hour) comes round."""
        if raw:
            try:
                return date.fromisoformat(str(raw)[:10])
            except ValueError:
                return None
        if day is None:
            return None
        now = datetime.now(ZoneInfo(u.timezone or "UTC"))
        ahead = (int(day) - now.weekday()) % 7
        if ahead == 0 and hour is not None and int(hour) <= now.hour:
            ahead = 7
        return now.date() + timedelta(days=ahead)

    @app.delete("/api/plan/<int:iid>")
    @login_required
    def plan_delete(u, iid):
        item = db.session.get(PlanItem, iid)
        if item and item.user_id == u.id:
            db.session.delete(item)
            db.session.commit()
        return jsonify({"ok": True})

    @app.post("/api/feedback")
    @login_required
    def feedback(u):
        b = request.json or {}
        if b.get("action") not in ("accept", "skip") or b.get("kind") not in ("plan", "fix"):
            return err("kind must be plan|fix and action accept|skip")
        db.session.add(Feedback(user_id=u.id, kind=b["kind"], key=(b.get("key") or "")[:80], action=b["action"]))
        db.session.commit()
        return jsonify({"ok": True})

    @app.post("/api/create/suggest")
    @login_required
    def create_suggest(u):
        body = request.json or {}
        topic = (body.get("topic") or "").strip()
        if not topic:
            return err("Tell me what the post is about")
        df = user_df(u)
        table = [t for t in hashtag_table(df) if not t["generic"] and t["verdict"] != "drop"]
        voice = mem.voice_profile(u)
        caps = captions_mod.generate(cfg, u, df, topic[:300], body.get("tone", "casual"), [t["tag"] for t in table][:6], voice)
        good_hooks = [m.key.split(".")[1] for m in Memory.query.filter(Memory.user_id == u.id, Memory.key.like("hooks.%")).all()
                      if m.value and json.loads(m.value) and json.loads(m.value) > 1.05]
        caps["on_screen"] = captions_mod.on_screen_text(cfg, topic, voice, good_hooks)
        caps["voice"] = voice.get("summary")
        caps["items"] = [{"text": c, **_caption_meta(c)} for c in caps["captions"]]
        used = {t for ts in (df["tags"] if not df.empty else []) for t in ts}
        proven = [{"tag": t["tag"], "lift": insights.signed(t["avg_lift"]), "tested": True} for t in table[:2]]
        fresh = [t["tag"] for t in detect_trends(pooled_df(roles=("creator",))) if t["niche"] in (u.niche, None) and t["tag"] not in used]
        fresh += [t.tag for t in Trend.query.filter(Trend.niche.in_([u.niche])).all() if t.tag not in used]
        caps["hashtags"] = proven + [{"tag": t, "lift": "untested", "tested": False} for t in list(dict.fromkeys(fresh))[:2]]
        bt = best_times(df, platform_prior(peer_df(u)))
        caps["best_time"] = insights.best_time_card(df, bt)
        return jsonify(caps)

    def _caption_meta(c):
        hooks = detect_hooks(c)
        words = len(HASHTAG_RE.sub("", c).split())
        kind = ("Question hook" if "question" in hooks else "Save prompt" if "save_prompt" in hooks
                else "Share prompt" if "share_prompt" in hooks else "Statement")
        return {"label": f"{kind}, {words} words", "hooks": hooks}

    @app.post("/api/chat")
    @login_required
    def chat(u):
        msg = ((request.json or {}).get("message") or "").strip()[:500]
        if not msg:
            return err("Ask me something")

        def last_analysis():
            df = user_df(u)
            low = msg.lower()
            want = next((mt for word, mt in (("reel", "REELS"), ("carousel", "CAROUSEL_ALBUM"), ("photo", "IMAGE")) if word in low), None)
            sub = df[df.media_type == want] if want and not df.empty else df
            if sub.empty:
                return None
            pid = int(sub.sort_values("ts").iloc[-1]["post_id"])
            post = db.session.get(Post, pid)
            snaps = PostSnapshot.query.filter_by(post_id=pid).order_by(PostSnapshot.hours).all()
            return insights.analysis(post, df, predictor_for(u, before=post.timestamp), snaps)

        def hook_effect(hook, metric):
            r = insights.with_ratios(user_df(u))
            if r is None or r.empty:
                return None
            has = r["hooks"].apply(lambda hs: hook in hs)
            if has.sum() < 3 or (~has).sum() < 3:
                return None
            gap = r.loc[has, f"r_{metric}"].mean() / r.loc[~has, f"r_{metric}"].mean()
            return {"pct": insights.pct(gap)} if gap > 1.03 else None

        def n_format(mt):
            df = user_df(u)
            return int((df.media_type == mt).sum()) if not df.empty else 0

        def rewrite(text):
            df = user_df(u)
            if not text:
                text = df.sort_values("ts").iloc[-1]["caption"] if not df.empty else "my next post"
            strong = [t["tag"] for t in hashtag_table(df) if t["verdict"] != "drop" and not t["generic"]][:6]
            return captions_mod.rewrite(cfg, u, df, text, strong, mem.voice_profile(u))

        def facts():
            """Everything the AI may use, computed from this account's data."""
            df = user_df(u)
            bt = best_times(df, platform_prior(peer_df(u)))
            dash = insights.dashboard(u, df, bt, _now())
            tags = hashtag_table(df)
            f = {
                "account": {"username": u.username, "niche": u.niche, "categories": u.category_list, "followers": u.followers,
                            "posts_analysed": int(len(df)), "last_30_days_vs_previous_30": dash["stats"]},
                "best_times": {"top": [f"{DAY_NAMES[x['day']]}, {insights.window_label(x['bucket'])} ({x['score']:.2f}x your usual)" for x in bt["top"]],
                               "note": bt["message"]},
                "insight_cards": [{k: c.get(k) for k in ("title", "text", "why")} for c in dash["insights"]],
                "content_advice": feat.content_advice(df, limit=3),
                "hooks": {h: hook_effect(h, m) for h, m in (("save_prompt", "saves"), ("share_prompt", "shares"), ("question", "reach"))},
                "hashtags_that_work": [f"#{t['tag']} ({t['avg_lift']:.2f}x over {t['uses']} posts)" for t in tags if t["verdict"] == "boost" and not t["generic"]][:6],
                "hashtags_to_drop": [f"#{t['tag']} ({t['avg_lift']:.2f}x over {t['uses']} posts)" for t in tags if t["verdict"] == "drop"][:5],
                "next_post_ideas": [{k: p[k] for k in ("title", "format", "when", "why", "confidence")} for p in _plan(u)],
                "memory": [m.text for m in Memory.query.filter_by(user_id=u.id).all() if m.value is not None][:12],
                "brand_voice": mem.voice_profile(u).get("summary"),
                "recent_captions": [(p.caption or "")[:280] for p in Post.query.filter_by(user_id=u.id).order_by(Post.timestamp.desc()).limit(3).all()],
            }
            la = last_analysis()
            if la:
                f["last_post"] = {"format": la["post"]["format"], "caption_start": la["post"]["first_line"], "hooks": la["post"].get("hooks"),
                                  "status": la["status"], "predicted_vs_actual": la["metrics"], "insight": la["insight"]}
            try:
                b = feat.benchmark(u, df, _peers(u), _now())
                if b.get("available"):
                    f["vs_niche_peers"] = {"peers": b["peers"], "focus": b["focus"], "strength": b["strength"]}
            except Exception:
                pass
            try:
                pooled = pooled_df(roles=("creator",))
                tf = feat.trend_alignment(u, df, pooled, detect_trends(pooled), [t.to_dict() for t in Trend.query.all()])
                f["trends_for_you"] = [{k: x[k] for k in ("tag", "label", "score", "why")} for x in tf[:4]]
            except Exception:
                pass
            return f

        tools = {
            "last_analysis": last_analysis, "hook_effect": hook_effect, "n_format": n_format, "rewrite": rewrite,
            "plan": lambda day=None: _plan(u, day),
            "best_times": lambda: best_times(user_df(u), platform_prior(peer_df(u))),
            "dashboard": lambda: insights.dashboard(u, user_df(u), best_times(user_df(u), platform_prior(peer_df(u))), _now()),
        }
        tools["facts"] = facts
        tools["recent_captions"] = lambda: [p.caption for p in Post.query.filter_by(user_id=u.id).order_by(Post.timestamp.desc()).limit(3).all()]
        tools["benchmark"] = lambda: feat.benchmark(u, user_df(u), _peers(u), _now())
        history = (request.json or {}).get("history") or []
        return jsonify(chat_mod.answer(msg, tools, cfg, history if isinstance(history, list) else []))

    @app.get("/api/model")
    @login_required
    def model_info(u):
        from .content import _cached
        classifier(cfg)  # make sure it's trained in this process
        clf = _cached["clf"]
        return jsonify({"predictor": predict_summary(predictor_for(u)),
                        "classifier": {"trained_on": clf.n_train if clf else 0, "source": clf.source if clf else "rules"}})

    # ------------------------------------------------------------ novelty features
    def _forecast(u):
        from .forecast import account_forecast
        snaps = AccountSnapshot.query.filter_by(user_id=u.id).order_by(AccountSnapshot.day).all()
        per_day = {}
        for p in Post.query.filter_by(user_id=u.id).all():
            d = (p.timestamp + timedelta(hours=5, minutes=30)).date()
            per_day[d] = per_day.get(d, 0) + 1
        return account_forecast(u, snaps, per_day)

    @app.get("/api/forecast")
    @login_required
    def forecast(u):
        return jsonify(_forecast(u))

    def _thumb_model():
        from . import thumbnails as th
        rows = []
        for other in User.query.all():  # pooled across every account with cover images
            d = user_df(other)
            if d.empty:
                continue
            has = {p.id for p in Post.query.filter(Post.user_id == other.id, Post.image_url.isnot(None)).all()}
            rows += [(int(r.post_id), r.ts.timestamp(), float(r.lift)) for r in d.itertuples() if r.post_id in has]
        return th.cached_train("all", rows, cfg.THUMB_PRETRAINED)

    @app.get("/api/thumbnails/status")
    @login_required
    def thumbs_status(u):
        from . import thumbnails as th
        if not th.torch_available():
            return jsonify({"available": False, "torch": False,
                            "message": "The cover scorer isn't set up on this server yet."})
        mine = Post.query.filter(Post.user_id == u.id, Post.image_url.isnot(None)).count()
        info = _thumb_model()
        return jsonify({**th.summary(info), "torch": True, "your_images": mine})

    @app.post("/api/thumbnails/score")
    @login_required
    def thumbs_score(u):
        from . import thumbnails as th
        if not th.torch_available():
            return err("PyTorch isn't installed: pip install -r requirements-ml.txt", 503)
        files = request.files.getlist("images")
        if not 1 <= len(files) <= 4:
            return err("Upload 1 to 4 images")
        info = _thumb_model()
        if not info.get("available"):
            return err(info.get("message", "Not enough images to train yet"), 409)
        df = user_df(u)
        lift = {int(r.post_id): float(r.lift) for r in df.itertuples()} if not df.empty else {}
        try:
            res = th.score_images(info, [(f.filename or f"image {i + 1}", f.stream) for i, f in enumerate(files)], lift)
        except Exception as e:
            return err(f"Couldn't read one of the images ({type(e).__name__})")
        return jsonify({"results": res, "model": th.summary(info)})

    @app.get("/api/content-advice")
    @login_required
    def content_advice(u):
        return jsonify(feat.content_advice(user_df(u), limit=6))

    def _peers(u):
        cats = u.category_list
        q = User.query.filter(User.role == "creator", User.id != u.id)
        if cats:
            q = q.filter(User.niche.in_(cats))
        out = [(p, user_df(p)) for p in q.all()]
        return [(p, d) for p, d in out if not d.empty]

    @app.get("/api/benchmark")
    @login_required
    def benchmark(u):
        res = feat.benchmark(u, user_df(u), _peers(u), _now())
        res["categories"] = u.category_list
        return jsonify(res)

    @app.get("/api/trends/fit")
    @login_required
    def trends_fit(u):
        pooled = pooled_df(roles=("creator",))
        detected = detect_trends(pooled)
        manual = [t.to_dict() for t in Trend.query.order_by(Trend.created_at.desc()).all()]
        return jsonify({"categories": u.category_list, "trends": feat.trend_alignment(u, user_df(u), pooled, detected, manual)})

    @app.get("/api/track-record")
    @login_required
    def track(u):
        return jsonify(feat.track_record(user_df(u), peer_df(u)))

    @app.get("/api/portfolio/<username>")
    def portfolio(username):
        p = User.query.filter_by(username=username).first()
        if not p or not p.portfolio_public or p.role != "creator":
            return err("This portfolio isn't public", 404)
        a = Audience.query.filter_by(user_id=p.id).order_by(Audience.fetched_at.desc()).first()
        res = feat.portfolio(p, user_df(p), json.loads(a.payload) if a else None, _now())
        return jsonify(res) if res else err("No posts yet", 404)

    @app.get("/api/brands/match")
    @login_required
    def brands_match(u):
        if u.role != "creator":
            return err("Creator accounts only", 403)
        applied = {x.brand_id: x.to_dict() for x in Application.query.filter_by(creator_id=u.id).all()}
        brands = User.query.filter_by(role="brand").all()
        return jsonify(feat.match_brands(u, user_df(u), brands, applied))

    @app.post("/api/brands/<int:bid>/apply")
    @login_required
    def brand_apply(u, bid):
        b = db.session.get(User, bid)
        if u.role != "creator" or not b or b.role != "brand":
            return err("Can't apply here", 400)
        if Application.query.filter_by(creator_id=u.id, brand_id=bid).first():
            return err("You've already applied", 409)
        fit = next((m["fit"] for m in feat.match_brands(u, user_df(u), [b], {})), None)
        app_ = Application(creator_id=u.id, brand_id=bid, note=((request.json or {}).get("note") or "")[:1000], fit=fit)
        db.session.add(app_)
        db.session.commit()
        return jsonify(app_.to_dict(brand=b)), 201

    @app.get("/api/brand/applications")
    @brand_required
    def brand_applications(u):
        rows = Application.query.filter_by(brand_id=u.id).order_by(Application.created_at.desc()).all()
        return jsonify([r.to_dict(creator=db.session.get(User, r.creator_id)) for r in rows])

    @app.patch("/api/applications/<int:aid>")
    @brand_required
    def application_update(u, aid):
        r = db.session.get(Application, aid)
        if not r or r.brand_id != u.id:
            return err("Not found", 404)
        b = request.json or {}
        if b.get("status") in ("accepted", "declined", "completed"):
            r.status = b["status"]
        if b.get("outcome") is not None:
            r.outcome = max(1, min(5, int(b["outcome"])))
            r.status = "completed"
        db.session.commit()
        return jsonify(r.to_dict(creator=db.session.get(User, r.creator_id)))

    @app.get("/api/memory")
    @login_required
    def memory_list(u):
        return jsonify({"groups": mem.as_groups(u), "voice": mem.voice_profile(u), "scope": scope_info(u)})

    @app.post("/api/memory")
    @login_required
    def memory_add(u):
        b = request.json or {}
        key = b.get("key")
        allowed = {"voice.tone": "voice", "voice.avoid": "voice", "voice.always": "voice", "voice.notes": "voice",
                   "preference.avoid_content": "preference"}
        if key not in allowed:
            return err("key must be one of " + ", ".join(allowed))
        value = b.get("value")
        if key in ("voice.avoid", "voice.always", "preference.avoid_content"):
            value = [str(x).strip() for x in (value if isinstance(value, list) else str(value or "").split(",")) if str(x).strip()]
        texts = {"voice.tone": f"Your voice: {value}.", "voice.avoid": "Never use: " + ", ".join(value or []) + ".",
                 "voice.always": "Always include: " + ", ".join(value or []) + ".", "voice.notes": f"Note: {value}",
                 "preference.avoid_content": "Don't suggest: " + ", ".join(v.replace("_", "-") for v in (value or [])) + " posts."}
        m = mem.remember(u, key, allowed[key], value, texts[key], "You told Signl.", source="correction", force=True)
        db.session.add(ActionLog(user_id=u.id, kind="memory", message=f"You told Signl: {m.text}"))
        db.session.commit()
        return jsonify(m.to_dict()), 201

    @app.patch("/api/memory/<int:mid>")
    @login_required
    def memory_edit(u, mid):
        m = db.session.get(Memory, mid)
        if not m or m.user_id != u.id:
            return err("Not found", 404)
        b = request.json or {}
        return jsonify(mem.correct(u, m, text=(b.get("text") or "").strip() or None, value=b.get("value")).to_dict())

    @app.delete("/api/memory/<int:mid>")
    @login_required
    def memory_forget(u, mid):
        m = db.session.get(Memory, mid)
        if not m or m.user_id != u.id:
            return err("Not found", 404)
        if (request.args.get("hard") == "1") or m.value is None:
            db.session.delete(m)  # undo a forget: let Signl learn it again
            db.session.commit()
            return jsonify({"ok": True, "relearn": True})
        mem.forget(u, m)
        return jsonify(m.to_dict())

    @app.post("/api/memory/reset")
    @login_required
    def memory_reset(u):
        what = (request.json or {}).get("what", "learned")
        return jsonify({"cleared": mem.reset(u, "all" if what == "all" else "learned")})

    @app.get("/api/loop")
    @login_required
    def loop(u):
        posts = Post.query.filter(Post.user_id == u.id, Post.reach.isnot(None)).count()
        mems = Memory.query.filter_by(user_id=u.id).all()
        by = {}
        for m in mems:
            by[m.source] = by.get(m.source, 0) + 1
        tr = Memory.query.filter_by(user_id=u.id, key="outcome.track_record").first()
        last = ActionLog.query.filter_by(user_id=u.id).order_by(ActionLog.created_at.desc()).first()
        return jsonify({
            "suggest": {"count": PlanItem.query.filter_by(user_id=u.id).count() + Feedback.query.filter_by(user_id=u.id).count(),
                        "label": "suggestions acted on"},
            "publish": {"count": posts, "label": "posts measured"},
            "measure": {"text": tr.text if tr and tr.value else "Run a check to score past predictions"},
            "memory": {"count": len([m for m in mems if m.value]), "by_source": by},
            "corrections": by.get("correction", 0),
            "last_run": last.created_at.isoformat() + "Z" if last else None,
        })

    # ------------------------------------------------------------ serve built frontend (single-service deploy)
    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def spa(path):
        if path.startswith("api/"):
            abort(404)
        dist = os.path.abspath(FRONTEND_DIST)
        if not os.path.isdir(dist):
            return "Signl API is running. Start the frontend with `npm run dev` in /frontend.", 200
        if path and os.path.exists(os.path.join(dist, path)):
            return send_from_directory(dist, path)
        return send_from_directory(dist, "index.html")


