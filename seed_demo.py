"""
Optional demo data seeder for Leave Manager.

Run with:  python seed_demo.py
Adds three extra employees and a year of realistic leave history so the
manager dashboard charts have meaningful data to display.
"""

import sqlite3
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import database
from leave_rules import INITIAL_LEAVE_BALANCE, count_leave_days

EXTRA_EMPLOYEES = [
    ("arjun", "arjun123", "Arjun Nair", "employee"),
    ("meera", "meera123", "Meera Pillai", "employee"),
    ("kabir", "kabir123", "Kabir Singh", "employee"),
]


def seed():
    database.init_db()
    db = sqlite3.connect(database.DATABASE_PATH)
    db.row_factory = sqlite3.Row

    for username, password, name, role in EXTRA_EMPLOYEES:
        db.execute(
            "INSERT OR IGNORE INTO users (username, password_hash, full_name, role, balance) "
            "VALUES (?, ?, ?, ?, ?)",
            (username, generate_password_hash(password), name, role, INITIAL_LEAVE_BALANCE),
        )

    db.execute("DELETE FROM leave_requests")
    db.execute("UPDATE users SET balance = ? WHERE role = 'employee'", (INITIAL_LEAVE_BALANCE,))

    users = {row["username"]: row["id"] for row in db.execute("SELECT id, username FROM users")}
    today = date.today()
    y = today.year
    next_mon = today + timedelta(days=(7 - today.weekday()) % 7 or 7)

    # (username, start, end, reason, status, created, decided)
    samples = [
        ("alice", date(y, 1, 12), date(y, 1, 14), "Family gathering in Kochi", "Approved", f"{y}-01-05 09:30", f"{y}-01-06 11:00"),
        ("rahul", date(y, 2, 19), date(y, 2, 20), "Dental procedure", "Approved", f"{y}-02-12 10:15", f"{y}-02-12 16:40"),
        ("neha",  date(y, 3, 9),  date(y, 3, 12), "Sister's wedding", "Approved", f"{y}-02-25 14:00", f"{y}-02-26 09:50"),
        ("arjun", date(y, 4, 15), date(y, 4, 18), "Trip to Coorg", "Approved", f"{y}-04-02 11:20", f"{y}-04-03 10:10"),
        ("meera", date(y, 5, 4),  date(y, 5, 6),  "Home renovation work", "Approved", f"{y}-04-28 09:05", f"{y}-04-28 15:30"),
        ("kabir", date(y, 5, 22), date(y, 5, 23), "Personal errand", "Rejected", f"{y}-05-18 16:00", f"{y}-05-19 10:00"),
        ("alice", date(y, 6, 8),  date(y, 6, 11), "Annual vacation", "Approved", f"{y}-05-29 10:00", f"{y}-05-30 14:20"),
        ("rahul", date(y, 7, 13), date(y, 7, 17), "Family visit to Jaipur", "Approved", f"{y}-07-01 09:45", f"{y}-07-02 11:30"),
        ("arjun", date(y, 8, 17), date(y, 8, 19), "Medical checkup and rest", "Approved", f"{y}-08-10 13:15", f"{y}-08-11 09:20"),
        ("meera", date(y, 9, 14), date(y, 9, 18), "Travel to Himachal", "Approved", f"{y}-09-01 10:40", f"{y}-09-02 12:00"),
        ("neha",  date(y, 10, 5), date(y, 10, 7), "Festival break", "Approved", f"{y}-09-24 15:10", f"{y}-09-25 11:15"),
        ("kabir", date(y, 10, 26), date(y, 10, 29), "Wedding in Pune", "Approved", f"{y}-10-15 09:30", f"{y}-10-16 10:45"),
        ("rahul", date(y, 11, 2), date(y, 11, 5), "Extended Diwali break", "Rejected", f"{y}-10-22 14:20", f"{y}-10-23 09:30"),
        # Currently away / overlapping today
        ("kabir", today - timedelta(days=1), today + timedelta(days=1), "Out of station for family event", "Approved",
         (today - timedelta(days=6)).isoformat() + " 10:00", (today - timedelta(days=5)).isoformat() + " 11:30"),
        # Pending requests for the manager to review
        ("alice", next_mon, next_mon + timedelta(days=2), "Short break in Pondicherry", "Pending",
         today.isoformat() + " 09:10", None),
        ("neha",  next_mon + timedelta(days=3), next_mon + timedelta(days=5), "Attending developer workshop", "Pending",
         today.isoformat() + " 09:25", None),
        ("meera", next_mon + timedelta(days=7), next_mon + timedelta(days=13), "Year-end family trip to Kerala", "Pending",
         today.isoformat() + " 09:40", None),
        ("arjun", next_mon + timedelta(days=14), next_mon + timedelta(days=21), "Long winter holiday (exceeds balance)", "Pending",
         today.isoformat() + " 09:50", None),
    ]

    for username, start, end, reason, status, created, decided in samples:
        days = count_leave_days(start, end)
        if days == 0:
            continue
        uid = users[username]
        db.execute(
            "INSERT INTO leave_requests (user_id, start_date, end_date, days, reason, status, created_at, decided_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (uid, start.isoformat(), end.isoformat(), days, reason, status, created, decided),
        )
        if status == "Approved":
            db.execute("UPDATE users SET balance = MAX(0, balance - ?) WHERE id = ?", (days, uid))

    db.commit()
    db.close()
    print(f"Seeded {len(samples)} leave requests across {len(users) - 1} employees.")


if __name__ == "__main__":
    seed()
