"""Self-updating memory (feature 14) and brand voice memory (feature 9).

What is stored: one row per belief about the account (key), in plain language (text),
with the numbers behind it (evidence) and where it came from (source):

  learned     re-computed from the account's posts on every agent run
  outcome     learned from predicted-vs-actual results
  feedback    learned from Apply / Skip / Add-to-plan clicks
  correction  the user said so; ALWAYS wins and is never overwritten by learning

How corrections override: the learner skips any key whose current source is
'correction'. Deleting a learned belief stores a correction with value None, so it
stays forgotten. Users can inspect everything, edit, forget one item, or reset.
"""
import json
import re
from collections import Counter

from sklearn.feature_extraction.text import CountVectorizer

from .content import HOOK_LABELS, clean
from .insights import best_format_card, best_time_card, conf_n, signed, with_ratios
from .models import ActionLog, Feedback, Memory, db

KIND_LABELS = {"timing": "Timing", "format": "Format", "content": "Content", "hooks": "Captions & hooks",
               "hashtags": "Hashtags", "voice": "Brand voice", "preference": "Your preferences", "outcome": "Prediction results"}


def _get(user, key):
    return Memory.query.filter_by(user_id=user.id, key=key).first()


def remember(user, key, kind, value, text, evidence="", source="learned", confidence=None, force=False):
    """Upsert one belief. Learned/outcome/feedback never overwrite a correction."""
    m = _get(user, key)
    if m and m.source == "correction" and not force:
        return None
    new_val = json.dumps(value, default=str)
    changed = m is None or m.value != new_val or m.text != text
    if m is None:
        m = Memory(user_id=user.id, key=key)
        db.session.add(m)
    m.kind, m.value, m.text, m.evidence, m.source, m.confidence = kind, new_val, text, evidence, source, confidence
    if changed and source != "correction":
        db.session.add(ActionLog(user_id=user.id, kind="memory", message=f"Memory updated: {text}",
                                 data=json.dumps({"key": key, "source": source})))
    return m


def learn(user, df, bt, tags, plan_feedback=None, track=None, content_adv=None):
    """Re-derive learned beliefs from current data. Called on every agent run."""
    if df is None or df.empty:
        return 0
    n0 = Memory.query.filter_by(user_id=user.id).count()
    c = best_time_card(df, bt)
    remember(user, "timing.best_slot", "timing", c["action"], f"Your best time to post is {c['text']}.", c["why"], confidence=c["confidence"])
    f = best_format_card(df)
    if f:
        remember(user, "format.best", "format", f["text"], f["text"] + ".", f["why"], confidence=f["confidence"])
    for i, a in enumerate((content_adv or [])[:2]):
        remember(user, f"content.advice.{a['content_type']}", "content", a["text"], a["text"] + ".", a["why"], confidence=a["confidence"])

    r = with_ratios(df)
    for hook, metric in (("save_prompt", "saves"), ("share_prompt", "shares"), ("question", "reach")):
        has = r["hooks"].apply(lambda hs, h=hook: h in hs)
        if has.sum() >= 3 and (~has).sum() >= 3:
            gap = r.loc[has, f"r_{metric}"].mean() / r.loc[~has, f"r_{metric}"].mean()
            verb = "lift" if gap > 1.05 else "don't lift" if gap < 0.95 else "barely change"
            remember(user, f"hooks.{hook}", "hooks", round(float(gap), 2),
                     f"{HOOK_LABELS[hook]}s {verb} your {metric} ({signed(gap)}).",
                     f"{int(has.sum())} posts with one vs {int((~has).sum())} without.", confidence=conf_n(min(has.sum(), (~has).sum())))

    good = [t["tag"] for t in tags if t["verdict"] == "boost" and not t["generic"]][:5]
    bad = [t["tag"] for t in tags if t["verdict"] == "drop"][:5]
    if good:
        remember(user, "hashtags.use", "hashtags", good, "Tags that work for you: " + ", ".join("#" + t for t in good) + ".",
                 "Each beat your usual over 2+ posts.", confidence="Medium")
    if bad:
        remember(user, "hashtags.avoid", "hashtags", bad, "Tags that underperform for you: " + ", ".join("#" + t for t in bad) + ".",
                 "Each scored below 0.92x over 3+ posts.", confidence="Medium")

    v = learned_voice(df)
    remember(user, "voice.learned", "voice", v, v["summary"], f"From your {v['n']} captions.", confidence=conf_n(v["n"] // 3))

    for (key, action), n in (plan_feedback or {}).items():
        if action == "skip" and n >= 2:
            ct, mt = key.split(":") if ":" in key else (key, "")
            from .insights import FORMAT
            label = f"{ct.replace('_', '-')} {FORMAT.get(mt, ('', 'posts'))[1].lower()}"
            remember(user, f"feedback.skip.{key}", "preference", {"key": key, "skips": n},
                     f"You usually skip {label} ideas, so they're ranked lower.", f"Skipped {n} times.", source="feedback")

    if track and track.get("available"):
        hits = track["hits"]
        remember(user, "outcome.track_record", "outcome", {"hits": hits, "n": track["n"]}, track["text"],
                 "Model trained only on posts older than these.", source="outcome", confidence=conf_n(track["n"]))
        over = [x for x in track["rows"] if x["actual"] > x["predicted"] * 1.25]
        fmts = Counter(x["format"] for x in over)
        if fmts:
            fm, k = fmts.most_common(1)[0]
            if k >= 2:
                remember(user, "outcome.underrated", "outcome", fm,
                         f"Your {fm.lower()}s often beat Signl's prediction; it now leans up for them.",
                         f"{k} of the last {track['n']} posts beat the prediction by 25%+.", source="outcome")
    db.session.commit()
    return Memory.query.filter_by(user_id=user.id).count() - n0


STOP = {"this", "that", "with", "your", "you", "the", "and", "for", "our"}


def learned_voice(df):
    caps = [c for c in df.sort_values("lift", ascending=False)["caption"].fillna("")]
    bodies = [clean(c) for c in caps if c]
    n = len(bodies)
    lengths = sorted(len(b.split()) for b in bodies) or [0]
    emoji = sum(bool(re.search("[\U0001F300-\U0001FAFF☀-➿]", b)) for b in bodies) / max(n, 1)
    lower = sum(b[:30] == b[:30].lower() for b in bodies if b) / max(n, 1)
    phrases = []
    top = bodies[: max(5, n // 4)]
    if len(top) >= 3:
        try:
            cv = CountVectorizer(ngram_range=(2, 3), stop_words="english", min_df=2, token_pattern=r"(?u)\b[\w']{2,}\b")
            X = cv.fit_transform(top)
            counts = X.sum(axis=0).A1
            names = cv.get_feature_names_out()
            phrases = [names[i] for i in counts.argsort()[::-1][:5]]
        except ValueError:
            phrases = []
    ends = Counter(re.split(r"(?<=[.!?])\s+", b.strip())[-1] for b in bodies if b)
    signoff = ends.most_common(1)[0][0] if ends and ends.most_common(1)[0][1] >= 3 else None
    words = lengths[len(lengths) // 2]
    style = []
    style.append("short" if words < 18 else "medium-length" if words < 40 else "long")
    style.append("uses emojis" if emoji > 0.4 else "few emojis")
    if lower > 0.6:
        style.append("lowercase")
    summary = f"Your captions are {', '.join(style)} (about {words} words)" + (f"; your best ones use phrases like “{phrases[0]}”" if phrases else "") + "."
    return {"median_words": words, "emoji_rate": round(emoji, 2), "lowercase": lower > 0.6, "phrases": phrases,
            "signoff": signoff, "summary": summary, "n": n}


def voice_profile(user):
    """Learned voice + the user's corrections. Corrections win."""
    learned = _get(user, "voice.learned")
    v = json.loads(learned.value) if learned and learned.value else {}
    corr = {m.key: m for m in Memory.query.filter(Memory.user_id == user.id, Memory.key.like("voice.%"), Memory.source == "correction").all()}
    for key in ("voice.tone", "voice.avoid", "voice.always", "voice.notes"):
        if key in corr and corr[key].value:
            v[key.split(".")[1]] = json.loads(corr[key].value)
    if "avoid" in v and any("emoji" in a.lower() for a in v["avoid"]):
        v["emoji_rate"] = 0.0
    return v


def plan_exclusions(user):
    """Content types the user told Signl not to suggest."""
    m = _get(user, "preference.avoid_content")
    return set(json.loads(m.value)) if m and m.value else set()


def correct(user, mem, text=None, value=None):
    mem.text = text if text is not None else mem.text
    if value is not None:
        mem.value = json.dumps(value)
    mem.source = "correction"
    db.session.add(ActionLog(user_id=user.id, kind="memory", message=f"You corrected: {mem.text}", data=json.dumps({"key": mem.key})))
    db.session.commit()
    return mem


def forget(user, mem):
    """Forget a belief and keep it forgotten (a correction with no value)."""
    mem.value, mem.source = None, "correction"
    mem.text = "Forgotten: " + (mem.text or mem.key)
    db.session.add(ActionLog(user_id=user.id, kind="memory", message=mem.text, data=json.dumps({"key": mem.key})))
    db.session.commit()


def reset(user, what="learned"):
    q = Memory.query.filter_by(user_id=user.id)
    if what != "all":
        q = q.filter(Memory.source != "correction")
    n = q.delete(synchronize_session=False)
    if what == "all":
        Feedback.query.filter_by(user_id=user.id).delete()
    db.session.add(ActionLog(user_id=user.id, kind="memory", message=f"Memory reset ({what}): {n} items cleared."))
    db.session.commit()
    return n


def as_groups(user):
    rows = Memory.query.filter_by(user_id=user.id).order_by(Memory.kind, Memory.key).all()
    groups = {}
    for m in rows:
        groups.setdefault(m.kind or "other", []).append(m.to_dict())
    return [{"kind": k, "label": KIND_LABELS.get(k, k.title()), "items": v} for k, v in groups.items()]

