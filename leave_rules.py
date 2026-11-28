"""
Leave rules for the Leave Manager.

Pure Python business logic with no Flask or database code, so every rule
can be read, explained and tested on its own.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

INITIAL_LEAVE_BALANCE = 12          # every employee starts with 12 days
ACTIVE_STATUSES = ("Pending", "Approved")   # statuses that block overlapping requests
SUNDAY = 6                          # date.weekday(): Monday = 0 ... Sunday = 6


@dataclass
class ValidationResult:
    """Outcome of checking a new leave request."""
    errors: list = field(default_factory=list)
    start: date | None = None
    end: date | None = None
    days: int = 0

    @property
    def is_valid(self):
        return not self.errors


def parse_date(value):
    """Turn a 'YYYY-MM-DD' string into a date, or return None if it is not valid."""
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def iter_leave_days(start, end):
    """Yield every date from start to end (inclusive) that counts as leave, i.e. not a Sunday."""
    current = start
    while current <= end:
        if current.weekday() != SUNDAY:
            yield current
        current += timedelta(days=1)


def count_leave_days(start, end):
    """Count the days between start and end (inclusive), skipping Sundays."""
    return sum(1 for _ in iter_leave_days(start, end))


def ranges_overlap(start_a, end_a, start_b, end_b):
    """Two inclusive date ranges overlap unless one ends before the other begins."""
    return start_a <= end_b and start_b <= end_a


def find_overlapping_request(start, end, existing_requests):
    """Return the first Pending/Approved request that overlaps the new range, if any."""
    for leave in existing_requests:
        if leave["status"] not in ACTIVE_STATUSES:
            continue
        if ranges_overlap(start, end, parse_date(leave["start_date"]), parse_date(leave["end_date"])):
            return leave
    return None


def validate_leave_request(start_text, end_text, reason, existing_requests, today):
    """
    Apply every rule for a new leave request:
      - both dates and a reason are required
      - the from date cannot be in the past
      - the to date cannot be before the from date
      - the range must contain at least one working (non-Sunday) day
      - it cannot overlap an existing Pending or Approved request
    """
    result = ValidationResult()
    start = parse_date(start_text)
    end = parse_date(end_text)

    if start is None:
        result.errors.append("Enter a valid from date.")
    if end is None:
        result.errors.append("Enter a valid to date.")
    if not reason.strip():
        result.errors.append("Enter a reason for the leave.")
    if result.errors:
        return result

    if start < today:
        result.errors.append("The from date cannot be in the past.")
    if end < start:
        result.errors.append("The to date cannot be before the from date.")
    if result.errors:
        return result

    days = count_leave_days(start, end)
    if days == 0:
        result.errors.append("The selected dates fall only on a Sunday, which is not counted as leave.")
        return result

    clash = find_overlapping_request(start, end, existing_requests)
    if clash is not None:
        result.errors.append(
            f"These dates overlap your {clash['status'].lower()} leave from "
            f"{format_date(clash['start_date'])} to {format_date(clash['end_date'])}."
        )
        return result

    result.start, result.end, result.days = start, end, days
    return result


def approval_error(days_requested, current_balance):
    """Return a reason the approval must be blocked, or None if it can go ahead."""
    if days_requested > current_balance:
        return (f"Cannot approve: {days_requested} days requested but the employee "
                f"has only {current_balance} days left.")
    return None


def format_date(value):
    """Display helper: '2026-12-04' -> '4 Dec 2026'."""
    parsed = parse_date(str(value)[:10])
    return f"{parsed.day} {parsed.strftime('%b %Y')}" if parsed else ""
