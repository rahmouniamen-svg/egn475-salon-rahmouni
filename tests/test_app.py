"""Tests for the Bella Vista Salon app (Week 7: automated tests).

Written in three parts: a first hand-written test, happy-path tests
drafted with help and then reviewed, and edge-case tests marked with
EDGE CASE comments.
"""
from conftest import login_client, login_staff


def test_home_page_returns_200(client):
    """First test, written by hand: the home page loads."""
    response = client.get("/")
    assert response.status_code == 200
