"""Post analysis: every chart and table for the report's Results chapter, from Signl's database.

    cd backend
    python -m analysis.post_analysis --user your.username      # your real, connected account
    python -m analysis.post_analysis --demo                     # the demo account, for practice

Output goes to backend/analysis_output/<username>/:
    posts.csv                   one row per post: time, format, content type, metrics, lift
    predictions.csv             test posts: predicted vs actual (time-based split)
    summary.txt                 the key numbers, ready to copy into the report
    fig01 ... fig11 .png        the charts (explained in the Post Analysis Guide)
"""
import argparse
import math
import os
from datetime import timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from signl.app import create_app  # noqa: E402
from signl.models import AccountSnapshot, User  # noqa: E402
from signl.predictor import METRICS, _model, add_targets, features  # noqa: E402
from signl.services import pooled_df, user_df  # noqa: E402

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
FORMAT = {"IMAGE": "Photo", "CAROUSEL_ALBUM": "Carousel", "VIDEO": "Reel", "REELS": "Reel"}
ACCENT, GREY, GOOD, BAD = "#c2185b", "#9e9e9e", "#2e7d32", "#c62828"

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlesize": 12,
                     "figure.dpi": 150, "savefig.bbox": "tight"})


def save(fig, out, name):
    fig.savefig(os.path.join(out, name))
    plt.close(fig)


def bar_lift(ax, s, counts, title):
    colors = [GOOD if v >= 1.1 else BAD if v <= 0.9 else GREY for v in s.values]
    labels = [str(i).replace("_", " ").capitalize() for i in s.index]
    bars = ax.bar(labels, s.values, color=colors)
    ax.tick_params(axis="x", labelsize=8)
    ax.axhline(1, color="black", lw=0.8, ls="--")
    ax.text(len(s) - 0.5, 1.02, "your usual = 1.0x", ha="right", va="bottom", fontsize=8)
    for b, v, n in zip(bars, s.values, counts):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.03, f"{v:.2f}x\n({n} posts)", ha="center", va="bottom", fontsize=8)
    ax.set_ylabel("Lift vs your usual post")
    ax.set_title(title, loc="left")
    ax.set_ylim(0, max(s.max() * 1.3, 1.4))


def run(user, out):
    os.makedirs(out, exist_ok=True)
    df = user_df(user)
    if df.empty:
        raise SystemExit(f"@{user.username} has no posts yet. Log in to Signl first so it syncs them.")
    df = df.sort_values("ts").reset_index(drop=True)
    df["format"] = df["media_type"].map(FORMAT).fillna("Photo")
    df["local"] = df["ts"] + timedelta(hours=5, minutes=30)  # IST
    lines = [f"Post analysis for @{user.username}: {len(df)} posts, "
             f"{df['local'].min():%d %b %Y} to {df['local'].max():%d %b %Y}", ""]

    cols = ["post_id", "local", "format", "content_type", "dow", "hour", "n_tags", "caption_len", "has_cta",
            "reach", "views", "likes", "comments", "saves", "shares", "er", "lift", "caption"]
    df[cols].rename(columns={"local": "posted_at_ist"}).to_csv(os.path.join(out, "posts.csv"), index=False)

    # 1. Reach over time
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.plot(df["local"], df["reach"], "o", color=GREY, ms=3, label="each post")
    roll = df.set_index("local")["reach"].rolling(10, min_periods=3).median()
    ax.plot(roll.index, roll.values, color=ACCENT, lw=2, label="usual (median of last 10)")
    ax.set_ylabel("Reach (accounts)")
    ax.set_title("Reach per post over time", loc="left")
    ax.legend(frameon=False, fontsize=8)
    save(fig, out, "fig01_reach_over_time.png")

    # 2 and 3. Lift by format and by content type
    for col, name, title in (("format", "fig02_lift_by_format.png", "Which format works best"),
                             ("content_type", "fig03_lift_by_content_type.png", "Which kind of content works best")):
        g = df.groupby(col)["lift"].agg(["median", "count"]).sort_values("median", ascending=False)
        g = g[g["count"] >= 2]
        fig, ax = plt.subplots(figsize=(8, 3.6))
        bar_lift(ax, g["median"], g["count"], title)
        save(fig, out, name)
        best = g.index[0]
        lines.append(f"Best {col.replace('_', ' ')}: {best} at {g['median'].iloc[0]:.2f}x your usual "
                     f"({int(g['count'].iloc[0])} posts); worst: {g.index[-1]} at {g['median'].iloc[-1]:.2f}x.")

    # 4. Best time heatmap (day x 3-hour slot)
    grid = df.pivot_table(index="dow", columns="bucket", values="lift", aggfunc="median").reindex(index=range(7), columns=range(8))
    count = df.pivot_table(index="dow", columns="bucket", values="lift", aggfunc="count").reindex(index=range(7), columns=range(8))
    fig, ax = plt.subplots(figsize=(8, 3.8))
    im = ax.imshow(grid.values, cmap="RdYlGn", vmin=0.5, vmax=1.5, aspect="auto")
    for i in range(7):
        for j in range(8):
            n = count.values[i, j]
            if not np.isnan(n):
                ax.text(j, i, f"{grid.values[i, j]:.1f}x\nn={int(n)}", ha="center", va="center", fontsize=7)
    ax.set_xticks(range(8), [f"{b * 3}-{b * 3 + 3}h" for b in range(8)])
    ax.set_yticks(range(7), DAYS)
    ax.set_title("When you post vs how it does (median lift, IST)", loc="left")
    fig.colorbar(im, ax=ax, label="lift")
    save(fig, out, "fig04_best_time_heatmap.png")

    # 5. Caption choices: hooks and calls to action
    feats = {"Has a call to action": df["has_cta"].astype(bool)}
    for h, label in (("question", "Question hook"), ("save", "Save prompt"), ("share", "Share prompt"), ("number", "Number hook")):
        feats[label] = df["hooks"].apply(lambda hs, h=h: any(h in x for x in hs))
    rows = []
    for label, mask in feats.items():
        if mask.sum() >= 2 and (~mask).sum() >= 2:
            rows.append((label, df.loc[mask, "lift"].median(), df.loc[~mask, "lift"].median(), int(mask.sum())))
    if rows:
        fig, ax = plt.subplots(figsize=(8, 3.4))
        y = np.arange(len(rows))
        ax.barh(y + 0.2, [r[1] for r in rows], 0.4, color=ACCENT, label="with it")
        ax.barh(y - 0.2, [r[2] for r in rows], 0.4, color=GREY, label="without it")
        ax.set_yticks(y, [f"{r[0]} ({r[3]} posts)" for r in rows])
        ax.axvline(1, color="black", lw=0.8, ls="--")
        ax.set_xlabel("Median lift vs your usual post")
        ax.set_title("Caption choices: with vs without", loc="left")
        ax.legend(frameon=False, fontsize=8)
        save(fig, out, "fig05_caption_choices.png")

    # 6-8. Predictor: time-based split, predicted vs actual, error vs baseline, feature importance
    own = add_targets(df)
    data, kind = (own, "personal") if own is not None and len(own) >= 40 else (add_targets(pooled_df()), "pooled")
    data = data.sort_values("ts").reset_index(drop=True)
    X = features(data)
    cut = int(len(data) * 0.8)
    errs, preds, imps = {}, {}, None
    for m in METRICS:
        y = data[f"y_{m}"].values
        mdl = _model().fit(X.iloc[:cut], y[:cut])
        p = mdl.predict(X.iloc[cut:])
        errs[m] = (math.exp(np.mean(np.abs(p - y[cut:]))) - 1, math.exp(np.mean(np.abs(np.median(y[:cut]) - y[cut:]))) - 1)
        preds[m] = p
        if m == "reach":
            imps = pd.Series(mdl.feature_importances_, index=X.columns).sort_values().tail(10)
    test = data.iloc[cut:].copy()
    usual = test["reach"] / np.exp(test["y_reach"])
    test["predicted_reach"] = (usual * np.exp(preds["reach"])).round()
    test["error_pct"] = ((test["predicted_reach"] - test["reach"]) / test["reach"] * 100).round(1)
    test["within_25pct"] = test["error_pct"].abs() <= 25
    test[["post_id", "ts", "media_type", "reach", "predicted_reach", "error_pct", "within_25pct"]].to_csv(
        os.path.join(out, "predictions.csv"), index=False)

    fig, ax = plt.subplots(figsize=(5.2, 5))
    lo, hi = test[["reach", "predicted_reach"]].min().min() * 0.8, test[["reach", "predicted_reach"]].max().max() * 1.2
    xs = np.linspace(lo, hi, 50)
    ax.fill_between(xs, xs * 0.75, xs * 1.25, color=ACCENT, alpha=0.08, label="within ±25%")
    ax.plot(xs, xs, color="black", lw=0.8, ls="--", label="perfect prediction")
    ok = test["within_25pct"]
    ax.scatter(test.loc[ok, "reach"], test.loc[ok, "predicted_reach"], color=GOOD, s=18, label="within ±25%")
    ax.scatter(test.loc[~ok, "reach"], test.loc[~ok, "predicted_reach"], color=BAD, s=18, label="outside ±25%")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Actual reach")
    ax.set_ylabel("Predicted reach")
    ax.set_title(f"Predicted vs actual reach ({len(test)} test posts)", loc="left")
    ax.legend(frameon=False, fontsize=8)
    save(fig, out, "fig06_predicted_vs_actual.png")

    fig, ax = plt.subplots(figsize=(7, 3.2))
    y = np.arange(len(METRICS))
    ax.barh(y + 0.2, [errs[m][1] * 100 for m in METRICS], 0.4, color=GREY, label="baseline: predict your usual")
    ax.barh(y - 0.2, [errs[m][0] * 100 for m in METRICS], 0.4, color=ACCENT, label="Signl predictor")
    for i, m in enumerate(METRICS):
        ax.text(errs[m][1] * 100 + 1, i + 0.2, f"±{errs[m][1] * 100:.0f}%", va="center", fontsize=8)
        ax.text(errs[m][0] * 100 + 1, i - 0.2, f"±{errs[m][0] * 100:.0f}%", va="center", fontsize=8)
    ax.set_yticks(y, [m.title() for m in METRICS])
    ax.invert_yaxis()
    ax.set_xlabel("Typical error on the newest 20% of posts (lower is better)")
    ax.set_title(f"Prediction error vs baseline ({kind} model)", loc="left")
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=2)
    ax.set_xlim(0, max(max(e) for e in errs.values()) * 100 * 1.15)
    save(fig, out, "fig07_error_vs_baseline.png")

    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.barh(imps.index, imps.values, color=ACCENT)
    ax.set_xlabel("Importance in the reach model")
    ax.set_title("What the model relies on most", loc="left")
    save(fig, out, "fig08_feature_importance.png")

    lines += ["", f"Predictor ({kind} model, {len(data)} posts, tested on the newest {len(test)}):"]
    for m in METRICS:
        lines.append(f"  {m}: typical error ±{errs[m][0] * 100:.0f}% vs baseline ±{errs[m][1] * 100:.0f}%"
                     f" -> {'beats' if errs[m][0] < errs[m][1] else 'does NOT beat'} the baseline")
    lines.append(f"  reach predictions within ±25% on {int(ok.sum())} of {len(test)} test posts ({ok.mean():.0%})")

    # 9. Track record: last 10 posts, predicted vs actual
    last = test.tail(10)
    fig, ax = plt.subplots(figsize=(8, 3.4))
    x = np.arange(len(last))
    ax.bar(x - 0.2, last["predicted_reach"], 0.4, color=GREY, label="predicted")
    ax.bar(x + 0.2, last["reach"], 0.4, color=[GOOD if w else BAD for w in last["within_25pct"]], label="actual")
    ax.set_xticks(x, [f"{t:%d %b}" for t in last["ts"] + timedelta(hours=5, minutes=30)], rotation=0, fontsize=8)
    ax.set_ylabel("Reach")
    ax.set_title(f"Track record: last {len(last)} posts (green = within ±25%)", loc="left")
    ax.legend(frameon=False, fontsize=8)
    save(fig, out, "fig09_track_record.png")

    # 10. Engagement funnel: reach -> likes -> comments/saves/shares
    tot = df[["reach", "likes", "saves", "comments", "shares"]].sum()
    fig, ax = plt.subplots(figsize=(7, 2.8))
    ax.barh(tot.index[::-1].str.title(), tot.values[::-1], color=[ACCENT, ACCENT, ACCENT, ACCENT, GREY])
    for i, v in enumerate(tot.values[::-1]):
        pct = "" if i == len(tot) - 1 else f"  ({v / tot['reach'] * 100:.1f}% of reach)"
        ax.text(v, i, f" {int(v):,}{pct}", va="center", fontsize=8)
    ax.set_title("From reach to interactions (all posts)", loc="left")
    ax.set_xlim(0, tot["reach"] * 1.35)
    save(fig, out, "fig10_interaction_funnel.png")
    lines += ["", "Totals: " + ", ".join(f"{k} {int(v):,}" for k, v in tot.items()),
              f"Median engagement rate per post: {df['er'].median() * 100:.2f}%"]

    # 11. Follower history + 30-day forecast
    snaps = AccountSnapshot.query.filter_by(user_id=user.id).order_by(AccountSnapshot.day).all()
    if len(snaps) >= 14:
        from signl.forecast import account_forecast
        per_day = df.groupby(df["local"].dt.date).size().to_dict()
        fc = account_forecast(user, snaps, per_day)
        if fc.get("available"):
            f = fc["followers"]
            hist = pd.DataFrame(f["history"])
            fut = pd.DataFrame(f["forecast"])
            fig, ax = plt.subplots(figsize=(8, 3.4))
            ax.plot(pd.to_datetime(hist["date"]), hist["value"], color="black", lw=1.5, label="actual")
            ax.plot(pd.to_datetime(fut["date"]), fut["value"], color=ACCENT, lw=2, ls="--", label=f"forecast ({f['winner_label']})")
            ax.fill_between(pd.to_datetime(fut["date"]), fut["low"], fut["high"], color=ACCENT, alpha=0.15, label="90% range")
            ax.set_ylabel("Followers")
            ax.set_title("Followers: history and next 30 days", loc="left")
            ax.legend(frameon=False, fontsize=8)
            save(fig, out, "fig11_follower_forecast.png")
            lines += ["", f"Forecast: {fc['followers_now']:,} followers now -> about {fc['followers_30d']:,} in 30 days "
                      f"(model: {f['winner_label']}; backtest error per model: "
                      + ", ".join(f"{k} {v:.1f}" for k, v in f["backtest_mae"].items()) + ")"]

    with open(os.path.join(out, "summary.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nCharts and CSVs saved in {os.path.abspath(out)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user", help="Instagram username (without @) of an account that has logged in to Signl")
    ap.add_argument("--demo", action="store_true", help="use the demo account @stagelight.sessions")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "analysis_output"))
    a = ap.parse_args()
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": True} if a.demo else None)
    with app.app_context():
        name = "stagelight.sessions" if a.demo else a.user
        if not name:
            users = User.query.filter(User.ig_user_id.isnot(None)).all() if hasattr(User, "ig_user_id") else []
            raise SystemExit("Pass --user <username>. Accounts in the database: "
                             + ", ".join(u.username for u in (users or User.query.all())))
        u = User.query.filter_by(username=name.lstrip("@")).first()
        if not u:
            raise SystemExit(f"No account @{name} in the database. Log in to Signl with it first.")
        run(u, os.path.join(a.out, u.username))


if __name__ == "__main__":
    main()
