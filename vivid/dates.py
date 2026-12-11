"""Understands "show my notes from <date>" requests, however the date is written.

    notes from Monday 7 December · my notes on 7th Dec · notes 7/12 · notes for 07-12-2026
    notes yesterday · notes nnɛra · notes from last Friday · notes this week · notes last month
    notes from December · show me the notes I saved on Monday · download notes from 7 December

Only short requests count: every word must be a date word or a filler word ("show", "my", "from"...),
so "Note: board meeting Monday 7 December" (a new note) is never mistaken for a request.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = {name: i for i, names in enumerate([
    (), ("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",),
    ("june", "jun"), ("july", "jul"), ("august", "aug"), ("september", "sep", "sept"),
    ("october", "oct"), ("november", "nov"), ("december", "dec")]) for name in names}
WEEKDAYS = {name: i for i, names in enumerate([
    ("monday", "mon"), ("tuesday", "tue", "tues"), ("wednesday", "wed"), ("thursday", "thu", "thur", "thurs"),
    ("friday", "fri"), ("saturday", "sat"), ("sunday", "sun")]) for name in names}
TODAY_WORDS = {"today", "nnɛ", "nne", "ndɛ", "nde"}
YESTERDAY_WORDS = {"yesterday", "nnɛra", "nnera", "ndɛra", "ndera"}
TOMORROW_WORDS = {"tomorrow", "ɔkyena", "okyena"}
NOTE_WORDS = {"note", "notes", "sticky", "stickies"}
ACTION_WORDS = {"download", "export", "pdf", "print"}
FILLER = {"show", "me", "my", "the", "from", "on", "for", "of", "in", "at", "dated", "date", "save", "saved", "keep", "kept", "write", "written", "took", "taken",
          "wrote", "made", "i", "did", "what", "which", "all", "please", "pls", "plz", "kindly", "see", "view",
          "open", "get", "bring", "out", "find", "list", "send", "can", "you", "a", "day", "that", "were",
          "was", "are", "is", "have", "had", "as", "it", "them", "back", "up", "mɛ", "wo", "hwɛ", "ma"}


@dataclass
class DayRange:
    start: date
    end: date      # inclusive
    label: str     # "Monday 7 December", "this week (7–13 December)"

    def __contains__(self, day: date) -> bool:
        return self.start <= day <= self.end


def _day_label(d: date, today: date) -> str:
    year = "" if d.year == today.year else f" {d.year}"
    return f"{d:%A} {d.day} {d:%B}{year}"


def _span_label(start: date, end: date, today: date) -> str:
    year = "" if end.year == today.year else f" {end.year}"
    if start.month == end.month:
        return f"{start.day}–{end.day} {end:%B}{year}"
    return f"{start.day} {start:%B} – {end.day} {end:%B}{year}"


def _month_range(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def _with_year(day: int, month: int, year: int | None, today: date) -> date | None:
    if year is not None and year < 100:
        year += 2000
    try:
        d = date(year or today.year, month, day)
    except ValueError:
        return None
    if year is None and d > today + timedelta(days=183):
        d = d.replace(year=d.year - 1)   # "notes from 20 December", said in January
    return d


def parse_notes_date(command: str, today: date) -> tuple[DayRange, bool] | None:
    """(the dates asked about, whether a PDF download was asked for), or None if this isn't such a request."""
    text = command.lower().replace("’", "'")
    words = re.findall(r"[\wɛɔ/.\-]+", text)
    words = [w.strip(".-") for w in words if w.strip(".-")]
    if not words or len(words) > 12 or not NOTE_WORDS & set(words):
        return None
    download = bool(ACTION_WORDS & set(words))
    rest = [w for w in words if w not in NOTE_WORDS | ACTION_WORDS | FILLER]
    if not rest:
        return None  # plain "notes" / "download notes": handled elsewhere

    joined = " ".join(rest)
    found: DayRange | None = None

    # Numeric dates: 7/12, 07-12-2026, 7.12.26 (day first, as in Ghana), or 2026-12-07.
    if m := re.fullmatch(r"(?:[a-z]+ )?(\d{4})-(\d{1,2})-(\d{1,2})", joined):
        d = _with_year(int(m.group(3)), int(m.group(2)), int(m.group(1)), today)
        found = DayRange(d, d, _day_label(d, today)) if d else None
    elif m := re.fullmatch(r"(?:[a-z]+ )?(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?", joined):
        d = _with_year(int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None, today)
        found = DayRange(d, d, _day_label(d, today)) if d else None
    else:
        tokens = [re.sub(r"^(\d{1,2})(st|nd|rd|th)$", r"\1", w) for w in rest]
        month = next((MONTHS[t] for t in tokens if t in MONTHS), None)
        numbers = [int(t) for t in tokens if t.isdigit()]
        weekday = next((WEEKDAYS[t] for t in tokens if t in WEEKDAYS), None)
        known = set(MONTHS) | set(WEEKDAYS) | TODAY_WORDS | YESTERDAY_WORDS | TOMORROW_WORDS | {
            "last", "this", "past", "previous", "week", "month", "next"}
        if any(not t.isdigit() and t not in known for t in tokens):
            return None
        last = bool({"last", "past", "previous"} & set(tokens))

        if month is not None:
            day = next((n for n in numbers if 1 <= n <= 31), None)
            year = next((n for n in numbers if n >= 2000), None)
            if day is not None:
                d = _with_year(day, month, year, today)
                found = DayRange(d, d, _day_label(d, today)) if d else None
            elif not [n for n in numbers if n < 2000]:
                y = year or (today.year if month <= today.month + 6 else today.year - 1)
                start, end = _month_range(y, month)
                found = DayRange(start, end, f"{start:%B}" + ("" if y == today.year else f" {y}"))
        elif numbers:
            return None
        elif "week" in tokens:
            monday = today - timedelta(days=today.weekday())
            if last:
                monday -= timedelta(days=7)
            end = monday + timedelta(days=6)
            found = DayRange(monday, end, f"{'last' if last else 'this'} week ({_span_label(monday, end, today)})")
        elif "month" in tokens:
            y, mth = (today.year, today.month) if not last else (
                (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1))
            start, end = _month_range(y, mth)
            found = DayRange(start, end, f"{'last' if last else 'this'} month ({start:%B})")
        elif weekday is not None:
            back = (today.weekday() - weekday) % 7
            if last and back == 0:
                back = 7
            if "next" in tokens:
                back = -((weekday - today.weekday()) % 7 or 7)
            d = today - timedelta(days=back)
            found = DayRange(d, d, _day_label(d, today))
        elif TODAY_WORDS & set(tokens):
            found = DayRange(today, today, f"today ({_day_label(today, today)})")
        elif YESTERDAY_WORDS & set(tokens):
            d = today - timedelta(days=1)
            found = DayRange(d, d, f"yesterday ({_day_label(d, today)})")
        elif TOMORROW_WORDS & set(tokens):
            d = today + timedelta(days=1)
            found = DayRange(d, d, f"tomorrow ({_day_label(d, today)})")
    return (found, download) if found else None
