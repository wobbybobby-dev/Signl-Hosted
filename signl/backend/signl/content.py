"""Content-type classifier and caption hook detection.

Content types let Signl say things like "behind-the-scenes Reels got 31% more shares".
Instagram doesn't label posts, so we train our own classifier:

  1. Weak supervision: keyword rules label the captions they're sure about.
  2. Optional: an LLM labels a batch of the captions the rules couldn't.
  3. A TF-IDF + logistic regression model is trained on those labels and then
     classifies *every* post, including ones with none of the keywords.

`python -m signl.ml_eval` measures accuracy against the demo data's true labels.
"""
import json
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline

CONTENT_TYPES = {
    "behind_the_scenes": "Behind-the-scenes",
    "tutorial": "Tutorial / how-to",
    "list": "List / line-up",
    "announcement": "Announcement",
    "showcase": "Showcase / final result",
    "story": "Personal story",
    "humor": "Humour / POV",
}

RULES = {
    "behind_the_scenes": r"\b(behind the scenes|bts|soundcheck|rehearsal|prep day|making of|nobody sees|unfiltered|messy version)\b",
    "tutorial": r"\b(how to|step by step|guide|in \d steps|tutorial|try this)\b",
    "list": r"(\b(top \d+|\d+ things|line-?up|ranked|swipe through|setlist)\b)",
    "announcement": r"(\bis back\b|\bbig news\b|\bmark your calendars?\b|\bcoming soon\b|\btickets\b|\blaunch|it'?s official)",
    "showcase": r"\b(final result|start to finish|here it is|caught this moment|full performance|still not over)\b",
    "story": r"\b(story time|a year ago|honest post|changed things|my journey|almost gave up)\b",
    "humor": r"\b(pov|expectations vs\.? reality|me pretending|nobody:|go(es)? to plan)",
}
_RULES = {k: re.compile(v, re.I) for k, v in RULES.items()}

HOOKS = {
    "question": re.compile(r"\?"),
    "save_prompt": re.compile(r"\b(save (this|it)|bookmark)\b", re.I),
    "share_prompt": re.compile(r"\b(share (this|with)|send (this|it) to|tag (a|your) friend)\b", re.I),
    "comment_prompt": re.compile(r"\b(comment|tell me|let me know|drop (a|your))\b", re.I),
    "number_hook": re.compile(r"^\s*(top )?\d+\b", re.I),
}
HOOK_LABELS = {
    "question": "Question hook",
    "save_prompt": "Save prompt",
    "share_prompt": "Share prompt",
    "comment_prompt": "Comment prompt",
    "number_hook": "Number hook",
}

HASHTAGS = re.compile(r"#[\wऀ-ॿ]+")


def clean(caption):
    return HASHTAGS.sub(" ", caption or "").strip()


def first_line(caption):
    c = clean(caption)
    return re.split(r"(?<=[.!?])\s|\n", c, maxsplit=1)[0].strip()


def detect_hooks(caption):
    c = clean(caption)
    found = [h for h, rx in HOOKS.items() if h != "question" and rx.search(c)]
    if "?" in first_line(caption) or ("?" in c and len(c) < 160):
        found.insert(0, "question")
    return found


def rule_label(caption):
    c = clean(caption)
    hits = [k for k, rx in _RULES.items() if rx.search(c)]
    return hits[0] if len(hits) == 1 else None


class ContentClassifier:
    def __init__(self):
        self.pipe = None
        self.n_train = 0
        self.source = "rules"

    def fit(self, captions, extra_labels=None):
        X, y = [], []
        for c in captions:
            lab = rule_label(c)
            if lab:
                X.append(clean(c))
                y.append(lab)
        for c, lab in (extra_labels or {}).items():
            if lab in CONTENT_TYPES:
                X.append(clean(c))
                y.append(lab)
        self.n_train = len(X)
        if len(set(y)) < 2 or len(X) < 15:
            self.pipe = None
            return self
        feats = FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)),
        ])
        self.pipe = make_pipeline(feats, LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced"))
        self.pipe.fit(X, y)
        self.source = "trained" + ("+llm" if extra_labels else "")
        return self

    def predict(self, captions):
        out = []
        probs = self.pipe.predict_proba([clean(c) for c in captions]) if self.pipe is not None else None
        for i, c in enumerate(captions):
            if probs is not None:
                j = int(np.argmax(probs[i]))
                out.append((self.pipe.classes_[j], float(probs[i][j])))
            else:
                lab = rule_label(c)
                out.append((lab or "showcase", 1.0 if lab else 0.2))
        return out


def llm_labels(cfg, captions, limit=60):
    """Ask the configured LLM to label captions the rules couldn't. Returns {caption: label}."""
    from .captions import DEFAULT_MODELS, call_llm

    if cfg.LLM_PROVIDER not in DEFAULT_MODELS:
        return {}
    todo = [c for c in captions if not rule_label(c)][:limit]
    if not todo:
        return {}
    numbered = "\n".join(f"{i}. {clean(c)[:200]}" for i, c in enumerate(todo))
    prompt = ("Classify each Instagram caption into exactly one content type: "
              + ", ".join(CONTENT_TYPES) + ".\n\n" + numbered
              + '\n\nReply with ONLY a JSON object mapping the number to the type, e.g. {"0": "tutorial"}.')
    try:
        text = call_llm(cfg, prompt)
        m = re.search(r"\{.*\}", text, re.S)
        data = json.loads(m.group(0)) if m else {}
        return {todo[int(k)]: v for k, v in data.items() if k.isdigit() and int(k) < len(todo) and v in CONTENT_TYPES}
    except Exception:
        return {}


_cached = {"key": None, "clf": None}


def classify_posts(posts, cfg=None, all_captions=None):
    """Label posts in place (content_type + hooks). Trains on every caption in the DB."""
    captions = all_captions if all_captions is not None else [p.caption or "" for p in posts]
    key = (len(captions), hash(tuple(captions[-50:])))
    if _cached["key"] != key:
        extra = llm_labels(cfg, captions) if cfg is not None else {}
        _cached["clf"] = ContentClassifier().fit(captions, extra)
        _cached["key"] = key
    clf = _cached["clf"]
    preds = clf.predict([p.caption or "" for p in posts])
    for p, (lab, _) in zip(posts, preds):
        p.content_type = lab
        p.hooks = " ".join(detect_hooks(p.caption))
    return clf
