"""Per-metric performance predictor (the main trained model).

For each metric (reach, saves, shares) a gradient-boosted regressor predicts
log(metric / account's median metric), i.e. how far above or below *this account's*
normal a post will land. Normalising per account lets us train one model across
every connected account, which is what makes it work for small accounts.

Evaluation is time-based: train on the older 80% of posts, test on the newest 20%,
and compare with "always predict the account's usual" (the baseline).
"""
import math

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor

from .content import CONTENT_TYPES, HOOKS
from .recommender import featurize

METRICS = ["reach", "saves", "shares"]
METRIC_WEIGHTS = {"reach": 0.4, "saves": 0.3, "shares": 0.3}
PERSONAL_MIN = 40
BASELINE_WINDOW = 15


def add_targets(df):
    """Per-account metric ratios (log). Needs reach; rows without it are dropped."""
    if df is None or df.empty:
        return df
    df = df[df["reach"].notna()].sort_values(["user_id", "ts"]).copy()
    for m in METRICS:
        df[f"base_{m}"] = baseline(df, m)
        df[f"y_{m}"] = np.log((df[m].astype(float) + 1) / (df[f"base_{m}"] + 1))
    return df


def baseline(df, m, window=BASELINE_WINDOW):
    """An account's 'usual' at the time of each post: median of its previous 15 posts.
    A rolling baseline keeps a growing (or shrinking) account from looking like every
    new post is a hit."""
    vals = df[m].astype(float)
    roll = vals.groupby(df["user_id"]).transform(lambda s: s.shift(1).rolling(window, min_periods=3).median())
    overall = vals.groupby(df["user_id"]).transform("median")
    return roll.fillna(overall)


def current_usual(df, m, window=BASELINE_WINDOW):
    """The account's usual right now (median of the latest posts) for turning ratios into numbers."""
    s = df.sort_values("ts")[m].astype(float)
    return float(s.tail(window).median()) if len(s) else 0.0


def features(df):
    X = featurize(df)
    for ct in CONTENT_TYPES:
        X[f"ct_{ct}"] = (df["content_type"] == ct).astype(int)
    for h in HOOKS:
        X[f"hook_{h}"] = df["hooks"].apply(lambda hs, h=h: int(h in hs))
    X["first_line_len"] = np.log1p(df["first_line_len"])
    return X


def _model():
    return GradientBoostingRegressor(n_estimators=200, max_depth=3, learning_rate=0.05, subsample=0.85,
                                     min_samples_leaf=5, random_state=11)


def train(user_df, pooled_df):
    """Returns {"kind", "n", "models": {metric: model}, "eval": {...}, "columns"} or None."""
    own = add_targets(user_df)
    pool = add_targets(pooled_df)
    if own is not None and len(own) >= PERSONAL_MIN:
        data, kind = own, "personal"
    elif pool is not None and len(pool) >= 60:
        data, kind = pool, "pooled"
    else:
        return None
    data = data.sort_values("ts")
    X = features(data)
    cut = int(len(data) * 0.8)
    ev = {}
    models = {}
    for m in METRICS:
        y = data[f"y_{m}"].values
        mdl = _model().fit(X.iloc[:cut], y[:cut])
        pred = mdl.predict(X.iloc[cut:])
        mae = float(np.mean(np.abs(pred - y[cut:])))
        base = float(np.mean(np.abs(np.median(y[:cut]) - y[cut:])))
        ev[m] = {"mae": round(mae, 3), "baseline_mae": round(base, 3),
                 "typical_error_pct": round((math.exp(mae) - 1) * 100),
                 "baseline_error_pct": round((math.exp(base) - 1) * 100),
                 "beats_baseline": mae < base}
        models[m] = _model().fit(X, y)
    return {"kind": kind, "n": len(data), "test_n": len(data) - cut, "models": models, "eval": ev,
            "columns": list(X.columns)}


def predict(info, rows):
    """rows: DataFrame shaped like build_df output. Returns list of {metric: ratio}."""
    if info is None:
        return [{m: 1.0 for m in METRICS} for _ in range(len(rows))]
    X = features(rows)[info["columns"]]
    preds = {m: np.exp(info["models"][m].predict(X)) for m in METRICS}
    return [{m: float(preds[m][i]) for m in METRICS} for i in range(len(rows))]


def combined(ratios):
    return math.exp(sum(METRIC_WEIGHTS[m] * math.log(max(ratios[m], 1e-3)) for m in METRICS))


def score_from_lift(lift):
    """0-100 score; 50 = your usual post, ~75 = 1.5x your usual."""
    return int(max(1, min(99, round(50 + 25 * math.log(lift) / math.log(1.5)))))


def confidence(n_similar, info):
    beats = info is not None and sum(e["beats_baseline"] for e in info["eval"].values()) >= 2
    if n_similar >= 10 and beats:
        return "High"
    if n_similar >= 5:
        return "Medium"
    return "Low"


def summary(info):
    if info is None:
        return {"kind": "none", "message": "Not enough posts on Signl yet to train the predictor."}
    parts = ", ".join(f"{m} ±{e['typical_error_pct']}% (baseline ±{e['baseline_error_pct']}%)" for m, e in info["eval"].items())
    return {"kind": info["kind"], "n": info["n"], "test_n": info["test_n"], "eval": info["eval"],
            "message": f"{'Personal' if info['kind'] == 'personal' else 'Platform-wide'} model, {info['n']} posts. "
                       f"Error on the newest {info['test_n']} posts: {parts}."}


def draft_frame(caption, dow, hour, media_type, tags, content_type, hooks, caption_len, first_len, emojis, has_cta):
    return pd.DataFrame([{
        "dow": dow, "hour": hour, "bucket": hour // 3, "tags": tags, "n_tags": len(tags),
        "caption_len": caption_len, "has_cta": has_cta, "emojis": emojis, "media_type": media_type,
        "content_type": content_type, "hooks": hooks, "first_line_len": first_len, "caption": caption,
    }])
