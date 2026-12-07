import os

from dotenv import load_dotenv

load_dotenv()


def _db_url():
    url = os.getenv("DATABASE_URL", "sqlite:///signl.db")
    # Render/Heroku hand out postgres://, SQLAlchemy wants postgresql://
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI = _db_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SAMESITE = "Lax"

    # Demo mode seeds sample creators/brands so the app works without Meta approval
    DEMO_MODE = os.getenv("DEMO_MODE", "true").lower() == "true"

    # Instagram API with Instagram Login (no Facebook Page needed)
    IG_APP_ID = os.getenv("IG_APP_ID", "")
    IG_APP_SECRET = os.getenv("IG_APP_SECRET", "")
    IG_REDIRECT_URI = os.getenv("IG_REDIRECT_URI", "http://localhost:5000/api/auth/instagram/callback")
    IG_API_VERSION = os.getenv("IG_API_VERSION", "v25.0")
    IG_CALLS_PER_HOUR = int(os.getenv("IG_CALLS_PER_HOUR", "200"))
    # Access tokens generated in the Meta dashboard (Instagram > API setup with Instagram login >
    # Generate token). Comma-separate to connect several accounts. Skips the OAuth redirect entirely.
    IG_ACCESS_TOKENS = [t.strip() for t in os.getenv("IG_ACCESS_TOKEN", "").split(",") if t.strip()]
    IG_INSIGHTS_POSTS = int(os.getenv("IG_INSIGHTS_POSTS", "100"))

    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")

    # Caption generation: groq | anthropic | openai | none (none = built-in template writer)
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "none").lower()
    LLM_MODEL = os.getenv("LLM_MODEL", "")
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

    REDIS_URL = os.getenv("REDIS_URL", "")
    # Thumbnail CNN: use ImageNet-pretrained ResNet-18 weights (downloaded once). Tests switch this off.
    THUMB_PRETRAINED = os.getenv("THUMB_PRETRAINED", "true").lower() == "true"

    @property
    def instagram_enabled(self):
        return bool(self.IG_APP_ID and self.IG_APP_SECRET)
