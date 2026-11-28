# Leave Manager

A small Flask web application for managing employee leave (MCA Semester I, E1CAB603, Set D).

Built with **Python, Flask, Jinja2 templates, HTML and vanilla CSS**, with no JavaScript. Charts on the manager dashboard are drawn on the server as HTML, CSS and inline SVG. Data is stored in SQLite (Python's built-in `sqlite3`).

## Run

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000

The database file `leave.db` is created automatically on first run with one manager and three employee accounts. Delete it to start fresh. Login details are shared separately and are not stored in this repository.

### Optional sample data

```bash
python seed_demo.py
```

Resets all leave requests and fills the database with a year of sample history (and three extra employees) so the manager dashboard charts have data to show. Historical records are inserted directly and are not subject to the "no past dates" rule that applies to new requests.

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
| Manager approvals: pending requests with employee name and days; manager cannot apply | `templates/approvals.html`, `role_required` |
| Manager dashboard: leave by month, status split, busiest weekdays, team balances, who is away, recent decisions | `insights.py`, `templates/manager_dashboard.html` |

## Project structure

```
app.py              routes, sessions and access control
leave_rules.py      business rules (pure Python, no Flask)
insights.py         numbers and chart geometry for the manager dashboard
database.py         SQLite schema, seed data and queries
seed_demo.py        optional sample data for demos
templates/          Jinja2 templates (base, layout, login, dashboards, approvals, apply)
static/css/         stylesheet
static/fonts/       self-hosted Schibsted Grotesk and IBM Plex Mono fonts
```
