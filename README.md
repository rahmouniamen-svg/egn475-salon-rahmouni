# Bella Vista Salon

A Flask + SQLite appointment booker for a small hair and beauty salon:
clients browse services and book appointments, and staff manage the
calendar and the service menu.

**Live site:** https://rahmouniamen.pythonanywhere.com

## Option and target users

Option B: Appointment booker. The target users are the clients of a
small salon like Bella Vista, who want to see services, prices, and
durations and book from their phone, and the salon staff, who need
one calendar showing every stylist's appointments and a simple way to
confirm, complete, or cancel them.

## Features

- Service menu grouped by category, with prices and durations, stored
  in SQLite and shown from the database
- Service detail pages, with a custom 404 page for missing services
- Register, log in, and log out, with two roles: client and staff
- Booking form with server-side validation: opening hours, no past
  times, no double-booking the same stylist, realistic prices
- My Appointments page where a client sees and cancels only their
  own appointments
- Staff calendar, one column per stylist, with status buttons for
  the allowed workflow: requested, confirmed, completed, or canceled
- Staff-only service management: add, edit, and delete services
  (a service with appointments is marked unavailable instead)
- 99 automated tests with pytest covering the happy paths, roles,
  validation, and edge cases found in bug-bash testing

## Screenshots

Services menu:

![Services](docs/screenshots/services.png)

Booking form (logged in as a client):

![Booking form](docs/screenshots/booking.png)

My Appointments (client view):

![My Appointments](docs/screenshots/my-appointments.png)

Staff calendar with status buttons (logged in as staff):

![Staff calendar](docs/screenshots/staff-calendar.png)

## Run it locally

```bash
git clone https://github.com/rahmouniamen-svg/egn475-salon-rahmouni.git
cd egn475-salon-rahmouni
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app app init-db
flask --app app run --debug
```

Then visit http://127.0.0.1:5000/ and click through every screen.
`flask --app app init-db` creates `instance/egn475.sqlite` from
`schema.sql` and seeds the services, appointments, and the two demo
accounts below. The secret key is read from the `SECRET_KEY`
environment variable, with a development fallback.

## Demo accounts

Test passwords only, used nowhere else:

| Role | Username | Password |
|---|---|---|
| Client | `lucia` | `lucia1234` |
| Staff | `sofia` | `sofia1234` |

## Tests

```bash
python -m pytest -q
```

99 tests pass.

## How I used Copilot

I used Copilot as a reviewer and a second opinion, not as the author
of the app. When I asked it for the edit and delete routes, it
pointed out they were already implemented and quoted my own code
back, so no Copilot code was kept there. When I asked it for a
`staff_required` decorator, it wrote a Flask-Login version using
`current_user`; I rejected it because this app loads the user into
`g.user` from the session and does not use Flask-Login, and kept my
own decorator. The detailed prompt-by-prompt log is in each week's
assignment PDF. Muse (a different AI assistant) also helped with
testing, bug fixing, and deployment preparation, and that use is
disclosed in the assignment PDFs too.

## Known limitations and next steps

- Stylists are a fixed list in the code; there is no stylists table
  or staff account management yet.
- No online payments, reminders, or email confirmations.
- The phone layout works but the navigation wraps awkwardly at
  small widths.
- Next steps: a stylists table with per-stylist working hours,
  reminder emails, and a cleaner mobile navigation.
