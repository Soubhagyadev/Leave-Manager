# Leave Manager

A small Flask web application for managing employee leave (MCA Semester I, E1CAB603, Set D).

Built with **Python, Flask, Jinja2 templates, HTML and vanilla CSS**, with no JavaScript. Data is stored in SQLite (Python's built-in `sqlite3`).

## Run

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000

The database file `leave.db` is created and seeded automatically on first run. Delete it to start fresh.

## Demo accounts

| Role     | Username  | Password    |
|----------|-----------|-------------|
| Manager  | manager   | manager123  |
| Employee | alice     | alice123    |
| Employee | rahul     | rahul123    |
| Employee | neha      | neha123     |

## Features and rules

| Requirement | Where |
|---|---|
| Login with error on wrong details; blocked after 3 failed attempts (5-minute lockout per username) | `app.py` → `attempt_login`, `database.py` → login attempts |
| Only logged-in users can open pages; Logout clears the session | `login_required`, `/logout` |
| Every employee starts with 12 days | `leave_rules.INITIAL_LEAVE_BALANCE` |
| From date not in the past, to date not before from date, no overlap with Pending/Approved leave | `leave_rules.validate_leave_request` |
| Sundays not counted | `leave_rules.count_leave_days` |
| Approval blocked if days exceed balance; balance reduced on approval | `leave_rules.approval_error`, `database.approve_request` |
| Employee dashboard: balance and request history | `templates/employee_dashboard.html` |
| Manager dashboard: pending requests with employee name and days; manager cannot apply | `templates/manager_dashboard.html`, `role_required` |

## Project structure

```
app.py              routes, sessions and access control
leave_rules.py      business rules (pure Python, no Flask)
database.py         SQLite schema, seed data and queries
templates/          Jinja2 templates (base, layout, login, dashboards, apply)
static/css/         stylesheet
static/fonts/       self-hosted Schibsted Grotesk and IBM Plex Mono fonts
```
