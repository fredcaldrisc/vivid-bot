"""The month calendar shown with every reminder: the whole month laid out, each weekday in its own
colour, and the reminder's date bold and filled in that day's colour, with the time and task beneath.
"""

import calendar
import io
from datetime import date, datetime

from PIL import Image, ImageDraw, ImageFont

from .stickynote import BOLD, REGULAR

# One colour per weekday, Monday first.
DAY_COLOURS = [
    (229, 57, 53),    # Monday: red
    (251, 140, 0),    # Tuesday: orange
    (242, 169, 0),    # Wednesday: gold
    (67, 160, 71),    # Thursday: green
    (30, 136, 229),   # Friday: blue
    (123, 63, 228),   # Saturday: violet
    (216, 27, 96),    # Sunday: magenta
]
DAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
INK = (34, 34, 40)
MUTED = (150, 150, 160)
PAPER = (255, 255, 255)
BACKDROP = (246, 244, 250)

W = 1080
MARGIN = 60
CELL = (W - 2 * MARGIN) // 7          # 137
TOP = 250                             # where the weekday row starts


def _font(path, size):
    return ImageFont.truetype(str(path), size)


def _tint(colour, amount):
    """Mixes a colour with white: amount 0 = white, 1 = the colour."""
    return tuple(round(255 - (255 - c) * amount) for c in colour)


def _shade(colour, amount=0.8):
    """A darker version of a colour, for text that must stay readable on white."""
    return tuple(round(c * amount) for c in colour)


def _centre(draw, box, text, font, fill):
    x0, y0, x1, y1 = box
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    draw.text(((x0 + x1 - (r - l)) / 2 - l, (y0 + y1 - (b - t)) / 2 - t), text, font=font, fill=fill)


def _fit(draw, text, font_path, size, width, min_size=30):
    while size > min_size and draw.textlength(text, font=_font(font_path, size)) > width:
        size -= 2
    font = _font(font_path, size)
    if draw.textlength(text, font=font) > width:
        while text and draw.textlength(text + "…", font=font) > width:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, font


def render_calendar(when: datetime, task: str = "", today: date | None = None, label: str = "") -> bytes:
    """PNG of `when`'s month with its date highlighted. `label` is a small tag above the task
    (e.g. "REMINDER #12")."""
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdayscalendar(when.year, when.month)
    grid_h = 70 + len(weeks) * CELL
    footer_top = TOP + grid_h + 30
    H = footer_top + 230

    img = Image.new("RGB", (W, H), BACKDROP)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((24, 24, W - 24, H - 24), radius=48, fill=PAPER)
    colour = DAY_COLOURS[when.weekday()]

    # Header: month and year, with a strip in the day's colour.
    draw.rounded_rectangle((24, 24, W - 24, 70), radius=48, fill=colour)
    draw.rectangle((24, 48, W - 24, 70), fill=PAPER)
    draw.text((MARGIN, 105), f"{when:%B}", font=_font(BOLD, 76), fill=INK)
    month_w = draw.textlength(f"{when:%B}", font=_font(BOLD, 76))
    draw.text((MARGIN + month_w + 22, 131), f"{when.year}", font=_font(REGULAR, 46), fill=MUTED)

    # Weekday names, each in its own colour.
    for i, name in enumerate(DAY_NAMES):
        x0 = MARGIN + i * CELL
        draw.rounded_rectangle((x0 + 8, TOP, x0 + CELL - 8, TOP + 54), radius=27, fill=_tint(DAY_COLOURS[i], 0.16))
        _centre(draw, (x0, TOP, x0 + CELL, TOP + 54), name, _font(BOLD, 28), _shade(DAY_COLOURS[i]))

    # The dates.
    regular, bold_big = _font(REGULAR, 40), _font(BOLD, 52)
    for row, week in enumerate(weeks):
        for col, day in enumerate(week):
            if not day:
                continue
            x0, y0 = MARGIN + col * CELL, TOP + 70 + row * CELL
            box = (x0 + 12, y0 + 12, x0 + CELL - 12, y0 + CELL - 12)
            this = date(when.year, when.month, day)
            if day == when.day:
                draw.ellipse((box[0] - 6, box[1] - 6, box[2] + 6, box[3] + 6), fill=_tint(colour, 0.25))
                draw.ellipse(box, fill=colour)
                _centre(draw, box, str(day), bold_big, PAPER)
            else:
                draw.ellipse(box, fill=_tint(DAY_COLOURS[col], 0.07))
                if today and this == today:
                    draw.ellipse(box, outline=INK, width=4)
                _centre(draw, box, str(day), regular, INK if this >= (today or this) else MUTED)

    # Footer: the full date, the time and the task.
    draw.rounded_rectangle((MARGIN, footer_top, W - MARGIN, footer_top + 170), radius=34, fill=_tint(colour, 0.12))
    draw.rounded_rectangle((MARGIN, footer_top, MARGIN + 18, footer_top + 170), radius=9, fill=colour)
    hour = when.strftime("%I").lstrip("0") or "12"
    top_line = f"{when:%A} {when.day} {when:%B}  ·  {hour}:{when:%M} {when:%p}"
    line, font = _fit(draw, top_line, BOLD, 44, W - 2 * MARGIN - 70)
    draw.text((MARGIN + 46, footer_top + 28), line, font=font, fill=_shade(colour))
    sub = (f"{label}  ·  " if label else "") + (task or "")
    if sub:
        line, font = _fit(draw, sub, REGULAR, 38, W - 2 * MARGIN - 70, min_size=26)
        draw.text((MARGIN + 46, footer_top + 100), line, font=font, fill=INK)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
