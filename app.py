"""Bella Vista Salon (Option B) — EGN 475 Week 4 Assignment 4.1.

Flask + SQLite. Services are read from the database (schema.sql, via db.py);
the staff calendar and My Appointments pages still use sample lists in Week 4
(their tables are seeded, and they move to the database in a later week).
Prices are stored as whole cents and shown with two decimals via the
``money`` filter.
"""

import functools
import os
import sqlite3
from datetime import date, datetime, time as time_type

from flask import (
    Flask, abort, flash, g, redirect, render_template, request, session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

import db

app = Flask(__name__)
app.config["DATABASE"] = os.path.join(app.instance_path, "salon.sqlite")
# Flash messages need a secret key. The key comes from the environment in a
# real deployment; "dev" is only the fallback for this class prototype.
# Never commit a real secret key to GitHub.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev")
os.makedirs(app.instance_path, exist_ok=True)
db.init_app(app)

# ---------------------------------------------------------------------------
# Sample data still used in Week 5: the stylists (no stylists table yet).
# Appointments now live in the database (schema.sql) with the Week 5
# status workflow: requested -> confirmed -> completed, or canceled
# from requested or confirmed.
SAMPLE_STYLISTS = [
    {"id": 1, "name": "Sofia Marino", "role": "Senior Stylist"},
    {"id": 2, "name": "Elena Ruiz", "role": "Color Specialist"},
    {"id": 3, "name": "Maya Chen", "role": "Nail Artist"},
]

# The appointment status workflow, defined in one place. A move is only
# allowed if the new status is in the list for the current status.
ALLOWED_MOVES = {
    "requested": ["confirmed", "canceled"],
    "confirmed": ["completed", "canceled"],
    "completed": [],
    "canceled": [],
}


def find_by_id(records, record_id):
    """Return the dict with the given id, or None if there is no match."""
    for record in records:
        if record["id"] == record_id:
            return record
    return None


def get_services():
    """All active services from the database, ordered by category then name."""
    return db.get_db().execute(
        "SELECT id, name, category, description, duration_minutes, price_cents"
        " FROM services WHERE active = 1 ORDER BY category, name"
    ).fetchall()


def validate_service(form, exclude_id=None):
    """Check a service form and return a list of error messages (empty = OK).

    One function for both the create and the edit form, so the rules live in
    one place. ``form.get(..., type=int)`` and ``type=float`` return None for
    bad input instead of crashing. ``exclude_id`` is the service being edited,
    so saving it under its own name is not a duplicate.
    """
    errors = []
    name = form.get("name", "").strip()
    if not name:
        errors.append("A service name is required.")
    elif len(name) > 80:
        errors.append("A service name must be 80 characters or fewer.")
    else:
        # A service name must be unique (case-insensitive, ignoring extra
        # spaces), so two identical cards never appear on the services list
        # or twice in the booking dropdown.
        existing = db.get_db().execute(
            "SELECT id FROM services WHERE LOWER(name) = LOWER(?)",
            (name,),
        ).fetchone()
        if existing is not None and existing["id"] != exclude_id:
            errors.append("A service with this name already exists.")
    duration = form.get("duration_minutes", type=int)
    if duration is None:
        errors.append("Enter a duration in whole minutes.")
    elif duration < 15 or duration > 240:
        errors.append("Duration must be between 15 and 240 minutes.")
    elif duration % 15 != 0:
        errors.append(
            "Duration must be a multiple of 15 minutes: the salon books in "
            "15-minute slots, so a duration like 23 minutes cannot be scheduled."
        )
    price = form.get("price_dollars", type=float)
    price_text = form.get("price_dollars", "").strip()
    if price is None:
        errors.append("Enter a price in dollars.")
    elif price <= 0:
        errors.append("Price must be more than $0.")
    elif price > 1000:
        errors.append("Price must be $1000 or less.")
    elif "." in price_text and len(price_text.split(".")[1]) > 2:
        # 45.999 would silently round to $46.00 when stored as cents.
        errors.append("Enter a price with at most two decimal places.")
    return errors


def _minutes_since_midnight(time_text):
    """Minutes since midnight for 'HH:MM' or seeded 'H:MM AM' times."""
    text = time_text.strip().upper()
    try:
        parsed = time_type.fromisoformat(text)
        return parsed.hour * 60 + parsed.minute
    except ValueError:
        pass
    for suffix, offset in ((" AM", 0), (" PM", 12 * 60)):
        if text.endswith(suffix):
            hour_text, minute_text = text[: -len(suffix)].split(":")
            hour = int(hour_text) % 12
            return offset + hour * 60 + int(minute_text)
    return None


def validate_appointment(form):
    """Check a booking form and return a list of error messages (empty = OK)."""
    errors = []
    if not form.get("name", "").strip():
        errors.append("Your name is required.")
    elif len(form.get("name", "").strip()) > 80:
        errors.append("Your name must be 80 characters or fewer.")
    service = None
    service_id = form.get("service_id", type=int)
    if service_id is None:
        errors.append("Choose a service.")
    else:
        service = db.get_db().execute(
            "SELECT id, duration_minutes FROM services"
            " WHERE id = ? AND active = 1",
            (service_id,),
        ).fetchone()
        if service is None:
            errors.append("Choose an available service.")
    stylist_id = form.get("stylist_id", type=int)
    if stylist_id not in {stylist["id"] for stylist in SAMPLE_STYLISTS}:
        errors.append("Choose a stylist.")
        stylist_id = None
    date_text = form.get("date", "")
    day = None
    try:
        day = date.fromisoformat(date_text)
        if day < date.today():
            errors.append("Choose a date that is not in the past.")
    except ValueError:
        errors.append("Choose a date.")
    time_text = form.get("time", "")
    chosen = None
    try:
        chosen = time_type.fromisoformat(time_text)
        if not (time_type(9, 0) <= chosen <= time_type(17, 30)):
            errors.append("Choose a time between 09:00 and 17:30.")
    except ValueError:
        errors.append("Choose a time.")
    # A booking for today at a time that already passed is in the past,
    # even though the date is not.
    now = datetime.now()
    if day is not None and chosen and day == now.date() \
            and chosen < now.time():
        errors.append("Choose a time that is not in the past.")
    # The salon closes at 18:00, so an appointment must end by then.
    # A 150-minute balayage starting at 17:30 would end at 20:00.
    if service is not None and chosen:
        end_minutes = chosen.hour * 60 + chosen.minute \
            + service["duration_minutes"]
        if end_minutes > 18 * 60:
            errors.append(
                "That appointment would end after closing time (18:00)."
                " Choose an earlier time or a shorter service."
            )
    # A stylist cannot be in two places at once: reject a booking that
    # overlaps one the stylist already has that day. Canceled
    # appointments free their slot, and back-to-back is allowed.
    if service is not None and stylist_id is not None and day and chosen:
        new_start = chosen.hour * 60 + chosen.minute
        new_end = new_start + service["duration_minutes"]
        existing = db.get_db().execute(
            "SELECT a.time, s.duration_minutes FROM appointments a"
            " JOIN services s ON s.id = a.service_id"
            " WHERE a.stylist_id = ? AND a.date = ?"
            " AND a.status != 'canceled'",
            (stylist_id, date_text),
        ).fetchall()
        for row in existing:
            start = _minutes_since_midnight(row["time"])
            if start is None:
                continue
            end = start + row["duration_minutes"]
            if new_start < end and start < new_end:
                errors.append(
                    "That stylist is already booked at that time."
                    " Choose another time or stylist."
                )
                break
    return errors


# ---------------------------------------------------------------------------
# Jinja helpers
# ---------------------------------------------------------------------------

@app.template_filter("money")
def money_filter(price_cents):
    """Show a price stored in whole cents with two decimals, e.g. $45.00."""
    # Integer arithmetic, not float division: 4500 cents -> $45.00 exactly.
    dollars, cents = divmod(int(price_cents), 100)
    return f"${dollars}.{cents:02d}"


@app.context_processor
def lookup_helpers():
    """Helpers so templates can look up a service/stylist by id."""

    def service_for(service_id):
        return db.get_db().execute(
            "SELECT * FROM services WHERE id = ?", (service_id,)
        ).fetchone()

    def stylist_for(stylist_id):
        return find_by_id(SAMPLE_STYLISTS, stylist_id)

    def status_label(status):
        return status

    return {
        "service_for": service_for,
        "stylist_for": stylist_for,
        "status_label": status_label,
    }


# ---------------------------------------------------------------------------
# Who is logged in (Part 4): loaded before every request, so templates and
# views can use g.user. The session only stores the user id, never a password.
# ---------------------------------------------------------------------------

@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        g.user = db.get_db().execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()


# ---------------------------------------------------------------------------
# Register, log in, log out (Part 3)
# ---------------------------------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    """Create a client account. GET shows the form, POST saves it."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        errors = []
        if not username:
            errors.append("A username is required.")
        elif len(username) > 30:
            errors.append("A username must be 30 characters or fewer.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters.")
        elif not password.strip():
            errors.append("Password must not be only spaces.")
        if errors:
            return render_template(
                "register.html", errors=errors, username=username,
            ), 400
        database = db.get_db()
        # Usernames are unique ignoring case, so LUCIA cannot become a
        # second account that looks like lucia. The UNIQUE constraint
        # alone is case-sensitive and would allow it.
        existing = database.execute(
            "SELECT id FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
        if existing is not None:
            return render_template(
                "register.html",
                errors=["That username is taken."],
                username=username,
            ), 400
        try:
            database.execute(
                "INSERT INTO users (username, password_hash, role)"
                " VALUES (?, ?, 'client')",
                (username, generate_password_hash(password)),
            )
            database.commit()
        except sqlite3.IntegrityError:
            # The username is UNIQUE, so a second account with the same name
            # fails here instead of crashing.
            return render_template(
                "register.html",
                errors=["That username is taken."],
                username=username,
            ), 400
        flash("Account created. Please log in.")
        return redirect(url_for("login"))
    return render_template("register.html", errors=[], username="")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log in. GET shows the form, POST checks the password."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db.get_db().execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
            (username,)
        ).fetchone()
        if user is None or not check_password_hash(
            user["password_hash"], password
        ):
            # One message for both cases, so a wrong guess does not tell an
            # attacker whether the username exists.
            return render_template(
                "login.html",
                errors=["Incorrect username or password."],
                username=username,
            ), 400
        # A fresh session, then remember who logged in. Clearing first stops
        # an old session from carrying over into the new login.
        session.clear()
        session["user_id"] = user["id"]
        flash(f"Welcome back, {user['username']}.")
        return redirect(url_for("index"))
    return render_template("login.html", errors=[], username="")


@app.route("/logout")
def logout():
    """Log out: clear the session and go home."""
    session.clear()
    flash("You are logged out.")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Route protection (Part 5)
# ---------------------------------------------------------------------------

def login_required(view):
    """Only let logged-in users through; guests go to the login page."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        return view(**kwargs)
    return wrapped_view


def staff_required(view):
    """Only let staff through; anyone else gets a 403.

    I wrote this one myself: it checks the role on g.user and stops the
    request with abort(403) when the role is not staff. It sits under
    @login_required on every staff route, so g.user is never None here —
    a guest is redirected to the login page before this check runs.
    """
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user["role"] != "staff":
            abort(403)
        return view(**kwargs)
    return wrapped_view


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    featured = db.get_db().execute(
        "SELECT id, name, category, description, duration_minutes, price_cents"
        " FROM services WHERE active = 1 ORDER BY id LIMIT 3"
    ).fetchall()
    return render_template("index.html", featured=featured)


@app.route("/services")
def services():
    all_services = get_services()
    # Group services by category, keeping the order they first appear in.
    grouped = {}
    for service in all_services:
        grouped.setdefault(service["category"], []).append(service)
    unavailable = db.get_db().execute(
        "SELECT id, name, category, description, duration_minutes, price_cents"
        " FROM services WHERE active = 0 ORDER BY category, name"
    ).fetchall()
    return render_template(
        "services.html", services=all_services, grouped_services=grouped,
        unavailable=unavailable,
    )


@app.route("/services/<int:service_id>")
def service_detail(service_id):
    service = db.get_db().execute(
        "SELECT * FROM services WHERE id = ?", (service_id,)
    ).fetchone()
    if service is None:
        abort(404)
    related = db.get_db().execute(
        "SELECT id, name, category, description, duration_minutes, price_cents"
        " FROM services WHERE category = ? AND id != ? AND active = 1"
        " ORDER BY name LIMIT 3",
        (service["category"], service["id"]),
    ).fetchall()
    return render_template("service.html", service=service, related=related)


@app.route("/admin/services/new", methods=["GET", "POST"])
@login_required
@staff_required
def service_new():
    """Staff form to add a service. GET shows the form, POST saves it."""
    if request.method == "POST":
        errors = validate_service(request.form)
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "Hair").strip() or "Hair"
        description = request.form.get("description", "").strip()
        duration_raw = request.form.get("duration_minutes", "")
        price_raw = request.form.get("price_dollars", "")
        if errors:
            return render_template(
                "service_new.html", errors=errors,
                name=name, category=category, description=description,
                duration_minutes=duration_raw, price_dollars=price_raw,
            ), 400
        duration_minutes = request.form.get("duration_minutes", type=int)
        price_cents = int(round(request.form.get("price_dollars", type=float) * 100))
        database = db.get_db()
        database.execute(
            "INSERT INTO services (name, category, description,"
            " duration_minutes, price_cents, active)"
            " VALUES (?, ?, ?, ?, ?, 1)",
            (name, category, description, duration_minutes, price_cents),
        )
        database.commit()
        flash(f"Added {name}.")
        return redirect(url_for("services"))
    return render_template(
        "service_new.html", errors=[],
        name="", category="Hair", description="",
        duration_minutes="", price_dollars="",
    )


@app.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
@login_required
@staff_required
def service_edit(service_id):
    """Staff form to edit a service. GET shows the current values, POST saves."""
    service = db.get_db().execute(
        "SELECT * FROM services WHERE id = ?", (service_id,)
    ).fetchone()
    if service is None:
        abort(404)
    if request.method == "POST":
        errors = validate_service(request.form, exclude_id=service_id)
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "Hair").strip() or "Hair"
        description = request.form.get("description", "").strip()
        duration_raw = request.form.get("duration_minutes", "")
        price_raw = request.form.get("price_dollars", "")
        if errors:
            return render_template(
                "service_edit.html", service=service, errors=errors,
                name=name, category=category, description=description,
                duration_minutes=duration_raw, price_dollars=price_raw,
            ), 400
        duration_minutes = request.form.get("duration_minutes", type=int)
        price_cents = int(round(request.form.get("price_dollars", type=float) * 100))
        database = db.get_db()
        database.execute(
            "UPDATE services SET name = ?, category = ?, description = ?,"
            " duration_minutes = ?, price_cents = ? WHERE id = ?",
            (name, category, description, duration_minutes, price_cents, service_id),
        )
        database.commit()
        flash(f"Updated {name}.")
        return redirect(url_for("services"))
    return render_template(
        "service_edit.html", service=service, errors=[],
        name=service["name"], category=service["category"],
        description=service["description"],
        duration_minutes=str(service["duration_minutes"]),
        price_dollars=f"{service['price_cents'] / 100:.2f}",
    )


@app.route("/services/<int:service_id>/delete", methods=["POST"])
@login_required
@staff_required
def service_delete(service_id):
    """Delete a service. POST only, so a plain link can never delete anything.

    A service that already has appointments is not deleted: it is marked
    unavailable (active = 0) instead, so the old appointments still make sense.
    """
    database = db.get_db()
    service = database.execute(
        "SELECT * FROM services WHERE id = ?", (service_id,)
    ).fetchone()
    if service is None:
        abort(404)
    has_appointments = database.execute(
        "SELECT COUNT(*) FROM appointments WHERE service_id = ?",
        (service_id,),
    ).fetchone()[0] > 0
    if has_appointments:
        database.execute(
            "UPDATE services SET active = 0 WHERE id = ?", (service_id,)
        )
        database.commit()
        flash(
            f"{service['name']} has appointments, so it was marked "
            "unavailable instead of deleted."
        )
    else:
        database.execute("DELETE FROM services WHERE id = ?", (service_id,))
        database.commit()
        flash(f"Deleted {service['name']}.")
    return redirect(url_for("services"))


@app.route("/book", methods=["GET", "POST"])
@login_required
def book():
    """Book an appointment. GET shows the form, POST saves it as requested."""
    if request.method == "POST":
        errors = validate_appointment(request.form)
        values = {
            "name": request.form.get("name", ""),
            "service_id": request.form.get("service_id", ""),
            "stylist_id": request.form.get("stylist_id", ""),
            "date": request.form.get("date", ""),
            "time": request.form.get("time", ""),
        }
        if errors:
            return render_template(
                "book.html", services=get_services(), stylists=SAMPLE_STYLISTS,
                errors=errors, **values,
            ), 400
        database = db.get_db()
        database.execute(
            "INSERT INTO appointments (user_id, service_id, stylist_id,"
            " client_name, date, time, status)"
            " VALUES (?, ?, ?, ?, ?, ?, 'requested')",
            (g.user["id"], values["service_id"], values["stylist_id"] or 1,
             values["name"].strip(), values["date"], values["time"]),
        )
        database.commit()
        flash("Appointment requested.")
        return redirect(url_for("appointments"))
    return render_template(
        "book.html", services=get_services(), stylists=SAMPLE_STYLISTS,
        errors=[], name="", service_id="", stylist_id="", date="", time="",
    )


@app.route("/calendar")
@login_required
@staff_required
def calendar():
    appointments = db.get_db().execute(
        "SELECT a.*, s.name AS service_name, s.duration_minutes"
        " FROM appointments a JOIN services s ON s.id = a.service_id"
        " ORDER BY a.date, a.time"
    ).fetchall()
    by_stylist = {stylist["id"]: [] for stylist in SAMPLE_STYLISTS}
    for appointment in appointments:
        by_stylist.setdefault(appointment["stylist_id"], []).append(appointment)
    return render_template(
        "calendar.html",
        stylists=SAMPLE_STYLISTS,
        by_stylist=by_stylist,
        allowed_moves=ALLOWED_MOVES,
    )


@app.route("/appointments/<int:appointment_id>/cancel", methods=["POST"])
@login_required
def appointment_cancel(appointment_id):
    """Let a client cancel their own appointment. POST only.

    A client may cancel only their own appointment (staff may cancel any),
    and only from requested or confirmed, the same moves the staff calendar
    allows. Anything else changes nothing and flashes why.
    """
    database = db.get_db()
    appointment = database.execute(
        "SELECT * FROM appointments WHERE id = ?", (appointment_id,)
    ).fetchone()
    if appointment is None:
        abort(404)
    if g.user["role"] != "staff" and appointment["user_id"] != g.user["id"]:
        abort(403)
    if "canceled" not in ALLOWED_MOVES.get(appointment["status"], []):
        flash(
            "That appointment cannot be canceled: it is already "
            f"{appointment['status']}."
        )
        return redirect(url_for("appointments"))
    database.execute(
        "UPDATE appointments SET status = 'canceled' WHERE id = ?",
        (appointment_id,),
    )
    database.commit()
    flash("Appointment canceled.")
    return redirect(url_for("appointments"))


@app.route("/appointments/<int:appointment_id>/status", methods=["POST"])
@login_required
@staff_required
def appointment_status(appointment_id):
    """Move an appointment to its next status. POST only.

    The move must be allowed by ALLOWED_MOVES for the current status.
    An invalid move changes nothing and flashes an error instead.
    """
    database = db.get_db()
    appointment = database.execute(
        "SELECT * FROM appointments WHERE id = ?", (appointment_id,)
    ).fetchone()
    if appointment is None:
        abort(404)
    new_status = request.form.get("status", "")
    if new_status not in ALLOWED_MOVES.get(appointment["status"], []):
        flash(
            f"Cannot move an appointment from {appointment['status']} to "
            f"{new_status or 'that status'}."
        )
        return redirect(url_for("calendar"))
    database.execute(
        "UPDATE appointments SET status = ? WHERE id = ?",
        (new_status, appointment_id),
    )
    database.commit()
    flash(f"Appointment moved to {new_status}.")
    return redirect(url_for("calendar"))


@app.route("/appointments")
@login_required
def appointments():
    # Ownership rule: a client sees only their own appointments. Staff see
    # all of them — they need the full list to run the salon, and the staff
    # calendar already shows every appointment anyway.
    if g.user["role"] == "staff":
        rows = db.get_db().execute(
            "SELECT * FROM appointments ORDER BY date, time"
        ).fetchall()
    else:
        rows = db.get_db().execute(
            "SELECT * FROM appointments WHERE user_id = ? ORDER BY date, time",
            (g.user["id"],),
        ).fetchall()
    return render_template(
        "appointments.html", appointments=rows
    )


@app.errorhandler(403)
def forbidden(error):
    return render_template("403.html"), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)
