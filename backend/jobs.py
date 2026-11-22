"""Background jobs for connected Instagram accounts.

    python jobs.py hourly   # snapshot posts < 48h old (draws the first-24h reach curve)
    python jobs.py daily    # full sync + audience + agent run (recommendations, action log)

Locally: run by hand, or schedule with cron / Windows Task Scheduler.
On Render: the cron services in render.yaml run these.
"""
import json
import sys

from signl.agent import run_agent
from signl.app import create_app
from signl.instagram import InstagramClient, InstagramError, snapshot_recent, store_daily
from signl.models import AccountSnapshot, Audience, Post, PostSnapshot, User, db

app = create_app()
cfg = app.extensions["signl_cfg"]

with app.app_context():
    mode = sys.argv[1] if len(sys.argv) > 1 else "hourly"
    users = User.query.filter(User.access_token.isnot(None)).all()
    # accounts logged in with a token from .env count too
    client = InstagramClient(cfg)
    for u in users:
        try:
            if mode == "hourly":
                n = snapshot_recent(client, u, db, Post, PostSnapshot)
                print(f"@{u.username}: snapshotted {n} recent posts")
            else:
                run_agent(u, cfg, client)
                store_daily(client, u, db, AccountSnapshot)
                demo = client.follower_demographics(u.access_token, u.ig_user_id, u.ig_user_id)
                if demo:
                    db.session.add(Audience(user_id=u.id, payload=json.dumps(demo)))
                    db.session.commit()
                print(f"@{u.username}: synced, audience {'saved' if demo else 'not available'}")
        except InstagramError as e:
            print(f"@{u.username}: {e}")
