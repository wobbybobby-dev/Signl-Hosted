"""Features 4, 7, 8, 10, 11(track record), 12(portfolio) and the loop summary.

Every function returns plain dicts with a `why` (the numbers behind it) and a
confidence level, so the frontend can show "Why this suggestion" everywhere.
"""
import math
from datetime import timedelta

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .content import CONTENT_TYPES, clean
from .insights import FORMAT, conf_n, signed, with_ratios
from .predictor import METRICS, METRIC_WEIGHTS, add_targets, features, train
from .recommender import GENERIC_TAGS

CT_SHORT = {k: v.split(" /")[0].lower() for k, v in CONTENT_TYPES.items()}


# ------------------------------------------------------------------ 4. content-type advice

def content_advice(df, limit=3):
    """Turn 'carousels did well' into 'carousels beat Reels for you on tutorial posts'."""
    if df is None or df.empty:
        return []
    r = with_ratios(df)
    out = []
    for ct, g in r.groupby("content_type"):
        by = g.groupby("media_type")
        sizes = by.size()
        fmts = [f for f in sizes.index if sizes[f] >= 2]
        if len(fmts) < 2:
            continue
        best = None
        for m in METRICS:
            means = by[f"r_{m}"].mean()[fmts]
            hi, lo = means.idxmax(), means.idxmin()
            gap = means[hi] / means[lo]
            if best is None or gap > best[0]:
                best = (gap, m, hi, lo, float(means[hi]), float(means[lo]))
        gap, m, hi, lo, a, b = best
        if gap < 1.15:
            continue
        n1, n2 = int(sizes[hi]), int(sizes[lo])
        out.append({
            "content_type": ct,
            "text": f"{FORMAT[hi][1]} beat {FORMAT[lo][1].lower()} for you on {CT_SHORT[ct]} posts",
            "advice": f"Make your next {CT_SHORT[ct]} post a {FORMAT[hi][0].lower()}.",
            "why": f"{m.capitalize()}: {a:.2f}x vs {b:.2f}x your usual ({n1} {FORMAT[hi][1].lower()}, {n2} {FORMAT[lo][1].lower()}).",
            "metric": m, "gap": round(gap, 2), "confidence": conf_n(min(n1, n2) * 2),
            "score": gap * math.log1p(min(n1, n2)),
        })
    out.sort(key=lambda x: x["score"], reverse=True)
    for o in out:
        o.pop("score")
    return out[:limit]


# ------------------------------------------------------------------ 7. niche benchmarking

BENCH = [
    ("posts_per_week", "Posts per week", "{:.1f}", "Post a little more often; your niche peers post more."),
    ("reel_share", "Share of posts that are Reels", "{:.0f}%", "Try more Reels; they carry most reach in your niche."),
    ("reach_rate", "Median reach per post, % of followers", "{:.0f}%", "Reach is low for your size: post at your peak time and use proven tags."),
    ("saves_per_1k", "Saves per 1,000 reached", "{:.1f}", "Add save prompts and useful, keep-worthy posts (lists, tutorials)."),
    ("shares_per_1k", "Shares per 1,000 reached", "{:.1f}", "Ask people to send it to a friend; behind-the-scenes and humour get shared."),
]


def account_stats(user, df, now):
    if df is None or df.empty:
        return None
    recent = df[df.ts >= now - timedelta(days=90)]
    d = recent if len(recent) >= 6 else df
    weeks = max((d.ts.max() - d.ts.min()).days / 7, 1)
    reach = d["reach"].astype(float)
    return {
        "posts_per_week": len(d) / weeks,
        "reel_share": float((d.media_type == "REELS").mean() * 100),
        "reach_rate": float(reach.median() / max(user.followers or 1, 1) * 100),
        "saves_per_1k": float(d["saves"].sum() / max(reach.sum(), 1) * 1000),
        "shares_per_1k": float(d["shares"].sum() / max(reach.sum(), 1) * 1000),
    }


def benchmark(user, mine, peers, now):
    """peers: list of (user, df) in the same categories."""
    me = account_stats(user, mine, now)
    others = [s for s in (account_stats(u, d, now) for u, d in peers) if s]
    if not me or len(others) < 2:
        return {"available": False, "peers": len(others),
                "message": "Need at least 2 other creators in your categories to compare with."}
    rows = []
    for key, label, fmt, tip in BENCH:
        vals = np.array([o[key] for o in others])
        mine_v = me[key]
        pct_rank = int(round((vals < mine_v).mean() * 100))
        rows.append({"key": key, "label": label, "you": fmt.format(mine_v), "peer_median": fmt.format(float(np.median(vals))),
                     "percentile": pct_rank, "tip": tip})
    weakest = min(rows, key=lambda r: r["percentile"])
    strongest = max(rows, key=lambda r: r["percentile"])
    return {
        "available": True, "peers": len(others), "rows": rows,
        "strength": {"text": f"{strongest['label']}: ahead of {strongest['percentile']}% of peers",
                     "why": f"You {strongest['you']} vs peer median {strongest['peer_median']}."},
        "focus": {"text": weakest["tip"],
                  "why": f"{weakest['label']}: you {weakest['you']} vs peer median {weakest['peer_median']} "
                         f"(ahead of {weakest['percentile']}% of peers)."},
        "confidence": conf_n(len(others) * 2),
    }


# ------------------------------------------------------------------ 8. trend-alignment scoring

def trend_alignment(user, mine, pooled, detected, manual):
    """Score each trend for THIS creator: content similarity, niche match, momentum."""
    cats = set(user.category_list)
    if mine is None or mine.empty:
        return []
    my_doc = " ".join(clean(c) for c in mine["caption"]) + " " + " ".join(" ".join(t) for t in mine["tags"])
    used = {t: True for ts in mine["tags"] for t in ts}
    lift = {}
    if not mine.empty:
        ex = mine[["tags", "lift"]].explode("tags").dropna()
        lift = ex.groupby("tags")["lift"].mean().to_dict()

    items = []
    for t in detected:
        posts = pooled[pooled["tags"].apply(lambda ts, tag=t["tag"]: tag in ts)] if pooled is not None and not pooled.empty else None
        doc = " ".join(clean(c) for c in posts["caption"].head(40)) if posts is not None and len(posts) else t["tag"]
        items.append({**t, "doc": doc + " " + t["tag"], "momentum": min(1.0, max(0.0, (t["growth"] - 1) / 3))})
    for t in manual:
        items.append({"tag": t["tag"], "niche": t["niche"], "note": t["note"], "source": "manual",
                      "doc": f"{t['tag']} {t['note']}", "momentum": 0.5, "growth": None})
    if not items:
        return []
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True)
    M = vec.fit_transform([my_doc] + [i["doc"] for i in items])
    sims = cosine_similarity(M[1:], M[0]).ravel()
    terms = np.array(vec.get_feature_names_out())
    top_sim = max(float(sims.max()), 1e-6)
    out = []
    for i, it in enumerate(items):
        niche = 1.0 if it.get("niche") in cats else 0.6 if it.get("niche") is None else 0.2
        sim_n = float(sims[i]) / top_sim
        score = 100 * (0.45 * sim_n + 0.35 * niche + 0.20 * it["momentum"])
        if it["tag"] in used and lift.get(it["tag"], 1) > 1.05:
            score += 5
        score = int(round(min(score, 99)))
        label = "Fits you" if score >= 60 else "Stretch" if score >= 35 else "Skip"
        overlap = M[i + 1].multiply(M[0]).toarray().ravel()
        shared = [terms[j] for j in overlap.argsort()[::-1][:3] if overlap[j] > 0 and terms[j] != it["tag"]]
        parts = []
        if it.get("growth") and it.get("previous_uses") == 0:
            parts.append(f"new in {it.get('niche') or 'several niches'} in the last 2 weeks ({it['recent_uses']} posts)")
        elif it.get("growth"):
            parts.append(f"rising {it['growth']}x in {it.get('niche') or 'several niches'}")
        elif it["source"] == "manual":
            parts.append("spotted manually" + (f" in {it['niche']}" if it.get("niche") else ""))
        parts.append("in your categories" if niche == 1.0 else "outside your categories" if niche < 0.5 else "cross-niche")
        if shared:
            parts.append("its posts talk about " + ", ".join(shared) + ", like yours")
        if it["tag"] in used:
            parts.append(f"you've used it ({signed(lift.get(it['tag'], 1))} vs your usual)")
        out.append({"tag": it["tag"], "niche": it.get("niche"), "source": it["source"], "score": score, "label": label,
                    "why": "; ".join(parts).capitalize() + ".", "growth": it.get("growth"),
                    "id": next((m["id"] for m in manual if m["tag"] == it["tag"]), None)})
    out.sort(key=lambda x: x["score"], reverse=True)
    return out


# ------------------------------------------------------------------ 11. accountability: track record

def track_record(user_df_, pooled_df_, n=10, tolerance=0.25):
    """How close were Signl's predictions on the last n posts? The model is trained only on
    posts older than the first of them, so none of these posts were seen in training."""
    own = add_targets(user_df_)
    if own is None or len(own) < n + 15:
        return {"available": False, "message": f"Needs at least {n + 15} posts with insights."}
    own = own.sort_values("ts")
    test = own.tail(n)
    cut = test.ts.min()
    info = train(user_df_[user_df_.ts < cut], pooled_df_[pooled_df_.ts < cut] if pooled_df_ is not None and not pooled_df_.empty else pooled_df_)
    if info is None:
        return {"available": False, "message": "Not enough older posts to train on."}
    X = features(test)[info["columns"]]
    rows, hits = [], 0
    errs = {m: [] for m in METRICS}
    for i, (_, r) in enumerate(test.iterrows()):
        pred = sum(METRIC_WEIGHTS[m] * info["models"][m].predict(X.iloc[[i]])[0] for m in METRICS)
        act = sum(METRIC_WEIGHTS[m] * r[f"y_{m}"] for m in METRICS)
        for m in METRICS:
            errs[m].append(abs(info["models"][m].predict(X.iloc[[i]])[0] - r[f"y_{m}"]))
        off = math.exp(abs(pred - act)) - 1
        hit = off <= tolerance
        hits += hit
        rows.append({"post_id": int(r.post_id), "first_line": clean(r.caption)[:60], "format": FORMAT.get(r.media_type, ("Post",))[0],
                     "predicted": round(math.exp(pred), 2), "actual": round(math.exp(act), 2), "hit": bool(hit),
                     "off_pct": int(round(off * 100))})
    return {"available": True, "n": n, "hits": hits, "tolerance_pct": int(tolerance * 100),
            "text": f"Signl's predictions landed within ±{int(tolerance * 100)}% on {hits} of your last {n} posts.",
            "typical_error": {m: int(round((math.exp(np.mean(e)) - 1) * 100)) for m, e in errs.items()},
            "rows": list(reversed(rows))}


# ------------------------------------------------------------------ 12. auto-portfolio

def portfolio(user, df, audience_payload, now):
    if df is None or df.empty:
        return None
    r = with_ratios(df)
    reels = r[r.media_type == "REELS"]
    pool = reels if len(reels) >= 3 else r
    best = pool.sort_values("r_all", ascending=False).head(6)
    stats = account_stats(user, df, now)
    strengths = []
    for ct, g in r.groupby("content_type"):
        if len(g) >= 3:
            strengths.append((float(g.r_all.mean()), ct, len(g)))
    strengths.sort(reverse=True)
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    filler = {"save", "expect", "honestly", "didn't", "didn", "isn", "don", "band", "took", "attempts", "worth", "details", "slides", "share", "send",
              "friend", "drop", "comment", "tell", "let", "know", "favourite", "try", "drafts", "forever", "later", "bookmark",
              "need", "next", "really", "actually", "quick", "final", "result", "story", "time", "nobody", "pov", "pretending",
              "planned", "trick", "fixed", "guide", "step", "things", "reasons", "means", "honest", "post", "big", "news",
              "official", "coming", "soon", "mark", "calendars", "ready", "getting", "happens", "version", "messy", "prep",
              "day", "unfiltered", "scenes", "bts", "line", "ranked", "swipe", "picks", "place", "caught", "moment", "start",
              "finish", "look", "looked", "like", "imagine", "year", "ago", "changed", "almost", "gave", "expectations", "reality",
              "plan", "goes", "wrong", "telling", "you've", "done", "won't", "easy", "way", "steps", "nail", "favorite", "you'll"}
    vec = TfidfVectorizer(stop_words=list(ENGLISH_STOP_WORDS | filler), ngram_range=(1, 2), max_features=2000, sublinear_tf=True,
                          token_pattern=r"(?u)\b[a-zA-Z]{3,}\b")
    docs = [clean(c) for c in r.sort_values("r_all", ascending=False)["caption"]]
    themes = []
    if docs:
        M = vec.fit_transform(docs)
        weights = np.asarray(M.sum(axis=0)).ravel()
        names = vec.get_feature_names_out()
        themes = [names[i] for i in weights.argsort()[::-1] if len(names[i]) > 3][:6]
    aud = None
    if audience_payload:
        age = audience_payload.get("age", {})
        city = audience_payload.get("city", {})
        g = audience_payload.get("gender", {})
        gt = sum(g.values()) or 1
        aud = {"top_age": max(age, key=age.get) if age else None, "top_city": max(city, key=city.get).split(",")[0] if city else None,
               "women_pct": round(g.get("F", 0) / gt * 100)}
    tags = [t for t, _ in sorted(
        ((t, v) for t, v in r[["tags", "r_all"]].explode("tags").dropna().groupby("tags")["r_all"].mean().items()
         if t not in GENERIC_TAGS), key=lambda x: -x[1])][:5]
    return {
        "profile": {"username": user.username, "display_name": user.display_name or user.username, "niche": user.niche,
                    "avatar": user.to_dict()["avatar"],
                    "categories": user.category_list, "followers": user.followers, "bio": user.bio},
        "stats": {"median_reach": int(df["reach"].median()), "engagement_rate": round(float(df["er"].median()) * 100, 1),
                  "posts_per_week": round(stats["posts_per_week"], 1), "saves_per_1k": round(stats["saves_per_1k"], 1)},
        "best_posts": [{"id": int(p.post_id), "first_line": clean(p.caption)[:80], "format": FORMAT.get(p.media_type, ("Post",))[0],
                        "reach": int(p.reach), "saves": int(p.saves), "shares": int(p.shares), "lift": round(float(p.r_all), 2),
                        "date": p.ts.strftime("%d %b %Y")} for p in best.itertuples()],
        "strengths": [{"label": CONTENT_TYPES[ct], "lift": signed(v), "posts": n} for v, ct, n in strengths[:3]],
        "themes": themes, "top_tags": tags, "audience": aud,
        "note": "Generated automatically from this creator's best-performing posts.",
    }


# ------------------------------------------------------------------ 10. creator-side brand matching

def match_brands(user, mine, brands, applied):
    """brands: list of brand users (their bio = campaign brief)."""
    if not brands:
        return []
    my_doc = (" ".join(user.category_list) + " ") * 3 + (user.bio or "") + " " + " ".join(clean(c) for c in mine["caption"]) if mine is not None and not mine.empty else (user.bio or "")
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    M = vec.fit_transform([my_doc] + [(b.bio or "") + " " + (b.niche or "") for b in brands])
    sims = cosine_similarity(M[1:], M[0]).ravel()
    terms = np.array(vec.get_feature_names_out())
    top = max(float(sims.max()), 1e-6)
    cats = set(user.category_list)
    out = []
    for i, b in enumerate(brands):
        niche = 1.0 if b.niche in cats else 0.0
        fit = 100 * (0.65 * float(sims[i]) / top + 0.3 * niche)
        overlap = M[i + 1].multiply(M[0]).toarray().ravel()
        why_terms = [terms[j] for j in overlap.argsort()[::-1][:4] if overlap[j] > 0]
        why = (("Same category (" + b.niche + "). ") if niche else "Different category. ") + (
            "Their brief mentions " + ", ".join(why_terms) + ", which you post about." if why_terms else "Little overlap with your posts.")
        out.append({"brand": b.to_dict(), "fit": int(round(fit)), "why": why, "terms": why_terms,
                    "application": applied.get(b.id)})
    out.sort(key=lambda x: x["fit"], reverse=True)
    return out
