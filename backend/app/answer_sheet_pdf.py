"""Answer sheet PDF: what one student answered in an exam session, as proof for the student.

Same three sections as the reference app (exam-generator/core/report_pdf.py,
generate_student_details_pdf):
  1. participant information, 2. every question (in the order the student got it),
  3. final result.
Several students can go in one file: each starts on a new page and has its own page numbers.
"""

import io
from dataclasses import dataclass, field

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (Flowable, HRFlowable, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from .pdf_common import FONT, FONT_BOLD, esc, setup_fonts

NAVY = colors.HexColor("#1E3A8A")
STATUS_LABEL = {"correct": "Correct", "wrong": "Incorrect", "blank": "Blank"}
STATUS_COLOR = {"correct": "#D4EDDA", "wrong": "#F8D7DA", "blank": "#FFF3CD"}


@dataclass
class SheetRow:
    number: int
    code: str
    ata: str
    selected: str | None
    correct: str
    status: str                  # correct / wrong / blank


@dataclass
class SheetData:
    id_number: str
    name: str
    date: str                    # date of the exam (local)
    submitted: str               # local time + how it was submitted
    course_code: str
    exam: str                    # "<title> — Examination <n>"
    correct_count: int
    wrong_count: int             # answered but wrong
    blank_count: int
    score: int
    passed: bool
    rows: list[SheetRow] = field(default_factory=list)


class _StudentStart(Flowable):
    """Invisible marker: the pages after it belong to this student (for the page numbers)."""

    def __init__(self, key: int, label: str):
        super().__init__()
        self.key, self.label = key, label
        self.width = self.height = 0

    def draw(self):
        self.canv.student_key = self.key
        self.canv.student_label = self.label


class _SheetCanvas(rl_canvas.Canvas):
    """Draws the footer after all pages are known: 'Page X of Y' counts the pages of ONE student."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []
        self.student_key, self.student_label = None, ""

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        totals: dict = {}
        for state in self._pages:
            totals[state["student_key"]] = totals.get(state["student_key"], 0) + 1
        seen: dict = {}
        for state in self._pages:
            self.__dict__.update(state)
            key = state["student_key"]
            seen[key] = seen.get(key, 0) + 1
            self._footer(state["student_label"], seen[key], totals[key])
            super().showPage()
        super().save()

    def _footer(self, label: str, page: int, total: int):
        width, _ = A4
        x0, x1, y = 1.5 * cm, width - 1.5 * cm, 1.0 * cm
        self.saveState()
        self.setStrokeColor(colors.HexColor("#CCCCCC"))
        self.setLineWidth(0.5)
        self.line(x0, y + 12, x1, y + 12)
        self.setFont(FONT, 8.5)
        self.setFillColor(colors.HexColor("#555555"))
        self.drawString(x0, y, f"Participant Answer Sheet — {label}")
        self.drawRightString(x1, y, f"Page {page} of {total}")
        self.restoreState()


def _styles():
    base = ParagraphStyle("cell", fontName=FONT, fontSize=9.5, leading=12, textColor=colors.HexColor("#1F2937"))
    return {
        "title": ParagraphStyle("title", fontName=FONT_BOLD, fontSize=15, leading=19, alignment=1,
                                textColor=colors.HexColor("#1A2530"), spaceAfter=3),
        "subtitle": ParagraphStyle("subtitle", fontName=FONT, fontSize=10.5, leading=13, alignment=1,
                                   textColor=colors.HexColor("#4A5568"), spaceAfter=8),
        "section": ParagraphStyle("section", fontName=FONT_BOLD, fontSize=11, leading=14, textColor=NAVY,
                                  spaceBefore=8, spaceAfter=5),
        "cell": base,
        "center": ParagraphStyle("center", parent=base, alignment=1),
        "bold_center": ParagraphStyle("bold_center", parent=base, alignment=1, fontName=FONT_BOLD),
        # Paragraphs ignore the table's TEXTCOLOR, so the white header text needs its own style.
        "head_white": ParagraphStyle("head_white", parent=base, alignment=1, fontName=FONT_BOLD,
                                     textColor=colors.white),
    }


def _student_story(sheet: SheetData, key: int, st) -> list:
    label = f"{sheet.id_number} {sheet.name}"
    story = [
        _StudentStart(key, label),
        Paragraph("PARTICIPANT EXAMINATION ANSWER DETAILS", st["title"]),
        Paragraph(esc(sheet.exam), st["subtitle"]),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E1"), spaceAfter=6),
        Paragraph("SECTION 1 — PARTICIPANT INFORMATION", st["section"]),
    ]
    b = lambda text: Paragraph(f"<b>{esc(text)}</b>", st["cell"])  # noqa: E731
    v = lambda text: Paragraph(esc(text), st["cell"])  # noqa: E731
    info = Table([
        [b("ID Number"), v(sheet.id_number), b("Name"), v(sheet.name)],
        [b("Date"), v(sheet.date), b("Course Code"), v(sheet.course_code)],
        [b("Exam"), v(sheet.exam), b("Submitted"), v(sheet.submitted)],
    ], colWidths=[2.8 * cm, 6.2 * cm, 2.8 * cm, 6.2 * cm])
    info.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#94A3B8")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [info, Spacer(1, 6)]

    total = len(sheet.rows)
    story.append(Paragraph(f"SECTION 2 — QUESTION ANSWER DETAILS (NO. 1 – {total})", st["section"]))
    head = ["No.", "Question Code", "ATA", "Participant Answer", "Answer Key", "Status"]
    rows = [[Paragraph(f"<b>{h}</b>", st["center"]) for h in head]]
    styles = []
    for i, r in enumerate(sheet.rows, start=1):
        rows.append([
            Paragraph(str(r.number), st["center"]),
            Paragraph(esc(r.code), st["bold_center"]),
            Paragraph(esc(r.ata), st["center"]),
            Paragraph(esc(r.selected or "-"), st["center"]),
            Paragraph(esc(r.correct), st["bold_center"]),
            Paragraph(f"<b>{STATUS_LABEL[r.status]}</b>", st["center"]),
        ])
        styles.append(("BACKGROUND", (5, i), (5, i), colors.HexColor(STATUS_COLOR[r.status])))
        if i % 2 == 0:
            styles.append(("BACKGROUND", (0, i), (4, i), colors.HexColor("#F9FAFB")))
    answers = Table(rows, colWidths=[1.6 * cm, 4.2 * cm, 2.0 * cm, 3.6 * cm, 3.0 * cm, 3.6 * cm], repeatRows=1)
    answers.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#94A3B8")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ] + styles))
    story += [answers, Spacer(1, 8)]

    result_label = "PASSED" if sheet.passed else "REMEDIAL"
    final = Table([
        [Paragraph(f"<b>{h}</b>", st["head_white"]) for h in ("Total Correct", "Total Incorrect", "Total Blank", "Score", "Result")],
        [Paragraph(f"<b>{sheet.correct_count}</b> / {total}", st["center"]),
         Paragraph(f"<b>{sheet.wrong_count}</b> / {total}", st["center"]),
         Paragraph(f"<b>{sheet.blank_count}</b> / {total}", st["center"]),
         Paragraph(f"<b>{sheet.score}</b>", st["bold_center"]),
         Paragraph(f"<b>{result_label}</b>", st["bold_center"])],
    ], colWidths=[3.6 * cm] * 5)
    final.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#EFF6FF")),
        ("BACKGROUND", (4, 1), (4, 1), colors.HexColor("#D4EDDA" if sheet.passed else "#F8D7DA")),
        ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#93C5FD")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    # heading and table stay together on one page
    story.append(KeepTogether([Paragraph("SECTION 3 — FINAL RESULT", st["section"]), final]))
    return story


def build_answer_sheets(sheets: list[SheetData], title: str) -> bytes:
    """One PDF with the answer sheet of every given student; each student starts on a new page."""
    setup_fonts()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.5 * cm, bottomMargin=1.8 * cm, title=title)
    st = _styles()
    story = []
    for key, sheet in enumerate(sheets):
        if key:
            story.append(PageBreak())
        story += _student_story(sheet, key, st)
    doc.build(story, canvasmaker=_SheetCanvas)
    return buffer.getvalue()
