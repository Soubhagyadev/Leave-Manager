"""
Manager dashboard insights.

Turns raw leave requests into the numbers and chart geometry the manager
dashboard template draws. Pure Python: no Flask, no SQL, no JavaScript.
Every chart is rendered on the server as HTML/CSS bars or an SVG donut.
"""

import calendar
import math
from datetime import timedelta

from leave_rules import INITIAL_LEAVE_BALANCE, iter_leave_days, parse_date

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]   # Sunday is never leave
UPCOMING_WINDOW_DAYS = 30
RECENT_DECISIONS = 6


def nice_ceiling(value):
    """Round a chart maximum up to an even, readable number (at least 4)."""
    if value <= 4:
        return 4
    step = 2 if value <= 20 else 5
    return int(math.ceil(value / step) * step)


def percent(part, whole):
    return round(part / whole * 100, 1) if whole else 0


# ------------------------------------------------------------------ charts

def monthly_leave_days(requests, year, today):
    """Leave days per month of `year`, split into approved and pending (stacked bar chart)."""
    approved = [0] * 12
    pending = [0] * 12
    for leave in requests:
        if leave["status"] not in ("Approved", "Pending"):
            continue
        bucket = approved if leave["status"] == "Approved" else pending
        for day in iter_leave_days(parse_date(leave["start_date"]), parse_date(leave["end_date"])):
            if day.year == year:
                bucket[day.month - 1] += 1

    peak = nice_ceiling(max(a + p for a, p in zip(approved, pending)))
    months = []
    for index in range(12):
        total = approved[index] + pending[index]
        months.append({
            "label": calendar.month_name[index + 1],
            "short": calendar.month_abbr[index + 1],
            "approved": approved[index],
            "pending": pending[index],
            "total": total,
            "height": percent(total, peak),
            "current": year == today.year and index + 1 == today.month,
        })
    return {"months": months, "max": peak, "mid": peak // 2,
            "total_approved": sum(approved), "total_pending": sum(pending)}


def status_breakdown(requests):
    """Share of requests by status, with SVG stroke offsets for a donut chart."""
    order = ["Approved", "Pending", "Rejected"]
    counts = {status: 0 for status in order}
    for leave in requests:
        counts[leave["status"]] += 1
    total = sum(counts.values())

    segments = []
    cursor = 0.0                       # how far round the ring we have drawn, in percent
    for status in order:
        share = percent(counts[status], total)
        segments.append({
            "status": status,
            "count": counts[status],
            "share": share,
            "dash": f"{share} {100 - share}",
            "offset": round(25 - cursor, 2),   # 25 starts the ring at 12 o'clock
        })
        cursor += share
    return {"segments": segments, "total": total}


def weekday_distribution(requests):
    """Approved and pending leave days by weekday, to show which days people take off."""
    counts = [0] * 6
    for leave in requests:
        if leave["status"] in ("Approved", "Pending"):
            for day in iter_leave_days(parse_date(leave["start_date"]), parse_date(leave["end_date"])):
                counts[day.weekday()] += 1
    peak = max(counts) or 1
    busiest = counts.index(max(counts)) if any(counts) else None
    return [
        {"label": WEEKDAY_NAMES[i], "days": counts[i], "width": percent(counts[i], peak),
         "busiest": i == busiest}
        for i in range(6)
    ]


# ------------------------------------------------------------------ tables

def team_balances(employees, requests):
    """Per-employee usage: approved days, pending days, remaining balance, lowest balance first."""
    rows = {e["id"]: {"name": e["full_name"], "balance": e["balance"], "used": 0,
                      "pending": 0, "requests": 0} for e in employees}
    for leave in requests:
        row = rows.get(leave["user_id"])
        if row is None:
            continue
        row["requests"] += 1
        if leave["status"] == "Approved":
            row["used"] += leave["days"]
        elif leave["status"] == "Pending":
            row["pending"] += leave["days"]

    for row in rows.values():
        row["used_pct"] = percent(row["used"], INITIAL_LEAVE_BALANCE)
        row["pending_pct"] = percent(min(row["pending"], row["balance"]), INITIAL_LEAVE_BALANCE)
        row["over_balance"] = row["pending"] > row["balance"]
    return sorted(rows.values(), key=lambda r: (r["balance"], r["name"]))


def upcoming_leave(requests, today):
    """Approved or pending leave that is happening now or starts in the next 30 days."""
    horizon = today + timedelta(days=UPCOMING_WINDOW_DAYS)
    upcoming = []
    for leave in requests:
        if leave["status"] not in ("Approved", "Pending"):
            continue
        start, end = parse_date(leave["start_date"]), parse_date(leave["end_date"])
        if end >= today and start <= horizon:
            upcoming.append({**dict(leave), "is_now": start <= today <= end})
    return sorted(upcoming, key=lambda l: (l["start_date"], l["full_name"]))


def recent_decisions(requests):
    decided = [dict(l) for l in requests if l["decided_at"]]
    return sorted(decided, key=lambda l: l["decided_at"], reverse=True)[:RECENT_DECISIONS]


# ------------------------------------------------------------------ summary

def build_overview(requests, employees, today):
    """Everything the manager dashboard needs, in one dictionary."""
    approved = [l for l in requests if l["status"] == "Approved"]
    rejected = [l for l in requests if l["status"] == "Rejected"]
    pending = [l for l in requests if l["status"] == "Pending"]
    decided = len(approved) + len(rejected)

    away_today = [l for l in upcoming_leave(requests, today)
                  if l["is_now"] and l["status"] == "Approved" and today.weekday() != 6]
    balances = [e["balance"] for e in employees]

    return {
        "year": today.year,
        "pending_count": len(pending),
        "pending_days": sum(l["days"] for l in pending),
        "approval_rate": round(len(approved) / decided * 100) if decided else None,
        "decided": decided,
        "approved_count": len(approved),
        "days_approved": sum(l["days"] for l in approved),
        "avg_balance": round(sum(balances) / len(balances), 1) if balances else 0,
        "away_today": away_today,
        "employee_count": len(employees),
        "monthly": monthly_leave_days(requests, today.year, today),
        "status": status_breakdown(requests),
        "weekdays": weekday_distribution(requests),
        "balances": team_balances(employees, requests),
        "upcoming": upcoming_leave(requests, today),
        "recent": recent_decisions(requests),
    }
