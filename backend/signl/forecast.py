"""Follower and reach forecasting (next 30 days).

Data: one row per account per day (AccountSnapshot), filled from Instagram's account
insights (follower_count = new followers per day, reach per day; Instagram returns the
last 30 days) and from the daily job, so history grows over time.

Three models compete on the same series and the winner is picked by backtest:
  naive     mean of the last 14 daily changes (the baseline to beat)
  trend     ridge regression on time + day-of-week + recent posting activity
  lstm      a small LSTM neural network on 14-day windows (needs PyTorch)

Backtest: hide the last 7 days, train on the rest, compare each model's error on the
hidden week. The winner is retrained on everything and forecasts 30 days ahead with an
uncertainty band from its backtest errors.
"""
import math
from datetime import date, timedelta

import numpy as np
from sklearn.linear_model import Ridge

HOLDOUT = 7
HORIZON = 30
WINDOW = 14
_cache = {}


def torch_available():
    import importlib.util
    return importlib.util.find_spec("torch") is not None


# ------------------------------------------------------------------ models (each forecasts daily CHANGES)

def naive_model(inc, days_ahead, _ctx=None):
    recent = inc[-WINDOW:] if len(inc) >= WINDOW else inc
    return np.full(days_ahead, float(np.mean(recent)) if len(recent) else 0.0)


def _trend_features(n_start, n, start_dow, activity):
    t = np.arange(n_start, n_start + n)
    X = np.zeros((n, 9))
    X[:, 0] = t / 100.0
    for i in range(n):
        X[i, 1 + (start_dow + i) % 7] = 1.0
    X[:, 8] = activity
    return X


def trend_model(inc, days_ahead, ctx):
    n = len(inc)
    act = ctx["activity"]
    X = _trend_features(0, n, ctx["start_dow"], act[:n])
    m = Ridge(alpha=1.0).fit(X, inc)
    future_act = np.full(days_ahead, float(np.mean(act[max(0, n - 28):n])) if n else 0.0)
    Xf = _trend_features(n, days_ahead, ctx["start_dow"], future_act)
    return m.predict(Xf)


def lstm_model(inc, days_ahead, _ctx=None, epochs=250, seed=7):
    import torch
    from torch import nn

    torch.manual_seed(seed)
    x = np.asarray(inc, dtype=np.float32)
    mu, sd = float(x.mean()), float(x.std() or 1.0)
    z = (x - mu) / sd
    if len(z) <= WINDOW + 5:
        raise ValueError("Series too short for the LSTM")
    xs = np.stack([z[i:i + WINDOW] for i in range(len(z) - WINDOW)])[:, :, None]
    ys = z[WINDOW:][:, None]

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.lstm = nn.LSTM(1, 16, batch_first=True)
            self.head = nn.Linear(16, 1)

        def forward(self, s):
            out, _ = self.lstm(s)
            return self.head(out[:, -1])

    net = Net()
    opt = torch.optim.Adam(net.parameters(), lr=0.01)
    X, Y = torch.tensor(xs), torch.tensor(ys)
    for _ in range(epochs):
        opt.zero_grad()
        loss = nn.functional.mse_loss(net(X), Y)
        loss.backward()
        opt.step()
    window = list(z[-WINDOW:])
    preds = []
    with torch.no_grad():
        for _ in range(days_ahead):
            p = float(net(torch.tensor(np.array(window[-WINDOW:], dtype=np.float32)[None, :, None]))[0, 0])
            preds.append(p)
            window.append(p)
    return np.array(preds) * sd + mu


MODELS = {"naive": naive_model, "trend": trend_model, "lstm": lstm_model}
LABELS = {"naive": "Recent average (baseline)", "trend": "Trend + weekly pattern (ridge regression)",
          "lstm": "LSTM neural network"}


# ------------------------------------------------------------------ pipeline

def _series(rows, field):
    """rows: list of (date, value) sorted by date, possibly with gaps -> daily values, gaps filled."""
    if not rows:
        return [], []
    d0, d1 = rows[0][0], rows[-1][0]
    by = dict(rows)
    days, vals, last = [], [], rows[0][1]
    d = d0
    while d <= d1:
        v = by.get(d)
        last = v if v is not None else last
        days.append(d)
        vals.append(last)
        d += timedelta(days=1)
    return days, vals


def forecast_series(days, values, activity, kind="level"):
    """kind='level' (followers: forecast changes, then add up) or 'flow' (daily reach)."""
    vals = np.asarray(values, dtype=float)
    inc = np.diff(vals) if kind == "level" else vals.copy()
    act = np.asarray(activity, dtype=float)
    act = act[1:] if kind == "level" else act
    if len(inc) < WINDOW + HOLDOUT + 5:
        return None
    ctx = {"start_dow": (days[1] if kind == "level" else days[0]).weekday(), "activity": act}
    names = ["naive", "trend"] + (["lstm"] if torch_available() else [])

    # backtest on the last week
    train, test = inc[:-HOLDOUT], inc[-HOLDOUT:]
    errors, residuals = {}, {}
    for name in names:
        try:
            pred = MODELS[name](train, HOLDOUT, {**ctx, "activity": act[:len(train)]})
        except Exception:
            continue
        if kind == "level":
            err = np.abs(np.cumsum(pred) - np.cumsum(test))  # error on the follower count itself
        else:
            err = np.abs(pred - test)
        errors[name] = float(err.mean())
        residuals[name] = pred - test
    if not errors:
        return None
    best = min(errors, key=errors.get)
    pred = MODELS[best](inc, HORIZON, ctx)
    sd = float(np.std(residuals[best])) or 1.0
    start = days[-1]
    out = []
    level = vals[-1]
    for h in range(1, HORIZON + 1):
        step = float(pred[h - 1])
        if kind == "level":
            level += step
            centre = level
            band = 1.64 * sd * math.sqrt(h)
        else:
            centre = max(0.0, step)
            band = 1.64 * sd
        out.append({"date": (start + timedelta(days=h)).isoformat(), "value": round(centre),
                    "low": round(max(0.0, centre - band)), "high": round(centre + band)})
    return {"winner": best, "winner_label": LABELS[best], "backtest_mae": {k: round(v, 1) for k, v in errors.items()},
            "beats_baseline": best != "naive", "forecast": out,
            "history": [{"date": d.isoformat(), "value": round(float(v))} for d, v in zip(days, values)]}


def account_forecast(user, snapshots, posts_per_day):
    """snapshots: AccountSnapshot rows. posts_per_day: {date: count} for the activity feature."""
    key = (user.id, len(snapshots), snapshots[-1].day.isoformat() if snapshots else None, torch_available())
    if key in _cache:
        return _cache[key]
    rows_f = [(s.day, s.followers) for s in snapshots if s.followers is not None]
    rows_r = [(s.day, s.reach) for s in snapshots if s.reach is not None]
    res = {"available": False, "lstm_available": torch_available()}
    days, vals = _series(rows_f, "followers")
    if days:
        act = [posts_per_day.get(d, 0) for d in days]
        f = forecast_series(days, vals, act, "level")
        if f:
            last = f["history"][-1]["value"]
            res.update({"available": True, "followers": f, "followers_now": last,
                        "followers_30d": f["forecast"][-1]["value"], "change": f["forecast"][-1]["value"] - last,
                        "days_of_history": len(days)})
    rdays, rvals = _series(rows_r, "reach")
    if rdays:
        act = [posts_per_day.get(d, 0) for d in rdays]
        r = forecast_series(rdays, rvals, act, "flow")
        if r:
            res["reach"] = r
            res["reach_next_30d"] = int(sum(x["value"] for x in r["forecast"]))
            res["reach_last_30d"] = int(sum(rvals[-30:]))
    if not res["available"]:
        res["message"] = ("Not enough daily history yet. Signl needs about 4 weeks of daily follower counts; "
                          "the daily sync collects them (Instagram itself only shares the last 30 days).")
    if len(_cache) > 200:
        _cache.clear()
    _cache[key] = res
    return res


def today():
    return date.today()
