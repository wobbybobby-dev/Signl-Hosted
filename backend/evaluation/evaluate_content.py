"""Evaluate Signl's Weakly-Supervised Content Classifier & Hook Detector.

Run from backend/:
    python -m evaluation.evaluate_content
"""
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evaluation.generate_synthetic_data import populate_app_db
from signl.app import create_app
from signl.content import CONTENT_TYPES, HOOK_LABELS, ContentClassifier, detect_hooks, rule_label
from signl.models import Post, db

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def run_evaluation():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})

    with app.app_context():
        populate_app_db(app)
        posts = Post.query.all()
        captions = [p.caption or "" for p in posts]

        rule_hits = [rule_label(c) for c in captions]
        matched_counts = Counter(r for r in rule_hits if r is not None)

        clf = ContentClassifier().fit(captions)
        preds = clf.predict(captions)
        pred_labels = [lab for lab, _ in preds]
        pred_confs = np.array([conf for _, conf in preds])
        pred_counts = Counter(pred_labels)

        hook_counts = Counter()
        for c in captions:
            for h in detect_hooks(c):
                hook_counts[h] += 1

        metrics = {
            "total_posts": len(posts),
            "classifier_mode": clf.source,
            "rule_matched_posts": sum(matched_counts.values()),
            "rule_matched_by_class": dict(matched_counts),
            "predicted_distribution": {k: pred_counts.get(k, 0) for k in CONTENT_TYPES},
            "mean_prediction_confidence": round(float(pred_confs.mean()), 4),
            "hook_detection_counts": {k: hook_counts.get(k, 0) for k in HOOK_LABELS},
        }

        with open(RESULTS_DIR / "content_metrics.json", "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)

        # Chart: Predicted Content Distribution & Detected Caption Hooks
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))

        ct_keys = list(CONTENT_TYPES.keys())
        ct_vals = [pred_counts.get(k, 0) for k in ct_keys]
        y1 = np.arange(len(ct_keys))
        ax1.barh(y1, ct_vals, color="#3b82f6", height=0.6)
        ax1.set_yticks(y1)
        ax1.set_yticklabels([CONTENT_TYPES[k] for k in ct_keys], fontsize=9)
        ax1.set_xlabel("Number of Posts")
        ax1.set_title(f"Content Classification Distribution (Mode: {clf.source})")
        for y, v in zip(y1, ct_vals):
            ax1.text(v + max(ct_vals) * 0.015, y, f"{v} ({v / len(posts):.1%})", va="center", fontsize=8.5)
        ax1.set_xlim(0, max(ct_vals) * 1.25)

        hk_keys = list(HOOK_LABELS.keys())
        hk_vals = [hook_counts.get(k, 0) for k in hk_keys]
        y2 = np.arange(len(hk_keys))
        ax2.barh(y2, hk_vals, color="#10b981", height=0.55)
        ax2.set_yticks(y2)
        ax2.set_yticklabels([HOOK_LABELS[k] for k in hk_keys], fontsize=9)
        ax2.set_xlabel("Posts with Detected Hook")
        ax2.set_title(f"Caption Hook Detection Across {len(posts)} Posts")
        for y, v in zip(y2, hk_vals):
            ax2.text(v + max(max(hk_vals) * 0.015, 1), y, f"{v} ({v / len(posts):.1%})", va="center", fontsize=8.5)
        ax2.set_xlim(0, max(max(hk_vals) * 1.28, 50))

        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "content_and_hooks_distribution.png", dpi=200)
        plt.close(fig)

        db.session.remove()

    print(json.dumps(metrics, indent=2))
    return metrics


if __name__ == "__main__":
    run_evaluation()