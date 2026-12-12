"""Repeating reminders: when one goes off, the next one is booked straight away."""

import calendar
from datetime import datetime, timedelta

REPEATS = ("daily", "weekdays", "weekly", "monthly", "yearly")
LABELS = {"daily": "every day", "weekdays": "every weekday", "weekly": "every week", "monthly": "every month",
          "yearly": "every year"}


def next_occurrence(due_local: datetime, repeat: str | None, after: datetime | None = None) -> datetime | None:
    """The next time after `after` (default: `due_local`) at the same local time, or None if it doesn't repeat."""
    if repeat not in REPEATS:
        return None
    after = after or due_local
    when = due_local
    for _ in range(4000):  # always finds one; the bound only guards against bad data
        if repeat == "daily":
            when += timedelta(days=1)
        elif repeat == "weekdays":
            when += timedelta(days=3 if when.weekday() == 4 else 2 if when.weekday() == 5 else 1)
        elif repeat == "weekly":
            when += timedelta(weeks=1)
        elif repeat == "monthly":
            year, month = (when.year + 1, 1) if when.month == 12 else (when.year, when.month + 1)
            day = min(due_local.day, calendar.monthrange(year, month)[1])   # 31 Jan -> 28/29 Feb
            when = when.replace(year=year, month=month, day=day)
        else:  # yearly
            year = when.year + 1
            day = min(due_local.day, calendar.monthrange(year, due_local.month)[1])
            when = when.replace(year=year, day=day)
        if when > after:
            return when
    return None
