"""Reset the demo data: python seed_demo.py"""
from signl.app import create_app
from signl.seed import seed

app = create_app()
with app.app_context():
    r = seed(reset=True)
    print({k: v for k, v in r.items() if k != "truth"})
