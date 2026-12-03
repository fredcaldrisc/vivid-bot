"""Draws a subscriber's note as a sticky-note picture (PNG) to send on WhatsApp.

Uses DejaVu Sans (brand/fonts, free licence in LICENSE_DEJAVU) because it has the
Twi letters (ɛ, ɔ, Ɛ, Ɔ) that most fonts lack.
"""

import io
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_DIR = Path(__file__).resolve().parent.parent / "brand" / "fonts"
REGULAR = FONT_DIR / "DejaVuSans.ttf"
BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"

SIZE = 1080                      # WhatsApp shows square images well
NOTE = (80, 90, 1000, 1010)      # the yellow square
PAD = 70
BG = (241, 238, 232)
YELLOW = (255, 233, 128)
YELLOW_DARK = (247, 214, 92)
INK = (45, 40, 30)
MUTED = (110, 98, 66)
ACCENT = (176, 64, 156)          # from the VIVID logo's magenta


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def when_text(dt: datetime) -> str:
    """Wed 03 Dec 2026 · 2:15 PM"""
    hour = dt.strftime("%I").lstrip("0") or "12"
    return f"{dt:%a %d %b %Y} · {hour}:{dt:%M} {dt:%p}"


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        words, line = paragraph.split(), ""
        if not words:
            lines.append("")
            continue
        for word in words:
            candidate = f"{line} {word}".strip()
            if font.getlength(candidate) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            # A single word wider than the line (e.g. a long link): break it by characters.
            while font.getlength(word) > width:
                cut = max(1, int(len(word) * width / font.getlength(word)) - 1)
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def render_sticky_note(title: str, body: str, saved_at: datetime, reminder_at: datetime | None = None,
                       number: int | None = None) -> bytes:
    """Returns PNG bytes of a sticky note showing the title, text, saved date/time and reminder time."""
    img = Image.new("RGB", (SIZE, SIZE), BG)

    # Soft shadow, then the note itself.
    shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((NOTE[0] + 14, NOTE[1] + 22, NOTE[2] + 14, NOTE[3] + 22), fill=(0, 0, 0, 70))
    img.paste(shadow.filter(ImageFilter.GaussianBlur(18)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)))
    draw = ImageDraw.Draw(img)
    draw.rectangle(NOTE, fill=YELLOW)
    draw.rectangle((NOTE[0], NOTE[1], NOTE[2], NOTE[1] + 18), fill=YELLOW_DARK)        # sticky strip
    draw.rectangle((SIZE // 2 - 110, NOTE[1] - 28, SIZE // 2 + 110, NOTE[1] + 26), fill=(232, 224, 204))  # tape

    left, right = NOTE[0] + PAD, NOTE[2] - PAD
    width = right - left
    y = NOTE[1] + 70

    # Header: pin + number, and the VIVID mark.
    small = _font(BOLD, 30)
    draw.text((left, y), f"STICKY NOTE{f'  #{number}' if number else ''}", font=small, fill=MUTED)
    draw.text((right, y), "VIVID", font=small, fill=ACCENT, anchor="ra")
    y += 62

    # Title (bold, up to 2 lines).
    title_font = _font(BOLD, 54)
    for line in _wrap(title.strip() or "Note", title_font, width)[:2]:
        draw.text((left, y), line, font=title_font, fill=INK)
        y += 68
    y += 18

    # Footer first, so the body knows how much room it has.
    footer_font = _font(REGULAR, 32)
    footer_bold = _font(BOLD, 32)
    footer_lines = [("Saved", when_text(saved_at), MUTED)]
    if reminder_at:
        footer_lines.append(("Reminder", when_text(reminder_at), ACCENT))
    footer_top = NOTE[3] - PAD - len(footer_lines) * 48
    draw.line((left, footer_top - 26, right, footer_top - 26), fill=YELLOW_DARK, width=4)

    # Body: shrink the text until it fits, cut it with … if it still doesn't.
    room = footer_top - 50 - y
    for size in (44, 40, 36, 32, 29, 26):
        body_font = _font(REGULAR, size)
        step = int(size * 1.38)
        lines = _wrap(body.strip(), body_font, width)
        if len(lines) * step <= room:
            break
    max_lines = max(1, room // step)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and body_font.getlength(last + " …") > width:
            last = last[:-1]
        lines[-1] = last.rstrip() + " …"
    for line in lines:
        draw.text((left, y), line, font=body_font, fill=INK)
        y += step

    for i, (label, value, colour) in enumerate(footer_lines):
        fy = footer_top + i * 48
        draw.text((left, fy), label, font=footer_bold, fill=colour)
        draw.text((left + 190, fy), value, font=footer_font, fill=colour if label == "Reminder" else INK)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
