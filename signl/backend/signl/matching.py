"""Brand -> creator matching by content fit, not follower count.

Each creator becomes a text document (niche, bio, captions, hashtags). A brand's brief
is compared against every document with TF-IDF cosine similarity. Engagement quality
(median engagement rate, as a percentile among candidates) then adjusts that score by
up to 30%, so among equally relevant creators the ones whose audiences respond win. Followers are shown but never scored.

Note on scope: Instagram's API only gives full post data for accounts that logged in
to the app. So discovery covers creators who joined Signl and opted in — which is how
real creator marketplaces work too.
"""
from datetime import timedelta

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .models import utcnow
from .recommender import HASHTAG_STRIP

# fit = content match x engagement adjustment. Multiplying (not adding) means a creator
# with great engagement but irrelevant content can't float to the top.
QUALITY_WEIGHT = 0.3


def creator_doc(user, df):
    caps = " ".join(HASHTAG_STRIP.sub("", c) for c in df["caption"].fillna("")) if not df.empty else ""
    tags = " ".join(" ".join(ts) for ts in df["tags"]) if not df.empty else ""
    niche = (user.niche or "") + " "
    return niche * 3 + (user.bio or "") + " " + caps + " " + tags


def rank_creators(brief, candidates, top=10, now=None):
    """candidates: list of (user, df). Returns ranked dicts."""
    if not candidates:
        return []
    now = now or utcnow()
    docs = [creator_doc(u, df) for u, df in candidates]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True, min_df=1)
    M = vec.fit_transform(docs + [brief or ""])
    brief_vec = M[-1]
    C = M[:-1]
    sims = cosine_similarity(C, brief_vec).ravel()
    max_sim = sims.max() if sims.size and sims.max() > 0 else 1.0
    terms = np.array(vec.get_feature_names_out())

    ers = np.array([float(df["er"].median()) if not df.empty else 0.0 for _, df in candidates])
    order = ers.argsort().argsort()
    pct = order / max(len(ers) - 1, 1)

    results = []
    for i, (u, df) in enumerate(candidates):
        sim_scaled = sims[i] / max_sim
        fit = sim_scaled * ((1 - QUALITY_WEIGHT) + QUALITY_WEIGHT * pct[i])
        overlap = C[i].multiply(brief_vec).toarray().ravel()
        why = [terms[j] for j in overlap.argsort()[::-1][:5] if overlap[j] > 0]
        recent = int((df["ts"] >= now - timedelta(days=30)).sum()) if not df.empty else 0
        samples = df.sort_values("lift", ascending=False)["caption"].head(2).tolist() if not df.empty else []
        results.append({
            "creator": u.to_dict(),
            "fit": round(float(fit) * 100, 1),
            "content_match": round(float(sims[i]), 3),
            "content_match_relative": round(float(sim_scaled) * 100),
            "engagement_percentile": round(float(pct[i]) * 100),
            "median_er": round(float(ers[i]) * 100, 2),
            "er_basis": df["er_basis"].iloc[0] if not df.empty else None,
            "posts": int(len(df)),
            "posts_last_30d": recent,
            "why": why,
            "sample_captions": samples,
        })
    results.sort(key=lambda r: r["fit"], reverse=True)
    return results[:top]
