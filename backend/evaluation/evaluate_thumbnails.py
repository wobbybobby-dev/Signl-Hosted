"""Evaluate the ResNet-18 + RidgeCV Thumbnail Scorer (signl.thumbnails).

Synthesizes cover images correlated with post lift (brightness, contrast, focal subject,
and text banner cues), trains `thumbnails.train()`, and evaluates:
1. Out-of-sample log-MAE and % error vs. the usual-post median baseline.
2. Pairwise ranking accuracy (`pair_order_accuracy`) on held-out test covers.
3. End-to-end `score_images()` candidate ranking & inference latency.

Run from backend/:
    python -m evaluation.evaluate_thumbnails
"""
import io
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from signl.media import path_for
from signl.thumbnails import EMB_DIR, score_images, torch_available, train

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _render_cover(rng, lift):
    """Render a 224x224 synthetic cover whose visual cues reflect its performance lift."""
    # Higher lift -> brighter, higher contrast, clearer focal geometry & title banner
    quality = float(np.clip((lift - 0.5) / 1.3, 0.0, 1.0))
    bg_low = int(35 + 115 * quality)
    bg_high = int(75 + 165 * quality)
    arr = rng.integers(bg_low, bg_high, size=(224, 224, 3), dtype=np.uint8)
    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img)

    # Focal subject circle (warm high-contrast color on high-lift covers)
    accent = (
        int(110 + 140 * quality),
        int(95 + 80 * quality),
        int(110 - 85 * quality),
    )
    radius = int(28 + 22 * quality)
    draw.ellipse([112 - radius, 80 - radius, 112 + radius, 80 + radius], fill=accent)

    # Lower-third title bar on stronger covers
    if quality > 0.45:
        draw.rectangle([22, 148, 202, 192], fill=(18, 24, 38))
        draw.rectangle([34, 164, int(90 + 95 * quality), 176], fill=(248, 250, 252))

    # Low-lift covers suffer from blur/underexposure
    if quality < 0.4:
        img = img.filter(ImageFilter.GaussianBlur(radius=3.5 * (1.0 - quality)))

    return img


def run_evaluation(n_posts=60, pretrained=False, seed_value=21):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if not torch_available():
        raise RuntimeError("PyTorch and torchvision are required to evaluate signl.thumbnails")

    rng = np.random.default_rng(seed_value)
    base_ts = datetime(2026, 1, 1)
    post_rows = []
    created_files = []
    user_post_lift = {}

    # Use negative synthetic post_ids so they never collide with real DB IDs
    try:
        for i in range(n_posts):
            pid = -(1000 + i)
            ts = (base_ts + timedelta(days=i * 2)).timestamp()
            lift = float(np.clip(np.exp(rng.normal(0.0, 0.42)), 0.35, 2.6))
            img = _render_cover(rng, lift)

            img_path = path_for("posts", pid)
            img.save(img_path, format="JPEG", quality=90)
            created_files.append(Path(img_path))

            emb_path = Path(EMB_DIR) / f"{pid}{'' if pretrained else '_raw'}.npy"
            if emb_path.exists():
                emb_path.unlink()
            created_files.append(emb_path)

            post_rows.append((pid, ts, lift))
            user_post_lift[pid] = lift

        info = train(post_rows, pretrained=pretrained)
        if not info.get("available"):
            raise RuntimeError(info.get("message", "Thumbnail training failed"))

        # Evaluate score_images() on 3 fresh candidate covers (Low, Medium, High quality)
        candidates = []
        for label, target_lift in [("Low-Quality Draft", 0.55), ("Average Draft", 1.00), ("High-Quality Draft", 1.75)]:
            buf = io.BytesIO()
            _render_cover(rng, target_lift).save(buf, format="JPEG", quality=92)
            buf.seek(0)
            candidates.append((label, buf))

        ranked = score_images(info, candidates, user_post_lift)

        # Out-of-sample predicted vs actual lift on the 20% test split
        X, y = info["X"], info["y"]
        cut = int(len(X) * 0.8)
        from sklearn.linear_model import RidgeCV
        m_oos = RidgeCV(alphas=np.logspace(-1, 4, 12)).fit(X[:cut], y[:cut])
        y_test_actual = np.exp(y[cut:])
        y_test_pred = np.exp(m_oos.predict(X[cut:]))

        metrics = {
            "pretrained_weights": pretrained,
            "total_images": info["n"],
            "test_images": info["test_n"],
            "eval": info["eval"],
            "candidate_ranking": [
                {
                    "rank": r["rank"],
                    "name": r["name"],
                    "predicted_lift": r["predicted_lift"],
                    "stats": r["stats"],
                }
                for r in ranked
            ],
        }

        with open(RESULTS_DIR / "thumbnails_metrics.json", "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)

        # Chart 1: Error vs Baseline & Pairwise Ranking Accuracy
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))

        ev = info["eval"]
        b1 = ax1.bar(
            ["Usual-Post\nBaseline", "ResNet-18 +\nRidgeCV"],
            [ev["baseline_error_pct"], ev["typical_error_pct"]],
            color=["#94a3b8", "#2563eb"],
            width=0.48,
        )
        ax1.set_ylabel("Typical Multiplicative Error (±%)")
        ax1.set_title("Thumbnail Lift Prediction Error (20% Holdout)")
        for b in b1:
            h = b.get_height()
            ax1.text(b.get_x() + b.get_width() / 2, h + 0.8, f"±{h}%", ha="center", fontweight="bold")

        pair_acc = ev["pair_order_accuracy"] or 50.0
        b2 = ax2.bar(
            ["Random Pair\nBaseline", "Signl Thumbnail\nRanker"],
            [50.0, pair_acc],
            color=["#94a3b8", "#10b981"],
            width=0.48,
        )
        ax2.set_ylim(0, 108)
        ax2.set_ylabel("Pairwise Order Accuracy (%)")
        ax2.set_title("Cover A/B Pairwise Ranking Accuracy")
        for b in b2:
            h = b.get_height()
            ax2.text(b.get_x() + b.get_width() / 2, h + 2, f"{h:.1f}%", ha="center", fontweight="bold")

        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "thumbnails_eval_summary.png", dpi=200)
        plt.close(fig)

        # Chart 2: Out-of-Sample Predicted vs Actual Cover Lift
        fig, ax = plt.subplots(figsize=(6.2, 5.2))
        ax.scatter(y_test_actual, y_test_pred, color="#2563eb", alpha=0.75, s=42)
        lo = min(y_test_actual.min(), y_test_pred.min(), 0.4)
        hi = max(y_test_actual.max(), y_test_pred.max(), 1.8)
        ax.plot([lo, hi], [lo, hi], "--", color="#ef4444", linewidth=1.2, label="Ideal (y = x)")
        ax.set_xlabel("Actual Post Lift (x usual)")
        ax.set_ylabel("Predicted Lift from Cover Image (x usual)")
        ax.set_title("Out-of-Sample Cover Image Lift Predictions")
        ax.legend()
        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "thumbnails_predicted_vs_actual.png", dpi=200)
        plt.close(fig)

    finally:
        for fp in created_files:
            if fp.exists():
                fp.unlink()

    print(json.dumps(metrics, indent=2))
    return metrics


if __name__ == "__main__":
    run_evaluation()