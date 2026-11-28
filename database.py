"""
SQLite storage for the Leave Manager.

All SQL lives here so the routes in app.py only call named functions.
The database file is created and seeded automatically on first run.
"""

import os
import sqlite3
from datetime import datetime, timedelta

from flask import g
from werkzeug.security import generate_password_hash

from leave_rules import INITIAL_LEAVE_BALANCE

DATABASE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leave.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('employee', 'manager')),
    balance       INTEGER
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users (id),
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    days        INTEGER NOT NULL,
    reason      TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'Pending'
                CHECK (status IN ('Pending', 'Approved', 'Rejected')),
    created_at  TEXT NOT NULL,
    decided_at  TEXT
);

CREATE TABLE IF NOT EXISTS login_attempts (
    username     TEXT PRIMARY KEY,
    failures     INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT
);
"""

# (username, password, full name, role) - demo accounts created on first run
SEED_USERS = [
    ("manager", "manager123", "Priya Sharma", "manager"),
    ("alice", "alice123", "Alice Fernandes", "employee"),
    ("rahul", "rahul123", "Rahul Mehta", "employee"),
    ("neha", "neha123", "Neha Iyer", "employee"),
]

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"


# ---------------------------------------------------------------- connection

def get_db():
    """Return one connection per request, stored on Flask's `g` object."""
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(_error=None):
    """Close the request's connection (registered as a teardown handler)."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create tables and seed demo users if the database is empty."""
    db = sqlite3.connect(DATABASE_PATH)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO users (username, password_hash, full_name, role, balance) VALUES (?, ?, ?, ?, ?)",
            [
                (username, generate_password_hash(password), name, role,
                 INITIAL_LEAVE_BALANCE if role == "employee" else None)
                for username, password, name, role in SEED_USERS
            ],
        )
    db.commit()
    db.close()


def now_stamp():
    return datetime.now().strftime(TIMESTAMP_FORMAT)


# --------------------------------------------------------------------- users

def get_user_by_id(user_id):
    return get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def get_user_by_username(username):
    return get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def count_employees():
    return get_db().execute("SELECT COUNT(*) FROM users WHERE role = 'employee'").fetchone()[0]


def get_employees():
    return get_db().execute(
        "SELECT * FROM users WHERE role = 'employee' ORDER BY full_name"
    ).fetchall()


# ------------------------------------------------------------ login attempts

def get_lock_expiry(username):
    """Return the datetime until which this username is blocked, or None."""
    row = get_db().execute(
        "SELECT locked_until FROM login_attempts WHERE username = ?", (username,)
    ).fetchone()
    if row is None or row["locked_until"] is None:
        return None
    locked_until = datetime.strptime(row["locked_until"], TIMESTAMP_FORMAT)
    if datetime.now() >= locked_until:
        clear_failed_logins(username)      # block has expired
        return None
    return locked_until


def record_failed_login(username, max_attempts, lockout_minutes):
    """Add one failure; lock the username once it reaches max_attempts. Returns the failure count."""
    db = get_db()
    db.execute(
        "INSERT INTO login_attempts (username, failures) VALUES (?, 1) "
        "ON CONFLICT (username) DO UPDATE SET failures = failures + 1",
        (username,),
    )
    failures = db.execute(
        "SELECT failures FROM login_attempts WHERE username = ?", (username,)
    ).fetchone()[0]
    if failures >= max_attempts:
        locked_until = (datetime.now() + timedelta(minutes=lockout_minutes)).strftime(TIMESTAMP_FORMAT)
        db.execute("UPDATE login_attempts SET locked_until = ? WHERE username = ?", (locked_until, username))
    db.commit()
    return failures


def clear_failed_logins(username):
    db = get_db()
    db.execute("DELETE FROM login_attempts WHERE username = ?", (username,))
    db.commit()


# ------------------------------------------------------------ leave requests

def get_requests_for_user(user_id):
    """Full request history for one employee, newest first."""
    return get_db().execute(
        "SELECT * FROM leave_requests WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ).fetchall()


def get_active_requests_for_user(user_id):
    """Pending and Approved requests, used for the overlap rule."""
    return get_db().execute(
        "SELECT * FROM leave_requests WHERE user_id = ? AND status IN ('Pending', 'Approved')",
        (user_id,),
    ).fetchall()


def create_leave_request(user_id, start, end, days, reason):
    db = get_db()
    db.execute(
        "INSERT INTO leave_requests (user_id, start_date, end_date, days, reason, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, start.isoformat(), end.isoformat(), days, reason.strip(), now_stamp()),
    )
    db.commit()


def get_pending_requests():
    """All pending requests with the employee's name and current balance, earliest leave first."""
    return get_db().execute(
        "SELECT lr.*, u.full_name, u.username, u.balance "
        "FROM leave_requests lr JOIN users u ON u.id = lr.user_id "
        "WHERE lr.status = 'Pending' ORDER BY lr.start_date, lr.id"
    ).fetchall()


def get_all_requests():
    """Every leave request with the employee's name, used by the manager dashboard."""
    return get_db().execute(
        "SELECT lr.*, u.full_name, u.username "
        "FROM leave_requests lr JOIN users u ON u.id = lr.user_id ORDER BY lr.start_date"
    ).fetchall()


def count_pending():
    return get_db().execute(
        "SELECT COUNT(*) FROM leave_requests WHERE status = 'Pending'"
    ).fetchone()[0]


def get_request_with_employee(leave_id):
    return get_db().execute(
        "SELECT lr.*, u.full_name, u.balance "
        "FROM leave_requests lr JOIN users u ON u.id = lr.user_id WHERE lr.id = ?",
        (leave_id,),
    ).fetchone()


def approve_request(leave_id, user_id, days):
    """
    Mark the request Approved and deduct the days in a single transaction.
    The WHERE clauses guard against double approval and a negative balance.
    Returns True if the approval was applied.
    """
    db = get_db()
    try:
        updated = db.execute(
            "UPDATE leave_requests SET status = 'Approved', decided_at = ? "
            "WHERE id = ? AND status = 'Pending'",
            (now_stamp(), leave_id),
        ).rowcount
        deducted = db.execute(
            "UPDATE users SET balance = balance - ? WHERE id = ? AND balance >= ?",
            (days, user_id, days),
        ).rowcount
        if updated != 1 or deducted != 1:
            db.rollback()
            return False
        db.commit()
        return True
    except sqlite3.Error:
        db.rollback()
        return False


def reject_request(leave_id):
    db = get_db()
    updated = db.execute(
        "UPDATE leave_requests SET status = 'Rejected', decided_at = ? WHERE id = ? AND status = 'Pending'",
        (now_stamp(), leave_id),
    ).rowcount
    db.commit()
    return updated == 1
