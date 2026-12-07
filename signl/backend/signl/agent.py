"""The self-monitoring agent.

One run = sync -> recompute -> compare with last run -> check whether past advice worked
-> log every decision in plain language. The log is what the user sees on the
Action Log page, so the system's behaviour is never a black box.
"""
import json
from datetime import timedelta

from .instagram import InstagramClient, InstagramError, RateLimited, sync_user
from .models import ActionLog, Post, RecSnapshot, db, utcnow
from .recommender import COLD_START_POSTS, best_times, hashtag_table, model_summary
from .services import context_for


def log(user, kind, message, data=None, **extra):
    payload = {**(data or {}), **extra}
    entry = ActionLog(user_id=user.id, kind=kind, message=message, data=json.dumps(payload, default=str))
    db.session.add(entry)
    return entry


def run_agent(user, cfg, client=None):
    entries = []

    # 1. sync real accounts (demo accounts already have data)
    if user.is_connected and (cfg.instagram_enabled or user.access_token in cfg.IG_ACCESS_TOKENS):
        client = client or InstagramClient(cfg)
        try:
            if user.token_expires_at and user.token_expires_at - utcnow() < timedelta(days=7):
                t = client.refresh_token(user.access_token)
                user.access_token, user.token_expires_at = t["access_token"], t["expires_at"]
                entries.append(log(user, "token", "Refreshed your Instagram login so it doesn't expire."))
            res = sync_user(client, user, db, Post)
            entries.append(log(user, "sync", f"Synced {res['posts']} posts ({res['new']} new) using {res['api_calls']} API calls.", data=res))
        except RateLimited as e:
            entries.append(log(user, "error", f"Paused syncing: {e}. Using cached data for now."))
        except InstagramError as e:
            entries.append(log(user, "error", f"Instagram sync failed: {e}. Using the data already stored."))
        db.session.commit()

    df, prior, model = context_for(user)
    bt = best_times(df, prior)
    tags = hashtag_table(df)
    n = len(df)

    # 2. cold start
    if bt["status"] == "cold_start":
        entries.append(log(user, "coldstart",
                           f"Only {n} posts, so recommendations lean on the {bt['prior'].split(' (')[0]} baseline "
                           f"({int(bt['confidence'] * 100)}% personal). Need ~{COLD_START_POSTS} posts to fully personalise.",
                           posts=n))

    # 3. what changed since last run
    prev = RecSnapshot.query.filter_by(user_id=user.id).order_by(RecSnapshot.created_at.desc()).first()
    now_top = [t["label"] for t in bt["top"]]
    boost = [t["tag"] for t in tags if t["verdict"] == "boost"][:8]
    drop = [t["tag"] for t in tags if t["verdict"] == "drop"]
    if prev:
        old = json.loads(prev.payload)
        if old.get("top") and old["top"][0] != now_top[0]:
            entries.append(log(user, "adjust", f"Best posting slot moved from {old['top'][0]} to {now_top[0]} based on newer posts.",
                               before=old["top"], after=now_top))
        newly_dropped = sorted(set(drop) - set(old.get("drop", [])))
        if newly_dropped:
            entries.append(log(user, "adjust", "Stopped recommending " + ", ".join("#" + t for t in newly_dropped)
                               + ": they've underperformed across several posts.", tags=newly_dropped))
        newly_boosted = sorted(set(boost) - set(old.get("boost", [])))
        if newly_boosted:
            entries.append(log(user, "adjust", "Started recommending " + ", ".join("#" + t for t in newly_boosted[:5])
                               + ": posts using them are beating your average.", tags=newly_boosted))
    else:
        entries.append(log(user, "adjust", f"First recommendations generated. Top slot: {now_top[0]}.", top=now_top))

    # 4. did following the advice help? compare recent posts in top-5 slots vs elsewhere
    if n >= 10:
        ranked = sorted(bt["grid"], key=lambda c: c["score"], reverse=True)[:5]
        good = {(c["day"], c["bucket"]) for c in ranked}
        recent = df.sort_values("ts").tail(15)
        hit = recent[[(d, b) in good for d, b in zip(recent.dow, recent.bucket)]]
        miss = recent[[(d, b) not in good for d, b in zip(recent.dow, recent.bucket)]]
        if len(hit) >= 2 and len(miss) >= 2:
            entries.append(log(user, "evaluate",
                               f"Of your last {len(recent)} posts, {len(hit)} went out in recommended slots and averaged "
                               f"{hit.lift.mean():.2f}x vs {miss.lift.mean():.2f}x for the rest.",
                               in_slot=round(hit.lift.mean(), 3), off_slot=round(miss.lift.mean(), 3)))

    # 5. model health
    ms = model_summary(model)
    entries.append(log(user, "model", ms["message"] + ("" if ms.get("beats_baseline", True) else
                       " It isn't beating the simple average yet, so scores are shown as rough guides."), data=ms))

    db.session.add(RecSnapshot(user_id=user.id, payload=json.dumps({"top": now_top, "boost": boost, "drop": drop})))
    db.session.commit()

    # 6. update memory: learned beliefs, outcomes of past predictions, feedback (never over corrections)
    from . import features, memory
    from .models import Feedback
    from .services import peer_df, user_df
    fb = {}
    for f in Feedback.query.filter_by(user_id=user.id, kind="plan").all():
        fb[(f.key, f.action)] = fb.get((f.key, f.action), 0) + 1
    try:
        track = features.track_record(user_df(user), peer_df(user))
    except Exception:
        track = None
    added = memory.learn(user, df, bt, tags, fb, track, features.content_advice(df))
    entries.append(log(user, "memory", f"Memory refreshed: {added} new beliefs; your corrections were left as you set them."))
    db.session.commit()
    return [e.to_dict() for e in entries]
