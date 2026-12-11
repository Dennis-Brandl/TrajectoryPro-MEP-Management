"""Tests run against a real PostgreSQL database that they wipe first.

Set MISSION95_TEST_DATABASE_URL to a database used for nothing else, e.g.
postgresql://mission95:change-me@127.0.0.1:54329/mission95_test
"""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from mission95.app import _url, create_app

URL = os.environ.get("MISSION95_TEST_DATABASE_URL")
ADMIN = {"username": "admin", "password": "correct-horse-battery"}


@pytest.fixture(scope="session")
def app():
    if not URL:
        pytest.skip("MISSION95_TEST_DATABASE_URL is not set")
    engine = create_engine(_url(URL))
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    return create_app(URL, static_dir="no-such-dir")


@pytest.fixture(scope="session")
def admin(app):
    """A client signed in as the first administrator."""
    client = TestClient(app)
    assert client.get("/api/auth/status").json() == {"has_admin": False, "user": None}
    assert client.post("/api/auth/setup", json=ADMIN).status_code == 200
    return client


@pytest.fixture()
def anon(app):
    return TestClient(app)
