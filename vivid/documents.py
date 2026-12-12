"""Transcripts as files the subscriber can keep: a PDF and a Word document (.docx).

The PDF uses DejaVu Sans (brand/fonts) so Twi letters (ɛ, ɔ, Ɛ, Ɔ) print correctly, and keeps
real, selectable text (not a picture).
"""

import io
from datetime import datetime

from docx import Document
from docx.shared import Pt, RGBColor
from fpdf import FPDF

from . import PRODUCT_NAME
from .stickynote import BOLD, REGULAR, when_text

MAGENTA = (176, 64, 156)   # from the VIVID logo
MUTED = (110, 110, 120)


def _sections(text: str, translation: str | None, language: str) -> list[tuple[str, str]]:
    if translation:
        original = "Original (Twi and English)" if language == "mixed" else "Original (Twi)"
        return [("English translation", translation), (original, text)]
    return [("Transcript (English)" if language == "en" else "Transcript", text)]


def _study_sections(study: dict | None) -> list[tuple[str, list[str]]]:
    """Study notes as (heading, lines), shown before the transcript."""
    if not study:
        return []
    qs = study.get("questions") or []
    return [
        ("Summary", [study.get("summary", "")]),
        ("Key points", [f"•  {p}" for p in study.get("key_points") or []]),
        ("Practice questions", [f"{i}. {q['question']}" for i, q in enumerate(qs, 1)]),
        ("Answers", [f"{i}. {q['answer']}" for i, q in enumerate(qs, 1)]),
        ("Flashcards", [f"{c['front']}  →  {c['back']}" for c in study.get("flashcards") or []]),
    ]


def _all_sections(text, translation, language, study) -> list[tuple[str, list[str]]]:
    transcript = [(h, [p.strip() for p in body.split("\n") if p.strip()])
                  for h, body in _sections(text, translation, language)]
    return [(h, lines) for h, lines in _study_sections(study) if any(lines)] + transcript


def _language_label(language: str, translation: str | None) -> str:
    if translation:
        return "Twi and English, translated into English" if language == "mixed" else "Twi, translated into English"
    return {"en": "English", "tw": "Twi", "mixed": "Twi and English"}.get(language, language)


def transcript_pdf(title: str, created_at: datetime, language: str, text: str,
                   translation: str | None = None, number: int | None = None, study: dict | None = None) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font("DejaVu", "", str(REGULAR))
    pdf.add_font("DejaVu", "B", str(BOLD))
    pdf.set_title(title)
    pdf.set_author(f"VIVID ({PRODUCT_NAME})")
    pdf.alias_nb_pages()

    def footer():
        pdf.set_y(-14)
        pdf.set_font("DejaVu", "", 8)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 6, f"VIVID transcript{f' #{number}' if number else ''}  ·  page {pdf.page_no()} of {{nb}}",
                 align="C")

    pdf.footer = footer
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 10)
    pdf.set_text_color(*MAGENTA)
    pdf.cell(0, 6, f"VIVID TRANSCRIPT{f'  #{number}' if number else ''}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("DejaVu", "B", 20)
    pdf.set_text_color(30, 30, 35)
    pdf.multi_cell(0, 9, title or "Transcript", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 10)
    pdf.set_text_color(*MUTED)
    lang = _language_label(language, translation)
    pdf.cell(0, 6, f"Recorded {when_text(created_at)}  ·  {lang}", new_x="LMARGIN", new_y="NEXT")
    for heading, lines in _all_sections(text, translation, language, study):
        pdf.ln(5)
        pdf.set_draw_color(230, 220, 235)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(3)
        pdf.set_font("DejaVu", "B", 12)
        pdf.set_text_color(*MAGENTA)
        pdf.cell(0, 7, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        pdf.set_font("DejaVu", "", 11.5)
        pdf.set_text_color(30, 30, 35)
        for paragraph in lines:
            pdf.multi_cell(0, 6.2, paragraph, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
    return bytes(pdf.output())


def transcript_docx(title: str, created_at: datetime, language: str, text: str,
                    translation: str | None = None, number: int | None = None, study: dict | None = None) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11.5)
    doc.core_properties.title = title
    doc.core_properties.author = f"VIVID ({PRODUCT_NAME})"

    label = doc.add_paragraph()
    run = label.add_run(f"VIVID TRANSCRIPT{f'  #{number}' if number else ''}")
    run.bold, run.font.size, run.font.color.rgb = True, Pt(9), RGBColor(*MAGENTA)
    doc.add_heading(title or "Transcript", level=0)
    lang = _language_label(language, translation)
    meta = doc.add_paragraph().add_run(f"Recorded {when_text(created_at)}  ·  {lang}")
    meta.font.size, meta.font.color.rgb = Pt(9.5), RGBColor(*MUTED)
    for heading, lines in _all_sections(text, translation, language, study):
        doc.add_heading(heading, level=1)
        for paragraph in lines:
            doc.add_paragraph(paragraph)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
