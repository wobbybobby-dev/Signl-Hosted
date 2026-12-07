"""Evaluate Signl's ML models against the ground-truth multi-account generator in signl/seed.py.

Runs inside an isolated in-memory SQLite database (does NOT touch production signl.db).
Measures exact metrics that require planted ground truth:
1. 7-class ContentClassifier accuracy, Macro F1, and normalized confusion matrix.
2. Bayesian best_times() Top-3 recall against each creator's planted peak posting slots.
3. 30-day follower/reach forecast competition across all 7 seeded creators.

Run from backend/:
    python -m evaluation.evaluate_seed_benchmark
"""
import json
import sys
from datetime import timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from signl.app import create_app
from signl.content import CONTENT_TYPES, ContentClassifier, rule_label
from signl.forecast import account_forecast
from signl.models import AccountSnapshot, Post, User, db
from signl.recommender import best_times, platform_prior
from signl.seed import CREATORS, seed
from signl.services import pooled_df, user_df

RESULTS_DIR = Path(__file__).resolve().parent / "results"
IST_OFFSET = timedelta(hours=5, minutes=30)


def run_seed_benchmark(seed_value=21):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})

    with app.app_context():
        truth = seed(reset=True, seed_value=seed_value)["truth"]

        # 1. Ground-Truth 7-Class Content Classification
        posts = Post.query.all()
        captions = [p.caption or "" for p in posts]
        y_true = np.array([truth[p.ig_media_id] for p in posts])

        clf = ContentClassifier().fit(captions)
        y_pred = np.array([lab for lab, _ in clf.predict(captions)])
        is_ruled = np.array([rule_label(c) is not None for c in captions])

        labels = list(CONTENT_TYPES.keys())
        cm = confusion_matrix(y_true, y_pred, labels=labels)
        cm_norm = cm.astype(float) / np.maximum(cm.sum(axis=1, keepdims=True), 1)

        overall_acc = float(accuracy_score(y_true, y_pred))
        unruled_acc = float(accuracy_score(y_true[~is_ruled], y_pred[~is_ruled]))
        macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))

        # 2. Planted Peak Slot Recovery (Top-3 Recall)
        slot_hits = []
        per_creator_slots = {}
        for row in CREATORS:
            uname = row[0]
            true_slots = row[-1] 
            u = User.query.filter_by(username=uname).first()
            udf = user_df(u)
            bt = best_times(udf, platform_prior(pooled_df(exclude_user_id=u.id)))
            rec_top3 = {(t["day"], t["bucket"]) for t in bt["top"]}
            planted = {(d, h // 3) for d, h in true_slots}
            hit_rate = len(rec_top3 & planted) / max(len(planted), 1)
            slot_hits.append(hit_rate)
            per_creator_slots[uname] = {
                "planted_slots": [f"day={d}, hour={h}" for d, h in true_slots],
                "top3_recommended": [t["label"] for t in bt["top"]],
                "planted_slot_recall": round(hit_rate, 3),
            }

        # 3. 30-Day Growth Forecast across all 7 seeded creators
        fc_beats = 0
        fc_total = 0
        for u in User.query.filter_by(role="creator").all():
            snaps = AccountSnapshot.query.filter_by(user_id=u.id).order_by(AccountSnapshot.day).all()
            per_day = {}
            for p in Post.query.filter_by(user_id=u.id).all():
                d = (p.timestamp + IST_OFFSET).date()
                per_day[d] = per_day.get(d, 0) + 1
            fc = account_forecast(u, snaps, per_day)
            if fc.get("available"):
                fc_total += 1
                fc_beats += int(fc["followers"]["beats_baseline"])

        summary = {
            "seed_value": seed_value,
            "total_seeded_posts": len(posts),
            "content_classifier_ground_truth": {
                "overall_accuracy": round(overall_acc, 4),
                "unruled_generalization_accuracy": round(unruled_acc, 4),
                "macro_f1": round(macro_f1, 4),
                "chance_baseline": round(1.0 / len(labels), 4),
            },
            "recommender_planted_slot_recovery": {
                "mean_top3_recall_across_creators": round(float(np.mean(slot_hits)), 4),
                "random_top3_baseline": round(3.0 / 56.0, 4),
                "per_creator": per_creator_slots,
            },
            "forecast_seeded_creators": {
                "creators_evaluated": fc_total,
                "beats_naive_baseline_count": fc_beats,
            },
        }

        with open(RESULTS_DIR / "seed_benchmark_metrics.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        # Save 7x7 Ground-Truth Confusion Matrix
        fig, ax = plt.subplots(figsize=(8.4, 6.8))
        im = ax.imshow(cm_norm, cmap="Blues", vmin=0, vmax=1)
        ax.set_xticks(range(len(labels)))
        ax.set_yticks(range(len(labels)))
        short = [l.replace("_", "\n") for l in labels]
        ax.set_xticklabels(short, fontsize=9)
        ax.set_yticklabels(short, fontsize=9)
        ax.set_xlabel("Predicted Content Type")
        ax.set_ylabel("Ground-Truth Content Type (seed.py)")
        ax.set_title(f"7-Class Content Confusion Matrix (Acc = {overall_acc:.1%}, Macro F1 = {macro_f1:.2f})")
        for i in range(len(labels)):
            for j in range(len(labels)):
                v = cm_norm[i, j]
                ax.text(j, i, f"{v:.2f}\n({cm[i, j]})", ha="center", va="center", fontsize=8,
                        color="white" if v > 0.5 else "black")
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "seed_content_confusion_matrix.png", dpi=200)
        plt.close(fig)

        db.session.remove()

    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_seed_benchmark()    