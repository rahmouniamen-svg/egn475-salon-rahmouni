import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import db  # noqa: E402
from app import app  # noqa: E402


@pytest.fixture
def client(tmp_path):
    """A test client with a fresh database from schema.sql."""
    app.config["DATABASE"] = str(tmp_path / "test.sqlite")
    app.config["TESTING"] = True
    with app.app_context():
        db.init_db()
    with app.test_client() as test_client:
        yield test_client


def test_home(client):
    assert client.get("/").status_code == 200


def test_services(client):
    assert client.get("/services").status_code == 200


def test_service_detail(client):
    assert client.get("/services/2").status_code == 200


def test_book(client):
    assert client.get("/book").status_code == 200


def test_calendar(client):
    assert client.get("/calendar").status_code == 200


def test_appointments(client):
    assert client.get("/appointments").status_code == 200


def test_missing_service_returns_404(client):
    assert client.get("/services/999").status_code == 404


def test_non_integer_service_id_returns_404(client):
    assert client.get("/services/abc").status_code == 404


def test_price_shows_two_decimals(client):
    html = client.get("/services").get_data(as_text=True)
    assert "$45.00" in html


def test_services_list_shows_every_service(client):
    html = client.get("/services").get_data(as_text=True)
    # Jinja escapes "&" to "&amp;" in the rendered HTML.
    for name in ["Signature Haircut", "Blowout &amp; Style", "Balayage",
                 "Full Color &amp; Gloss", "Classic Manicure", "Spa Pedicure",
                 "Bridal Updo"]:
        assert name in html


def test_new_service_form_shows(client):
    assert client.get("/admin/services/new").status_code == 200


def test_new_service_saves_and_redirects(client):
    response = client.post("/admin/services/new", data={
        "name": "Test Facial",
        "category": "Nails",
        "description": "A test service.",
        "duration_minutes": "30",
        "price_dollars": "25.50",
    })
    assert response.status_code == 302
    assert "/services" in response.headers["Location"]
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" in html
    assert "$25.50" in html


def test_new_service_empty_name_is_refused(client):
    response = client.post("/admin/services/new", data={
        "name": "",
        "category": "Hair",
        "description": "",
        "duration_minutes": "30",
        "price_dollars": "10.00",
    })
    assert response.status_code == 400
    html = client.get("/services").get_data(as_text=True)
    assert "$10.00" not in html


def test_services_come_from_the_database(client):
    # The seeded list is in schema.sql, not in a Python list any more.
    with app.app_context():
        rows = db.get_db().execute("SELECT COUNT(*) FROM services").fetchone()
    assert rows[0] == 7


# ---------------------------------------------------------------------------
# Week 5: server-side validation (shared by create and edit)
# ---------------------------------------------------------------------------

def _service_form(**overrides):
    data = {
        "name": "Test Facial",
        "category": "Nails",
        "description": "A test service.",
        "duration_minutes": "30",
        "price_dollars": "25.50",
    }
    data.update(overrides)
    return data


def test_new_service_duration_must_be_multiple_of_15(client):
    # My own rule: the salon books in 15-minute slots.
    response = client.post("/admin/services/new", data=_service_form(duration_minutes="23"))
    assert response.status_code == 400
    assert "multiple of 15" in response.get_data(as_text=True)
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" not in html


def test_new_service_price_text_is_refused(client):
    response = client.post("/admin/services/new", data=_service_form(price_dollars="abc"))
    assert response.status_code == 400
    assert "Enter a price" in response.get_data(as_text=True)
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" not in html


def test_new_service_zero_duration_and_price_are_refused(client):
    for overrides in ({"duration_minutes": "0"}, {"price_dollars": "0"}):
        response = client.post("/admin/services/new", data=_service_form(**overrides))
        assert response.status_code == 400
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" not in html


def test_new_service_duration_over_240_is_refused(client):
    response = client.post("/admin/services/new", data=_service_form(duration_minutes="300"))
    assert response.status_code == 400
    assert "between 15 and 240" in response.get_data(as_text=True)


def test_new_service_error_keeps_typed_values(client):
    response = client.post(
        "/admin/services/new",
        data=_service_form(name="", duration_minutes="45", price_dollars="19.99"),
    )
    assert response.status_code == 400
    html = response.get_data(as_text=True)
    assert "A service name is required." in html
    assert 'value="45"' in html
    assert 'value="19.99"' in html


# ---------------------------------------------------------------------------
# Week 5: edit a service
# ---------------------------------------------------------------------------

def test_edit_form_loads_current_values(client):
    html = client.get("/services/1/edit").get_data(as_text=True)
    assert 'value="Signature Haircut"' in html
    assert 'value="60"' in html
    assert 'value="45.00"' in html


def test_edit_saves_and_redirects(client):
    response = client.post("/services/1/edit", data=_service_form(
        name="Signature Haircut Plus", duration_minutes="60",
        price_dollars="55.00",
    ), follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Updated Signature Haircut Plus." in html
    assert "Signature Haircut Plus" in html
    assert "$55.00" in html
    with app.app_context():
        row = db.get_db().execute(
            "SELECT name, price_cents FROM services WHERE id = 1"
        ).fetchone()
    assert row["name"] == "Signature Haircut Plus"
    assert row["price_cents"] == 5500


def test_edit_redirects_after_post(client):
    # Post, redirect, get: a successful save answers with a redirect, not a page.
    response = client.post("/services/1/edit", data=_service_form(
        name="Signature Haircut", duration_minutes="60", price_dollars="45.00",
    ))
    assert response.status_code == 302
    assert "/services" in response.headers["Location"]


def test_edit_empty_name_shows_error_and_saves_nothing(client):
    response = client.post("/services/1/edit", data=_service_form(
        name="", duration_minutes="45", price_dollars="19.99",
    ))
    assert response.status_code == 400
    html = response.get_data(as_text=True)
    assert "A service name is required." in html
    assert 'value="45"' in html
    assert 'value="19.99"' in html
    with app.app_context():
        row = db.get_db().execute(
            "SELECT name FROM services WHERE id = 1"
        ).fetchone()
    assert row["name"] == "Signature Haircut"


def test_edit_bad_price_and_duration_are_refused(client):
    for overrides in (
        {"price_dollars": "0"},
        {"price_dollars": "abc"},
        {"duration_minutes": "0"},
        {"duration_minutes": "23"},
    ):
        response = client.post("/services/1/edit", data=_service_form(**overrides))
        assert response.status_code == 400
    with app.app_context():
        row = db.get_db().execute(
            "SELECT price_cents, duration_minutes FROM services WHERE id = 1"
        ).fetchone()
    assert row["price_cents"] == 4500
    assert row["duration_minutes"] == 60


def test_edit_missing_service_returns_404(client):
    assert client.get("/services/999/edit").status_code == 404
    response = client.post("/services/999/edit", data=_service_form())
    assert response.status_code == 404


def test_flash_appears_once_after_a_successful_form(client):
    response = client.post("/services/1/edit", data=_service_form(
        name="Signature Haircut", duration_minutes="60", price_dollars="45.00",
    ), follow_redirects=True)
    html = response.get_data(as_text=True)
    assert html.count("Updated Signature Haircut.") == 1
    # A second load of the same page shows no flash message any more.
    html = client.get("/services").get_data(as_text=True)
    assert "Updated Signature Haircut." not in html


def test_services_list_has_edit_links(client):
    html = client.get("/services").get_data(as_text=True)
    assert "/services/1/edit" in html
    assert "/services/2/edit" in html


# ---------------------------------------------------------------------------
# Week 5: delete a service (POST only)
# ---------------------------------------------------------------------------

def test_delete_get_returns_405(client):
    # Typing the delete URL in the address bar must not delete anything.
    assert client.get("/services/4/delete").status_code == 405
    html = client.get("/services").get_data(as_text=True)
    assert "Full Color &amp; Gloss" in html


def test_delete_post_removes_service_without_appointments(client):
    # Service 4 (Full Color & Gloss) has no appointments in the seed data.
    response = client.post("/services/4/delete", follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Deleted Full Color &amp; Gloss." in html
    assert "Full Color &amp; Gloss" not in client.get("/services").get_data(as_text=True)
    with app.app_context():
        row = db.get_db().execute(
            "SELECT COUNT(*) FROM services WHERE id = 4"
        ).fetchone()
    assert row[0] == 0


def test_delete_post_marks_unavailable_service_with_appointments(client):
    # Service 1 (Signature Haircut) has appointments, so it stays in the
    # database and is marked unavailable instead of deleted.
    response = client.post("/services/1/delete", follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "marked unavailable instead of deleted" in html
    assert "Unavailable" in html
    with app.app_context():
        row = db.get_db().execute(
            "SELECT active FROM services WHERE id = 1"
        ).fetchone()
    assert row["active"] == 0
    # On a fresh load (no flash message), the name is gone from the main
    # list and shows only in the Unavailable section.
    html = client.get("/services").get_data(as_text=True)
    before, after = html.split("<h2>Unavailable</h2>")
    assert "Signature Haircut" not in before
    assert "Signature Haircut" in after


def test_delete_missing_service_returns_404(client):
    assert client.post("/services/999/delete").status_code == 404


# ---------------------------------------------------------------------------
# Week 5: appointment status workflow
# ---------------------------------------------------------------------------

def _appointment_status(appointment_id):
    with app.app_context():
        row = db.get_db().execute(
            "SELECT status FROM appointments WHERE id = ?", (appointment_id,)
        ).fetchone()
    return row["status"]


def test_calendar_shows_status_badges_and_buttons(client):
    html = client.get("/calendar").get_data(as_text=True)
    assert "requested" in html
    assert "confirmed" in html
    assert "completed" in html
    assert "canceled" in html
    # Appointment 3 is requested: Confirm and Cancel buttons.
    assert 'action="/appointments/3/status"' in html
    assert 'value="confirmed"' in html
    assert html.count('value="canceled"') == 2


def test_appointments_come_from_the_database(client):
    html = client.get("/appointments").get_data(as_text=True)
    assert "2026-11-29" in html
    assert "Balayage" in html
    assert "requested" in html


def test_status_valid_move_works(client):
    assert _appointment_status(3) == "requested"
    response = client.post(
        "/appointments/3/status", data={"status": "confirmed"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Appointment moved to confirmed." in response.get_data(as_text=True)
    assert _appointment_status(3) == "confirmed"


def test_status_moves_through_every_step(client):
    client.post("/appointments/3/status", data={"status": "confirmed"})
    assert _appointment_status(3) == "confirmed"
    client.post("/appointments/3/status", data={"status": "completed"})
    assert _appointment_status(3) == "completed"
    # A completed appointment has no more buttons on the calendar.
    html = client.get("/calendar").get_data(as_text=True)
    assert 'action="/appointments/3/status"' not in html


def test_status_invalid_move_is_rejected(client):
    # Appointment 1 is completed: it cannot go back to confirmed.
    response = client.post(
        "/appointments/1/status", data={"status": "confirmed"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Cannot move an appointment from completed" in response.get_data(as_text=True)
    assert _appointment_status(1) == "completed"


def test_status_canceled_is_terminal(client):
    response = client.post(
        "/appointments/2/status", data={"status": "confirmed"},
        follow_redirects=True,
    )
    assert "Cannot move an appointment from canceled" in response.get_data(as_text=True)
    assert _appointment_status(2) == "canceled"


def test_status_get_returns_405(client):
    assert client.get("/appointments/3/status").status_code == 405
    assert _appointment_status(3) == "requested"


def test_status_missing_appointment_returns_404(client):
    assert client.post("/appointments/999/status", data={"status": "confirmed"}).status_code == 404


# ---------------------------------------------------------------------------
# Week 5: book an appointment (validation + save as requested)
# ---------------------------------------------------------------------------

def _booking_form(**overrides):
    data = {
        "name": "Ana Gomez",
        "service_id": "1",
        "stylist_id": "1",
        "date": "2027-01-15",
        "time": "10:00",
    }
    data.update(overrides)
    return data


def test_book_valid_appointment_saves_as_requested(client):
    response = client.post("/book", data=_booking_form(), follow_redirects=True)
    assert response.status_code == 200
    assert "Appointment requested." in response.get_data(as_text=True)
    assert "2027-01-15" in response.get_data(as_text=True)
    with app.app_context():
        row = db.get_db().execute(
            "SELECT client_name, status FROM appointments"
            " WHERE client_name = 'Ana Gomez'"
        ).fetchone()
    assert row["status"] == "requested"


def test_book_past_date_is_refused(client):
    response = client.post("/book", data=_booking_form(date="2020-01-01"))
    assert response.status_code == 400
    assert "not in the past" in response.get_data(as_text=True)


def test_book_time_outside_opening_hours_is_refused(client):
    for time in ("08:00", "18:00"):
        response = client.post("/book", data=_booking_form(time=time))
        assert response.status_code == 400
        assert "between 09:00 and 17:30" in response.get_data(as_text=True)


def test_book_opening_and_closing_times_are_allowed(client):
    for time in ("09:00", "17:30"):
        response = client.post("/book", data=_booking_form(time=time))
        assert response.status_code == 302


def test_book_error_keeps_typed_values(client):
    response = client.post("/book", data=_booking_form(date="2020-01-01"))
    html = response.get_data(as_text=True)
    assert 'value="Ana Gomez"' in html
    assert 'value="2020-01-01"' in html
