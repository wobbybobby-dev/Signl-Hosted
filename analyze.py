"""
Signl - first analysis of the extracted Instagram data.

Run (Colab):  !python analyze.py --db data/raw/project_sem7.db
Run (laptop): python analyze.py --db data/raw/signl.db

What it prints
  1. Data quality (how much data, how complete)
  2. When you actually post (so you know what the model can and cannot learn)
  3. Engagement by media type
  4. Posting-time blocks with shrinkage score and a confidence label
  5. Best weekday + time-block combinations
  6. Hashtag lift
  7. Top and bottom posts
Also saves data/processed/posts_with_er.csv
"""
import argparse
import os
import sqlite3

import pandas as pd

K = 5  # shrinkage strength: how hard small groups are pulled toward the average

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="data/raw/signl.db")
args = ap.parse_args()

con = sqlite3.connect(args.db)
posts = pd.read_sql("select * from posts", con)
met = pd.read_sql("select * from post_metrics", con)
df = posts.merge(met, on="ig_media_id", how="left", suffixes=("", "_m"))

for c in ["likes", "comments", "reach", "saved", "shares", "views", "total_interactions"]:
    df[c] = pd.to_numeric(df[c], errors="coerce")

# ---- engagement rate = (likes + comments + saves + shares) / reach
df["interactions"] = df[["likes", "comments", "saved", "shares"]].fillna(0).sum(axis=1)
df["er"] = df["interactions"] / df["reach"].where(df["reach"] > 0)

# ---- local time (IST) and blocks
t = pd.to_datetime(df["posted_at_utc"], utc=True, errors="coerce").dt.tz_convert("Asia/Kolkata")
df["local"] = t
df["weekday"] = t.dt.day_name()
df["block"] = pd.cut(t.dt.hour, [-1, 5, 11, 16, 20, 23],
                     labels=["night", "morning", "afternoon", "evening", "late"])

# ---- engagement relative to the same media type (so Reels vs carousels don't confuse timing)
type_mean = df.groupby("media_type")["er"].transform("mean")
df["er_rel"] = df["er"] / type_mean
ok = df.dropna(subset=["er_rel"]).copy()
overall = ok["er_rel"].mean()


def confidence(n, lift):
    if n < 3:
        return "not enough data"
    if n >= 8 and lift >= 0.15:
        return "High"
    if 4 <= n <= 7 or 0.05 <= lift < 0.15:
        return "Medium"
    return "Low"


def shrink_table(group_cols):
    g = ok.groupby(group_cols, observed=True)["er_rel"].agg(["mean", "count"]).reset_index()
    g["score"] = (g["count"] * g["mean"] + K * overall) / (g["count"] + K)
    g["lift_pct"] = (g["score"] / overall - 1) * 100
    g["confidence"] = [confidence(n, l / 100) for n, l in zip(g["count"], g["lift_pct"])]
    return g.sort_values("score", ascending=False)


pd.set_option("display.width", 200)
fmt = lambda d: d.to_string(index=False, float_format=lambda x: f"{x:.3f}")

print("=== 1. DATA QUALITY ===")
print("Posts:", len(df), "| with reach > 0:", int((df["reach"] > 0).sum()),
      "| missing saves:", int(df["saved"].isna().sum()), "| missing shares:", int(df["shares"].isna().sum()))
print("Date range (IST):", df["local"].min().date(), "to", df["local"].max().date())
weeks = max((df["local"].max() - df["local"].min()).days / 7, 1)
print("Average posts per week:", round(len(df) / weeks, 1))

print("\n=== 2. WHEN YOU POST (counts) ===")
print(df["block"].value_counts().reindex(["night", "morning", "afternoon", "evening", "late"]).to_string())
print("Hour of day (IST), counts:")
print(df["local"].dt.hour.value_counts().sort_index().to_string())
print("Weekday counts:")
print(df["weekday"].value_counts().to_string())

print("\n=== 3. ENGAGEMENT BY MEDIA TYPE (raw engagement rate) ===")
print(fmt(df.groupby("media_type")["er"].agg(["count", "mean", "median"]).reset_index()))

print("\n=== 4. TIME BLOCKS (engagement relative to own media type, shrunk) ===")
print(fmt(shrink_table(["block"])[["block", "count", "mean", "score", "lift_pct", "confidence"]]))

print("\n=== 5. BEST WEEKDAY + BLOCK (needs 3+ posts) ===")
wb = shrink_table(["weekday", "block"])
print(fmt(wb[wb["count"] >= 3][["weekday", "block", "count", "score", "lift_pct", "confidence"]].head(8)))

print("\n=== 6. HASHTAGS (used in 3+ posts) ===")
rows = []
for _, r in ok.iterrows():
    for tag in str(r["hashtags"] or "").split():
        rows.append((tag, r["er_rel"]))
if rows:
    h = pd.DataFrame(rows, columns=["tag", "er_rel"]).groupby("tag")["er_rel"].agg(["count", "mean"]).reset_index()
    h = h[h["count"] >= 3]
    h["lift_pct"] = (h["mean"] / overall - 1) * 100
    print(fmt(h.sort_values("lift_pct", ascending=False).head(10)) if len(h) else "No hashtag used in 3+ posts.")
else:
    print("No hashtags found in captions.")

print("\n=== 7. TOP AND BOTTOM POSTS BY ENGAGEMENT RATE ===")
cols = ["local", "media_type", "reach", "likes", "comments", "saved", "shares", "er"]
print("Top 5:\n" + fmt(ok.sort_values("er", ascending=False)[cols].head(5)))
print("Bottom 5:\n" + fmt(ok.sort_values("er")[cols].head(5)))

os.makedirs("data/processed", exist_ok=True)
df.drop(columns=["local"]).to_csv("data/processed/posts_with_er.csv", index=False)
print("\nSaved data/processed/posts_with_er.csv")
print("Reminder: small groups are noisy. Treat labels as indicative, not proof.")
