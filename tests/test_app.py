"""Tests for the Bella Vista Salon app (Week 7: automated tests).

Written in three parts: a first hand-written test, happy-path tests
drafted with help and then reviewed, and edge-case tests marked with
EDGE CASE comments.
"""
import db
from app import app
from conftest import login_client, login_staff

VALID_BOOKING = {
    "name": "Ana Gomez",
    "service_id": "1",   # Signature Haircut, 60 minutes
    "stylist_id": "1",   # Sofia Marino
    "date": "2027-02-01",
    "time": "10:00",
}


def test_home_page_returns_200(client):
    """First test, written by hand: the home page loads."""
    response = client.get("/")
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Happy-path tests: first draft, then reviewed (see PDF AI log).
# ---------------------------------------------------------------------------

def test_services_page_loads(client):
    response = client.get("/services")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Signature Haircut" in html
    assert "$45.00" in html


def test_client_can_book_appointment_and_it_is_saved(client):
    login_client(client)
    response = client.post(
        "/book", data={**VALID_BOOKING, "date": "2027-02-10"}
    )
    assert response.status_code == 302
    with app.app_context():
        row = db.get_db().execute(
            "SELECT status FROM appointments"
            " WHERE client_name = 'Ana Gomez' AND date = '2027-02-10'"
        ).fetchone()
    assert row is not None
    assert row["status"] == "requested"


def test_booking_redirects_to_my_appointments(client):
    login_client(client)
    response = client.post(
        "/book", data={**VALID_BOOKING, "date": "2027-02-11"}
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/appointments")


def test_staff_can_open_staff_calendar(client):
    login_staff(client)
    response = client.get("/calendar")
    assert response.status_code == 200
    assert "Sofia Marino" in response.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Edge cases written by me. Each one checks a different risk.
# ---------------------------------------------------------------------------

def _appointment_count():
    with app.app_context():
        return db.get_db().execute(
            "SELECT COUNT(*) AS c FROM appointments"
        ).fetchone()["c"]


# EDGE CASE (mine): two clients must not book the same stylist at the
# same time, or overlapping times, or the salon is double-booked
def test_double_booked_slot_is_rejected(client):
    login_client(client)
    assert client.post("/book", data=VALID_BOOKING).status_code == 302
    before = _appointment_count()
    same_slot = client.post(
        "/book", data={**VALID_BOOKING, "name": "Second Person"}
    )
    assert same_slot.status_code == 400
    assert "already booked" in same_slot.get_data(as_text=True)
    overlap = client.post(
        "/book", data={**VALID_BOOKING, "name": "Overlap", "time": "10:30"}
    )
    assert overlap.status_code == 400
    assert _appointment_count() == before
    # Back-to-back is fine: the first appointment ends at 11:00.
    next_client = client.post(
        "/book", data={**VALID_BOOKING, "name": "Next Client", "time": "11:00"}
    )
    assert next_client.status_code == 302


# EDGE CASE (mine): a stylist id that does not exist must not save an
# appointment with a stylist the salon does not have
def test_unknown_stylist_is_rejected(client):
    login_client(client)
    before = _appointment_count()
    response = client.post(
        "/book", data={**VALID_BOOKING, "stylist_id": "999"}
    )
    assert response.status_code == 400
    assert _appointment_count() == before


# EDGE CASE (mine): a client name made only of spaces passes a simple
# "if name" check unless the form value is stripped
def test_spaces_only_client_name_is_rejected(client):
    login_client(client)
    before = _appointment_count()
    response = client.post("/book", data={**VALID_BOOKING, "name": "   "})
    assert response.status_code == 400
    assert _appointment_count() == before


# EDGE CASE (mine): a client must not confirm their own appointment;
# only staff can move an appointment through the workflow
def test_client_cannot_confirm_own_appointment(client):
    login_client(client)
    assert client.post("/book", data=VALID_BOOKING).status_code == 302
    with app.app_context():
        appointment_id = db.get_db().execute(
            "SELECT id FROM appointments WHERE client_name = 'Ana Gomez'"
        ).fetchone()["id"]
    response = client.post(
        f"/appointments/{appointment_id}/status", data={"status": "confirmed"}
    )
    assert response.status_code == 403
    with app.app_context():
        status = db.get_db().execute(
            "SELECT status FROM appointments WHERE id = ?", (appointment_id,)
        ).fetchone()["status"]
    assert status == "requested"


# EDGE CASE (mine): posting a booking while logged out must redirect
# to the login page and save nothing
def test_logged_out_booking_redirects_to_login_and_saves_nothing(client):
    before = _appointment_count()
    response = client.post("/book", data=VALID_BOOKING)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert _appointment_count() == before


# EDGE CASE (mine): a canceled appointment must free its slot, so the
# same stylist, date and time can be booked again
def test_canceled_slot_can_be_booked_again(client):
    login_client(client)
    form = {**VALID_BOOKING, "date": "2027-02-05"}
    assert client.post("/book", data=form).status_code == 302
    with app.app_context():
        appointment_id = db.get_db().execute(
            "SELECT id FROM appointments WHERE client_name = 'Ana Gomez'"
        ).fetchone()["id"]
    cancel = client.post(f"/appointments/{appointment_id}/cancel")
    assert cancel.status_code == 302
    rebooked = client.post("/book", data={**form, "name": "Second Person"})
    assert rebooked.status_code == 302


# ---------------------------------------------------------------------------
# Bug bash regression tests (Week 7.2). Each test failed on the old code
# and passes after its fix.
# ---------------------------------------------------------------------------

def test_booking_ending_after_closing_is_rejected(client):
    """Bug #1: a 150-minute balayage at 17:30 ends at 20:00, after the
    salon closes at 18:00. It must be refused."""
    login_client(client)
    before = _appointment_count()
    response = client.post("/book", data={
        **VALID_BOOKING, "service_id": "3", "date": "2027-02-12",
        "time": "17:30",
    })
    assert response.status_code == 400
    assert "closing" in response.get_data(as_text=True)
    assert _appointment_count() == before
    # A haircut ending exactly at closing time is still allowed.
    ok = client.post("/book", data={
        **VALID_BOOKING, "date": "2027-02-12", "time": "17:00",
    })
    assert ok.status_code == 302


def test_booking_earlier_today_is_rejected(client, monkeypatch):
    """Bug #2: booking today at a time that already passed must be
    refused, even though the date itself is not in the past."""
    import app as app_module
    from datetime import datetime as real_datetime

    class FakeDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 2, 1, 14, 0)

    monkeypatch.setattr(app_module, "datetime", FakeDatetime, raising=False)
    login_client(client)
    before = _appointment_count()
    response = client.post("/book", data={
        **VALID_BOOKING, "date": "2027-02-01", "time": "09:00",
    })
    assert response.status_code == 400
    assert "not in the past" in response.get_data(as_text=True)
    assert _appointment_count() == before
    # Later today is still fine.
    ok = client.post("/book", data={
        **VALID_BOOKING, "date": "2027-02-01", "time": "15:00",
    })
    assert ok.status_code == 302


def test_register_username_case_duplicate_is_rejected(client):
    """Bug #3: registering LUCIA must not create a second account that
    looks like the existing lucia account."""
    response = client.post("/register", data={
        "username": "LUCIA", "password": "password123",
    })
    assert response.status_code == 400
    assert "taken" in response.get_data(as_text=True)
    # Login ignores case, so lucia can sign in as LUCIA with her password.
    login = client.post("/login", data={
        "username": "LUCIA", "password": "lucia1234",
    })
    assert login.status_code == 302


def test_long_text_fields_are_rejected(client):
    """Bug #4: pasting 500 characters into name fields must be refused,
    not saved to break lists and pages."""
    login_client(client)
    booking = client.post("/book", data={
        **VALID_BOOKING, "name": "A" * 500, "date": "2027-02-15",
    })
    assert booking.status_code == 400
    client.get("/logout")
    register = client.post("/register", data={
        "username": "u" * 500, "password": "password123",
    })
    assert register.status_code == 400
    login_staff(client)
    service = client.post("/admin/services/new", data={
        "name": "B" * 500, "category": "Hair", "description": "desc",
        "duration_minutes": "30", "price_dollars": "20.00",
    })
    assert service.status_code == 400


def test_register_spaces_only_password_is_rejected(client):
    """Bug #5: a password of eight spaces passed the length check."""
    response = client.post("/register", data={
        "username": "spacepw", "password": "        ",
    })
    assert response.status_code == 400
    assert "spaces" in response.get_data(as_text=True)


def test_service_price_must_be_realistic(client):
    """Bug #6: a price of 99999999 saved, and 45.999 silently rounded
    to $46.00. Prices must be $1000 or less with at most two decimals."""
    login_staff(client)
    form = {
        "category": "Hair", "description": "desc",
        "duration_minutes": "30",
    }
    huge = client.post("/admin/services/new", data={
        **form, "name": "Pricey", "price_dollars": "99999999",
    })
    assert huge.status_code == 400
    rounded = client.post("/admin/services/new", data={
        **form, "name": "Rounding", "price_dollars": "45.999",
    })
    assert rounded.status_code == 400
    ok = client.post("/admin/services/new", data={
        **form, "name": "Fair Price", "price_dollars": "45.99",
    })
    assert ok.status_code == 302
