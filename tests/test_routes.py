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
        db.seed_users()
    with app.test_client() as test_client:
        yield test_client


def login_as(test_client, username, password):
    """Log in and return the response; the login must redirect home."""
    response = test_client.post(
        "/login", data={"username": username, "password": password}
    )
    assert response.status_code == 302
    return response


def login_client(test_client):
    return login_as(test_client, "lucia", "lucia1234")


def login_staff(test_client):
    return login_as(test_client, "sofia", "sofia1234")


def test_home(client):
    assert client.get("/").status_code == 200


def test_services(client):
    assert client.get("/services").status_code == 200


def test_service_detail(client):
    assert client.get("/services/2").status_code == 200


def test_book(client):
    login_staff(client)
    assert client.get("/book").status_code == 200


def test_calendar(client):
    login_staff(client)
    assert client.get("/calendar").status_code == 200


def test_appointments(client):
    login_client(client)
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
    login_staff(client)
    assert client.get("/admin/services/new").status_code == 200


def test_new_service_saves_and_redirects(client):
    login_staff(client)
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
    login_staff(client)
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
    login_staff(client)
    # My own rule: the salon books in 15-minute slots.
    response = client.post("/admin/services/new", data=_service_form(duration_minutes="23"))
    assert response.status_code == 400
    assert "multiple of 15" in response.get_data(as_text=True)
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" not in html


def test_new_service_price_text_is_refused(client):
    login_staff(client)
    response = client.post("/admin/services/new", data=_service_form(price_dollars="abc"))
    assert response.status_code == 400
    assert "Enter a price" in response.get_data(as_text=True)
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" not in html


def test_new_service_zero_duration_and_price_are_refused(client):
    login_staff(client)
    for overrides in ({"duration_minutes": "0"}, {"price_dollars": "0"}):
        response = client.post("/admin/services/new", data=_service_form(**overrides))
        assert response.status_code == 400
    html = client.get("/services").get_data(as_text=True)
    assert "Test Facial" not in html


def test_new_service_duration_over_240_is_refused(client):
    login_staff(client)
    response = client.post("/admin/services/new", data=_service_form(duration_minutes="300"))
    assert response.status_code == 400
    assert "between 15 and 240" in response.get_data(as_text=True)


def test_new_service_error_keeps_typed_values(client):
    login_staff(client)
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
    login_staff(client)
    html = client.get("/services/1/edit").get_data(as_text=True)
    assert 'value="Signature Haircut"' in html
    assert 'value="60"' in html
    assert 'value="45.00"' in html


def test_edit_saves_and_redirects(client):
    login_staff(client)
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
    login_staff(client)
    # Post, redirect, get: a successful save answers with a redirect, not a page.
    response = client.post("/services/1/edit", data=_service_form(
        name="Signature Haircut", duration_minutes="60", price_dollars="45.00",
    ))
    assert response.status_code == 302
    assert "/services" in response.headers["Location"]


def test_edit_empty_name_shows_error_and_saves_nothing(client):
    login_staff(client)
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
    login_staff(client)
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
    login_staff(client)
    assert client.get("/services/999/edit").status_code == 404
    response = client.post("/services/999/edit", data=_service_form())
    assert response.status_code == 404


def test_flash_appears_once_after_a_successful_form(client):
    login_staff(client)
    response = client.post("/services/1/edit", data=_service_form(
        name="Signature Haircut", duration_minutes="60", price_dollars="45.00",
    ), follow_redirects=True)
    html = response.get_data(as_text=True)
    assert html.count("Updated Signature Haircut.") == 1
    # A second load of the same page shows no flash message any more.
    html = client.get("/services").get_data(as_text=True)
    assert "Updated Signature Haircut." not in html


def test_services_list_has_edit_links(client):
    login_staff(client)
    html = client.get("/services").get_data(as_text=True)
    assert "/services/1/edit" in html
    assert "/services/2/edit" in html


# ---------------------------------------------------------------------------
# Week 5: delete a service (POST only)
# ---------------------------------------------------------------------------

def test_delete_get_returns_405(client):
    login_staff(client)
    # Typing the delete URL in the address bar must not delete anything.
    assert client.get("/services/4/delete").status_code == 405
    html = client.get("/services").get_data(as_text=True)
    assert "Full Color &amp; Gloss" in html


def test_delete_post_removes_service_without_appointments(client):
    login_staff(client)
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
    login_staff(client)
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
    login_staff(client)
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
    login_staff(client)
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
    login_client(client)
    html = client.get("/appointments").get_data(as_text=True)
    assert "2026-11-29" in html
    assert "Balayage" in html
    assert "requested" in html


def test_status_valid_move_works(client):
    login_staff(client)
    assert _appointment_status(3) == "requested"
    response = client.post(
        "/appointments/3/status", data={"status": "confirmed"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Appointment moved to confirmed." in response.get_data(as_text=True)
    assert _appointment_status(3) == "confirmed"


def test_status_moves_through_every_step(client):
    login_staff(client)
    client.post("/appointments/3/status", data={"status": "confirmed"})
    assert _appointment_status(3) == "confirmed"
    client.post("/appointments/3/status", data={"status": "completed"})
    assert _appointment_status(3) == "completed"
    # A completed appointment has no more buttons on the calendar.
    html = client.get("/calendar").get_data(as_text=True)
    assert 'action="/appointments/3/status"' not in html


def test_status_invalid_move_is_rejected(client):
    login_staff(client)
    # Appointment 1 is completed: it cannot go back to confirmed.
    response = client.post(
        "/appointments/1/status", data={"status": "confirmed"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Cannot move an appointment from completed" in response.get_data(as_text=True)
    assert _appointment_status(1) == "completed"


def test_status_canceled_is_terminal(client):
    login_staff(client)
    response = client.post(
        "/appointments/2/status", data={"status": "confirmed"},
        follow_redirects=True,
    )
    assert "Cannot move an appointment from canceled" in response.get_data(as_text=True)
    assert _appointment_status(2) == "canceled"


def test_status_get_returns_405(client):
    login_staff(client)
    assert client.get("/appointments/3/status").status_code == 405
    assert _appointment_status(3) == "requested"


def test_status_missing_appointment_returns_404(client):
    login_staff(client)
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
    login_client(client)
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
    login_client(client)
    response = client.post("/book", data=_booking_form(date="2020-01-01"))
    assert response.status_code == 400
    assert "not in the past" in response.get_data(as_text=True)


def test_book_time_outside_opening_hours_is_refused(client):
    login_client(client)
    for time in ("08:00", "18:00"):
        response = client.post("/book", data=_booking_form(time=time))
        assert response.status_code == 400
        assert "between 09:00 and 17:30" in response.get_data(as_text=True)


def test_book_opening_and_closing_times_are_allowed(client):
    login_client(client)
    for time in ("09:00", "17:30"):
        response = client.post("/book", data=_booking_form(time=time))
        assert response.status_code == 302


def test_book_error_keeps_typed_values(client):
    login_client(client)
    response = client.post("/book", data=_booking_form(date="2020-01-01"))
    html = response.get_data(as_text=True)
    assert 'value="Ana Gomez"' in html
    assert 'value="2020-01-01"' in html


# ---------------------------------------------------------------------------
# Week 6: users, login, and access control
# ---------------------------------------------------------------------------

def test_seed_users_have_scrypt_hashes(client):
    with app.app_context():
        rows = db.get_db().execute(
            "SELECT username, password_hash, role FROM users ORDER BY id"
        ).fetchall()
    assert [(r["username"], r["role"]) for r in rows] == [
        ("lucia", "client"), ("sofia", "staff"),
    ]
    for row in rows:
        assert row["password_hash"].startswith("scrypt:")
        assert row["password_hash"] != "placeholder-hash-lucia"


def test_role_check_rejects_other_roles(client):
    import sqlite3
    with app.app_context():
        with pytest.raises(sqlite3.IntegrityError):
            db.get_db().execute(
                "INSERT INTO users (username, password_hash, role)"
                " VALUES ('boss', 'x', 'admin')"
            )


def test_register_page_shows(client):
    assert client.get("/register").status_code == 200


def test_register_short_password_is_refused(client):
    response = client.post("/register", data={
        "username": "ana", "password": "short",
    })
    assert response.status_code == 400
    assert "at least 8 characters" in response.get_data(as_text=True)


def test_register_empty_username_is_refused(client):
    response = client.post("/register", data={
        "username": "", "password": "longenough",
    })
    assert response.status_code == 400
    assert "A username is required." in response.get_data(as_text=True)


def test_register_saves_client_with_hashed_password(client):
    response = client.post("/register", data={
        "username": "ana", "password": "ana12345",
    })
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with app.app_context():
        row = db.get_db().execute(
            "SELECT username, password_hash, role FROM users"
            " WHERE username = 'ana'"
        ).fetchone()
    assert row["role"] == "client"
    assert row["password_hash"].startswith("scrypt:")
    assert row["password_hash"] != "ana12345"


def test_register_duplicate_username_is_refused(client):
    client.post("/register", data={"username": "ana", "password": "ana12345"})
    response = client.post("/register", data={
        "username": "ana", "password": "different1",
    })
    assert response.status_code == 400
    assert "That username is taken." in response.get_data(as_text=True)
    with app.app_context():
        count = db.get_db().execute(
            "SELECT COUNT(*) FROM users WHERE username = 'ana'"
        ).fetchone()[0]
    assert count == 1


def test_login_wrong_password_is_refused(client):
    response = client.post("/login", data={
        "username": "sofia", "password": "wrongpass",
    })
    assert response.status_code == 400
    assert "Incorrect username or password." in response.get_data(as_text=True)
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_login_wrong_username_gets_the_same_message(client):
    response = client.post("/login", data={
        "username": "nobody", "password": "whatever12",
    })
    assert response.status_code == 400
    assert "Incorrect username or password." in response.get_data(as_text=True)


def test_login_sets_the_session(client):
    response = client.post("/login", data={
        "username": "sofia", "password": "sofia1234",
    })
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session["user_id"] == 2


def test_logout_clears_the_session(client):
    login_client(client)
    with client.session_transaction() as session:
        assert session["user_id"] == 1
    response = client.get("/logout", follow_redirects=True)
    assert response.status_code == 200
    assert "You are logged out." in response.get_data(as_text=True)
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_guest_is_redirected_to_login(client):
    for path in ("/calendar", "/admin/services/new", "/appointments", "/book"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


def test_client_gets_403_on_staff_pages(client):
    login_client(client)
    assert client.get("/calendar").status_code == 403
    assert client.get("/admin/services/new").status_code == 403
    assert client.post(
        "/appointments/3/status", data={"status": "confirmed"}
    ).status_code == 403


def test_staff_can_open_staff_pages(client):
    login_staff(client)
    assert client.get("/calendar").status_code == 200
    assert client.get("/admin/services/new").status_code == 200


def test_403_page_explains_itself(client):
    login_client(client)
    html = client.get("/calendar").get_data(as_text=True)
    assert "403" in html
    assert "staff only" in html


def test_custom_404_page(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert "that page does not exist" in response.get_data(as_text=True)


def test_client_sees_only_her_own_appointments(client):
    login_client(client)
    html = client.get("/appointments").get_data(as_text=True)
    # Lucia has all 4 seeded appointments; nothing else exists yet.
    assert html.count("<tr>") - 1 == 4
    assert "2026-11-29" in html


def test_new_client_sees_only_what_she_books(client):
    client.post("/register", data={"username": "ana", "password": "ana12345"})
    login_as(client, "ana", "ana12345")
    client.post("/book", data=_booking_form())
    html = client.get("/appointments").get_data(as_text=True)
    assert html.count("<tr>") - 1 == 1
    assert "2027-01-15" in html
    assert "2026-11-29" not in html


def test_staff_sees_every_appointment(client):
    login_staff(client)
    html = client.get("/appointments").get_data(as_text=True)
    assert html.count("<tr>") - 1 == 4


def test_booking_saves_the_logged_in_user_id(client):
    client.post("/register", data={"username": "ana", "password": "ana12345"})
    login_as(client, "ana", "ana12345")
    client.post("/book", data=_booking_form())
    with app.app_context():
        row = db.get_db().execute(
            "SELECT user_id FROM appointments WHERE client_name = 'Ana Gomez'"
        ).fetchone()
    assert row["user_id"] == 3


def test_navigation_shows_links_by_role(client):
    html = client.get("/").get_data(as_text=True)
    assert "Log in" in html
    assert "Register" in html
    assert "Staff Calendar" not in html
    login_client(client)
    html = client.get("/").get_data(as_text=True)
    assert "My Appointments" in html
    assert "Book" in html
    assert "Staff Calendar" not in html
    assert "Log out (lucia)" in html
    login_staff(client)
    html = client.get("/").get_data(as_text=True)
    assert "Staff Calendar" in html
    assert "Add Service" in html
    assert "Log out (sofia)" in html


def test_guests_do_not_see_edit_links(client):
    html = client.get("/services").get_data(as_text=True)
    assert "/services/1/edit" not in html
    login_staff(client)
    html = client.get("/services").get_data(as_text=True)
    assert "/services/1/edit" in html


def test_detail_of_unavailable_service_has_no_book_button(client):
    login_staff(client)
    # Service 1 (Signature Haircut) has appointments, so deleting it marks
    # it unavailable instead of removing it.
    client.post("/services/1/delete", follow_redirects=True)
    html = client.get("/services/1").get_data(as_text=True)
    assert "Unavailable" in html
    assert "Book this service" not in html
    # An available service still offers booking.
    html = client.get("/services/2").get_data(as_text=True)
    assert "Book this service" in html
    assert "Unavailable" not in html


# ---------------------------------------------------------------------------
# Week 6 Assignment 6.2, fix 1 (finding #1): clients can cancel their own
# appointments. The walkthrough found no cancel control on My Appointments
# in any of the three sessions.
# ---------------------------------------------------------------------------

def test_client_cancels_own_requested_appointment(client):
    login_client(client)
    # Appointment 3 (Balayage, 2026-11-29) is requested and belongs to lucia.
    assert _appointment_status(3) == "requested"
    response = client.post("/appointments/3/cancel", follow_redirects=True)
    assert response.status_code == 200
    assert "Appointment canceled." in response.get_data(as_text=True)
    assert _appointment_status(3) == "canceled"
    # A canceled appointment has no Cancel button any more.
    html = client.get("/appointments").get_data(as_text=True)
    assert 'action="/appointments/3/cancel"' not in html


def test_client_cancels_own_confirmed_appointment(client):
    login_client(client)
    # Appointment 4 (Blowout & Style, 2026-12-05) is confirmed.
    assert _appointment_status(4) == "confirmed"
    response = client.post("/appointments/4/cancel", follow_redirects=True)
    assert "Appointment canceled." in response.get_data(as_text=True)
    assert _appointment_status(4) == "canceled"


def test_client_cannot_cancel_another_users_appointment(client):
    # Ana books an appointment as herself.
    client.post("/register", data={"username": "ana", "password": "ana12345"})
    login_as(client, "ana", "ana12345")
    client.post("/book", data=_booking_form())
    with app.app_context():
        row = db.get_db().execute(
            "SELECT id FROM appointments WHERE client_name = 'Ana Gomez'"
        ).fetchone()
    ana_appointment = row["id"]
    # Lucia tries to cancel Ana's appointment.
    login_client(client)
    response = client.post(f"/appointments/{ana_appointment}/cancel")
    assert response.status_code == 403
    assert _appointment_status(ana_appointment) == "requested"


def test_client_cannot_cancel_a_completed_appointment(client):
    login_client(client)
    # Appointment 1 is completed.
    assert _appointment_status(1) == "completed"
    response = client.post("/appointments/1/cancel", follow_redirects=True)
    assert response.status_code == 200
    assert "cannot be canceled" in response.get_data(as_text=True)
    assert _appointment_status(1) == "completed"


def test_staff_can_cancel_any_appointment(client):
    login_staff(client)
    response = client.post("/appointments/3/cancel", follow_redirects=True)
    assert "Appointment canceled." in response.get_data(as_text=True)
    assert _appointment_status(3) == "canceled"


def test_guest_is_redirected_to_login_for_cancel(client):
    response = client.post("/appointments/3/cancel")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert _appointment_status(3) == "requested"


def test_cancel_get_returns_405(client):
    login_client(client)
    assert client.get("/appointments/3/cancel").status_code == 405
    assert _appointment_status(3) == "requested"


def test_cancel_missing_appointment_returns_404(client):
    login_client(client)
    assert client.post("/appointments/999/cancel").status_code == 404


def test_my_appointments_shows_cancel_button_for_open_appointments(client):
    login_client(client)
    html = client.get("/appointments").get_data(as_text=True)
    # Appointments 3 (requested) and 4 (confirmed) can be canceled.
    assert 'action="/appointments/3/cancel"' in html
    assert 'action="/appointments/4/cancel"' in html
    # Appointments 1 (completed) and 2 (canceled) cannot.
    assert 'action="/appointments/1/cancel"' not in html
    assert 'action="/appointments/2/cancel"' not in html


# ---------------------------------------------------------------------------
# Week 6 Assignment 6.2, fix 2 (finding #2): duplicate service names are
# rejected. The walkthrough added "Kids cut" three times with no error.
# ---------------------------------------------------------------------------

def _service_count():
    with app.app_context():
        return db.get_db().execute(
            "SELECT COUNT(*) FROM services"
        ).fetchone()[0]


def test_new_service_duplicate_name_is_refused(client):
    login_staff(client)
    assert _service_count() == 7
    response = client.post("/admin/services/new", data=_service_form(
        name="Balayage", duration_minutes="30", price_dollars="18.00",
    ))
    assert response.status_code == 400
    assert "A service with this name already exists." in response.get_data(as_text=True)
    assert _service_count() == 7


def test_new_service_duplicate_name_case_is_refused(client):
    login_staff(client)
    response = client.post("/admin/services/new", data=_service_form(
        name="balayage", duration_minutes="30", price_dollars="18.00",
    ))
    assert response.status_code == 400
    assert "A service with this name already exists." in response.get_data(as_text=True)
    assert _service_count() == 7


def test_new_service_duplicate_name_with_spaces_is_refused(client):
    login_staff(client)
    response = client.post("/admin/services/new", data=_service_form(
        name="  Balayage  ", duration_minutes="30", price_dollars="18.00",
    ))
    assert response.status_code == 400
    assert "A service with this name already exists." in response.get_data(as_text=True)
    assert _service_count() == 7


def test_new_service_duplicate_error_keeps_typed_values(client):
    login_staff(client)
    response = client.post("/admin/services/new", data=_service_form(
        name="Balayage", duration_minutes="45", price_dollars="19.99",
    ))
    assert response.status_code == 400
    html = response.get_data(as_text=True)
    assert "A service with this name already exists." in html
    assert 'value="45"' in html
    assert 'value="19.99"' in html


def test_edit_to_another_services_name_is_refused(client):
    login_staff(client)
    # Service 2 (Blowout & Style) renamed to Balayage, which already exists.
    response = client.post("/services/2/edit", data=_service_form(
        name="Balayage", duration_minutes="45", price_dollars="35.00",
    ))
    assert response.status_code == 400
    assert "A service with this name already exists." in response.get_data(as_text=True)
    with app.app_context():
        row = db.get_db().execute(
            "SELECT name FROM services WHERE id = 2"
        ).fetchone()
    assert row["name"] == "Blowout & Style"


def test_edit_keeping_its_own_name_succeeds(client):
    login_staff(client)
    response = client.post("/services/1/edit", data=_service_form(
        name="Signature Haircut", duration_minutes="60", price_dollars="45.00",
    ))
    assert response.status_code == 302
    assert "/services" in response.headers["Location"]
    with app.app_context():
        row = db.get_db().execute(
            "SELECT name FROM services WHERE id = 1"
        ).fetchone()
    assert row["name"] == "Signature Haircut"
