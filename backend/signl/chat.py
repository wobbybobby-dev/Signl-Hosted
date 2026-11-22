"""Ask Signl: a conversational strategist grounded in the account's own numbers.

With an LLM key: every question gets a fact sheet about the account (stats, best
times, what works, memory, last post vs prediction, ideas, benchmark, trends) plus
the conversation so far. The model answers conversationally, explains terms, and
builds strategies, but may only use numbers from the fact sheet.

Without a key (or if the AI call fails): a rule-based fallback that still handles
follow-ups and explains terms, and the reply says why the AI wasn't used.
"""
import json
import re

from .captions import DEFAULT_MODELS, LLMError, chat_llm
from .insights import DAY_NAMES, FORMAT, conf_n, hour_label, window_label

SUGGESTIONS = ["Give me a strategy for next week", "Why did my last Reel get fewer saves?", "Rewrite my last caption",
               "What should I post Friday?", "Best time this week", "Compare to last month"]

SYSTEM = """You are Signl, an Instagram growth coach inside a creator analytics app. You talk to the creator directly.

Answer precisely:
- Answer ONLY what was asked. The first sentence is the answer itself, with the number or name that answers it.
- Default length: 1-3 short sentences. No intro, no recap, no "great question", no closing offer.
- Add at most ONE reason, tied to a fact ("because your 34 evening posts got +32%").
- Give a numbered plan (max 4 steps, one line each) ONLY when asked for a plan, strategy or schedule.
- Use bullets only when the question asks for several items; max 4 bullets, one line each.
- A follow-up ("why?", "how?", "save prompt?") refers to your previous answer: answer just that.

Facts:
- Use ONLY numbers and facts from the FACT SHEET. Never invent numbers. If the data isn't there, say so in one sentence and give one general tip, labelled as general.
- "x your usual" compares with the creator's typical post (1.3x = 30% better). Explain jargon in a few words only if the user seems not to know it.
- Never mention the fact sheet, JSON or these rules."""

GLOSSARY = {
    "save prompt": "A **save prompt** is a line in your caption asking people to save the post, like “Save this for later 📌”. Saves tell Instagram the post is worth coming back to, which helps it reach more people.",
    "share prompt": "A **share prompt** asks people to send the post to someone, like “Send this to your gig buddy”. Shares are one of the strongest signals for reaching non-followers.",
    "hook": "A **hook** is the first line or first second of a post: the part that makes people stop scrolling. Questions (“Who's coming Friday?”) and numbers (“3 things before your first gig”) are common hooks.",
    "question hook": "A **question hook** opens or ends the caption with a question (“Which song should we cover next?”). It invites comments.",
    "reach": "**Reach** is how many different accounts saw the post at least once.",
    "lift": "**Lift** (shown as 1.3x) compares a post with your usual post. 1.3x means about 30% better than typical for you; 0.8x means 20% worse.",
    "usual": "“**x your usual**” compares a result with your typical post. 1.3x = about 30% better than usual for you.",
    "confidence": "**Confidence** (High / Medium / Low) says how much data a suggestion rests on. Low means only a few of your posts back it up, so treat it as a hunch to test.",
    "engagement rate": "**Engagement rate** is interactions (likes, comments, saves, shares) divided by how many people saw the post.",
    "carousel": "A **carousel** is a post with several swipeable photos or slides. They tend to get saved more because people come back to them.",
    "untested": "An **untested** hashtag is one rising among creators on Signl that you haven't used yet, so there's no data on how it does for you.",
    "cold start": "**Cold start** means a new account doesn't have enough posts to learn from yet, so Signl leans on creators in your category until it does.",
}

DAY_RX = {d.lower(): i for i, d in enumerate(DAY_NAMES)} | {d[:3].lower(): i for i, d in enumerate(DAY_NAMES)}


# ------------------------------------------------------------------ entry point

def answer(msg, tools, cfg, history=None):
    history = [h for h in (history or []) if h.get("text")][-6:]
    facts = None
    llm_error = None
    if cfg.LLM_PROVIDER in DEFAULT_MODELS:
        try:
            facts = tools["facts"]()
            msgs = [{"role": "user" if h.get("role") == "user" else "assistant", "content": str(h["text"])[:700]} for h in history]
            sheet = json.dumps(facts, default=str, separators=(",", ":"))[:6000]  # compact: fits free-tier token limits
            msgs.append({"role": "user", "content": f"FACT SHEET:\n{sheet}\n\nQUESTION: {msg}"})
            text = chat_llm(cfg, msgs, system=SYSTEM, temperature=0.4, max_tokens=700)
            n = facts.get("account", {}).get("posts_analysed", 0)
            return {"answer": text, "basis": f"Based on your {n} posts and Signl's analysis.", "confidence": conf_n(n // 6),
                    "intent": "ai", "llm": cfg.LLM_PROVIDER, "suggestions": _suggest(msg)}
        except LLMError as e:
            llm_error = str(e)
        except Exception as e:  # never break the chat
            llm_error = f"{type(e).__name__}: {e}"[:200]
    res = fallback(msg, tools, history)
    res["suggestions"] = _suggest(msg)
    if llm_error:
        res["llm_error"] = llm_error
    return res


def _suggest(msg):
    return [s for s in SUGGESTIONS if s.lower() != msg.lower()][:3]


# ------------------------------------------------------------------ fallback (no AI)

def route(msg, last_bot=None):
    m = msg.lower().strip(" ?!.")
    for term in sorted(GLOSSARY, key=len, reverse=True):
        if term in m and len(m.split()) <= len(term.split()) + 4:
            return "glossary"
    if re.search(r"\b(strateg|plan|grow|growth|improve|tips?|advice|how (do|can) i (get|grow))", m):
        return "strategy"
    if re.search(r"\b(why|fewer|less|low|drop|didn'?t)\b", m) and re.search(r"\b(save|share|reach|view|last|recent|reel|post)", m):
        return "why_last"
    if re.search(r"\bwhat should i post\b|\bpost (on|this|next)\b|\bidea", m):
        return "what_to_post"
    if re.search(r"\b(best|good) time\b|\bwhen should i post\b", m):
        return "best_time"
    if re.search(r"\b(rewrite|reword|improve|fix|better)\b", m) and "caption" in m:
        return "rewrite"
    if "caption" in m and re.search(r"\b(last|latest|recent|previous|what)\b", m):
        return "last_caption"
    if re.search(r"\b(rewrite|reword)\b", m):
        return "rewrite"
    if re.search(r"\b(compare|last month|vs|versus|doing)\b", m):
        return "compare"
    if last_bot and len(m.split()) <= 4 and re.search(r"\b(why|how|what|explain|meaning|mean)\b", m):
        return "explain_last"
    return "help"


def fallback(msg, tools, history):
    last_bot = next((h for h in reversed(history) if h.get("role") != "user"), None)
    intent = route(msg, last_bot)
    try:
        res = HANDLERS[intent](msg, tools, last_bot)
    except Exception as e:
        res = {"answer": f"I couldn't work that out ({type(e).__name__}). Try one of the suggestions below.",
               "basis": None, "confidence": None}
    res["intent"] = intent
    return res


def glossary(msg, t, last):
    m = msg.lower()
    term = next(term for term in sorted(GLOSSARY, key=len, reverse=True) if term in m)
    text = GLOSSARY[term]
    hook = {"save prompt": ("save_prompt", "saves"), "share prompt": ("share_prompt", "shares"),
            "question hook": ("question", "reach")}.get(term)
    if hook:
        stat = t["hook_effect"](*hook)
        if stat:
            text += f" On your account, posts with one got **{stat['pct']}% more {hook[1]}**."
    return {"answer": text, "basis": None, "confidence": None}


def explain_last(msg, t, last):
    m = (last or {}).get("text", "").lower()
    for term in sorted(GLOSSARY, key=len, reverse=True):
        if term in m:
            return glossary(term, t, last)
    return {"answer": "Every suggestion comes from comparing your own posts: what you did differently on the ones that beat "
                      "your usual. Tap “Why?” on any card in the app to see the exact numbers behind it.", "basis": None,
            "confidence": None}


def strategy(msg, t, last):
    plan = t["plan"](None)
    bt = t["best_times"]()
    hs = t["hook_effect"]("save_prompt", "saves")
    bench = t["benchmark"]()
    steps = []
    for i, p in enumerate(plan[:3], 1):
        steps.append(f"{i}. **{p['when']}: {p['title']}** ({p['format']}). {p['why']}")
    tips = []
    if hs:
        tips.append(f"- Add a **save prompt** to every post; yours get {hs['pct']}% more saves with one.")
    top = bt["top"][0]
    tips.append(f"- Your strongest slot is **{DAY_NAMES[top['day']]}, {window_label(top['bucket'])}**; keep at least one post there each week.")
    if bench and bench.get("available"):
        tips.append(f"- Biggest gap vs creators in your niche: {bench['focus']['text'][0].lower() + bench['focus']['text'][1:]}")
    text = "Here's a plan for next week, built from what has worked on your account:\n\n" + "\n".join(steps) + "\n\n" + "\n".join(tips)
    return {"answer": text, "basis": f"Based on {bt['n_posts']} posts.", "confidence": conf_n(bt["n_posts"] // 6)}


def why_last(msg, t, last):
    a = t["last_analysis"]()
    if not a:
        return {"answer": "You don't have any posts with insights yet.", "basis": None, "confidence": None}
    metric = next((m for m in ("saves", "shares", "reach", "views") if m in msg.lower()), None)
    mets = {x["metric"]: x for x in a["metrics"]}
    fmt = a["post"]["format"]
    if metric in mets:
        x = mets[metric]
        diff = (x["actual"] + 1) / (x["predicted"] + 1)
        if diff < 1:
            lead = f"Your last {fmt} got {x['actual']} {metric}, {abs(round((diff - 1) * 100))}% below what Signl expected ({x['predicted']})."
        else:
            lead = (f"Your last {fmt} actually got {x['actual']} {metric}, {round((diff - 1) * 100)}% above what Signl "
                    f"expected ({x['predicted']}), so it isn't low for you.")
    else:
        lead = f"Your last {fmt}: {a['insight']['title'].lower()}."
    reasons = []
    hooks = a["post"].get("hooks", [])
    if metric in (None, "saves") and "save_prompt" not in hooks:
        stat = t["hook_effect"]("save_prompt", "saves")
        reasons.append("It had no **save prompt** (a line like “Save this for later”)" +
                       (f"; your posts with one got {stat['pct']}% more saves" if stat else "") + ".")
    if metric in (None, "shares") and "share_prompt" not in hooks:
        stat = t["hook_effect"]("share_prompt", "shares")
        if stat:
            reasons.append(f"No **share prompt** either; those lift your shares by {stat['pct']}%.")
    if not reasons:
        reasons.append(a["insight"]["text"])
    n = t["n_format"](a["post"]["media_type"])
    return {"answer": lead + " " + " ".join(reasons), "basis": f"Based on {n} {FORMAT.get(a['post']['media_type'], ('', 'posts'))[1]}.",
            "confidence": conf_n(n)}


def what_to_post(msg, t, last):
    day = next((i for k, i in DAY_RX.items() if re.search(rf"\b{k}\b", msg.lower())), None)
    plan = t["plan"](day)
    if not plan:
        return {"answer": "I need a few more posts before I can suggest what to post.", "basis": None, "confidence": None}
    p = plan[0]
    when = f"{DAY_NAMES[day]} at {hour_label(p['hour'])}" if day is not None else p["when"]
    return {"answer": f"Post a **{p['title'].lower()}** {p['format'].lower()} on **{when}**. {p['why']}",
            "basis": f"Based on {p['n']} similar posts.", "confidence": p["confidence"]}


def best_time(msg, t, last):
    bt = t["best_times"]()
    lines = [f"{DAY_NAMES[x['day']]}, {window_label(x['bucket'])}" for x in bt["top"]]
    return {"answer": f"Aim for **{lines[0]}**. Runners-up: {lines[1]} and {lines[2]}.",
            "basis": f"Based on {bt['n_posts']} posts.", "confidence": conf_n(bt["n_posts"] // 6)}


def rewrite(msg, t, last):
    m = re.search(r"[\"“](.+?)[\"”]", msg)
    res = t["rewrite"](m.group(1) if m else None)
    caps = res["captions"]
    return {"answer": "Here's a tighter version" + (" of your last caption" if not m else "") + ":\n\n" + caps[0],
            "basis": f"Based on your {res['examples_used']} best captions.", "confidence": "Medium"}


def last_caption(msg, t, last):
    a = t["last_analysis"]()
    caps = t["recent_captions"]()
    if not caps:
        return {"answer": "You don't have any posts yet.", "basis": None, "confidence": None}
    text = f"Your last caption was:\n\n{caps[0]}"
    if a:
        text += f"\n\nThat {a['post']['format'].lower()} {a['status'].lower()}: {a['insight']['title'].lower()}."
    return {"answer": text + " Want me to rewrite it?", "basis": None, "confidence": None}


def compare(msg, t, last):
    d = t["dashboard"]()
    parts = [f"{s['label'].split(',')[0].lower()} {'+' if s['change'] >= 0 else ''}{s['change']}%" for s in d["stats"] if s["change"] is not None]
    if not parts:
        return {"answer": "There isn't a previous month to compare with yet.", "basis": None, "confidence": None}
    return {"answer": "Last 30 days vs the 30 before: " + ", ".join(parts) + ".", "basis": "Totals across your posts in each period.",
            "confidence": "High"}


def help_(msg, t, last):
    return {"answer": "I can build you a posting strategy, explain why a post did well or badly, suggest what to post and when, "
                      "rewrite a caption, or explain terms like “save prompt”. What would help?", "basis": None, "confidence": None}


HANDLERS = {"last_caption": last_caption, "glossary": glossary, "explain_last": explain_last, "strategy": strategy, "why_last": why_last,
            "what_to_post": what_to_post, "best_time": best_time, "rewrite": rewrite, "compare": compare, "help": help_}
