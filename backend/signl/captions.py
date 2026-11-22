"""Caption generation in the creator's own voice.

Few-shot prompting: we send the account's best-performing captions as examples, plus
its strongest hashtags, and ask for new captions in the same style. If no LLM key is
configured (or the call fails), a built-in template writer keeps the feature working.
"""
import json
import random
import re

import requests

TONES = ["casual", "funny", "informative", "inspiring", "professional"]

DEFAULT_MODELS = {
    # llama-3.3-70b-versatile was retired by Groq in Aug 2026; GPT-OSS models are production there now
    "groq": "openai/gpt-oss-120b",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-5-5",
}
FALLBACK_MODELS = {"groq": ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]}  # separate rate-limit buckets


class LLMError(RuntimeError):
    pass


def style_profile(df):
    if df is None or df.empty:
        return {"avg_len": 120, "emoji_rate": 0.5, "uses_cta": 0.5, "lowercase": False}
    caps = df["caption"].fillna("")
    lower = caps.apply(lambda c: c[:40] == c[:40].lower() and any(ch.isalpha() for ch in c[:40]))
    return {
        "avg_len": int(df["caption_len"].median()),
        "emoji_rate": float((df["emojis"] > 0).mean()),
        "uses_cta": float(df["has_cta"].mean()),
        "lowercase": bool(lower.mean() > 0.6),
    }


def best_examples(df, k=5):
    if df is None or df.empty:
        return []
    top = df.sort_values("lift", ascending=False)
    return [c for c in top["caption"].tolist() if c and len(c) > 15][:k]


def apply_voice(style, voice):
    """Merge the stored brand voice (learned + user corrections) into the style used for writing."""
    if not voice:
        return style
    style = dict(style)
    if "emoji_rate" in voice:
        style["emoji_rate"] = voice["emoji_rate"]
    if "lowercase" in voice:
        style["lowercase"] = voice["lowercase"]
    for k in ("phrases", "avoid", "always", "tone", "notes", "signoff"):
        if voice.get(k):
            style[k] = voice[k]
    return style


def voice_lines(style):
    lines = []
    if style.get("tone"):
        lines.append(f"Their voice: {style['tone']}.")
    if style.get("phrases"):
        lines.append("Phrases from their best posts (reuse naturally, don't force): " + ", ".join(style["phrases"][:4]) + ".")
    if style.get("always"):
        lines.append("Always include: " + ", ".join(style["always"]) + ".")
    if style.get("avoid"):
        lines.append("Never use: " + ", ".join(style["avoid"]) + ".")
    if style.get("notes"):
        lines.append(f"Notes from the creator: {style['notes']}")
    return "\n".join(lines)


def build_prompt(user, examples, topic, tone, tags, style):
    ex = "\n\n".join(f"Example {i + 1}:\n{c}" for i, c in enumerate(examples)) or "(no past captions yet)"
    return (
        f"You write Instagram captions for @{user.username}, a {user.niche or 'general'} creator.\n"
        f"Match their voice exactly: vocabulary, length (~{style['avg_len']} characters before hashtags), "
        f"emoji use ({'often' if style['emoji_rate'] > 0.5 else 'rarely'}), "
        f"{'mostly lowercase, ' if style['lowercase'] else ''}and how they end posts.\n\n"
        f"{voice_lines(style)}\n"
        f"Their best-performing captions:\n{ex}\n\n"
        f"Write 3 different captions for a new post about: {topic}\n"
        f"Tone: {tone}.\n"
        f"End each with 3-5 hashtags, preferring these proven ones where relevant: "
        f"{' '.join('#' + t for t in tags) or '(choose specific niche tags)'}.\n"
        f"Avoid generic tags like #explore, #viral, #fyp.\n"
        'Reply with ONLY a JSON array of 3 strings, no other text.'
    )


def call_llm(cfg, prompt):
    return chat_llm(cfg, [{"role": "user", "content": prompt}])


def chat_llm(cfg, messages, system=None, temperature=0.8, max_tokens=1400):
    """One chat completion. Tries the configured model, then known-good fallbacks.
    Raises LLMError with a readable reason (bad key, retired model, network) instead of failing silently."""
    provider = cfg.LLM_PROVIDER
    if provider not in DEFAULT_MODELS:
        raise LLMError("No AI provider set (LLM_PROVIDER in backend/.env)")
    models = [cfg.LLM_MODEL] if cfg.LLM_MODEL else []
    models += [m for m in FALLBACK_MODELS.get(provider, [DEFAULT_MODELS[provider]]) if m not in models]
    last = None
    for model in models:
        try:
            if provider in ("groq", "openai"):
                key = cfg.GROQ_API_KEY if provider == "groq" else cfg.OPENAI_API_KEY
                if not key:
                    raise LLMError(f"{provider.upper()}_API_KEY is empty in backend/.env")
                url = ("https://api.groq.com/openai/v1/chat/completions" if provider == "groq"
                       else "https://api.openai.com/v1/chat/completions")
                msgs = ([{"role": "system", "content": system}] if system else []) + messages
                body = {"model": model, "temperature": temperature, "max_tokens": max_tokens, "messages": msgs}
                if "gpt-oss" in model:
                    body["reasoning_effort"] = "low"  # faster, and plenty for this
                r = requests.post(url, headers={"Authorization": f"Bearer {key}"}, timeout=60, json=body)
                if r.status_code == 401:
                    raise LLMError("The API key was rejected (401). Check GROQ_API_KEY in backend/.env")
                if r.status_code in (400, 404) and "model" in r.text.lower():
                    last = LLMError(f"Model {model} isn't available: {r.text[:160]}")
                    continue
                if r.status_code == 429:
                    # free tiers limit tokens per minute per model: wait briefly if asked, else try the next model
                    wait = float(r.headers.get("retry-after", "0") or 0)
                    if 0 < wait <= 6:
                        import time
                        time.sleep(wait)
                        r = requests.post(url, headers={"Authorization": f"Bearer {key}"}, timeout=60, json=body)
                    if r.status_code == 429:
                        last = LLMError("Rate limited by the AI provider (free-tier per-minute limit); wait a minute and try again")
                        continue
                r.raise_for_status()
                text = r.json()["choices"][0]["message"].get("content") or ""
                if text.strip():
                    return text.strip()
                last = LLMError(f"{model} returned an empty reply")
                continue
            if provider == "anthropic":
                r = requests.post("https://api.anthropic.com/v1/messages", timeout=60, headers={
                    "x-api-key": cfg.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                }, json={"model": model, "max_tokens": max_tokens, "system": system or "",
                         "messages": messages, "temperature": temperature})
                if r.status_code == 401:
                    raise LLMError("The API key was rejected (401). Check ANTHROPIC_API_KEY in backend/.env")
                r.raise_for_status()
                return "".join(b.get("text", "") for b in r.json()["content"]).strip()
        except LLMError:
            raise
        except requests.RequestException as e:
            last = LLMError(f"Couldn't reach the AI provider ({type(e).__name__})")
    raise last or LLMError("AI call failed")


def parse_captions(text):
    m = re.search(r"\[.*\]", text, re.S)
    if m:
        try:
            arr = json.loads(m.group(0))
            arr = [str(x).strip() for x in arr if str(x).strip()]
            if arr:
                return arr[:3]
        except json.JSONDecodeError:
            pass
    parts = [p.strip(" -\n\"") for p in re.split(r"\n\s*\n|\n\d+[.)]\s", text) if len(p.strip()) > 20]
    return parts[:3]


def generate(cfg, user, df, topic, tone, strong_tags, voice=None):
    tone = tone if tone in TONES else "casual"
    style = apply_voice(style_profile(df), voice)
    examples = best_examples(df)
    tags = strong_tags[:6]
    if cfg.LLM_PROVIDER in DEFAULT_MODELS:
        try:
            caps = parse_captions(call_llm(cfg, build_prompt(user, examples, topic, tone, tags, style)))
            if caps:
                return {"captions": caps, "source": cfg.LLM_PROVIDER, "examples_used": len(examples)}
        except Exception as e:  # network, auth, bad JSON: fall back rather than break the page
            fallback = template_captions(topic, tone, tags, style)
            return {"captions": fallback, "source": "template", "examples_used": len(examples),
                    "warning": f"LLM call failed ({type(e).__name__}); used the built-in writer."}
    return {"captions": template_captions(topic, tone, tags, style), "source": "template",
            "examples_used": len(examples)}


OPENERS = {
    "casual": ["okay so {t} just became my whole personality", "{t}, but make it easy", "nobody talks about {t} enough",
               "trying {t} so you don't have to"],
    "funny": ["me pretending I planned {t} all along", "{t}: expectations vs. reality", "I was not emotionally ready for {t}",
              "POV: you said {t} would take ten minutes"],
    "informative": ["Everything I wish I knew about {t}", "{t} in 3 simple steps", "The one mistake people make with {t}",
                    "Quick guide: {t}"],
    "inspiring": ["Small steps, big change: {t}", "This is your sign to start {t}", "A year ago I couldn't do {t}. Today:",
                  "Showing up for {t}, one day at a time"],
    "professional": ["Introducing: {t}", "A closer look at {t}", "Behind the scenes of {t}", "What goes into {t}"],
}
MIDDLES = ["Took me a few tries to get it right, but it's worth it.", "Full breakdown in the carousel.",
           "Swipe for the details.", "Simple, quick, and actually works.", "Here's how I do it."]
CTAS = ["Save this for later 📌", "Which part are you trying first? 👇", "Send this to someone who needs it",
        "Tell me your version in the comments 👇"]


def template_captions(topic, tone, tags, style, n=3, seed=None):
    rng = random.Random(seed if seed is not None else hash((topic, tone)))
    t = topic.strip().rstrip(".") or "this"
    openers = rng.sample(OPENERS.get(tone, OPENERS["casual"]), k=min(n, 4))
    out = []
    for i, op in enumerate(openers[:n]):
        line = op.format(t=t)
        parts = [line[0].upper() + line[1:] if not style["lowercase"] else line.lower()]
        if style["avg_len"] > 90:
            parts.append(rng.choice(MIDDLES))
        cta = CTAS[i % len(CTAS)]
        if style["emoji_rate"] < 0.3:
            cta = re.sub(r"\s*[\U0001F300-\U0001FAFF]", "", cta)
        parts.append(cta)
        if style.get("always"):
            parts.append(" ".join(style["always"]))
        chosen = tags[:5] if tags else [re.sub(r"\W", "", t.lower())[:20]]
        body = " ".join(p if p[-1] in ".!?:📌👇" else p + "." for p in parts[:-1]) + " " + parts[-1]
        out.append(body + "\n\n" + " ".join("#" + x for x in chosen if x))
    return out


def rewrite(cfg, user, df, caption, strong_tags, voice=None):
    """Improve an existing caption. LLM if configured; otherwise apply the fixes the data supports."""
    from .content import detect_hooks, first_line
    from .instagram import parse_hashtags
    from .recommender import GENERIC_TAGS

    style = apply_voice(style_profile(df), voice)
    examples = best_examples(df)
    if cfg.LLM_PROVIDER in DEFAULT_MODELS:
        prompt = (build_prompt(user, examples, "a rewrite of this caption: " + caption, "same as the original", strong_tags[:6], style)
                  .replace("Write 3 different captions for a new post about", "Write 3 improved versions of")
                  + "\nKeep the meaning. Add a question or a save prompt if missing.")
        try:
            caps = parse_captions(call_llm(cfg, prompt))
            if caps:
                return {"captions": caps, "source": cfg.LLM_PROVIDER, "examples_used": len(examples)}
        except Exception:
            pass
    body = HASH.sub("", caption).strip()
    tags = [t for t in parse_hashtags(caption) if t not in GENERIC_TAGS]
    for t in strong_tags:
        if len(tags) >= 5:
            break
        if t not in tags:
            tags.append(t)
    tags = tags[:5]
    hooks = detect_hooks(caption)
    lead = first_line(caption)
    rest = body[len(lead):].strip()
    lead = lead[:1].upper() + lead[1:]
    versions = []
    for variant in range(3):
        parts = [lead]
        if rest:
            parts.append(rest)
        if "question" not in hooks and variant != 1:
            parts.append(["Who's in?", "Which one are you picking?", "Would you try this?"][variant])
        if "save_prompt" not in hooks and "share_prompt" not in hooks:
            parts.append(["Save this for later 📌", "Send this to a friend who needs it.", "Save this for your next one."][variant])
        text = " ".join(p if p[-1] in ".!?📌" else p + "." for p in parts if p)
        versions.append(text + "\n\n" + " ".join("#" + t for t in tags))
    return {"captions": versions, "source": "template", "examples_used": len(examples)}


HASH = re.compile(r"#[\wऀ-ॿ]+")


# ---------------------------------------------------------------- on-screen text for Reels (feature 9)

ONSCREEN = {
    "question": ["Coming to {t}?", "Ready for {t}?", "Who's in for {t}?"],
    "number_hook": ["3 things about {t}", "{t} in 3 steps", "5 reasons for {t}"],
    "pov": ["POV: {t}", "POV: it's {t}", "Me before {t}"],
    "statement": ["{t}. Watch this.", "This is {t}", "Wait for the end"],
}


def on_screen_text(cfg, topic, voice, hook_lifts):
    """3 short overlay lines (max ~6 words) for a Reel, led by the hook types that work for this account."""
    t = re.sub(r"\s+", " ", topic.strip().rstrip(".!?"))
    words = t.split()
    # drop trailing scheduling words: "open mic night this Friday" -> "open mic night"
    days = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "today", "tonight", "tomorrow", "weekend"}
    while len(words) > 2 and words[-1].lower().strip(",") in days | {"this", "next", "on", "at", "the", "for"}:
        words.pop()
    short = " ".join(words[:5])
    if cfg.LLM_PROVIDER in DEFAULT_MODELS:
        try:
            text = call_llm(cfg, (
                f"Write 3 short on-screen text overlays (max 6 words each) for an Instagram Reel about: {topic}.\n"
                f"{voice_lines(apply_voice({}, voice))}\nPrefer these hook types: {', '.join(hook_lifts) or 'question, number'}.\n"
                "Reply with ONLY a JSON array of 3 strings."))
            caps = parse_captions(text)
            if caps:
                return [{"text": c, "hook": "AI"} for c in caps[:3]]
        except Exception:
            pass
    order = [h for h in hook_lifts if h in ONSCREEN] + [h for h in ONSCREEN if h not in hook_lifts]
    out = []
    for i, h in enumerate(order[:3]):
        line = ONSCREEN[h][i % 3].format(t=short)
        if voice and voice.get("lowercase"):
            line = line.lower()
        out.append({"text": line[0].upper() + line[1:] if not (voice and voice.get("lowercase")) else line,
                    "hook": {"question": "Question", "number_hook": "Number", "pov": "POV", "statement": "Statement"}[h]})
    return out
