"""Evaluate the 30-day follower and reach forecasting models (Naive vs Ridge Trend vs LSTM).

Run from backend/:
    python -m evaluation.evaluate_forecast
"""
import json
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evaluation.generate_synthetic_data import populate_app_db
from signl.app import create_app
from signl.forecast import account_forecast, torch_available
from signl.models import AccountSnapshot, Post, User, db

RESULTS_DIR = Path(__file__).resolve().parent / "results"
IST_OFFSET = timedelta(hours=5, minutes=30)


def run_evaluation():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})

    with app.app_context():
        populate_app_db(app)

        follower_wins = Counter()
        reach_wins = Counter()
        beat_baseline = 0
        evaluated_accounts = 0
        maes_abs = {}
        maes_pct = {}
        sample_fc = None
        sample_user = None

        for u in User.query.order_by(User.id).all():
            snaps = AccountSnapshot.query.filter_by(user_id=u.id).order_by(AccountSnapshot.day).all()
            per_day = {}
            for p in Post.query.filter_by(user_id=u.id).all():
                d = (p.timestamp + IST_OFFSET).date()
                per_day[d] = per_day.get(d, 0) + 1

            fc = account_forecast(u, snaps, per_day)
            if not fc.get("available"):
                continue

            evaluated_accounts += 1
            follower_wins[fc["followers"]["winner"]] += 1
            beat_baseline += int(fc["followers"]["beats_baseline"])

            for model_name, mae_val in fc["followers"]["backtest_mae"].items():
                maes_abs.setdefault(model_name, []).append(mae_val)
                maes_pct.setdefault(model_name, []).append(mae_val / max(fc["followers_now"], 1) * 100)

            if "reach" in fc:
                reach_wins[fc["reach"]["winner"]] += 1

            if sample_fc is None:
                sample_fc = fc
                sample_user = u.username

        summary = {
            "torch_lstm_enabled": torch_available(),
            "accounts_evaluated": evaluated_accounts,
            "followers_beats_naive_count": beat_baseline,
            "followers_beats_naive_rate": round(beat_baseline / max(evaluated_accounts, 1), 4),
            "followers_winner_counts": dict(follower_wins),
            "reach_winner_counts": dict(reach_wins),
            "mean_7d_backtest_mae_followers": {
                k: round(float(np.mean(v)), 2) for k, v in maes_abs.items()
            },
            "mean_7d_backtest_error_pct_followers": {
                k: round(float(np.mean(v)), 3) for k, v in maes_pct.items()
            },
        }

        with open(RESULTS_DIR / "forecast_metrics.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        # Chart 1: Backtest Error (%) and Model Selection Wins
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6))

        models = list(maes_pct.keys())
        mean_errs = [np.mean(maes_pct[m]) for m in models]
        std_errs = [np.std(maes_pct[m]) for m in models]
        palette = {"naive": "#94a3b8", "trend": "#2563eb", "lstm": "#8b5cf6"}
        colors = [palette.get(m, "#3b82f6") for m in models]

        bars = ax1.bar([m.upper() for m in models], mean_errs, yerr=std_errs, capsize=4, color=colors, width=0.5)
        ax1.set_ylabel("Mean 7-Day Holdout Error (% of Followers)")
        ax1.set_title("Follower Forecast Backtest Error Across Accounts")
        for b, v in zip(bars, mean_errs):
            ax1.text(b.get_x() + b.get_width() / 2, v + 0.03, f"{v:.2f}%", ha="center", fontsize=9, fontweight="bold")

        all_models = sorted(set(follower_wins.keys()) | set(reach_wins.keys()) | set(models))
        x = np.arange(len(all_models))
        w = 0.35
        ax2.bar(x - w / 2, [follower_wins.get(m, 0) for m in all_models], width=w, label="Followers Forecast", color="#2563eb")
        ax2.bar(x + w / 2, [reach_wins.get(m, 0) for m in all_models], width=w, label="Daily Reach Forecast", color="#10b981")
        ax2.set_xticks(x)
        ax2.set_xticklabels([m.upper() for m in all_models])
        ax2.set_ylabel("Accounts Won (Lowest Backtest MAE)")
        ax2.set_title("Model Selection Winners by Backtest")
        ax2.legend()

        plt.tight_layout()
        fig.savefig(RESULTS_DIR / "forecast_model_comparison.png", dpi=200)
        plt.close(fig)

        # Chart 2: Sample 30-Day Follower Trajectory with Confidence Band
        if sample_fc and "followers" in sample_fc:
            f_data = sample_fc["followers"]
            hist = f_data["history"][-45:]
            fc_pts = f_data["forecast"]

            h_x = np.arange(-len(hist) + 1, 1)
            h_y = [p["value"] for p in hist]
            f_x = np.arange(1, len(fc_pts) + 1)
            f_y = [p["value"] for p in fc_pts]
            f_lo = [p["low"] for p in fc_pts]
            f_hi = [p["high"] for p in fc_pts]

            fig, ax = plt.subplots(figsize=(9.5, 4.5))
            ax.plot(h_x, h_y, color="#1e293b", linewidth=2, label="Historical Followers (Last 45d)")
            ax.plot(np.concatenate([[0], f_x]), np.concatenate([[h_y[-1]], f_y]), color="#2563eb", linewidth=2, linestyle="--",
                    label=f"30-Day Forecast ({f_data['winner'].upper()})")
            ax.fill_between(f_x, f_lo, f_hi, color="#93c5fd", alpha=0.35, label="90% Prediction Interval")
            ax.axvline(0, color="#64748b", linestyle=":", linewidth=1)
            ax.set_xlabel("Days Relative to Forecast Origin")
            ax.set_ylabel("Follower Count")
            ax.set_title(f"30-Day Follower Growth Forecast (@{sample_user})")
            ax.legend()
            plt.tight_layout()
            fig.savefig(RESULTS_DIR / "forecast_sample_trajectory.png", dpi=200)
            plt.close(fig)

        db.session.remove()

    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_evaluation()