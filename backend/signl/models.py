import json
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    display_name = db.Column(db.String(120))
    role = db.Column(db.String(10), nullable=False, default="creator")  # creator | brand
    niche = db.Column(db.String(40))
    categories = db.Column(db.String(200), default="")  # up to 3, comma separated; scope for personalisation
    portfolio_public = db.Column(db.Boolean, default=True)
    bio = db.Column(db.Text, default="")  # for brands: the default campaign brief
    followers = db.Column(db.Integer, default=0)
    following = db.Column(db.Integer, default=0)
    avatar_url = db.Column(db.Text)  # Instagram CDN url (expires); we keep a local copy, see media.py
    media_count = db.Column(db.Integer, default=0)
    timezone = db.Column(db.String(64), default="Asia/Kolkata")

    ig_user_id = db.Column(db.String(64), unique=True)
    access_token = db.Column(db.Text)
    token_expires_at = db.Column(db.DateTime)
    last_synced_at = db.Column(db.DateTime)

    is_demo = db.Column(db.Boolean, default=False)
    discoverable = db.Column(db.Boolean, default=True)  # creators opt in to brand search
    created_at = db.Column(db.DateTime, default=utcnow)

    posts = db.relationship("Post", backref="user", lazy=True, cascade="all, delete-orphan")

    @property
    def category_list(self):
        cats = [c.strip() for c in (self.categories or "").split(",") if c.strip()]
        return cats[:3] or ([self.niche] if self.niche else [])

    @property
    def is_connected(self):
        return bool(self.access_token)

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name or self.username,
            "role": self.role,
            "niche": self.niche,
            "categories": self.category_list,
            "portfolio_public": self.portfolio_public,
            "bio": self.bio,
            "followers": self.followers,
            "following": self.following,
            "avatar": f"/api/media/avatar/{self.id}" if self.avatar_url else None,
            "media_count": self.media_count,
            "timezone": self.timezone,
            "is_demo": self.is_demo,
            "connected": self.is_connected,
            "discoverable": self.discoverable,
            "last_synced_at": self.last_synced_at.isoformat() if self.last_synced_at else None,
        }


class Post(db.Model):
    __table_args__ = (db.UniqueConstraint("user_id", "ig_media_id"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    ig_media_id = db.Column(db.String(64), nullable=False)
    caption = db.Column(db.Text, default="")
    hashtags = db.Column(db.Text, default="")  # space separated, lowercase, no '#'
    media_type = db.Column(db.String(20), default="IMAGE")  # IMAGE | VIDEO | REELS | CAROUSEL_ALBUM
    permalink = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, nullable=False, index=True)  # naive UTC
    likes = db.Column(db.Integer, default=0)
    comments = db.Column(db.Integer, default=0)
    saves = db.Column(db.Integer, default=0)
    shares = db.Column(db.Integer, default=0)
    reach = db.Column(db.Integer)  # None when insights weren't fetched
    views = db.Column(db.Integer)
    content_type = db.Column(db.String(30))  # filled by the content classifier
    image_url = db.Column(db.Text)  # cover image (photo, carousel first image, or Reel thumbnail)
    hooks = db.Column(db.String(120), default="")  # e.g. "question save_prompt"

    @property
    def tag_list(self):
        return [t for t in (self.hashtags or "").split() if t]

    def to_dict(self):
        return {
            "id": self.id,
            "caption": self.caption,
            "hashtags": self.tag_list,
            "media_type": self.media_type,
            "permalink": self.permalink,
            "timestamp": self.timestamp.isoformat() + "Z",
            "likes": self.likes,
            "comments": self.comments,
            "saves": self.saves,
            "shares": self.shares,
            "reach": self.reach,
            "views": self.views,
            "content_type": self.content_type,
            "hooks": [h for h in (self.hooks or "").split() if h],
        }


class PostSnapshot(db.Model):
    """Insights are running totals, so we poll new posts hourly to draw the first-24h curve."""

    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("post.id"), nullable=False, index=True)
    hours = db.Column(db.Float, nullable=False)  # hours since the post went up
    reach = db.Column(db.Integer)
    saves = db.Column(db.Integer)
    shares = db.Column(db.Integer)
    views = db.Column(db.Integer)
    follower_reach = db.Column(db.Integer)  # reach from followers, when Instagram provides the breakdown


class Audience(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    fetched_at = db.Column(db.DateTime, default=utcnow)
    payload = db.Column(db.Text)  # {"age": {...}, "gender": {...}, "city": {...}, "online": {hour: count}}


class PlanItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    title = db.Column(db.String(200))
    content_type = db.Column(db.String(30))
    media_type = db.Column(db.String(20))
    day = db.Column(db.Integer)
    hour = db.Column(db.Integer)
    date = db.Column(db.Date)  # the calendar day it's planned for (local time)
    why = db.Column(db.Text)

    def to_dict(self):
        return {"id": self.id, "title": self.title, "content_type": self.content_type, "media_type": self.media_type,
                "day": self.day, "hour": self.hour, "date": self.date.isoformat() if self.date else None,
                "why": self.why, "created_at": self.created_at.isoformat() + "Z"}


class Feedback(db.Model):
    """Every Apply / Skip / Add to plan. The planner learns from these."""

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    kind = db.Column(db.String(30))  # plan | fix
    key = db.Column(db.String(80))  # e.g. "behind_the_scenes:REELS" or "save_prompt"
    action = db.Column(db.String(10))  # accept | skip


class ActionLog(db.Model):
    """What the agent did and why — shown to the user as the 'action log' (HCI transparency)."""

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    kind = db.Column(db.String(30))  # sync | adjust | evaluate | model | coldstart | token | error
    message = db.Column(db.Text)
    data = db.Column(db.Text, default="{}")

    def to_dict(self):
        return {
            "id": self.id,
            "created_at": self.created_at.isoformat() + "Z",
            "kind": self.kind,
            "message": self.message,
            "data": json.loads(self.data or "{}"),
        }


class RecSnapshot(db.Model):
    """Last recommendations, so the agent can explain what changed between runs."""

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    payload = db.Column(db.Text)


class Trend(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tag = db.Column(db.String(80), nullable=False)
    niche = db.Column(db.String(40))
    note = db.Column(db.Text, default="")
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "tag": self.tag,
            "niche": self.niche,
            "note": self.note,
            "source": "manual",
            "created_at": self.created_at.isoformat() + "Z",
        }


class Memory(db.Model):
    """What Signl believes about an account, and where each belief came from.

    source: learned (from the account's posts), outcome (from predicted vs actual),
    feedback (from Apply/Skip), correction (the user said so). A correction always
    wins: the learner never overwrites a key whose source is 'correction'.
    A correction with value None means "forget this and don't re-learn it".
    """

    __table_args__ = (db.UniqueConstraint("user_id", "key"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    key = db.Column(db.String(80), nullable=False)  # e.g. "best_slot", "voice.avoid", "skip.humor:REELS"
    kind = db.Column(db.String(20))  # timing | format | content | hashtags | voice | hooks | preference
    value = db.Column(db.Text)  # JSON
    text = db.Column(db.Text)  # plain-language statement shown to the user
    evidence = db.Column(db.Text)  # the numbers behind it
    source = db.Column(db.String(20), default="learned")
    confidence = db.Column(db.String(10))
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def to_dict(self):
        return {"id": self.id, "key": self.key, "kind": self.kind, "value": json.loads(self.value) if self.value else None,
                "text": self.text, "evidence": self.evidence, "source": self.source, "confidence": self.confidence,
                "updated_at": self.updated_at.isoformat() + "Z" if self.updated_at else None}


class Application(db.Model):
    """A creator applying to a brand (creator-side matching). Outcome ratings are the
    ground truth future matching can learn from."""

    id = db.Column(db.Integer, primary_key=True)
    creator_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    brand_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    note = db.Column(db.Text, default="")
    fit = db.Column(db.Float)
    status = db.Column(db.String(20), default="sent")  # sent | accepted | declined | completed
    outcome = db.Column(db.Integer)  # 1-5 rating after the collab

    def to_dict(self, creator=None, brand=None):
        d = {"id": self.id, "created_at": self.created_at.isoformat() + "Z", "note": self.note, "fit": self.fit,
             "status": self.status, "outcome": self.outcome}
        if creator is not None:
            d["creator"] = creator.to_dict()
        if brand is not None:
            d["brand"] = brand.to_dict()
        return d


class AccountSnapshot(db.Model):
    """One row per account per day: the time series the growth forecast learns from."""

    __table_args__ = (db.UniqueConstraint("user_id", "day"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    day = db.Column(db.Date, nullable=False)
    followers = db.Column(db.Integer)
    reach = db.Column(db.Integer)  # accounts reached that day
