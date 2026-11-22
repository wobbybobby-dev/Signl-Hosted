"""Evaluate the trained models on the demo data (numbers for the project report).

    python -m signl.ml_eval

1. Content classifier: accuracy vs the true content types the demo generator used,
   split into captions the keyword rules could label and ones they couldn't
   (the second number shows what the trained model adds beyond the rules).
2. Performance predictor: time-based split (train on the oldest 80%, test on the
   newest 20%), error vs the "predict the usual" baseline, per metric.
3. Best-time recovery: did the model find each demo account's hidden best window?
"""
from collections import Counter

from .app import create_app
from .content import CONTENT_TYPES, rule_label
from .models import Post, User, db
from .predictor import summary, train
from .recommender import best_times, platform_prior
from .seed import BRANDS, CREATORS, seed
from .services import pooled_df, user_df


def main():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})
    with app.app_context():
        truth = seed()["truth"]
        posts = Post.query.all()
        ruled = [p for p in posts if rule_label(p.caption)]
        unruled = [p for p in posts if not rule_label(p.caption)]

        def acc(ps):
            return sum(p.content_type == truth[p.ig_media_id] for p in ps) / max(len(ps), 1)

        print("== Content-type classifier (TF-IDF + logistic regression, weakly supervised)")
        print(f"   posts: {len(posts)}  | rule-labelled (training set): {len(ruled)}  | no rule matched: {len(unruled)}")
        print(f"   accuracy, all posts:          {acc(posts):.1%}")
        print(f"   accuracy, rule-labelled:      {acc(ruled):.1%}")
        print(f"   accuracy, NO keyword match:   {acc(unruled):.1%}   <- generalisation beyond the rules")
        print(f"   chance level ({len(CONTENT_TYPES)} classes):    {1 / len(CONTENT_TYPES):.1%}")
        wrong = Counter((truth[p.ig_media_id], p.content_type) for p in posts if p.content_type != truth[p.ig_media_id])
        print("   most common confusions:", ", ".join(f"{a}->{b} ({n})" for (a, b), n in wrong.most_common(3)))

        print("\n== Performance predictor (gradient boosting, per metric, time-based split)")
        pooled = pooled_df()
        info = train(None, pooled)
        print("   " + summary(info)["message"])
        for name in ("stagelight.sessions", "spiceroute.kitchen", "liftwith.meera"):
            u = User.query.filter_by(username=name).first()
            s = summary(train(user_df(u), pooled))
            print(f"   @{name}: {s['message']}")

        print("\n== Best-time recovery (hidden best day/window in the demo generator)")
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        hits = 0
        for row in CREATORS + BRANDS:
            u = User.query.filter_by(username=row[0]).first()
            bt = best_times(user_df(u), platform_prior(pooled_df(exclude_user_id=u.id)))
            found = {(t["day"], t["bucket"]) for t in bt["top"]}
            ok = bool(found & set(row[8]))
            hits += ok
            print(f"   @{row[0]:22s} hidden {', '.join(f'{days[d]} {b * 3}-{b * 3 + 3}h' for d, b in row[8]):28s} "
                  f"top-3 found: {', '.join(t['label'] for t in bt['top'])}  {'OK' if ok else '--'}  ({bt['n_posts']} posts)")
        print(f"   recovered for {hits}/{len(CREATORS) + len(BRANDS)} accounts")

        print("\n== Growth forecast (backtest: last 7 days hidden)")
        from collections import Counter as _C
        from datetime import timedelta as _td
        from .forecast import account_forecast
        from .models import AccountSnapshot
        wins_f, wins_r, beat = _C(), _C(), 0
        maes = {}
        for u in User.query.all():
            snaps = AccountSnapshot.query.filter_by(user_id=u.id).order_by(AccountSnapshot.day).all()
            per_day = {}
            for p in Post.query.filter_by(user_id=u.id).all():
                d = (p.timestamp + _td(hours=5, minutes=30)).date()
                per_day[d] = per_day.get(d, 0) + 1
            fc = account_forecast(u, snaps, per_day)
            if not fc.get("available"):
                continue
            wins_f[fc["followers"]["winner"]] += 1
            beat += fc["followers"]["beats_baseline"]
            for k, v in fc["followers"]["backtest_mae"].items():
                maes.setdefault(k, []).append(v / max(fc["followers_now"], 1) * 100)
            if "reach" in fc:
                wins_r[fc["reach"]["winner"]] += 1
        n = sum(wins_f.values())
        print(f"   accounts: {n}  | followers winner counts: {dict(wins_f)}  | reach winner counts: {dict(wins_r)}")
        print(f"   followers: beat the recent-average baseline on {beat}/{n} accounts")
        for k, v in sorted(maes.items()):
            print(f"   mean 7-day follower error, {k:6s}: {sum(v) / len(v):.2f}% of followers")
        db.session.remove()


if __name__ == "__main__":
    main()
