"""SQLite helper for Bella Vista Salon, following the Flask tutorial pattern.

One connection per request, stored on ``g`` and closed at the end of the
request. ``flask --app app init-db`` runs schema.sql to (re)create the tables.
"""

import sqlite3

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        # Rows act like dictionaries: row["name"] works in views and templates.
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    with current_app.open_resource("schema.sql") as f:
        db.executescript(f.read().decode("utf8"))


def seed_users(db=None):
    """Create the two seed accounts with real password hashes.

    A hash cannot be written by hand in schema.sql, so the users live here.
    lucia is a client (id 1, so the seeded appointments belong to her) and
    sofia is staff (id 2). Passwords are 'lucia1234' and 'sofia1234'.
    """
    database = db if db is not None else get_db()
    for username, password, role in (
        ("lucia", "lucia1234", "client"),
        ("sofia", "sofia1234", "staff"),
    ):
        database.execute(
            "INSERT INTO users (username, password_hash, role)"
            " VALUES (?, ?, ?)",
            (username, generate_password_hash(password), role),
        )
    database.commit()


@click.command("init-db")
def init_db_command():
    """Clear the existing data and create new tables."""
    init_db()
    seed_users()
    click.echo("Initialized the database.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
