"""The weekly report card: a picture of how the week went, made to be shared (WhatsApp Status, friends)."""

import io
from dataclasses import dataclass
from datetime import date

from PIL import Image, ImageDraw

from .stickynote import BOLD, REGULAR, _font
from .themes import theme_for

W, H = 1080, 1350          # portrait 4:5, good for WhatsApp Status


@dataclass
class Week:
    start: date
    end: date
    done: int
    missed: int
    notes: int
    best_day: str = ""     # e.g. "Tuesday"
    streak: int = 0        # days in a row (ending at the week's end) with something done

    @property
    def total(self) -> int:
        return self.done + self.missed

    @property
    def score(self) -> int:
        return round(100 * self.done / self.total) if self.total else 0


def grade(score: int, total: int) -> tuple[str, str]:
    """(grade, remark)."""
    if not total:
        return "–", "A quiet week. Set a few reminders and let's get a grade next week!"
    if score >= 90:
        return "A", "Excellent! You're on top of everything. Keep it up! 🏆"
    if score >= 75:
        return "B", "Very good! Just a few slipped through."
    if score >= 60:
        return "C", "Good effort. Let's tighten it up next week."
    if score >= 45:
        return "D", "You can do better. Try the snooze button instead of skipping."
    return "E", "Tough week. New week, fresh start. 💪"


AUNTIE_REMARKS = {
    "A": "Ei! Look at you. I'm proud of you, my child. 👏",
    "B": "Not bad o. But I saw the ones you skipped. 👀",
    "C": "Hmm. We will talk. Next week, I want better.",
    "D": "Is this what we agreed? Sit up!",
    "E": "Eiii. Come here. Next week, no excuses. 🩴",
    "–": "No reminders at all? You think I'm here for decoration?",
}


def render_report_card(week: Week, name: str = "", theme: str | None = None, auntie: bool = False) -> bytes:
    look = theme_for(theme)
    dark = look.key == "dark"
    bg = look.background
    card = look.papers[0]
    ink, muted, accent = look.ink, look.muted, look.accent
    band = look.band or (look.strip or accent, accent)

    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((60, 60, W - 60, H - 60), radius=40, fill=card)
    d.rounded_rectangle((60, 60, W - 60, 230), radius=40, fill=band[0])
    d.rectangle((60, 190, W - 60, 230), fill=band[0])
    d.rectangle((60, 230, W - 60, 244), fill=band[1] if len(band) > 1 else accent)

    white = (255, 255, 255)
    d.text((110, 100), "WEEKLY REPORT CARD", font=_font(BOLD, 44), fill=white)
    span = f"{week.start:%d %b} – {week.end:%d %b %Y}".lstrip("0")
    d.text((110, 162), span, font=_font(REGULAR, 32), fill=white)
    d.text((W - 110, 104), "VIVID", font=_font(BOLD, 40), fill=white, anchor="ra")
    if look.badge:
        d.text((W - 110, 164), look.badge, font=_font(BOLD, 30), fill=white, anchor="ra")

    who = (name or "").split()[0] if (name or "").strip() else "You"
    d.text((110, 300), who, font=_font(BOLD, 64), fill=ink)

    letter, remark = grade(week.score, week.total)
    if auntie:
        remark = AUNTIE_REMARKS[letter]
    # Big grade in a circle.
    cx, cy, r = W - 230, 470, 135
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=accent)
    d.text((cx, cy - 8), letter, font=_font(BOLD, 150), fill=white, anchor="mm")

    d.text((110, 410), f"{week.score}%", font=_font(BOLD, 140), fill=accent)
    d.text((114, 570), "of reminders done", font=_font(REGULAR, 34), fill=muted)

    # Stat tiles.
    tiles = [("✔", "Done", week.done), ("✖", "Missed", week.missed), ("✎", "Notes saved", week.notes),
             ("⚡", "Day streak", week.streak)]
    tile_bg = tuple(min(255, c + 18) for c in card) if dark else tuple(max(0, c - 14) for c in card)
    tw, th, gap, top = (W - 220 - 40) // 2, 170, 40, 660
    for i, (icon, label, value) in enumerate(tiles):
        x = 110 + (i % 2) * (tw + gap)
        y = top + (i // 2) * (th + 30)
        d.rounded_rectangle((x, y, x + tw, y + th), radius=24, fill=tile_bg)
        d.text((x + 34, y + 26), str(value), font=_font(BOLD, 72), fill=ink)
        d.text((x + 34, y + 116), f"{icon}  {label}", font=_font(REGULAR, 30), fill=muted)

    y = top + 2 * (th + 30) + 20
    if week.best_day:
        d.text((110, y), f"Best day: {week.best_day}", font=_font(BOLD, 34), fill=ink)
        y += 60
    remark = "".join(c for c in remark if ord(c) < 0x2600).strip()   # the font has no emoji
    for line in _wrap(remark, 44):
        d.text((110, y), line, font=_font(REGULAR, 34), fill=ink)
        y += 46

    d.text((W // 2, H - 110), "Get reminded on WhatsApp · VIVID Reminders", font=_font(BOLD, 28), fill=muted,
           anchor="mm")
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _wrap(text: str, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width and line:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + ([line] if line else [])
