"""Shared fixtures for every test.

Each test gets a brand-new temporary database (tmp_path), seeded from
schema.sql with the demo users, so tests never touch the real data and
never depend on each other.
"""
import pytest

import db
from app import app as flask_app


@pytest.fixture
def app(tmp_path):
    """The Flask app pointed at a fresh, empty test database."""
    flask_app.config.update(
        TESTING=True,
        DATABASE=str(tmp_path / "test.sqlite"),
    )
    with flask_app.app_context():
        db.init_db()       # fresh tables from schema.sql
        db.seed_users()    # lucia (client) and sofia (staff) demo users
    yield flask_app


@pytest.fixture
def client(app):
    """A test client for sending requests without a browser."""
    return app.test_client()


def login(client, username, password):
    """Log in through the real login form; it must redirect home."""
    response = client.post(
        "/login", data={"username": username, "password": password}
    )
    assert response.status_code == 302
    return response


def login_client(client):
    """Log in as lucia, the demo client."""
    return login(client, "lucia", "lucia1234")


def login_staff(client):
    """Log in as sofia, the demo staff user."""
    return login(client, "sofia", "sofia1234")
