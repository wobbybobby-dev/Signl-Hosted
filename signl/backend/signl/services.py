"""Glue between the DB and the models."""
import pandas as pd

from .models import Post, User
from .recommender import build_df, fit_model, platform_prior


def user_df(user):
    posts = Post.query.filter_by(user_id=user.id).order_by(Post.timestamp).all()
    return build_df(user, posts)


def pooled_df(exclude_user_id=None, roles=("creator", "brand"), niches=None):
    frames = []
    q = User.query.filter(User.role.in_(roles))
    if niches:
        q = q.filter(User.niche.in_(list(niches)))
    for u in q.all():
        if u.id == exclude_user_id:
            continue
        df = user_df(u)
        if not df.empty:
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


MIN_SCOPED_POSTS = 60


def peer_df(user, roles=("creator", "brand")):
    """Other accounts' posts, limited to the user's chosen categories (up to 3).
    Personalisation scope control: a music creator's baselines aren't diluted by
    fitness or finance accounts. Falls back to everyone if the scope is too thin."""
    scoped = pooled_df(exclude_user_id=user.id, roles=roles, niches=user.category_list or None)
    if len(scoped) >= MIN_SCOPED_POSTS:
        return scoped
    return pooled_df(exclude_user_id=user.id, roles=roles)


def scope_info(user):
    scoped = pooled_df(exclude_user_id=user.id, niches=user.category_list or None)
    used = len(scoped) >= MIN_SCOPED_POSTS
    return {"categories": user.category_list, "scoped": used, "peer_posts": int(len(scoped)),
            "peer_accounts": int(scoped.user_id.nunique()) if not scoped.empty else 0,
            "message": (f"Baselines use {scoped.user_id.nunique()} accounts in {', '.join(user.category_list)}."
                        if used else "Not enough accounts in your categories yet, so baselines use every account on Signl.")}


def context_for(user):
    """Everything a recommendation needs: own data, platform prior (excluding self), model."""
    mine = user_df(user)
    others = peer_df(user)
    prior = platform_prior(others)
    pooled_all = pd.concat([d for d in (others, mine) if not d.empty], ignore_index=True) if (not others.empty or not mine.empty) else pd.DataFrame()
    model = fit_model(mine, pooled_all)
    return mine, prior, model


# ---------------------------------------------------------------- per-metric predictor, cached

_pred_cache = {}


def predictor_for(user, before=None):
    """Train (or reuse) the per-metric predictor. `before` restricts training to posts older
    than that time, so predicted-vs-actual for a post never peeks at the post itself."""
    from .predictor import train

    mine = user_df(user)
    others = peer_df(user)
    if before is not None:
        mine = mine[mine.ts < before] if not mine.empty else mine
        others = others[others.ts < before] if not others.empty else others
    pooled = pd.concat([d for d in (others, mine) if not d.empty], ignore_index=True) if (not others.empty or not mine.empty) else pd.DataFrame()
    key = (user.id, len(mine), len(pooled), int(pooled["post_id"].sum()) if not pooled.empty else 0)
    if key not in _pred_cache:
        if len(_pred_cache) > 300:
            _pred_cache.clear()
        _pred_cache[key] = train(mine, pooled)
    return _pred_cache[key]


def classifier(cfg=None):
    from .content import ContentClassifier, _cached, classify_posts

    if _cached["clf"] is None:
        classify_posts(Post.query.limit(1).all(), cfg, [c for (c,) in Post.query.with_entities(Post.caption).all()])
    clf = _cached["clf"] or ContentClassifier()
    return lambda caption: clf.predict([caption])[0][0]
