"""Evaluate Signl's Bayesian Best-Time Recommender & Hashtag Lift Engine.

Tests temporal holdout lift: trains best_times() and hashtag_table() on each account's
oldest 80% of posts, then measures realized lift on the held-out newest 20% of posts.

Run from backend/:
    python -m evaluation.evaluate_recommender
"""
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evaluation.generate_synthetic_data import populate_app_db
from signl.app import create_app
from signl.models import db
from signl.recommender import DAYS, best_times, bucket_label, hashtag_table, platform_prior
from signl.services import pooled_df, user_df

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def run_evaluation():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})

    with app.app_context():
        _, user_map, _ = populate_app_db(app)

        account_rows = []
        top3_test_lifts = []
        other_test_lifts = []
        boost_tag_test_lifts = []
        generic_tag_test_lifts = []
        sample_grid = None
        sample_label = None

        for idx, (u, _) in user_map.items():
            udf = user_df(u).sort_values("ts")
            cut = int(len(udf) * 0.8)
            tr, te = udf.iloc[:cut], udf.iloc[cut:]

            prior = platform_prior(pooled_df(exclude_user_id=u.id))
            bt = best_times(tr, prior)
            top3_slots = {(t["day"], t["bucket"]) for t in bt["top"]}

            in_top3 = te.apply(lambda r: (r["dow"], r["bucket"]) in top3_slots, axis=1)
            l_top3 = float(te.loc[in_top3, "lift"].mean()) if in_top3.any() else float(te["lift"].mean())
            l_other = float(te.loc[~in_top3, "lift"].mean()) if (~in_top3).any() else float(te["lift"].mean())

            top3_test_lifts.append(l_top3)
            other_test_lifts.append(l_other)

            ht = hashtag_table(tr)
            boost_tags = {r["tag"] for r in ht if r["verdict"] == "boost" and not r["generic"]}
            generic_tags = {r["tag"] for r in ht if r["generic"]}

            has_boost = te["tags"].apply(lambda ts: bool(set(ts) & boost_tags))
            has_gen = te["tags"].apply(lambda ts: bool(set(ts) & generic_tags))
            if has_boost.any():
                boost_tag_test_lifts.append(float(te.loc[has_boost, "lift"].mean()))
            if has_gen.any():
                generic_tag_test_lifts.append(float(te.loc[has_gen, "lift"].mean()))

            account_rows.append({
                "username": u.username,
                "n_train": len(tr),
                "n_test": len(te),
                "top3_recommended_slots": [t["label"] for t in bt["top"]],
                "realized_lift_top3_slots": round(l_top3, 3),
                "realized_lift_other_slots": round(l_other, 3),
            })

            # Pick the largest account for the heatmap visualization
            if sample_grid is None or len(udf) > sample_label[1]:
                sample_grid = bt["grid"]
                sample_label = (u.display_name or u.username, len(udf))

        metrics = {
            "accounts_evaluated": len(account_rows),
            "mean_test_lift_in_top3_slots": round(float(np.mean(top3_test_lifts)), 4),
            "mean_test_lift_outside_top3_slots": round(float(np.mean(other_test_lifts)), 4),
            "slot_recommendation_gain_pct": round(
                (float(np.mean(top3_test_lifts)) / max(float(np.mean(other_test_lifts)), 1e-6) - 1) * 100, 2
            ),
            "mean_test_lift_with_boost_hashtags": round(float(np.mean(boost_tag_test_lifts)), 4) if boost_tag_test_lifts else None,
            "mean_test_lift_with_generic_hashtags": round(float(np.mean(generic_tag_test_lifts)), 4) if generic_tag_test_lifts else None,
            "per_account": account_rows,
        }

        with open(RESULTS_DIR / "recommender_metrics.json", "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)

        # Chart 1: Out-of-Sample Lift Comparison (Top-3 Slots & Boost Tags)
        fig, ax = plt.subplots(figsize=(8.2, 4.6))
        labels = ["Non-Peak\nTime Slots", "Top-3 Recommended\nSlots", "Posts w/ Generic\nTags (#viral/#fyp)", "Posts w/ Boost\nNiche Tags"]
        vals = [
            metrics["mean_test_lift_outside_top3_slots"],
            metrics["mean_test_lift_in_top3_slots"],
            metrics["mean_test_lift_with_generic_hashtags"] or 1.0,
            metrics["mean_test_lift_with_boost_hashtags"] or 1.0,
        ]
        bars = ax.bar(labels, vals, color=["#94a3b8", "#2563eb", "#f59e0b", "#10b981"], width=0.5)
        ax.axhline(1.0, linestyle="--", color="#64748b", linewidth=1)
        ax.set_ylabel("Mean Realized Lift on Held-Out 20% Posts")
        ax.set_title("Out-of-Sample Lift: Time Slot & Hashtag Recommendations")
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.02, f"{v:.2f}x", ha="center", fontweight="bold", fontsize=9)
        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "recommender_holdout_lift.png", dpi=200)
        plt.close(fig)

        # Chart 2: 7x8 Slot Heatmap on Largest Synthetic Account
        if sample_grid:
            mat = np.zeros((7, 8))
            for cell in sample_grid:
                mat[cell["day"], cell["bucket"]] = cell["score"]
            fig, ax = plt.subplots(figsize=(9, 4.8))
            im = ax.imshow(mat, cmap="YlGnBu", aspect="auto")
            ax.set_yticks(range(7))
            ax.set_yticklabels(DAYS)
            ax.set_xticks(range(8))
            ax.set_xticklabels([bucket_label(b) for b in range(8)], rotation=25, ha="right", fontsize=8.5)
            for d in range(7):
                for b in range(8):
                    ax.text(b, d, f"{mat[d, b]:.2f}x", ha="center", va="center", fontsize=8,
                            color="white" if mat[d, b] > mat.mean() + 0.06 else "black")
            ax.set_title(f"Estimated Posting Slot Lift Heatmap ({sample_label[0]})")
            fig.colorbar(im, ax=ax, label="Expected Lift (x usual)")
            plt.tight_layout()
            fig.savefig(RESULTS_DIR / "recommender_slot_heatmap.png", dpi=200)
            plt.close(fig)

        db.session.remove()

    print(json.dumps({k: v for k, v in metrics.items() if k != "per_account"}, indent=2))
    return metrics


if __name__ == "__main__":
    run_evaluation()