"""Local copies of Instagram images.

Instagram's CDN links expire after a few days and often refuse to load inside other
websites, so the backend downloads profile photos and post covers once and serves
them itself. The same files feed the thumbnail CNN.
"""
import os

import requests

MEDIA_DIR = os.path.join(os.path.dirname(__file__), "..", "media")


def path_for(kind, key):
    d = os.path.abspath(os.path.join(MEDIA_DIR, kind))
    os.makedirs(d, exist_ok=True)
    safe = "".join(ch for ch in str(key) if ch.isalnum() or ch in "-_")
    return os.path.join(d, f"{safe}.jpg")


def download(url, kind, key, overwrite=False, session=None):
    """Save url to media/<kind>/<key>.jpg. Returns the path, or None if it failed."""
    if not url:
        return None
    p = path_for(kind, key)
    if os.path.exists(p) and not overwrite:
        return p
    try:
        r = (session or requests).get(url, timeout=20)
        if r.status_code == 200 and r.content and r.headers.get("content-type", "image").startswith("image"):
            with open(p, "wb") as f:
                f.write(r.content)
            return p
    except requests.RequestException:
        pass
    return None


def existing(kind, key):
    p = path_for(kind, key)
    return p if os.path.exists(p) else None
