import pytest

from signl.app import create_app
from signl.cache import get_cache


@pytest.fixture()
def app():
    get_cache().clear()
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "DEMO_MODE": True,
                      "LLM_PROVIDER": "none"})
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def login_as(client, username):
    accts = client.get("/api/auth/demo-accounts").json
    uid = next(a["id"] for a in accts if a["username"] == username)
    assert client.post("/api/auth/demo", json={"user_id": uid}).status_code == 200
