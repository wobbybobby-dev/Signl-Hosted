"""Evaluate Signl's Per-Metric Performance Predictor on the Synthetic Datasets.

Evaluates:
1. Chronological 80/20 split across all cleaned posts (reach, saves, shares).
2. Cross-dataset validation: trained on earlier synthetic batches, tested on held-out batches.
3. Feature importance breakdown for the report.

Run from backend/:
    python -m evaluation.evaluate_predictor
"""
import json
import math
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evaluation.generate_synthetic_data import populate_app_db
from signl.app import create_app
from signl.models import db
from signl.predictor import METRICS, _model, add_targets, features
from signl.services import user_df

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _eval_split(train_df, test_df):
    tr = add_targets(train_df)
    te = add_targets(test_df)
    X_tr, X_te = features(tr), features(te)
    X_te = X_te.reindex(columns=X_tr.columns, fill_value=0)

    metrics_out = {}
    importances = {}
    scatter = {}

    for m in METRICS:
        y_tr = tr[f"y_{m}"].values
        y_te = te[f"y_{m}"].values

        mdl = _model().fit(X_tr, y_tr)
        y_hat = mdl.predict(X_te)
        base_hat = np.full_like(y_te, np.median(y_tr))

        mae = float(mean_absolute_error(y_te, y_hat))
        base_mae = float(mean_absolute_error(y_te, base_hat))
        rmse = float(np.sqrt(mean_squared_error(y_te, y_hat)))
        r2 = float(r2_score(y_te, y_hat))

        metrics_out[m] = {
            "log_mae": round(mae, 4),
            "baseline_log_mae": round(base_mae, 4),
            "log_rmse": round(rmse, 4),
            "r2_log_lift": round(r2, 4),
            "typical_error_pct": round((math.exp(mae) - 1) * 100, 1),
            "baseline_error_pct": round((math.exp(base_mae) - 1) * 100, 1),
            "mae_reduction_pct": round((1 - mae / max(base_mae, 1e-6)) * 100, 1),
        }
        importances[m] = dict(zip(X_tr.columns, mdl.feature_importances_))
        scatter[m] = (np.exp(y_te), np.exp(y_hat))

    return metrics_out, importances, scatter


def run_evaluation():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})

    with app.app_context():
        _, user_map, _ = populate_app_db(app)

        # 1. Chronological 80/20 split per account
        train_parts, test_parts = [], []
        for idx, (u, _) in user_map.items():
            udf = user_df(u).sort_values("ts")
            cut = int(len(udf) * 0.8)
            train_parts.append(udf.iloc[:cut])
            test_parts.append(udf.iloc[cut:])

        chrono_train = pd.concat(train_parts, ignore_index=True)
        chrono_test = pd.concat(test_parts, ignore_index=True)
        chrono_metrics, importances, scatter = _eval_split(chrono_train, chrono_test)

        # 2. Cross-dataset validation (train split accounts -> validation split accounts)
        tr_frames = [user_df(u) for u, s in user_map.values() if s == "train"]
        va_frames = [user_df(u) for u, s in user_map.values() if s == "validation"]
        has_cross = bool(tr_frames and va_frames)
        if has_cross:
            ds_train = pd.concat(tr_frames, ignore_index=True)
            ds_val = pd.concat(va_frames, ignore_index=True)
            cross_metrics, _, _ = _eval_split(ds_train, ds_val)
        else:
            ds_train, ds_val, cross_metrics = chrono_train, chrono_test, chrono_metrics

        # 3. Per-account breakdown
        per_account = {}
        for idx, (u, _) in user_map.items():
            udf = user_df(u).sort_values("ts")
            cut = int(len(udf) * 0.8)
            if cut >= 10 and (len(udf) - cut) >= 5:
                m_acc, _, _ = _eval_split(udf.iloc[:cut], udf.iloc[cut:])
                per_account[u.username] = {
                    "n_posts": len(udf),
                    "reach_err_pct": m_acc["reach"]["typical_error_pct"],
                    "saves_err_pct": m_acc["saves"]["typical_error_pct"],
                    "shares_err_pct": m_acc["shares"]["typical_error_pct"],
                }

        summary = {
            "chronological_80_20_split": {
                "n_train": len(chrono_train),
                "n_test": len(chrono_test),
                "metrics": chrono_metrics,
            },
            "cross_dataset_validation": {
                "n_train": len(ds_train),
                "n_test": len(ds_val),
                "metrics": cross_metrics,
            },
            "per_account_summary": per_account,
        }

        with open(RESULTS_DIR / "predictor_metrics.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        # Chart 1: Error Comparison (Baseline vs Chronological vs Cross-Dataset)
        fig, ax = plt.subplots(figsize=(9, 5))
        x = np.arange(len(METRICS))
        w = 0.26
        b_base = ax.bar(x - w, [chrono_metrics[m]["baseline_error_pct"] for m in METRICS], width=w, label="Usual-Post Baseline", color="#94a3b8")
        b_chr = ax.bar(x, [chrono_metrics[m]["typical_error_pct"] for m in METRICS], width=w, label="GBDT (Chronological 80/20)", color="#2563eb")
        b_crs = ax.bar(x + w, [cross_metrics[m]["typical_error_pct"] for m in METRICS], width=w, label="GBDT (Cross-Dataset Validation)", color="#10b981")

        ax.set_xticks(x)
        ax.set_xticklabels([m.capitalize() for m in METRICS])
        ax.set_ylabel("Typical Multiplicative Error (±%)")
        ax.set_title("Performance Predictor Error Across Synthetic Posts")
        ax.legend()
        for bars in (b_base, b_chr, b_crs):
            for b in bars:
                h = b.get_height()
                ax.text(b.get_x() + b.get_width() / 2, h + 0.8, f"±{h:.0f}%", ha="center", fontsize=8.5)
        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "predictor_error_comparison.png", dpi=200)
        plt.close(fig)

        # Chart 2: Predicted vs Actual Lift Scatter
        fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.3))
        for ax, m in zip(axes, METRICS):
            act, pred = scatter[m]
            ax.scatter(act, pred, alpha=0.35, s=14, color="#2563eb", edgecolors="none")
            hi = min(float(np.percentile(act, 98)), 4.0)
            ax.plot([0.2, hi], [0.2, hi], "--", color="#ef4444", linewidth=1.2, label="Ideal (y = x)")
            ax.set_xlim(0.2, hi)
            ax.set_ylim(0.2, hi)
            ax.set_xlabel("Actual Lift (x usual)")
            ax.set_ylabel("Predicted Lift (x usual)")
            ax.set_title(f"{m.capitalize()} (Log-R² = {chrono_metrics[m]['r2_log_lift']:.2f})")
            ax.legend(fontsize=8)
        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "predictor_predicted_vs_actual.png", dpi=200)
        plt.close(fig)

        # Chart 3: Top 12 Feature Importances
        mean_imp = pd.DataFrame(importances).mean(axis=1).sort_values(ascending=True).tail(12)
        fig, ax = plt.subplots(figsize=(8.5, 5))
        ax.barh(mean_imp.index, mean_imp.values * 100, color="#0d9488", height=0.65)
        ax.set_xlabel("Mean Feature Importance (%)")
        ax.set_title("Top 12 Features Driving Performance Lift Predictions")
        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "predictor_feature_importance.png", dpi=200)
        plt.close(fig)

        db.session.remove()

    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_evaluation()