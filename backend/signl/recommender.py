"""Posting-time, hashtag and post-performance models.

Everything is measured as *lift*: how a post's reach, saves and shares compare with that
account's usual post (falls back to engagement rate when reach isn't available). 1.0 = a typical post for this account, 1.3 = 30% better.
Lift makes small and big accounts comparable, so we can pool data across creators
for a platform-wide prior.

Cold start: new accounts don't have enough posts to learn from, so every estimate is
shrunk toward a prior (Bayesian average). With few posts the prior dominates; as posts
pile up the account's own data takes over. No hard switch, no broken empty charts.
"""
import math
import re
from datetime import timezone as dt_tz
from zoneinfo import ZoneInfo

import numpy as np

from .content import first_line
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.model_selection import cross_val_score

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
N_BUCKETS = 8  # 3-hour windows

# Generic starting point used before we have platform data (evenings tend to do better).
DEFAULT_BUCKET_PRIOR = np.array([0.80, 0.65, 0.90, 1.00, 1.00, 1.05, 1.20, 1.10])
DEFAULT_DAY_PRIOR = np.array([0.97, 1.00, 1.00, 1.00, 1.00, 1.03, 1.00])

COLD_START_POSTS = 20
MARGINAL_K = 4  # how many posts' worth of weight the prior gets per day/time window
CELL_K = 3
TAG_K = 3

GENERIC_TAGS = {"explore", "explorepage", "viral", "instagood", "fyp", "trending", "reels", "instadaily", "follow", "like4like"}
CTA_RE = re.compile(r"\b(comment|save|share|tag|tell me|link in bio|follow|which one|what do you)\b|\?", re.I)
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
MEDIA_TYPES = ["IMAGE", "VIDEO", "REELS", "CAROUSEL_ALBUM"]


def fmt_hour(h):
    h %= 24
    return f"{h % 12 or 12}{'am' if h < 12 else 'pm'}"


def bucket_label(b):
    return f"{fmt_hour(b * 3)}–{fmt_hour(b * 3 + 3)}"


def slot_label(d, b):
    return f"{DAYS[d]} {bucket_label(b)}"


# ---------------------------------------------------------------- data frame

def engagement_rate(likes, comments, saves, shares, denom):
    interactions = (likes or 0) + (comments or 0) + 2 * (saves or 0) + 2 * (shares or 0)
    return interactions / max(denom or 0, 1)


def build_df(user, posts):
    """One row per post, with local time, features and lift."""
    tz = ZoneInfo(user.timezone or "UTC")
    use_reach = bool(posts) and all(p.reach for p in posts)
    rows = []
    for p in posts:
        local = p.timestamp.replace(tzinfo=dt_tz.utc).astimezone(tz)
        denom = p.reach if use_reach else user.followers
        cap = p.caption or ""
        tags = p.tag_list
        rows.append(
            {
                "post_id": p.id,
                "user_id": user.id,
                "niche": user.niche,
                "ts": p.timestamp,
                "dow": local.weekday(),
                "hour": local.hour,
                "bucket": local.hour // 3,
                "er": engagement_rate(p.likes, p.comments, p.saves, p.shares, denom),
                "tags": tags,
                "n_tags": len(tags),
                "caption": cap,
                "caption_len": len(HASHTAG_STRIP.sub("", cap).strip()),
                "has_cta": bool(CTA_RE.search(cap)),
                "emojis": len(EMOJI_RE.findall(cap)),
                "media_type": p.media_type if p.media_type in MEDIA_TYPES else "IMAGE",
                "reach": p.reach,
                "saves": p.saves or 0,
                "shares": p.shares or 0,
                "views": p.views,
                "likes": p.likes or 0,
                "comments": p.comments or 0,
                "content_type": p.content_type or "showcase",
                "hooks": [h for h in (p.hooks or "").split() if h],
                "first_line_len": len(first_line(cap)),
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    if use_reach:
        # Performance = reach, saves and shares vs this account's usual (weighted geometric mean).
        # Engagement *rate* alone hides timing effects: a post at a bad time reaches fewer
        # people, but the few it reaches may engage at the same rate.
        logl = 0.0
        for m, w in (("reach", 0.4), ("saves", 0.3), ("shares", 0.3)):
            col = df[m].astype(float)
            logl = logl + w * np.log((col + 1) / (col.median() + 1))
        df["lift"] = np.exp(logl)
    else:
        med = df["er"].median()
        df["lift"] = (df["er"] / med if med > 0 else 1.0)
    df["lift"] = df["lift"].clip(0.05, 20)
    df["er_basis"] = "reach" if use_reach else "followers"
    return df


HASHTAG_STRIP = re.compile(r"#[\wऀ-ॿ]+")


# ---------------------------------------------------------------- priors

def platform_prior(pooled):
    """Platform-wide day/time lift, shrunk toward the generic default."""
    if pooled is None or pooled.empty:
        return DEFAULT_BUCKET_PRIOR.copy(), DEFAULT_DAY_PRIOR.copy(), "default"
    k = 10
    b = np.array([_shrink(pooled.loc[pooled.bucket == i, "lift"], DEFAULT_BUCKET_PRIOR[i], k) for i in range(N_BUCKETS)])
    d = np.array([_shrink(pooled.loc[pooled.dow == i, "lift"], DEFAULT_DAY_PRIOR[i], k) for i in range(7)])
    return b, d, f"platform ({len(pooled)} posts, {pooled.user_id.nunique()} accounts)"


def _shrink(values, prior, k):
    n = len(values)
    return float((values.sum() + k * prior) / (n + k)) if n else float(prior)


# ---------------------------------------------------------------- best times

def best_times(df, prior):
    bp, dp, prior_name = prior
    n = 0 if df is None or df.empty else len(df)
    if n:
        pb = np.array([_shrink(df.loc[df.bucket == i, "lift"], bp[i], MARGINAL_K) for i in range(N_BUCKETS)])
        pdy = np.array([_shrink(df.loc[df.dow == i, "lift"], dp[i], MARGINAL_K) for i in range(7)])
    else:
        pb, pdy = bp, dp

    grid = []
    for d in range(7):
        for b in range(N_BUCKETS):
            cell = df.loc[(df.dow == d) & (df.bucket == b), "lift"] if n else pd.Series(dtype=float)
            base = pb[b] * pdy[d]
            score = _shrink(cell, base, CELL_K)
            grid.append({"day": d, "day_label": DAYS[d], "bucket": b, "bucket_label": bucket_label(b),
                         "score": round(score, 3), "n": int(len(cell))})

    ranked = sorted(grid, key=lambda c: c["score"], reverse=True)
    top = [{"label": slot_label(c["day"], c["bucket"]), **c} for c in ranked[:3]]
    cold = n < COLD_START_POSTS
    confidence = n / (n + COLD_START_POSTS)
    if cold:
        msg = (f"Only {n} posts so far, so these times lean on creators similar to you. "
               f"They'll personalise automatically as you post more (about {COLD_START_POSTS}+ posts).")
    else:
        msg = f"Based on your last {n} posts. One lucky post can't skew it."
    return {
        "grid": grid,
        "top": top,
        "by_bucket": [{"bucket": i, "label": bucket_label(i), "score": round(float(pb[i]), 3)} for i in range(N_BUCKETS)],
        "by_day": [{"day": i, "label": DAYS[i], "score": round(float(pdy[i]), 3)} for i in range(7)],
        "status": "cold_start" if cold else "personalized",
        "confidence": round(confidence, 2),
        "n_posts": n,
        "prior": prior_name,
        "message": msg,
    }


def slot_score(bt, d, b):
    for c in bt["grid"]:
        if c["day"] == d and c["bucket"] == b:
            return c["score"]
    return 1.0


# ---------------------------------------------------------------- hashtags

def hashtag_table(df):
    if df is None or df.empty:
        return []
    ex = df[["tags", "lift"]].explode("tags").dropna()
    if ex.empty:
        return []
    g = ex.groupby("tags")["lift"].agg(["count", "mean"])
    g["score"] = (g["count"] * g["mean"] + TAG_K * 1.0) / (g["count"] + TAG_K)
    out = []
    for tag, row in g.sort_values("score", ascending=False).iterrows():
        n = int(row["count"])
        s = float(row["score"])
        if s >= 1.08 and n >= 2:
            verdict = "boost"
        elif s <= 0.92 and n >= 3:
            verdict = "drop"
        else:
            verdict = "neutral"
        out.append({"tag": tag, "uses": n, "avg_lift": round(float(row["mean"]), 3), "score": round(s, 3),
                    "verdict": verdict, "generic": tag in GENERIC_TAGS})
    return out


def suggest_tags(df, draft_tags, limit=5):
    """Tags that co-occur with your draft tags on strong posts, then your best tags overall."""
    table = {r["tag"]: r for r in hashtag_table(df)}
    draft = set(draft_tags)
    scores = {}
    if df is not None and not df.empty and draft:
        for _, row in df.iterrows():
            if draft & set(row["tags"]):
                for t in row["tags"]:
                    if t not in draft:
                        scores[t] = scores.get(t, 0) + row["lift"]
    ranked = sorted(scores, key=lambda t: scores[t] * table.get(t, {"score": 1})["score"], reverse=True)
    ranked += [t for t, r in table.items() if r["verdict"] == "boost" and t not in ranked]
    out = []
    for t in ranked:
        if t in draft or t in GENERIC_TAGS or table.get(t, {}).get("verdict") == "drop":
            continue
        out.append(t)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- performance model

def featurize(df):
    X = pd.DataFrame(
        {
            "hour_sin": np.sin(2 * np.pi * df["hour"] / 24),
            "hour_cos": np.cos(2 * np.pi * df["hour"] / 24),
            "weekend": (df["dow"] >= 5).astype(int),
            "caption_len": np.log1p(df["caption_len"]),
            "n_tags": df["n_tags"].clip(0, 30),
            "generic_tags": df["tags"].apply(lambda ts: sum(t in GENERIC_TAGS for t in ts)),
            "has_cta": df["has_cta"].astype(int),
            "emojis": df["emojis"].clip(0, 10),
        }
    )
    for d in range(7):
        X[f"dow_{d}"] = (df["dow"] == d).astype(int)
    for m in MEDIA_TYPES:
        X[f"media_{m}"] = (df["media_type"] == m).astype(int)
    return X


_model_cache = {}


def fit_model(user_df, pooled_df):
    """Gradient-boosted model of log(lift). Personal if the account has 30+ posts, else pooled."""
    if user_df is not None and len(user_df) >= 30:
        data, kind = user_df, "personal"
    elif pooled_df is not None and len(pooled_df) >= 60:
        data, kind = pooled_df, "pooled"
    else:
        return None
    key = (kind, len(data), int(data["post_id"].sum()), int(data["user_id"].sum()))
    if key in _model_cache:
        return _model_cache[key]
    X = featurize(data)
    y = np.log(data["lift"].values)
    model = GradientBoostingRegressor(n_estimators=150, max_depth=2, learning_rate=0.05, subsample=0.9, random_state=7)
    folds = min(5, len(data) // 10)
    cv_mae = float(-cross_val_score(model, X, y, cv=folds, scoring="neg_mean_absolute_error").mean())
    baseline_mae = float(np.mean(np.abs(y - y.mean())))
    model.fit(X, y)
    info = {"model": model, "kind": kind, "n": len(data), "cv_mae": round(cv_mae, 3),
            "baseline_mae": round(baseline_mae, 3), "columns": list(X.columns)}
    if len(_model_cache) > 200:
        _model_cache.clear()
    _model_cache[key] = info
    return info


def predict_lift(info, rows_df):
    if info is None:
        return None
    X = featurize(rows_df)[info["columns"]]
    return float(math.exp(info["model"].predict(X)[0]))


def model_summary(info):
    if info is None:
        return {"kind": "none", "message": "Not enough data on the platform yet to train a model."}
    better = info["baseline_mae"] > 0 and info["cv_mae"] < info["baseline_mae"]
    return {
        "kind": info["kind"],
        "n": info["n"],
        "cv_mae": info["cv_mae"],
        "baseline_mae": info["baseline_mae"],
        "beats_baseline": better,
        "message": (f"{'Personal' if info['kind'] == 'personal' else 'Platform-wide'} model trained on {info['n']} posts. "
                    f"Cross-validated error {info['cv_mae']} vs {info['baseline_mae']} for always guessing average."),
    }


# ---------------------------------------------------------------- post review

def draft_row(caption, dow, hour, media_type, tags):
    return pd.DataFrame([{
        "dow": dow, "hour": hour, "bucket": hour // 3, "tags": tags, "n_tags": len(tags),
        "caption_len": len(HASHTAG_STRIP.sub("", caption).strip()), "has_cta": bool(CTA_RE.search(caption)),
        "emojis": len(EMOJI_RE.findall(caption)), "media_type": media_type if media_type in MEDIA_TYPES else "IMAGE",
    }])


def review_post(df, bt, model_info, caption, dow, hour, media_type, tags):
    row = draft_row(caption, dow, hour, media_type, tags)
    pred = predict_lift(model_info, row)
    s = slot_score(bt, dow, hour // 3)
    best = bt["top"][0]
    table = {r["tag"]: r for r in hashtag_table(df)}
    tag_report = []
    for t in tags:
        r = table.get(t)
        if t in GENERIC_TAGS:
            tag_report.append({"tag": t, "verdict": "generic", "note": "Generic tag, rarely helps reach"})
        elif r is None:
            tag_report.append({"tag": t, "verdict": "new", "note": "You haven't used this before"})
        else:
            tag_report.append({"tag": t, "verdict": r["verdict"], "note": f"{r['avg_lift']}x avg over {r['uses']} posts"})

    tips = []
    if s < best["score"] * 0.88 and (best["day"], best["bucket"]) != (dow, hour // 3):
        tips.append(f"This slot scores {s:.2f}x. {best['label']} scores {best['score']:.2f}x for you; consider moving it.")
    if not tags:
        tips.append("No hashtags. Add 3–5 specific ones that describe the post.")
    elif len(tags) > 8:
        tips.append(_compare_tip(df, df["n_tags"] > 8 if df is not None and not df.empty else None,
                                 "Your posts with 9+ hashtags", "Trim to the 3–5 most specific hashtags.",
                                 mask_should_win=False))
    if any(t in GENERIC_TAGS for t in tags):
        tips.append("Swap generic tags like #explore or #viral for niche ones; they compete with millions of posts.")
    drops = [t["tag"] for t in tag_report if t["verdict"] == "drop"]
    if drops:
        tips.append("These tags have underperformed for you: " + ", ".join("#" + d for d in drops) + ".")
    if not CTA_RE.search(caption):
        tips.append(_compare_tip(df, df["has_cta"] if df is not None and not df.empty else None,
                                 "Your posts with a question or call to action",
                                 "End with a question or a 'save this' line to invite replies."))
    if df is not None and len(df) >= 10:
        strong = df[df.lift >= df.lift.quantile(0.75)]
        target = int(strong["caption_len"].median())
        cur = int(row["caption_len"][0])
        if cur < target * 0.4:
            tips.append(f"Your best posts have ~{target} characters of caption; this one has {cur}. Add a line of context.")
        elif cur > target * 2.5 and cur > 300:
            tips.append(f"Your best posts have ~{target} characters of caption; this one has {cur}. Consider tightening it.")
    tips = [t for t in tips if t]
    return {
        "predicted_lift": round(pred, 2) if pred else None,
        "slot_score": round(s, 3),
        "best_slot": best,
        "hashtags": tag_report,
        "suggested_tags": suggest_tags(df, tags),
        "tips": tips,
        "model": model_summary(model_info),
    }


def _compare_tip(df, mask, label, fallback, mask_should_win=True):
    """Back a tip with the account's own numbers; drop it if their data says otherwise."""
    if mask is None or df is None or df.empty:
        return fallback
    a, b = df.loc[mask, "lift"], df.loc[~mask, "lift"]
    if len(a) >= 3 and len(b) >= 3:
        if (a.mean() > b.mean()) != mask_should_win:
            return None
        return f"{label} average {a.mean():.2f}x vs {b.mean():.2f}x otherwise. {fallback}"
    return fallback
