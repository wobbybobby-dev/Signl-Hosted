"""Demo data: fictional creators and brands with realistic, learnable patterns.

Each account has hidden 'truths': best time windows, which formats and content types
lift which metric, that save prompts lift saves, which tags help, and one rising tag.
The models should rediscover them, so the demo doubles as a sanity check
(`python -m signl.ml_eval` measures how well they do).
"""
import json
import math
import random
from datetime import timedelta

from .content import classify_posts
from .instagram import parse_hashtags
from .models import (AccountSnapshot, ActionLog, Application, Audience, Feedback, Memory, PlanItem, Post, PostSnapshot,
                     RecSnapshot, Trend, User, db, utcnow)

IST_OFFSET = timedelta(hours=5, minutes=30)

NICHES = {
    "music": {
        "tags": ["livemusic", "openmic", "indieodisha", "campusgigs", "bhubaneswar", "originalmusic", "acousticcover", "bandlife", "singersongwriter", "gignight"],
        "topics": ["open mic night", "Friday's gig", "our new single", "the campus fest set", "an acoustic cover", "the band's first EP",
                   "Sunday jam session", "the unplugged set", "our cover of an old classic", "the Bhubaneswar show"],
        "rising": "winterjams",
    },
    "food": {
        "tags": ["homecooking", "indianfood", "recipeoftheday", "foodie", "streetfood", "desikhana", "easyrecipes", "mealprep", "breakfastideas", "healthyeating"],
        "topics": ["10-minute poha", "street-style pav bhaji", "paneer tikka in an air fryer", "mom's rajma chawal", "a week of tiffin ideas",
                   "masala chai", "leftover roti wraps", "high-protein dal", "Kolkata kathi rolls", "no-bake mango dessert"],
        "rising": "winterrecipes",
    },
    "fitness": {
        "tags": ["fitness", "homeworkout", "gymmotivation", "protein", "fitindia", "legday", "mobility", "runningcommunity", "strengthtraining", "workoutroutine"],
        "topics": ["a 20-minute home workout", "squat depth", "my first 10k", "desk-job mobility", "pull-up progression",
                   "a high-protein vegetarian day", "rest days", "kettlebell basics", "core training", "gym anxiety"],
        "rising": "winterarc",
    },
    "tech": {
        "tags": ["tech", "coding", "developer", "aitools", "gadgets", "programming", "setupwars", "productivity", "webdev", "python"],
        "topics": ["my VS Code setup", "AI tools for students", "a portfolio site", "a budget mechanical keyboard", "learning DSA",
                   "Python automation", "my desk setup", "free APIs for side projects", "Git mistakes", "coding on a phone"],
        "rising": "aiagents",
    },
    "fashion": {
        "tags": ["ootd", "streetstyle", "thrifted", "fashionreels", "indianwear", "minimalstyle", "styletips", "sustainablefashion", "kurtastyle", "capsulewardrobe"],
        "topics": ["one kurta styled five ways", "a thrift haul under ₹1000", "college fits", "oversized shirts", "a capsule wardrobe",
                   "festive looks on a budget", "sneakers with ethnic wear", "colour matching", "monsoon outfits", "accessories"],
        "rising": "winterfashion",
    },
    "travel": {
        "tags": ["travelgram", "himalayas", "backpacking", "budgettravel", "incredibleindia", "roadtrip", "travelreels", "hiddengems", "mountains", "solotravel"],
        "topics": ["Spiti on a budget", "a weekend in Puri", "my first solo trip", "cafés in Gangtok", "train journeys",
                   "packing light", "Meghalaya's root bridges", "hostels vs homestays", "a Ladakh road trip", "sunrise at Tiger Hill"],
        "rising": "wintertrek",
    },
    "gaming": {
        "tags": ["gaming", "valorant", "bgmi", "pcgaming", "streamer", "gamingsetup", "esports", "clips", "gamingcommunity", "fps"],
        "topics": ["a 1v4 clutch", "a budget gaming PC", "crosshair settings", "the ranked grind", "my streaming setup",
                   "solo queue agents", "controller vs keyboard", "this week's fails", "aim training", "the new season"],
        "rising": "newseason",
    },
    "beauty": {
        "tags": ["skincare", "makeup", "glowup", "skincareroutine", "grwm", "beautytips", "nailart", "haircare", "sunscreen", "affordablebeauty"],
        "topics": ["my night routine", "sunscreen for oily skin", "drugstore makeup", "frizz-free hair", "college GRWM",
                   "skincare mistakes", "five-minute festive makeup", "budget nail art", "under-eye care", "products I'd skip"],
        "rising": "winterskincare",
    },
    "study": {
        "tags": ["studygram", "studymotivation", "engineering", "notes", "placements", "productivity", "exams", "codinglife", "studytips", "collegelife"],
        "topics": ["revision notes", "placement prep", "the pomodoro method", "exam week", "my DSA sheet",
                   "a focus desk setup", "end-sems", "fresher resumes", "note-taking apps", "a study session"],
        "rising": "endsems",
    },
}
GENERIC = ["explore", "viral", "instagood", "trending", "reels"]

TEMPLATES = {
    "behind_the_scenes": ["Behind the scenes of {t}", "BTS from {t} 🎬", "The part nobody sees: {t}", "Prep day for {t}, unfiltered",
                          "What actually happens before {t}", "Getting ready for {t}, the messy version"],
    "tutorial": ["How to nail {t} in 3 steps", "Quick guide: {t}", "Try this for {t}", "Step by step: {t}",
                 "Doing {t} the easy way", "The trick that fixed {t} for me"],
    "list": ["5 things about {t} you need", "Top picks: {t}", "Swipe through: {t}, ranked", "{t}: the full line-up",
             "3 reasons {t} works", "Everything you need for {t}, in one place"],
    "announcement": ["{t} is back!", "Big news: {t}", "Mark your calendars, {t}", "Coming soon: {t}",
                     "It's official, {t}", "Finally saying it out loud: {t}"],
    "showcase": ["Final result: {t}", "Here it is, {t}", "Caught this moment: {t}", "{t}, start to finish",
                 "Still not over {t}", "This is what {t} looked like"],
    "story": ["A year ago I couldn't imagine {t}", "Story time: {t}", "Honest post about {t}", "How {t} changed things for me",
              "I almost gave up before {t}", "Why {t} means so much to me"],
    "humor": ["POV: {t} goes wrong", "Me pretending {t} was planned", "{t}: expectations vs reality", "Nobody: ... me during {t}",
              "When {t} doesn't go to plan 😅", "Tell me you've done {t} without telling me"],
}
SAVE_PROMPTS = ["Save this for later 📌", "Save this for your next one.", "Bookmark this, you'll need it."]
SHARE_PROMPTS = ["Send this to a friend who needs it.", "Share with your gig buddy.", "Tag a friend who'd love this."]
COMMENT_PROMPTS = ["Tell me in the comments!", "Drop your favourite below 👇", "Let me know what you think."]
QUESTIONS = ["Who's coming?", "Which one is your favourite?", "Would you try this?", "What should I do next?"]
FILLERS = ["Took a few attempts but it's so worth it.", "Honestly didn't expect this.", "Full details in the slides.",
           "This one's been in my drafts forever.", ""]

# username, display, niche, followers, following, posts, bio, habitual hours, best (day, bucket) cells
CREATORS = [
    ("stagelight.sessions", "Stagelight Sessions", "music", 4200, 310, 86,
     "Indie band from Bhubaneswar. Open mics, campus gigs, original songs and acoustic covers.", [19, 20, 18, 16, 21], [(3, 6), (4, 6)]),
    ("spiceroute.kitchen", "Spice Route Kitchen", "food", 48000, 412, 80,
     "Home-style Indian recipes in under 30 minutes. Vegetarian-friendly, tiffin ideas, street food at home.", [8, 13, 19, 20], [(5, 4), (4, 6)]),
    ("tiffin.tales", "Tiffin Tales", "food", 12500, 520, 30, "Budget college meals, hostel cooking and quick snacks.", [12, 18, 22], [(2, 4)]),
    ("liftwith.meera", "Meera | Strength", "fitness", 31000, 280, 60,
     "Strength training for women. Home workouts, vegetarian protein, mobility.", [6, 7, 18, 19], [(0, 2), (2, 6)]),
    ("bytesized.dev", "bytesized.dev", "tech", 22000, 640, 65,
     "Coding tips, AI tools and desk setups for students and junior devs.", [11, 17, 21, 22], [(1, 7), (5, 3)]),
    ("thrift.and.thread", "Thrift & Thread", "fashion", 39000, 900, 50,
     "Thrifted and sustainable fashion, Indian wear styling, college fits.", [10, 16, 19], [(6, 5)]),
    ("offbeat.trails", "Offbeat Trails", "travel", 56000, 350, 45, "Budget backpacking across India's hills and hidden corners.", [7, 9, 18], [(4, 6)]),
    ("clutch.kid.plays", "Clutch Kid", "gaming", 27000, 210, 55, "Valorant and BGMI clips, settings, streaming setup.", [14, 21, 23], [(5, 7)]),
    ("dewdrop.skin", "Dewdrop Skin", "beauty", 18000, 760, 40, "Affordable skincare for Indian skin, honest reviews, GRWM.", [9, 19, 20], [(6, 3)]),
    ("raag.room", "Raag Room", "music", 6800, 420, 48,
     "Indie and fusion covers from Kolkata. Acoustic sessions, gig diaries and songwriting.", [18, 20, 21], [(4, 6), (5, 7)]),
    ("basement.beats", "Basement Beats", "music", 3100, 260, 40,
     "College band from Cuttack. Rehearsals, open mics and campus fest sets.", [17, 19, 22], [(3, 6)]),
    ("notes.by.aarav", "Aarav's Notes", "study", 2100, 180, 8, "Engineering student sharing notes, placement prep and study routines.", [20, 22], [(0, 7)]),
]
BRANDS = [
    ("kettleandcrumb", "Kettle & Crumb", "food", 9000, 120, 25,
     "Kettle & Crumb makes baked, healthy Indian snacks. We want creators who post easy home recipes, tiffin and snack ideas, "
     "and healthy eating content for young people.", [12, 18], [(5, 4)]),
    ("stride.labs", "Stride Labs", "fitness", 15000, 95, 20,
     "Stride Labs sells running and gym wear. Looking for creators doing strength training, running, home workouts and mobility, "
     "with an engaged community rather than a huge one.", [7, 19], [(1, 2)]),
    ("fretline.strings", "Fretline Strings", "music", 7000, 150, 15,
     "Fretline makes guitar strings and accessories. We want indie musicians who post live sets, acoustic covers, "
     "rehearsals and songwriting, especially at open mics and campus gigs.", [11, 19], [(4, 6)]),
    ("brewhouse.social", "Brewhouse Social", "food", 5200, 300, 18,
     "Café in Bhubaneswar with live music nights. Looking for local bands and singers for open mic and gig nights, "
     "plus food creators who post about cafés and snacks.", [18], [(5, 6)]),
]

CITIES = {
    "music": {"Bhubaneswar, Odisha": 34, "Cuttack, Odisha": 12, "Kolkata, West Bengal": 9, "Puri, Odisha": 6, "Bengaluru, Karnataka": 5},
    "default": {"Mumbai, Maharashtra": 18, "Delhi, Delhi": 15, "Bengaluru, Karnataka": 12, "Kolkata, West Bengal": 8, "Pune, Maharashtra": 6},
}

# metric multipliers: format -> (reach, saves, shares); content type -> (reach, saves, shares)
FORMAT_FX = {"REELS": (1.25, 0.95, 1.15), "CAROUSEL_ALBUM": (0.95, 1.3, 1.0), "IMAGE": (0.85, 0.85, 0.85)}
TYPE_FX = {
    "behind_the_scenes": (1.05, 1.0, 1.35), "tutorial": (1.0, 1.4, 1.1), "list": (1.0, 1.35, 1.05),
    "announcement": (1.1, 0.8, 1.2), "showcase": (1.0, 0.95, 1.0), "story": (0.95, 0.9, 1.1), "humor": (1.15, 0.8, 1.3),
}


def _caption(rng, ctype, topic, tags):
    first = rng.choice(TEMPLATES[ctype]).format(t=topic)
    first = first[0].upper() + first[1:]
    hooks = set()
    parts = [first]
    if rng.random() < 0.3:
        parts.append(rng.choice(QUESTIONS))
        hooks.add("question")
    f = rng.choice(FILLERS)
    if f:
        parts.append(f)
    r = rng.random()
    if r < 0.3:
        parts.append(rng.choice(SAVE_PROMPTS))
        hooks.add("save_prompt")
    elif r < 0.5:
        parts.append(rng.choice(SHARE_PROMPTS))
        hooks.add("share_prompt")
    elif r < 0.7:
        parts.append(rng.choice(COMMENT_PROMPTS))
    return " ".join(parts) + "\n\n" + " ".join("#" + t for t in tags), hooks


def _make_posts(rng, user, niche, n_posts, hours, best_cells, now, start_id):
    info = NICHES[niche]
    tag_effect = {t: rng.uniform(0.75, 1.45) for t in info["tags"]}
    for g in GENERIC:
        tag_effect[g] = rng.uniform(0.7, 0.85)
    tag_effect[info["rising"]] = 1.5
    if niche == "music":
        tag_effect.update({"livemusic": 1.45, "openmic": 1.15})
    best_buckets = {b for _, b in best_cells}
    types = list(TEMPLATES)
    type_weights = [rng.uniform(0.5, 1.5) for _ in types]
    reach_rate = rng.uniform(0.25, 0.45)
    span_days = 200 if n_posts > 15 else 40
    posts, truth = [], {}
    for i in range(n_posts):
        days_ago = span_days * (1 - i / n_posts) + rng.uniform(-1, 1)
        recent = days_ago <= 14
        hour = rng.choice(hours) if rng.random() < 0.7 else rng.randint(0, 23)
        local = (now - timedelta(days=days_ago)).replace(hour=hour, minute=rng.choice([0, 15, 30, 45]), second=0, microsecond=0)
        ts_utc = local - IST_OFFSET
        if ts_utc > now - IST_OFFSET - timedelta(hours=1):
            ts_utc -= timedelta(days=1)
        media = rng.choices(["IMAGE", "REELS", "CAROUSEL_ALBUM"], weights=[2, 5, 3])[0]
        ctype = rng.choices(types, weights=type_weights)[0]
        k = rng.choice([2, 3, 4, 5, 5, 6, 8, 12])
        pool = info["tags"] + GENERIC
        tags = rng.sample(pool, k=min(k, len(pool)))
        if recent and rng.random() < 0.95:
            tags = [info["rising"]] + tags[:-1]
        caption, hooks = _caption(rng, ctype, rng.choice(info["topics"]), tags)

        dow = local.weekday()
        t = 1.0
        if (dow, hour // 3) in best_cells:
            t = 1.5
        elif (hour // 3) in best_buckets:
            t = 1.2
        elif hour < 6:
            t = 0.7
        t *= 1.05 if dow >= 5 else 1.0
        tg = max(0.5, 1 + 0.35 * sum(tag_effect.get(x, 1.0) - 1 for x in tags))
        tg *= 0.85 if len(tags) > 10 else 1.0
        fr, fs, fsh = FORMAT_FX[media]
        cr, cs, csh = TYPE_FX[ctype]
        q = 1.1 if "question" in hooks else 1.0
        noise = lambda: math.exp(rng.gauss(0, 0.18))  # noqa: E731

        growth = 0.7 + 0.6 * i / n_posts  # accounts grow over time
        reach = int(user.followers * reach_rate * growth * t * tg * fr * cr * q * noise() + rng.randint(20, 80))
        saves = int(reach * 0.022 * fs * cs * (1.45 if "save_prompt" in hooks else 1.0) * noise())
        shares = int(reach * 0.009 * fsh * csh * (1.35 if "share_prompt" in hooks else 1.0) * noise())
        likes = int(reach * 0.07 * noise())
        comments = int(likes * rng.uniform(0.03, 0.08) * (1.5 if "question" in hooks else 1))
        views = int(reach * (rng.uniform(2.2, 3.2) if media == "REELS" else rng.uniform(1.3, 1.8)))
        mid = f"demo_{start_id + i}"
        truth[mid] = ctype
        posts.append(Post(user_id=user.id, ig_media_id=mid, caption=caption, hashtags=" ".join(parse_hashtags(caption)),
                          media_type=media, timestamp=ts_utc, likes=likes, comments=comments, saves=saves, shares=shares,
                          reach=reach, views=views))
    return posts, truth


def _snapshots(rng, post):
    tau = rng.uniform(3, 6)
    follower_share = rng.uniform(0.55, 0.7)
    out = []
    for h in (1, 2, 3, 4, 6, 8, 12, 16, 20, 24, 36, 48):
        f = (1 - math.exp(-h / tau)) / (1 - math.exp(-48 / tau))
        reach = int(post.reach * f)
        out.append(PostSnapshot(post_id=post.id, hours=h, reach=reach, saves=int(post.saves * f), shares=int(post.shares * f),
                                views=int((post.views or 0) * f),
                                follower_reach=int(reach * (follower_share + (1 - follower_share) * (1 - f) * 0.3))))
    return out


def _audience(rng, user, hours):
    ages = {"13-17": 4, "18-24": 38, "25-34": 31, "35-44": 15, "45-54": 8, "55-64": 3, "65+": 1}
    ages = {k: int(v * rng.uniform(0.8, 1.2) * user.followers / 100) for k, v in ages.items()}
    w = rng.uniform(45, 62)
    gender = {"F": int(w * user.followers / 100), "M": int((96 - w) * user.followers / 100), "U": int(4 * user.followers / 100)}
    cities = {k: int(v * rng.uniform(0.85, 1.15) * user.followers / 100) for k, v in CITIES.get(user.niche, CITIES["default"]).items()}
    online = {h: int(user.followers * 0.04 * (1 + 2.5 * math.exp(-min(abs(h - p), 24 - abs(h - p)) ** 2 / 4)) * rng.uniform(0.9, 1.1))
              for h in range(24) for p in [max(hours, key=hours.count) if hours else 19]}
    return {"age": ages, "gender": gender, "city": cities, "online": online}


def _daily_history(rng, user, posts, now, days=120):
    """Daily followers + reach for the growth forecast: steady growth, a weekly rhythm,
    and jumps on days with strong posts (so posting activity really drives it)."""
    by_day = {}
    for p in posts:
        d = (p.timestamp + IST_OFFSET).date()
        by_day.setdefault(d, []).append(p)
    end = now.date()
    base = user.followers * rng.uniform(0.0012, 0.0025)
    weekly = [0.9, 0.95, 1.0, 1.05, 1.1, 1.25, 1.15]
    incs, reach = [], []
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        ps = by_day.get(d, [])
        boost = sum(p.reach for p in ps) * rng.uniform(0.004, 0.008)
        incs.append(max(0.0, base * weekly[d.weekday()] * (0.85 + 0.4 * i / days) + boost + rng.gauss(0, base * 0.35)))
        reach.append(int(user.followers * rng.uniform(0.05, 0.09) * weekly[d.weekday()] + sum(p.reach for p in ps) * 0.6))
    total = user.followers
    levels = []
    for inc in reversed(incs):
        levels.append(total)
        total -= inc
    levels.reverse()
    return [AccountSnapshot(user_id=user.id, day=end - timedelta(days=days - 1 - i), followers=int(round(levels[i])),
                            reach=reach[i]) for i in range(days)]


def seed(reset=True, seed_value=21, now=None):
    rng = random.Random(seed_value)
    now = now or (utcnow() + IST_OFFSET)  # 'now' in IST
    if reset:
        for model in (ActionLog, RecSnapshot, Trend, PostSnapshot, Audience, PlanItem, Feedback, Memory, Application, AccountSnapshot):
            model.query.delete()
        demo_ids = [u.id for u in User.query.filter_by(is_demo=True).all()]
        if demo_ids:
            Post.query.filter(Post.user_id.in_(demo_ids)).delete(synchronize_session=False)
        User.query.filter_by(is_demo=True).delete()
        db.session.commit()
    pid, truth, all_posts = 0, {}, []
    for role, rows in (("creator", CREATORS), ("brand", BRANDS)):
        for username, display, niche, followers, following, n_posts, bio, hours, best in rows:
            u = User(username=username, display_name=display, role=role, niche=niche, categories=niche, followers=followers,
                     following=following, media_count=n_posts, bio=bio, is_demo=True, timezone="Asia/Kolkata",
                     discoverable=(role == "creator"))
            db.session.add(u)
            db.session.flush()
            posts, t = _make_posts(rng, u, niche, n_posts, hours, set(best), now, pid)
            db.session.add_all(posts)
            truth.update(t)
            all_posts.extend(posts)
            pid += n_posts
            db.session.flush()
            for p in sorted(posts, key=lambda p: p.timestamp)[-12:]:
                db.session.add_all(_snapshots(rng, p))
            db.session.add(Audience(user_id=u.id, payload=json.dumps(_audience(rng, u, hours))))
            db.session.add_all(_daily_history(rng, u, posts, now))
    classify_posts(all_posts)
    db.session.add_all([
        Trend(tag="festivefits", niche="fashion", note="Added manually: lots of festive styling reels on Explore this week."),
        Trend(tag="dayinmylife", niche=None, note="Added manually: format trending across niches."),
        Trend(tag="campusfest", niche="music", note="Added manually: college fest season, lots of gig reels."),
    ])
    db.session.commit()
    _demo_memory()
    return {"creators": len(CREATORS), "brands": len(BRANDS), "posts": pid, "truth": truth}


def _demo_memory():
    """Give the main demo account a filled memory: one agent run, one voice correction,
    two skipped ideas and one brand application, so every screen has something to show."""
    from .agent import run_agent
    from .config import Config
    from .memory import remember

    u = User.query.filter_by(username="stagelight.sessions").first()
    if not u:
        return
    db.session.add_all([Feedback(user_id=u.id, kind="plan", key="humor:IMAGE", action="skip") for _ in range(2)])
    today = utcnow().date()
    db.session.add_all([
        PlanItem(user_id=u.id, title="Rehearsal BTS carousel", content_type="bts", media_type="CAROUSEL_ALBUM",
                 date=today + timedelta(days=2), day=(today + timedelta(days=2)).weekday(), hour=19),
        PlanItem(user_id=u.id, title="Acoustic cover Reel", content_type="showcase", media_type="VIDEO",
                 date=today + timedelta(days=6), day=(today + timedelta(days=6)).weekday(), hour=18),
    ])
    remember(u, "voice.always", "voice", ["#stagelightsessions"], "Always include: #stagelightsessions.", "You told Signl.",
             source="correction", force=True)
    brand = User.query.filter_by(username="brewhouse.social").first()
    if brand:
        db.session.add(Application(creator_id=u.id, brand_id=brand.id, note="We'd love to play your Friday live music night.",
                                   fit=71, status="accepted"))
    db.session.commit()
    run_agent(u, Config())


if __name__ == "__main__":
    from .app import create_app

    app = create_app()
    with app.app_context():
        r = seed()
        print({k: v for k, v in r.items() if k != "truth"})
