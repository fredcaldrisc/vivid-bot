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
# Notes take turns through these colours (note #1 yellow, #2 pink, #3 blue...), so a list of
# notes looks like a real sticky-note board. Each pair: (paper, darker strip/line).
PALETTE = [
    (YELLOW, YELLOW_DARK),                  # yellow
    ((255, 196, 214), (244, 158, 186)),     # pink
    ((182, 222, 255), (138, 196, 244)),     # blue
    ((196, 240, 180), (152, 216, 132)),     # green
    ((255, 207, 150), (246, 176, 102)),     # orange
    ((222, 206, 255), (190, 166, 246)),     # lilac
]


def note_colours(number: int | None) -> tuple[tuple, tuple]:
    """The colour for note #number; the same note always gets the same colour."""
    return PALETTE[((number or 1) - 1) % len(PALETTE)]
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


MAX_HEIGHT = 1920               # a long note grows to a phone-screen-tall page, then continues on the next
MAX_PAGES = 12
BODY_SIZE = 40                  # body text never shrinks below this, so it stays readable
BODY_STEP = 56
SHORT_BODY_SIZES = (44, 40)     # short notes may use a slightly bigger font


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _draw_page(height: int, header: str, title_lines: list[str], title_font, body_lines: list[str], body_font,
               step: int, footer_lines: list[tuple[str, str, tuple]],
               colours: tuple[tuple, tuple] = (YELLOW, YELLOW_DARK)) -> Image.Image:
    paper, strip = colours
    img = Image.new("RGB", (SIZE, height), BG)
    note = (NOTE[0], NOTE[1], NOTE[2], height - 70)

    # Soft shadow, then the note itself.
    shadow = Image.new("RGBA", (SIZE, height), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((note[0] + 14, note[1] + 22, note[2] + 14, note[3] + 22), fill=(0, 0, 0, 70))
    blurred = shadow.filter(ImageFilter.GaussianBlur(18))
    img.paste(blurred, (0, 0), blurred)
    draw = ImageDraw.Draw(img)
    draw.rectangle(note, fill=paper)
    draw.rectangle((note[0], note[1], note[2], note[1] + 18), fill=strip)              # sticky strip
    draw.rectangle((SIZE // 2 - 110, note[1] - 28, SIZE // 2 + 110, note[1] + 26), fill=(232, 224, 204))  # tape

    left, right = note[0] + PAD, note[2] - PAD
    y = note[1] + 70
    small = _font(BOLD, 30)
    draw.text((left, y), header, font=small, fill=MUTED)
    draw.text((right, y), "VIVID", font=small, fill=ACCENT, anchor="ra")
    y += 62
    for line in title_lines:
        draw.text((left, y), line, font=title_font, fill=INK)
        y += int(title_font.size * 1.26)
    y += 18
    for line in body_lines:
        draw.text((left, y), line, font=body_font, fill=INK)
        y += step

    footer_font, footer_bold = _font(REGULAR, 32), _font(BOLD, 32)
    footer_top = note[3] - PAD - len(footer_lines) * 48
    draw.line((left, footer_top - 26, right, footer_top - 26), fill=strip, width=4)
    for i, (label, value, colour) in enumerate(footer_lines):
        fy = footer_top + i * 48
        draw.text((left, fy), label, font=footer_bold, fill=colour)
        draw.text((left + 190, fy), value, font=footer_font, fill=colour if label == "Reminder" else INK)
    return img


def sticky_note_pages(title: str, body: str, saved_at: datetime, reminder_at: datetime | None = None,
                      number: int | None = None) -> list[Image.Image]:
    """Draws a note in full, however long. Short notes are a 1080×1080 square; longer ones grow
    taller (up to a phone-screen height) and then continue on further pages marked 1/3, 2/3..."""
    width = NOTE[2] - NOTE[0] - 2 * PAD
    colours = note_colours(number)
    title_font = _font(BOLD, 54)
    title_lines = _wrap(title.strip() or "Note", title_font, width)[:3]
    footer = [("Saved", when_text(saved_at), MUTED)]
    if reminder_at:
        footer.append(("Reminder", when_text(reminder_at), ACCENT))

    head_h = NOTE[1] + 70 + 62                        # top of the note to the end of the header line
    title_h = len(title_lines) * int(54 * 1.26) + 18
    cont_title_h = int(34 * 1.26) + 18                # "Title (continued)" on later pages
    foot_h = PAD + len(footer) * 48 + 26 + 50 + 70    # footer block, gaps and the bottom margin

    # A short note: try a bigger font and keep the classic square.
    for size in SHORT_BODY_SIZES:
        font, step = _font(REGULAR, size), int(size * 1.38)
        lines = _wrap(body.strip(), font, width)
        if head_h + title_h + len(lines) * step + foot_h <= SIZE:
            header = f"STICKY NOTE{f'  #{number}' if number else ''}"
            return [_draw_page(SIZE, header, title_lines, title_font, lines, font, step, footer, colours)]

    # A long note: fixed readable font, pages as tall as needed, nothing cut off.
    font, step = _font(REGULAR, BODY_SIZE), BODY_STEP
    lines = _wrap(body.strip(), font, width)
    chunks: list[list[str]] = []
    rest = lines
    while rest and len(chunks) < MAX_PAGES:
        top = head_h + (title_h if not chunks else cont_title_h)
        fit = max(1, (MAX_HEIGHT - top - foot_h) // step)
        chunks.append(rest[:fit])
        rest = rest[fit:]
    if rest:  # only past MAX_PAGES, far longer than one WhatsApp message (4,096 characters) can be
        chunks[-1][-1] = chunks[-1][-1] + " …"

    pages = []
    cont_font = _font(BOLD, 34)
    first_title = title_lines
    cont_title = _wrap(f"{title_lines[0]} (continued)", cont_font, width)[:1]
    for i, chunk in enumerate(chunks):
        top = head_h + (title_h if i == 0 else cont_title_h)
        height = max(SIZE, min(MAX_HEIGHT, top + len(chunk) * step + foot_h))
        page_no = f"  ·  {i + 1}/{len(chunks)}" if len(chunks) > 1 else ""
        header = f"STICKY NOTE{f'  #{number}' if number else ''}{page_no}"
        pages.append(_draw_page(height, header, first_title if i == 0 else cont_title,
                                title_font if i == 0 else cont_font, chunk, font, step, footer, colours))
    return pages


def render_sticky_note_pngs(title: str, body: str, saved_at: datetime, reminder_at: datetime | None = None,
                            number: int | None = None) -> list[bytes]:
    """PNG bytes for each page of the note (usually just one)."""
    return [_png(p) for p in sticky_note_pages(title, body, saved_at, reminder_at, number)]


def render_sticky_note(title: str, body: str, saved_at: datetime, reminder_at: datetime | None = None,
                       number: int | None = None) -> bytes:
    """PNG bytes of the note's first page."""
    return render_sticky_note_pngs(title, body, saved_at, reminder_at, number)[0]


def notes_pdf(pages: list[Image.Image]) -> bytes:
    """One downloadable PDF from sticky-note pages (one note or many)."""
    out = io.BytesIO()
    first, *rest = [p.convert("RGB") for p in pages]
    first.save(out, format="PDF", save_all=True, append_images=rest, resolution=150)
    return out.getvalue()
