"""
Leave Manager - Flask application.

This file only holds routes and access control.
  - leave_rules.py : business rules (day counting, validation, approval checks)
  - database.py    : SQLite storage
  - templates/     : Jinja2 HTML templates
  - static/css/    : stylesheet
Run with:  python app.py   then open http://127.0.0.1:5000
"""

import os
import secrets
from datetime import date, datetime
from functools import wraps

from flask import Flask, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

import database
import insights
import leave_rules

MAX_LOGIN_ATTEMPTS = 3
LOCKOUT_MINUTES = 5

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.teardown_appcontext(database.close_db)
database.init_db()


# ------------------------------------------------------------ template helpers

app.add_template_filter(leave_rules.format_date, "pretty_date")


@app.context_processor
def inject_globals():
    """Values available in every template."""
    pending_badge = (
        database.count_pending()
        if g.get("user") and g.user["role"] == "manager"
        else 0
    )
    return {
        "today_label": date.today().strftime("%A, %d %B %Y"),
        "initial_balance": leave_rules.INITIAL_LEAVE_BALANCE,
        "pending_badge": pending_badge,
    }


# -------------------------------------------------------------- access control

@app.before_request
def load_logged_in_user():
    """Attach the logged-in user (or None) to `g` for every request."""
    user_id = session.get("user_id")
    g.user = database.get_user_by_id(user_id) if user_id else None
    if user_id and g.user is None:      # user row no longer exists
        session.clear()


@app.after_request
def prevent_caching(response):
    """Stop the browser showing protected pages from cache after logout."""
    response.headers["Cache-Control"] = "no-store"
    return response


def login_required(view):
    """Redirect to the login page unless someone is signed in."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please sign in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(role, message):
    """Allow the view only for users with the given role."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user["role"] != role:
                flash(message, "error")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------- auth routes

@app.route("/")
def index():
    return redirect(url_for("dashboard" if g.user else "login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))

    error = None
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        error = attempt_login(username, password)
        if error is None:
            return redirect(url_for("dashboard"))

    return render_template("login.html", error=error, username=username)


def attempt_login(username, password):
    """Check credentials and the 3-attempt rule. Returns an error message, or None on success."""
    if not username or not password:
        return "Enter both your username and password."

    locked_until = database.get_lock_expiry(username)
    if locked_until:
        return (f"Sign-in is blocked after {MAX_LOGIN_ATTEMPTS} failed attempts. "
                f"Try again after {locked_until.strftime('%H:%M')}.")

    user = database.get_user_by_username(username)
    if user is None or not check_password_hash(user["password_hash"], password):
        failures = database.record_failed_login(username, MAX_LOGIN_ATTEMPTS, LOCKOUT_MINUTES)
        remaining = MAX_LOGIN_ATTEMPTS - failures
        if remaining <= 0:
            return (f"Incorrect username or password. Sign-in is now blocked for "
                    f"{LOCKOUT_MINUTES} minutes after {MAX_LOGIN_ATTEMPTS} failed attempts.")
        return (f"Incorrect username or password. {remaining} "
                f"attempt{'s' if remaining != 1 else ''} left before sign-in is blocked.")

    database.clear_failed_logins(username)
    session.clear()
    session["user_id"] = user["id"]
    return None


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


# ----------------------------------------------------------------- dashboards

@app.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"] == "manager":
        return manager_dashboard()
    return employee_dashboard()


def employee_dashboard():
    """Balance plus the full request history."""
    leaves = database.get_requests_for_user(g.user["id"])
    summary = {
        "used": sum(l["days"] for l in leaves if l["status"] == "Approved"),
        "pending_count": sum(1 for l in leaves if l["status"] == "Pending"),
        "pending_days": sum(l["days"] for l in leaves if l["status"] == "Pending"),
        "rejected_count": sum(1 for l in leaves if l["status"] == "Rejected"),
    }
    return render_template("employee_dashboard.html", leaves=leaves, summary=summary,
                           balance=g.user["balance"])


def manager_dashboard():
    """Detailed insights overview plus pending requests."""
    overview = insights.build_overview(
        database.get_all_requests(),
        database.get_employees(),
        date.today(),
    )
    pending = database.get_pending_requests()
    return render_template("manager_dashboard.html", overview=overview, pending=pending)


@app.route("/approvals")
@login_required
@role_required("manager", "Only the manager can view leave approvals.")
def approvals():
    """Focused queue of all pending leave requests."""
    pending = database.get_pending_requests()
    return render_template(
        "approvals.html",
        pending=pending,
        pending_days=sum(l["days"] for l in pending),
        employee_count=database.count_employees(),
        waiting_employees=len({l["user_id"] for l in pending}),
    )


# -------------------------------------------------------------- employee only

@app.route("/apply", methods=["GET", "POST"])
@login_required
@role_required("employee", "Managers approve leave and cannot apply for it.")
def apply_leave():
    form = {"start_date": "", "end_date": "", "reason": ""}
    errors = []

    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in form}
        result = leave_rules.validate_leave_request(
            form["start_date"], form["end_date"], form["reason"],
            database.get_active_requests_for_user(g.user["id"]),
            date.today(),
        )
        if result.is_valid:
            database.create_leave_request(g.user["id"], result.start, result.end,
                                          result.days, form["reason"])
            flash(f"Leave request for {result.days} day{'s' if result.days != 1 else ''} "
                  f"submitted for approval.", "success")
            return redirect(url_for("dashboard"))
        errors = result.errors

    return render_template("apply.html", form=form, errors=errors,
                           min_date=date.today().isoformat(), balance=g.user["balance"])


# --------------------------------------------------------------- manager only

MANAGER_ONLY = "Only the manager can approve or reject leave."


def _approval_redirect():
    """Return to whichever manager page submitted the decision."""
    target = request.form.get("next")
    return redirect(url_for("approvals" if target == "approvals" else "dashboard"))


@app.route("/requests/<int:leave_id>/approve", methods=["POST"])
@login_required
@role_required("manager", MANAGER_ONLY)
def approve_leave(leave_id):
    leave = database.get_request_with_employee(leave_id)
    if leave is None or leave["status"] != "Pending":
        flash("That request is no longer pending.", "error")
        return _approval_redirect()

    blocked = leave_rules.approval_error(leave["days"], leave["balance"])
    if blocked:
        flash(blocked, "error")
    elif database.approve_request(leave_id, leave["user_id"], leave["days"]):
        flash(f"Approved {leave['days']} days for {leave['full_name']}. "
              f"Balance is now {leave['balance'] - leave['days']} days.", "success")
    else:
        flash("The request could not be approved. Please try again.", "error")
    return _approval_redirect()


@app.route("/requests/<int:leave_id>/reject", methods=["POST"])
@login_required
@role_required("manager", MANAGER_ONLY)
def reject_leave(leave_id):
    leave = database.get_request_with_employee(leave_id)
    if leave is not None and database.reject_request(leave_id):
        flash(f"Rejected the request from {leave['full_name']}.", "success")
    else:
        flash("That request is no longer pending.", "error")
    return _approval_redirect()


if __name__ == "__main__":
    app.run(debug=True)
