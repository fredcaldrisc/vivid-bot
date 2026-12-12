"""Understands snooze replies to a reminder, however they're typed:

    snooze · 10 mins · snooze 30 · in 15 minutes · 1 hour · 2 hrs · half an hour · an hour
    later · tonight · this evening · this afternoon · tomorrow · tomorrow morning · tomorrow 8am
    Twi: akyiri yi (later) · anwummerɛ (evening) · ɔkyena (tomorrow) · ɔkyena anɔpa (tomorrow morning)

Only short replies made entirely of these words count, so ordinary messages are never mistaken for one.
"""

import re
from datetime import datetime, timedelta

UNITS = {"m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1, "h": 60, "hr": 60, "hrs": 60,
         "hour": 60, "hours": 60}
FILLER = {"snooze", "remind", "me", "again", "in", "for", "after", "please", "pls", "plz", "it", "ok", "okay",
          "a", "an", "the", "do", "this", "till", "until", "at", "then", "bra", "san", "ka"}
LATER = {"later", "akyiri", "yi", "akyire", "small", "time"}
PARTS = {"morning": 7, "anɔpa": 7, "anopa": 7, "afternoon": 13, "awia": 13, "evening": 18, "anwummerɛ": 18,
         "anwummere": 18, "tonight": 19, "night": 20, "anadwo": 20}
TOMORROW = {"tomorrow", "tmrw", "tmr", "2moro", "ɔkyena", "okyena"}
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30,
                "forty": 40, "half": 0.5}


def parse_snooze(command: str, now: datetime) -> datetime | None:
    """The new local time for the reminder, or None if this isn't a snooze reply."""
    text = command.lower().strip(" .!")
    text = re.sub(r"(\d+)\s*(m|min|mins|minutes?|h|hrs?|hours?)\b", r"\1 \2", text)   # "10mins" -> "10 mins"
    words = re.findall(r"[\wɛɔ:]+", text)
    if not words or len(words) > 6:
        return None
    clock = next((w for w in words if re.fullmatch(r"\d{1,2}(:\d{2})?(am|pm)", w)), None)
    if not clock and len(words) >= 2:  # "8 am"
        for a, b in zip(words, words[1:]):
            if re.fullmatch(r"\d{1,2}(:\d{2})?", a) and b in ("am", "pm"):
                clock, words = a + b, [w for w in words if w not in (a, b)] + [a + b]
                break
    rest = [w for w in words if w not in FILLER and w != clock]
    known = set(UNITS) | LATER | set(PARTS) | TOMORROW | set(NUMBER_WORDS)
    if any(not re.fullmatch(r"\d+(\.\d+)?", w) and w not in known for w in rest):
        return None
    if not rest and not clock:
        return now + timedelta(minutes=10) if "snooze" in words else None

    # "10 mins", "1 hour", "half an hour", "an hour", "2 hrs"
    unit = next((UNITS[w] for w in rest if w in UNITS), None)
    if unit is not None:
        numbers = [float(w) for w in rest if re.fullmatch(r"\d+(\.\d+)?", w)] + \
                  [NUMBER_WORDS[w] for w in rest if w in NUMBER_WORDS]
        amount = numbers[0] if numbers else 1
        minutes = amount * unit
        return now + timedelta(minutes=minutes) if 1 <= minutes <= 24 * 60 else None
    if [w for w in rest if re.fullmatch(r"\d+", w)] and not set(rest) & (TOMORROW | set(PARTS)):
        minutes = int(next(w for w in rest if w.isdigit()))   # "snooze 30"
        return now + timedelta(minutes=minutes) if 1 <= minutes <= 24 * 60 and "snooze" in words else None

    day = now.date() + timedelta(days=1) if set(rest) & TOMORROW else now.date()
    if clock:
        m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(am|pm)", clock)
        hour = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0)
        when = now.replace(year=day.year, month=day.month, day=day.day, hour=hour,
                           minute=int(m.group(2) or 0), second=0, microsecond=0)
        return when if when > now else when + timedelta(days=1)
    part = next((PARTS[w] for w in rest if w in PARTS), None)
    if part is not None:
        when = now.replace(year=day.year, month=day.month, day=day.day, hour=part, minute=0, second=0, microsecond=0)
        return when if when > now else None
    if set(rest) & TOMORROW:
        return now + timedelta(days=1)
    if set(rest) & LATER:
        return now + timedelta(hours=1)
    return None
