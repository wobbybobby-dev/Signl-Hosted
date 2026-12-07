"""Trend detection without a trends API.

Instagram's API doesn't expose platform-wide trends, so Signl combines two sources:
  1. Detected: hashtags whose usage is rising across creators connected to Signl
     (last 14 days vs the 15-60 days before), weighted by how well those posts did.
  2. Manual: tags the team or a user adds after spotting them in the wild.
Both are labelled with their source so nobody mistakes them for official Instagram data.
"""
from datetime import timedelta

import pandas as pd

from .models import utcnow
from .recommender import GENERIC_TAGS


def detect_trends(pooled, now=None, recent_days=14, base_days=60, min_recent=3, min_ratio=1.5, limit=15):
    if pooled is None or pooled.empty:
        return []
    now = now or utcnow()
    cut = now - timedelta(days=recent_days)
    start = now - timedelta(days=base_days)
    recent = pooled[pooled.ts >= cut]
    base = pooled[(pooled.ts < cut) & (pooled.ts >= start)]
    if recent.empty:
        return []

    def counts(frame):
        ex = frame[["tags", "lift", "niche", "user_id"]].explode("tags").dropna(subset=["tags"])
        return ex

    r = counts(recent)
    b = counts(base)
    n_r, n_b = max(len(recent), 1), max(len(base), 1)
    base_counts = b.groupby("tags").size() if not b.empty else pd.Series(dtype=int)
    out = []
    for tag, grp in r.groupby("tags"):
        if tag in GENERIC_TAGS:
            continue
        c_r = len(grp)
        if c_r < min_recent:
            continue
        c_b = int(base_counts.get(tag, 0))
        ratio = ((c_r + 0.5) / n_r) / ((c_b + 0.5) / n_b)
        if ratio < min_ratio:
            continue
        lift = float(grp["lift"].mean())
        out.append({
            "tag": tag,
            "niche": grp["niche"].mode().iloc[0] if not grp["niche"].dropna().empty else None,
            "recent_uses": c_r,
            "previous_uses": c_b,
            "growth": round(ratio, 2),
            "avg_lift": round(lift, 2),
            "creators": int(grp["user_id"].nunique()),
            "score": round(ratio * lift, 2),
            "source": "detected",
        })
    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:limit]
