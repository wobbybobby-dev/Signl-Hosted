"""Generate synthetic Instagram-export CSVs (26-column schema) and load them into an
in-memory database for model evaluation. Does NOT touch the production database.

Run from backend/:
    python -m evaluation.generate_synthetic_data
"""
import json
import math
import random
import re
import string
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from signl.app import create_app
from signl.content import classify_posts
from signl.instagram import parse_hashtags
from signl.models import AccountSnapshot, Post, User, db

EVAL_DIR = Path(__file__).resolve().parent
RAW_DIR = EVAL_DIR / "raw_datasets"
OUT_DIR = EVAL_DIR / "synthetic_data"

DOT_SPACER_RE = re.compile(r"(?:\n\s*\.\s*){2,}")

# ------------------------------------------------------------------ 1. CSV Generator

TOPICS = [
    ("Diwali fit check <3", ["ethnic", "diwali", "india", "ootd", "saree", "festive"]),
    ("Outfit of the day", ["saree", "fashion", "ootd", "jewels", "makeup", "dress", "india"]),
    ("Spooky season is here 🫶🏻", ["halloween", "makeup", "transition", "party", "inspo"]),
    ("Exam season mood 🫶🏻", ["college", "hostel", "students", "relatable", "funny", "vlog"]),
    ("Navratri fit check!!", ["navratri", "garba", "dandiya", "ootd", "ethnic", "india"]),
    ("Food tries pt. 2 :P", ["foodie", "food", "bhubaneswar", "cafe", "recipe", "india"]),
    ("Dussehra vibes", ["durgapuja", "dussehra", "festival", "odisha", "saree", "india"]),
    ("Exhibition '26", ["art", "exhibition", "bhubaneswar", "weekend", "aesthetic", "india"]),
    ("Wait for it :P", ["funny", "relatable", "comedy", "meme", "memes"]),
    ("Fresher vs senior 🥀", ["college", "hostel", "relatable", "funny", "campus"]),
    ("Behind the scenes of today's shoot", ["bts", "behindthescenes", "creator", "reels", "studio"]),
    ("How to style one kurta in 3 steps", ["tutorial", "howtostyle", "kurta", "fashiontips", "ootd"]),
    ("5 cafes in Bhubaneswar you need to try", ["top5", "bhubaneswar", "cafe", "foodie", "guide"]),
    ("POV: you said it would take 10 minutes", ["pov", "relatable", "funny", "college", "comedy"]),
]
GENERIC_POOL = ["reels", "viral", "trending", "explore", "explorepage", "fyp", "fypシ", "fypage", "foryoupage", "trend", "insta", "hehe"]
HANDLES = ["@chai.n.chaos", "@the_aarav_diaries", "@kriti_kollab", "@tanvi.tries", "@pixel_pari", "@riya.reels", "@dev.dazzle", "@nilu_notes", "@pinboard_priya", "@ananya.archive"]
CR_HANDLES = ["@reel.rani", "@vibes.by.veda", "@kriti_kollab", "@pinboard_priya", "@ananya.archive"]
MISSING_MSG_LONG = (
    "reach: The media was posted before the most recent time that the user's account was converted to a business account from; "
    "saved: The media was posted before the most recent time that the user's account was converted to a business account from; "
    "shares: The media was posted before the most recent time that the user's account was converted to a business account fro; "
    "views: The media was posted before the most recent time that the user's account was converted to a business account from; "
    "total_interactions: The media was posted before the most recent time that the user's account was converted to a business; "
    "ig_reels_avg_watch_time: The media was posted before the most recent time that the user's account was converted to a bus; "
    "ig_reels_video_view_total_time: The media was posted before the most recent time that the user's account was converted t"
)


def _time_block(hour):
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 16:
        return "afternoon"
    if 16 <= hour < 19:
        return "evening"
    if 19 <= hour < 23:
        return "night"
    return "late"


def generate_synthetic_csv_batch(
    out_dir=RAW_DIR,
    specs=(
        ("synthetic_batch_1.csv", 200, 101),
        ("synthetic_batch_2.csv", 500, 102),
        ("synthetic_batch_3.csv", 500, 103),
        ("synthetic_batch_4.csv", 1500, 104),
    ),
):
    """Generate synthetic CSV files matching the exact 26-column schema of synthetic_datas_1..9."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    end_dt = datetime(2026, 11, 15, 22, 0, tzinfo=timezone.utc)
    fetched_str = datetime(2026, 11, 17, 0, 0, tzinfo=timezone.utc).isoformat()

    created = []
    for filename, n_rows, seed in specs:
        rng = random.Random(seed)
        np_rng = np.random.default_rng(seed)
        rows = []
        base_reach = rng.uniform(1800, 3400)

        for i in range(n_rows):
            media_id = rng.randint(10_000_000_000_000_000, 18_999_999_999_999_999)
            is_reel = rng.random() < 0.76
            media_type = "VIDEO" if is_reel else "CAROUSEL_ALBUM"
            product_type = "REELS" if is_reel else "FEED"

            title, niche_tags = rng.choice(TOPICS)
            chosen_tags = rng.sample(niche_tags, k=min(len(niche_tags), rng.randint(2, 4))) + rng.sample(
                GENERIC_POOL, k=rng.randint(3, 9)
            )
            random.shuffle(chosen_tags)

            lines = [title]
            if rng.random() < 0.65:
                lines.extend(["."] * rng.randint(2, 5))
                lines.append(rng.choice(HANDLES))
            if rng.random() < 0.55:
                lines.append(f"CR: {rng.choice(CR_HANDLES)}")
            if rng.random() < 0.5:
                lines.extend(["."] * rng.randint(1, 3))
                kw = rng.sample(niche_tags + ["explore", "trending", "India"], k=min(6, len(niche_tags) + 2))
                lines.append(", ".join(kw))
            lines.append("")
            lines.append(" ".join(f"#{t}" for t in chosen_tags))
            caption = "\n".join(lines)
            hashtags_sorted = " ".join(f"#{t}" for t in sorted(set(chosen_tags)))

            posted_dt = end_dt - timedelta(minutes=rng.randint(30, 120 * 24 * 60))
            posted_str = posted_dt.strftime("%Y-%m-%dT%H:%M:%S+0000")
            code = "".join(rng.choices(string.ascii_letters + string.digits + "_-", k=11))
            permalink = f"https://www.instagram.com/{'reel' if is_reel else 'p'}/{code}/"

            # Realistic time-of-day & format signal
            hour = posted_dt.hour
            slot_mult = 1.35 if (posted_dt.weekday() in (4, 5, 6) and 15 <= hour <= 20) else 0.92
            fmt_mult = 1.25 if is_reel else 0.75
            noise = float(np.exp(np_rng.normal(0.0, 0.35)))

            likes = int(max(15, round((base_reach * 0.065) * slot_mult * noise)))
            comments = int(max(1, round(likes * rng.uniform(0.03, 0.14))))

            # ~9% pre-business-conversion rows with NaN insights (matching your datasets)
            is_missing = rng.random() < 0.09
            if is_missing:
                reach = saved = shares = views = total_inter = avg_wt = tot_wt = np.nan
                missing_val = MISSING_MSG_LONG
                interactions = float(likes + comments)
                er = np.nan
            else:
                reach = float(max(120, round(base_reach * slot_mult * fmt_mult * noise)))
                saved = float(max(0, round(reach * rng.uniform(0.002, 0.015) * (1.4 if not is_reel else 1.0))))
                shares = float(max(0, round(reach * rng.uniform(0.002, 0.035) * (1.3 if is_reel else 0.8))))
                views = float(max(reach, round(reach * rng.uniform(1.15, 1.9))))
                interactions = float(likes + comments + saved + shares)
                total_inter = float(interactions + rng.randint(0, 6))
                avg_wt = float(rng.randint(3600, 11000)) if is_reel else np.nan
                tot_wt = float(round(views * avg_wt)) if is_reel else np.nan
                missing_val = np.nan
                er = float(interactions / reach)

            rows.append({
                "ig_media_id": media_id,
                "ig_user_id": 17841400000000001,
                "media_type": media_type,
                "product_type": product_type,
                "caption": caption,
                "hashtags": hashtags_sorted,
                "posted_at_utc": posted_str,
                "permalink": permalink,
                "likes": likes,
                "comments": comments,
                "data_source": "synthetic",
                "reach": reach,
                "saved": saved,
                "shares": shares,
                "views": views,
                "total_interactions": total_inter,
                "avg_watch_time_ms": avg_wt,
                "total_watch_time_ms": tot_wt,
                "fetched_at": fetched_str,
                "missing": missing_val,
                "data_source_m": "synthetic",
                "interactions": interactions,
                "er": er,
                "weekday": posted_dt.strftime("%A"),
                "block": _time_block(hour),
                "er_rel": np.nan,
            })

        df = pd.DataFrame(rows)
        med_er = df["er"].median()
        df["er_rel"] = df["er"] / med_er if pd.notna(med_er) and med_er > 0 else np.nan
        out_path = out_dir / filename
        df.to_csv(out_path, index=False)
        created.append(out_path)
        print(f"Generated {out_path.name}: {len(df)} rows ({int(df['reach'].notna().sum())} with valid insights)")

    return created


# ------------------------------------------------------------------ 2. Loader & Preprocessor

def find_csv_files():
    search_dirs = [RAW_DIR, EVAL_DIR, BACKEND_DIR]
    found = {}
    for d in search_dirs:
        if not d.exists():
            continue
        for p in sorted(d.glob("synthetic_*.csv")):
            found.setdefault(p.name, p)
    return [found[k] for k in sorted(found.keys())]


def clean_caption_text(caption):
    return DOT_SPACER_RE.sub("\n", str(caption or "")).strip()


def infer_niche(df):
    tags = " ".join(df["hashtags"].fillna("").str.lower())
    if any(k in tags for k in ("food", "foodie", "recipe", "cafe")):
        return "food"
    if any(k in tags for k in ("saree", "ootd", "fashion", "navratri", "diwali")):
        return "fashion"
    if any(k in tags for k in ("makeup", "skincare", "halloween")):
        return "beauty"
    if any(k in tags for k in ("college", "hostel", "exam", "study")):
        return "study"
    return "lifestyle"


def preprocess_csv_batch(csv_paths=None):
    csv_paths = csv_paths or find_csv_files()
    if not csv_paths:
        csv_paths = generate_synthetic_csv_batch()

    cleaned_frames, accounts_meta, file_reports = [], [], []

    for idx, path in enumerate(csv_paths, start=1):
        raw = pd.read_csv(path)
        df = raw.drop_duplicates(subset=["ig_media_id"]).copy()
        n_dedup = len(df)

        valid_mask = df["reach"].notna() & (pd.to_numeric(df["reach"], errors="coerce") > 0)
        df = df[valid_mask].copy()

        prod = df["product_type"].fillna("").str.upper()
        mtype = df["media_type"].fillna("IMAGE").str.upper()
        df["media_type_clean"] = np.where(prod == "REELS", "REELS", mtype)

        for col in ("likes", "comments", "saved", "shares", "reach", "views"):
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).round().astype(int)
        df["views"] = np.maximum(df["views"], df["reach"])

        df["timestamp_utc"] = pd.to_datetime(df["posted_at_utc"], utc=True).dt.tz_convert(None)
        df["caption_clean"] = df["caption"].apply(clean_caption_text)
        df["hashtags_clean"] = df.apply(
            lambda r: " ".join(parse_hashtags(f"{r['caption_clean']} {r.get('hashtags', '')}")),
            axis=1,
        )

        niche = infer_niche(df)
        est_followers = int(max(1500, round(df["reach"].median() * 2.8)))
        df["synthetic_user_idx"] = idx
        df["source_file"] = path.name

        cleaned_frames.append(df)
        accounts_meta.append({
            "user_idx": idx,
            "username": f"synthetic_creator_{idx}",
            "source_file": path.name,
            "niche": niche,
            "followers": est_followers,
            "n_posts": len(df),
            "split": "validation" if idx > max(1, int(len(csv_paths) * 0.75)) else "train",
        })
        file_reports.append({
            "file": path.name,
            "raw_rows": len(raw),
            "clean_rows": len(df),
            "dropped_pre_business_rows": n_dedup - len(df),
            "inferred_niche": niche,
        })

    all_clean = pd.concat(cleaned_frames, ignore_index=True)
    report = {
        "files_processed": len(csv_paths),
        "total_raw_rows": sum(r["raw_rows"] for r in file_reports),
        "total_clean_rows": len(all_clean),
        "per_file": file_reports,
    }
    return all_clean, accounts_meta, report


def _derive_daily_snapshots(user, user_posts_df):
    df = user_posts_df.sort_values("timestamp_utc")
    start_day = df["timestamp_utc"].min().date()
    end_day = df["timestamp_utc"].max().date()
    if (end_day - start_day).days + 1 < 30:
        start_day = end_day - timedelta(days=59)

    by_day = df.groupby(df["timestamp_utc"].dt.date)["reach"].sum().to_dict()
    rng = np.random.default_rng(user.id + 100)
    days = pd.date_range(start_day, end_day, freq="D").date
    base_growth = max(1.0, user.followers * 0.0015)

    daily_incs, daily_reach = [], []
    for d in days:
        post_reach = float(by_day.get(d, 0.0))
        inc = max(0.0, base_growth * (0.9 + 0.2 * (d.weekday() >= 5)) + post_reach * 0.005 + rng.normal(0, base_growth * 0.25))
        daily_incs.append(inc)
        daily_reach.append(int(user.followers * 0.06 + post_reach * 0.65))

    level = float(user.followers)
    levels = []
    for inc in reversed(daily_incs):
        levels.append(int(round(level)))
        level = max(100.0, level - inc)
    levels.reverse()

    return [
        AccountSnapshot(user_id=user.id, day=d, followers=lvl, reach=rch)
        for d, lvl, rch in zip(days, levels, daily_reach)
    ]


def populate_app_db(app):
    clean_df, accounts_meta, report = preprocess_csv_batch()
    db.drop_all()
    db.create_all()

    all_post_objs = []
    user_map = {}

    for meta in accounts_meta:
        u = User(
            username=meta["username"],
            display_name=f"Synthetic Creator {meta['user_idx']} ({meta['source_file']})",
            role="creator",
            niche=meta["niche"],
            categories=meta["niche"],
            followers=meta["followers"],
            following=320,
            media_count=meta["n_posts"],
            bio=f"Synthetic {meta['niche']} creator dataset from {meta['source_file']}.",
            is_demo=True,
            timezone="Asia/Kolkata",
        )
        db.session.add(u)
        db.session.flush()
        user_map[meta["user_idx"]] = (u, meta["split"])

        sub = clean_df[clean_df["synthetic_user_idx"] == meta["user_idx"]].sort_values("timestamp_utc")
        for _, r in sub.iterrows():
            p = Post(
                user_id=u.id,
                ig_media_id=f"{meta['user_idx']}_{r['ig_media_id']}",
                caption=r["caption_clean"],
                hashtags=r["hashtags_clean"],
                media_type=r["media_type_clean"],
                permalink=r.get("permalink"),
                timestamp=r["timestamp_utc"].to_pydatetime(),
                likes=int(r["likes"]),
                comments=int(r["comments"]),
                saves=int(r["saved"]),
                shares=int(r["shares"]),
                reach=int(r["reach"]),
                views=int(r["views"]),
            )
            db.session.add(p)
            all_post_objs.append(p)

        db.session.add_all(_derive_daily_snapshots(u, sub))

    db.session.flush()
    classify_posts(all_post_objs)
    db.session.commit()
    return clean_df, user_map, report


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Generate 4 fresh synthetic CSV files in raw_datasets/ if none exist yet
    if not find_csv_files():
        generate_synthetic_csv_batch()
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "DEMO_MODE": False})
    with app.app_context():
        clean_df, _, report = populate_app_db(app)
        clean_df.to_csv(OUT_DIR / "cleaned_synthetic_posts.csv", index=False)
        with open(OUT_DIR / "preprocessing_report.json", "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        db.session.remove()
    print(json.dumps(report, indent=2))