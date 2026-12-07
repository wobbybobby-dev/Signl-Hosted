"""Everything the creator screens show: dashboard cards, post verdict, post analysis,
audience, next-post plan. Each suggestion carries a 'why' with the numbers behind it
and a confidence level based on how many posts it rests on."""
from datetime import timedelta

import numpy as np

from .content import CONTENT_TYPES, detect_hooks, first_line
from .instagram import parse_hashtags
from .predictor import METRICS, combined, confidence, current_usual, draft_frame, predict, score_from_lift
from .recommender import CTA_RE, EMOJI_RE, GENERIC_TAGS, HASHTAG_STRIP, hashtag_table, slot_score, suggest_tags

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
FORMAT = {"REELS": ("Reel", "Reels"), "IMAGE": ("Photo", "Photos"), "CAROUSEL_ALBUM": ("Carousel", "Carousels"),
          "VIDEO": ("Video", "Videos")}


def conf_n(n):
    return "High" if n >= 8 else "Medium" if n >= 4 else "Low"


def pct(ratio):
    return int(round((ratio - 1) * 100))


def signed(ratio):
    p = pct(ratio)
    return f"+{p}%" if p >= 0 else f"{p}%"


def hour_label(h):
    h %= 24
    return f"{h % 12 or 12} {'am' if h < 12 else 'pm'}"


def range_label(start, end):
    a, b = hour_label(start), hour_label(end)
    return f"{a[:-3]} to {b}" if a[-2:] == b[-2:] else f"{a} to {b}"


def window_label(bucket):
    return range_label(bucket * 3, bucket * 3 + 3)


def part_of_day(bucket):
    return ["late-night", "early-morning", "morning", "late-morning", "afternoon", "late-afternoon", "evening", "night"][bucket]


def with_ratios(df):
    """Add r_<metric>: post metric / account median for that metric."""
    if df is None or df.empty:
        return df
    df = df.copy()
    for m in METRICS:
        med = df[m].astype(float).median()
        df[f"r_{m}"] = (df[m].astype(float) + 1) / (med + 1)
    df["r_all"] = np.exp(sum(w * np.log(df[f"r_{m}"]) for m, w in {"reach": .4, "saves": .3, "shares": .3}.items()))
    return df


def peak_hour(df, bucket):
    if df is not None and not df.empty:
        hs = df.loc[df.bucket == bucket, "hour"]
        if len(hs):
            return int(hs.mode().iloc[0])
    return bucket * 3 + 1


# ------------------------------------------------------------------ dashboard (screen 1)

def dashboard(user, df, bt, now):
    out = {"profile": {"username": user.username, "display_name": user.display_name or user.username, "niche": user.niche,
                       "posts": user.media_count or (0 if df is None else len(df)), "followers": user.followers,
                       "following": user.following}}
    stats = []
    if df is not None and not df.empty:
        cur = df[df.ts >= now - timedelta(days=30)]
        prev = df[(df.ts < now - timedelta(days=30)) & (df.ts >= now - timedelta(days=60))]
        for col, label in [("reach", "Reach, 30 days"), ("views", "Views"), ("saves", "Saves"), ("shares", "Shares")]:
            a, b = float(cur[col].fillna(0).sum()), float(prev[col].fillna(0).sum())
            stats.append({"key": col, "label": label, "value": int(a),
                          "change": round((a / b - 1) * 100) if b > 0 else None})
    out["stats"] = stats
    out["insights"] = [c for c in (best_time_card(df, bt), best_format_card(df), hashtag_card(df)) if c]
    return out


def best_time_card(df, bt):
    top = bt["top"][0]
    n = 0 if df is None or df.empty else int((df.bucket == top["bucket"]).sum())
    lift = float(df.loc[df.bucket == top["bucket"], "lift"].mean()) if n else top["score"]
    why = (f"Based on {n} {part_of_day(top['bucket'])} posts, {signed(lift)} vs your average." if n
           else "Based on creators like you until you have more posts.")
    return {"key": "time", "title": "Best time to post", "text": f"{DAY_NAMES[top['day']]}, {window_label(top['bucket'])}",
            "why": why, "confidence": conf_n(n), "action": {"day": top["day"], "hour": peak_hour(df, top["bucket"])}}


def best_format_card(df):
    if df is None or df.empty:
        return None
    r = with_ratios(df)
    best = None
    for m in METRICS:
        g = r.groupby("media_type")[f"r_{m}"].agg(["mean", "size"])
        g = g[g["size"] >= 3]
        if len(g) < 2:
            continue
        hi, lo = g["mean"].idxmax(), g["mean"].idxmin()
        gap = g.loc[hi, "mean"] / g.loc[lo, "mean"]
        if best is None or gap > best[0]:
            best = (gap, m, hi, lo, int(g.loc[hi, "size"]), int(g.loc[lo, "size"]))
    if not best:
        return None
    gap, m, hi, lo, n1, n2 = best
    return {"key": "format", "title": "Best format", "text": f"{FORMAT[hi][1]} beat {FORMAT[lo][1].lower()} on {m}",
            "why": f"Based on {n1} {FORMAT[hi][1]} and {n2} {FORMAT[lo][1].lower()}, {signed(gap)}.",
            "confidence": conf_n(min(n1, n2))}


def hashtag_card(df):
    rows = [t for t in hashtag_table(df) if not t["generic"] and t["uses"] >= 2]
    if not rows:
        return None
    t = rows[0]
    return {"key": "hashtag", "title": "Hashtag lift", "text": f"#{t['tag']} lifts engagement",
            "why": f"Used in {t['uses']} posts, {signed(t['avg_lift'])} vs average.", "confidence": conf_n(t["uses"])}


# ------------------------------------------------------------------ post verdict (screen 4)

def verdict(df, bt, pinfo, classify, caption, dow, hour, media_type):
    tags = parse_hashtags(caption)
    hooks = detect_hooks(caption)
    ctype = classify(caption)
    body = HASHTAG_STRIP.sub("", caption).strip()
    row = draft_frame(caption, dow, hour, media_type, tags, ctype, hooks, len(body), len(first_line(caption)),
                      len(EMOJI_RE.findall(caption)), bool(CTA_RE.search(caption)))
    ratios = predict(pinfo, row)[0]
    lift = combined(ratios)
    score = score_from_lift(lift)
    n_sim = 0 if df is None or df.empty else int((df.media_type == media_type).sum())
    working, holding, fixes = [], [], []
    r = with_ratios(df) if df is not None and not df.empty else None

    # first line
    fl = first_line(caption)
    if fl and (("question" in hooks or "number_hook" in hooks) or 8 <= len(fl) <= 70):
        working.append("Strong first line")
    elif fl:
        holding.append("First line is long. Lead with a question or a number.")

    # caption length vs best posts
    if r is not None and len(r) >= 8:
        target = r[r.lift >= r.lift.quantile(0.75)]["caption_len"].median()
        if 0.6 * target <= len(body) <= 1.7 * target:
            working.append("Caption length matches your best posts")
        elif len(body) < 0.6 * target:
            holding.append(f"Caption is short. Your best posts run about {int(target)} characters.")
        else:
            holding.append(f"Caption is long. Your best posts run about {int(target)} characters.")

    # time
    best = bt["top"][0]
    s = slot_score(bt, dow, hour // 3)
    if (dow, hour // 3) != (best["day"], best["bucket"]) and s < best["score"] * 0.92:
        holding.append("Posting time is off your peak")
        h = peak_hour(df, best["bucket"])
        fixes.append({"id": "time", "title": f"Move to {DAY_NAMES[best['day']]}, {hour_label(h)}",
                      "detail": f"Past {part_of_day(best['bucket'])} posts did {pct(best['score'] / s)}% better",
                      "patch": {"day": best["day"], "hour": h}})
    else:
        working.append("Posting at one of your best times")

    # save / share prompt
    if "save_prompt" not in hooks and "share_prompt" not in hooks:
        holding.append("No save or share prompt")
        detail = "Prompts like this usually lift saves"
        if r is not None:
            has = r["hooks"].apply(lambda hs: "save_prompt" in hs)
            if has.sum() >= 3 and (~has).sum() >= 3:
                gap = r.loc[has, "r_saves"].mean() / r.loc[~has, "r_saves"].mean()
                if gap > 1.05:
                    detail = f"Your posts with one got {pct(gap)}% more saves"
        fixes.append({"id": "save", "title": "Add “save this for later”", "detail": detail,
                      "patch": {"append": "Save this for later 📌"}})
    else:
        working.append("Has a save or share prompt")

    # hashtags
    generic = [t for t in tags if t in GENERIC_TAGS]
    if len(tags) < 3:
        holding.append(f"Only {len(tags)} hashtag{'s' if len(tags) != 1 else ''}")
        add = suggest_tags(df, tags, limit=3)
        if add:
            fixes.append({"id": "tags", "title": "Add " + " ".join("#" + t for t in add),
                          "detail": "These worked on your past posts", "patch": {"add_tags": add}})
    elif len(tags) > 8:
        holding.append(f"{len(tags)} hashtags is a lot. 3–5 specific ones work better.")
    if generic:
        holding.append("Generic tags like " + ", ".join("#" + g for g in generic[:2]) + " rarely help")
        fixes.append({"id": "generic", "title": "Remove " + " ".join("#" + g for g in generic),
                      "detail": "They compete with millions of posts", "patch": {"remove_tags": generic}})

    # content type
    if r is not None:
        g = r[r.content_type == ctype]
        if len(g) >= 3 and g.r_all.mean() > 1.08:
            working.append(f"{CONTENT_TYPES[ctype]} posts do well for you ({signed(g.r_all.mean())})")

    label = "Above your average" if score >= 58 else "Below your average" if score <= 42 else "About your average"
    medians = {m: current_usual(df, m) for m in METRICS} if df is not None and not df.empty else {}
    return {
        "score": score, "label": label, "lift": round(lift, 2),
        "compared_with": f"Compared with {n_sim} similar {FORMAT.get(media_type, ('post', 'posts'))[1].lower()}",
        "confidence": confidence(n_sim, pinfo), "content_type": ctype, "content_label": CONTENT_TYPES.get(ctype),
        "hooks": hooks,
        "predicted": {m: {"ratio": round(ratios[m], 2), "value": int(medians[m] * ratios[m]) if m in medians else None} for m in METRICS},
        "working": working, "holding": holding, "fixes": fixes,
    }


# ------------------------------------------------------------------ post analysis (screen 5)

ADVICE = {"saves": "A save prompt next time may help.", "shares": "Asking people to send it to a friend may help.",
          "reach": "Posting at your peak time may help."}


def analysis(post, df, pinfo, snapshots):
    row = df[df.post_id == post.id]
    if row.empty:
        return None
    before = df[df.ts < post.timestamp]
    base = before if len(before) >= 5 else df
    med = {m: current_usual(base, m) for m in METRICS}
    ratios = predict(pinfo, row)[0]
    pred = {m: int(round(med[m] * ratios[m])) for m in METRICS}
    actual = {m: int(row.iloc[0][m] or 0) for m in METRICS}
    diff = {m: (actual[m] + 1) / (pred[m] + 1) for m in METRICS}
    overall = combined(diff)
    status = "Beat prediction" if overall >= 1.05 else "Below prediction" if overall <= 0.95 else "On prediction"

    curve, early, who = [], None, None
    if snapshots:
        curve = [{"hours": s.hours, "reach": s.reach} for s in snapshots if s.hours <= 24]
        final = max((s.reach or 0) for s in snapshots if s.hours <= 24) if curve else 0
        for s in snapshots:
            if final and (s.reach or 0) >= 0.6 * final:
                early = int(round(s.hours))
                break
        last = snapshots[-1]
        if last.follower_reach is not None and last.reach:
            f = last.follower_reach / last.reach
            who = {"followers": round(f * 100), "non_followers": round((1 - f) * 100)}

    hi = max(diff, key=diff.get)
    lo = min(diff, key=diff.get)
    parts = []
    if diff[hi] >= 1.05:
        title = f"{hi.capitalize()} {'was' if hi == 'reach' else 'were'} your strength"
    else:
        title = "In line with your usual" if status == "On prediction" else "Came in under your usual"
    text = f"{lo.capitalize()} lagged. {ADVICE[lo]}" if diff[lo] <= 0.95 else "Nothing lagged behind."
    for m in (lo, hi):
        if abs(pct(diff[m])) >= 3 and m not in [p[0] for p in parts]:
            parts.append((m, f"{m.capitalize()} {abs(pct(diff[m]))}% {'over' if diff[m] > 1 else 'under'} prediction"))
    why = ", ".join(p[1] if i == 0 else p[1][0].lower() + p[1][1:] for i, p in enumerate(parts)) + "." if parts else "Every metric landed close to the prediction."

    return {
        "post": {**post.to_dict(), "first_line": first_line(post.caption) or "(no caption)",
                 "format": FORMAT.get(post.media_type, ("Post", ""))[0]},
        "status": status,
        "metrics": [{"metric": m, "predicted": pred[m], "actual": actual[m]} for m in METRICS],
        "curve": curve, "early_hours": early, "who": who,
        "insight": {"title": title, "text": text, "why": why},
    }


# ------------------------------------------------------------------ audience (screen 2)

AGE_ORDER = ["13-17", "18-24", "25-34", "35-44", "45-54", "55-64", "65+"]


def audience_view(user, payload):
    if not payload:
        return {"available": False,
                "message": "Instagram only shows audience data once an account has 100+ followers." if (user.followers or 0) < 100
                else "No audience data yet. It's fetched once a day."}
    age = payload.get("age", {})
    tot = sum(age.values()) or 1
    rows = [(k, v / tot) for k, v in age.items()]
    over45 = sum(v for k, v in rows if k in ("45-54", "55-64", "65+"))
    ages = [{"label": k.replace("-", " to "), "pct": round(v * 100)} for k, v in rows if k not in ("45-54", "55-64", "65+")]
    if over45:
        ages.append({"label": "45 and over", "pct": round(over45 * 100)})
    ages.sort(key=lambda a: -a["pct"])
    g = payload.get("gender", {})
    gt = sum(g.values()) or 1
    names = {"F": "Women", "M": "Men", "U": "Other"}
    gender = [{"label": names.get(k, k), "pct": round(v / gt * 100)} for k, v in sorted(g.items(), key=lambda x: -x[1])]
    c = payload.get("city", {})
    ct = sum(c.values()) or 1
    cities = [{"label": k.split(",")[0], "pct": round(v / ct * 100)} for k, v in sorted(c.items(), key=lambda x: -x[1])[:3]]
    online = {int(k): v for k, v in payload.get("online", {}).items()}
    active = None
    if online:
        best = max(range(24), key=lambda h: online.get(h, 0) + online.get((h + 1) % 24, 0))
        period = "Mornings" if 5 <= best < 12 else "Afternoons" if best < 17 else "Evenings" if best < 22 else "Late nights"
        active = {"text": f"{period}, {range_label(best, best + 2)}",
                  "tip": "Schedule posts about 30 minutes before this window.", "hour": best}
    return {"available": True, "ages": ages, "gender": gender, "cities": cities, "active": active}


# ------------------------------------------------------------------ next post plan (screen 6)

NICHE_WORDS = {
    "music": {"bts": "soundcheck", "list": "Line-up reveal", "showcase": "Live performance clip", "tutorial": "Quick guitar tip",
              "announcement": "Next gig announcement", "story": "How the band started", "humor": "Gig-day expectations vs reality"},
    "food": {"bts": "kitchen prep", "list": "5 tiffin ideas", "showcase": "Final plating", "tutorial": "10-minute recipe",
             "announcement": "New recipe series", "story": "The dish that started it all", "humor": "Cooking expectations vs reality"},
    "fitness": {"bts": "training day", "list": "5 moves for beginners", "showcase": "Progress check", "tutorial": "Fix your form",
                "announcement": "New challenge", "story": "My first year of training", "humor": "Leg day POV"},
    "tech": {"bts": "desk setup", "list": "5 tools I use daily", "showcase": "Project demo", "tutorial": "Build it in 10 minutes",
             "announcement": "New series", "story": "How I learned to code", "humor": "Debugging POV"},
}
DEFAULT_WORDS = {"bts": "of my week", "list": "Top 5 picks", "showcase": "Final result", "tutorial": "Quick how-to",
                 "announcement": "Something new", "story": "Story time", "humor": "Expectations vs reality"}
TITLE = {"behind_the_scenes": "Behind-the-scenes {bts}", "list": "{list}", "showcase": "{showcase}", "tutorial": "{tutorial}",
         "announcement": "{announcement}", "story": "{story}", "humor": "{humor}"}


def plan_candidates(user, df, bt, feedback, limit=3, exclude=()):
    if df is None or df.empty:
        return []
    r = with_ratios(df)
    words = NICHE_WORDS.get(user.niche, DEFAULT_WORDS)
    cands = []
    for (ct, mt), g in r.groupby(["content_type", "media_type"]):
        n = len(g)
        if n < 2 or ct in exclude:
            continue
        shrunk = {m: (g[f"r_{m}"].sum() + 3) / (n + 3) for m in METRICS}
        allr = (g["r_all"].sum() + 3) / (n + 3)
        key = f"{ct}:{mt}"
        acc, skip = feedback.get((key, "accept"), 0), feedback.get((key, "skip"), 0)
        factor = (2 + acc) / (2 + acc + 2 * skip)
        best_m = max(shrunk, key=shrunk.get)
        cands.append({"key": key, "content_type": ct, "media_type": mt, "n": n, "score": allr * factor,
                      "metric": best_m, "metric_ratio": float(g[f"r_{best_m}"].mean())})
    cands.sort(key=lambda c: c["score"], reverse=True)
    picked, used_ct = [], set()
    for c in cands:
        if c["content_type"] in used_ct or c["metric_ratio"] <= 1.0:
            continue
        used_ct.add(c["content_type"])
        picked.append(c)
        if len(picked) == limit:
            break

    slots = sorted(bt["grid"], key=lambda c: c["score"], reverse=True)
    used_days, out = set(), []
    for c in picked:
        slot = next((s for s in slots if s["day"] not in used_days), slots[0])
        used_days.add(slot["day"])
        h = peak_hour(df, slot["bucket"])
        fmt_single, fmt_plural = FORMAT.get(c["media_type"], ("Post", "posts"))
        label = CONTENT_TYPES[c["content_type"]].split(" /")[0]
        why = (f"{label} {fmt_plural.lower()} got {pct(c['metric_ratio'])}% more {c['metric']} than your average "
               f"({c['n']} posts).")
        conf = conf_n(c["n"])
        if conf == "Low":
            why += " Low confidence."
        out.append({"key": c["key"], "content_type": c["content_type"], "media_type": c["media_type"],
                    "format": fmt_single, "title": TITLE[c["content_type"]].format(**words),
                    "day": slot["day"], "hour": h, "when": f"{DAY_NAMES[slot['day']][:3]}, {hour_label(h)}",
                    "why": why, "confidence": conf, "n": c["n"]})
    return out
