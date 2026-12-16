"""Exam paper PDF (Set A / Set B) for an exam on paper, when the clients cannot be used.

The layout is copied from the reference app (exam-generator/core/exam_pdf.py): cover page with the
instructions and the identity table, header with the logo, ATA headings, the official footer and
"Page X of Y" (the pages are counted in a first pass). Differences with the reference:
  - the data comes from an exam session (not from an Excel file);
  - question images are printed under the question text;
  - no answer sheet (the official answer sheet / Result Form is used).
"""

import io
from dataclasses import dataclass, field
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

from .pdf_common import FONT, FONT_BOLD, LOGO_PATH, esc, setup_fonts

# Sentences on the cover page (same wording as the reference app).
TEXT = {
    "title": "Written Examination Paper",
    "time": "The time allowed is {duration} minutes. There is no additional time allowance for reading the question paper.",
    "marks": "There is a maximum of {total_score} marks available; the pass mark is {pass_mark}%.",
    "sheets": "Your answers must be on the sheets which are supplied (Answer Sheet and Result Form). Additional loose sheets will not be accepted.",
    "comprises": ("It comprises {n} questions which require you to mark a cross (X) inside the box of the letter "
                  "({letters}) on the Answer Sheet to indicate which you judge to be the best answer. You must only "
                  "give one answer for each question and answers may not be altered. Each question is worth {marks} marks."),
    "pages": "Counting the pages you received, there must be {pages} pages in total of examination sheet.",
    "code": "Check that the course code printed on the answer sheet is {course_code}.",
    "return": "You must return the complete examination papers and answering sheet before leaving the classroom.",
    "cheat": ("Any trainee found during an examination to be cheating or in possession of material pertaining to the "
              "examination subject other than the examination papers and associated authorized documentation shall be "
              "<b>disqualified from the training</b> and may not take any training for at least 12 months after the "
              "date on the incident, (Refer.to : PM Sec. 2.8)"),
    "id_header": "Fill in the column below and write your personal identification",
}

MARGIN_X = 18 * mm
MARGIN_TOP = 36 * mm
MARGIN_BOTTOM = 30 * mm
IMAGE_MAX_W = 120 * mm
IMAGE_MAX_H = 70 * mm


@dataclass
class PaperQuestion:
    number: int
    ata: str
    ata_title: str
    text: str
    options: list[str]           # in order A, B, C(, D)
    image_path: Path | None = None


@dataclass
class PaperInfo:
    course_title: str            # header + cover line 2
    exam_name: str               # cover line 3, e.g. "Examination 7"
    course_code: str
    duration_minutes: float
    pass_mark: float
    model: str                   # "A" or "B" (footer MODEL)
    prepared_by: str
    organization: str
    form_label: str
    form_no: str
    issue: int
    year: int
    total_score: float = 100
    questions: list[PaperQuestion] = field(default_factory=list)


def fmt_num(x) -> str:
    """2.5 -> '2,5'; 3.3333 -> '3,33'; 100 -> '100' (decimal comma, like the official form)."""
    text = f"{float(x):.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _fit_text(text, font, size, max_w, min_size=8):
    while size > min_size and stringWidth(text, font, size) > max_w:
        size -= 0.5
    return size


# ---------------------------------------------------------------- header and footer (every page)
def _draw_header_footer(c, info: PaperInfo, page_no: int, total: int):
    W, H = A4
    x0, x1 = MARGIN_X, W - MARGIN_X
    w = x1 - x0
    h_top, h_h = H - 12 * mm, 17 * mm
    y0 = h_top - h_h
    c.setLineWidth(0.8)
    c.setStrokeColor(colors.black)
    c.rect(x0, y0, w, h_h)
    if LOGO_PATH.is_file():
        logo_w = 54 * mm
        c.line(x0 + logo_w, y0, x0 + logo_w, h_top)
        img = ImageReader(str(LOGO_PATH))
        iw, ih = img.getSize()
        box_w, box_h = logo_w - 8 * mm, h_h - 5 * mm
        s = min(box_w / iw, box_h / ih)
        c.drawImage(img, x0 + (logo_w - iw * s) / 2, y0 + (h_h - ih * s) / 2, iw * s, ih * s, mask="auto")
        tx0 = x0 + logo_w
    else:
        tx0 = x0
    title = info.course_title
    tw = x1 - tx0 - 8 * mm
    size = _fit_text(title, FONT_BOLD, 13, tw)
    c.setFont(FONT_BOLD, size)
    cx = (tx0 + x1) / 2
    if stringWidth(title, FONT_BOLD, size) <= tw:
        c.drawCentredString(cx, y0 + h_h / 2 - size * 0.35, title)
    else:  # still too long at the smallest size: split into two lines
        line1 = ""
        for word in title.split():
            if stringWidth((line1 + " " + word).strip(), FONT_BOLD, size) <= tw:
                line1 = (line1 + " " + word).strip()
            else:
                break
        line2 = title[len(line1):].strip()
        c.drawCentredString(cx, y0 + h_h / 2 + 1.5, line1)
        c.drawCentredString(cx, y0 + h_h / 2 - size - 0.5, line2)

    fy = 12 * mm
    row1_h, row2_h = 7 * mm, 6 * mm
    fr_top = fy + row2_h + row1_h
    xs = [x0]
    for ratio in (0.27, 0.23, 0.24, 0.26):
        xs.append(xs[-1] + w * ratio)
    c.setLineWidth(0.6)
    c.rect(x0, fr_top - row1_h, w, row1_h)
    for xv in xs[1:-1]:
        c.line(xv, fr_top - row1_h, xv, fr_top)
    c.setFont(FONT, 9)
    ty = fr_top - row1_h + 2.3 * mm
    c.drawString(xs[0] + 3 * mm, ty, info.organization)
    c.drawString(xs[1] + 3 * mm, ty, f"Issue:{info.issue}")
    c.drawCentredString((xs[2] + xs[3]) / 2, ty, str(info.year))
    c.drawRightString(xs[4] - 3 * mm, ty, f"Page {page_no} of {total}")
    ty2 = fy + 1.8 * mm
    c.drawString(x0 + 1 * mm, ty2, f"{info.form_label}: {info.form_no}")
    c.drawCentredString(x0 + w / 2, ty2, f"MODEL: {info.model}")
    c.drawRightString(x1, ty2, f"Prepare by: {info.prepared_by}")


def _numbered_canvas(info: PaperInfo):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                _draw_header_footer(self, info, self._pageNumber, total)
                super().showPage()
            super().save()
    return NumberedCanvas


def _new_doc(target, info: PaperInfo):
    doc = BaseDocTemplate(target, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
                          topMargin=MARGIN_TOP, bottomMargin=MARGIN_BOTTOM,
                          title=f"{info.course_title} - {info.exam_name} (Set {info.model})",
                          author=info.prepared_by, subject=info.course_code)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])
    return doc


def _styles():
    base = ParagraphStyle("base", fontName=FONT, fontSize=11, leading=14)
    return {
        "base": base,
        "cover_title": ParagraphStyle("ct", parent=base, fontName=FONT_BOLD, fontSize=19, leading=25,
                                      alignment=TA_CENTER),
        "center": ParagraphStyle("c", parent=base, alignment=TA_CENTER),
        "para": ParagraphStyle("p", parent=base, alignment=TA_JUSTIFY, spaceAfter=11),
        "tight": ParagraphStyle("t", parent=base, alignment=TA_JUSTIFY, spaceAfter=2),
        "q": ParagraphStyle("q", parent=base, leftIndent=20, bulletIndent=0, spaceAfter=5),
        "opt": ParagraphStyle("o", parent=base, leftIndent=40, bulletIndent=20, leading=14, spaceAfter=1.5),
    }


def _identity_table(width):
    data = [[TEXT["id_header"], "", ""], ["NAME", ":", ""], ["ID. NUMBER", ":", ""], ["SIGNATURE", ":", ""]]
    t = Table(data, colWidths=[52 * mm, 8 * mm, width - 60 * mm],
              rowHeights=[8 * mm, 10 * mm, 10 * mm, 17 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 10.5),
        ("SPAN", (0, 0), (-1, 0)), ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9D9D9")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 1), (0, -1), 8),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black), ("LINEBELOW", (0, 0), (-1, -2), 0.8, colors.black),
    ]))
    return t


def _question_image(path: Path | None):
    """The question image scaled to fit IMAGE_MAX_W x IMAGE_MAX_H, or None if there is none."""
    if not path or not path.is_file():
        return None
    try:
        iw, ih = ImageReader(str(path)).getSize()
    except Exception:  # unreadable file: print the question without it
        return None
    s = min(IMAGE_MAX_W / iw, IMAGE_MAX_H / ih, 0.75)  # 0.75 pt per pixel = 96 dpi: small images are not blown up
    image = Image(str(path), width=iw * s, height=ih * s)
    image.hAlign = "LEFT"
    return Table([[image]], colWidths=[iw * s + 20], style=[
        ("LEFTPADDING", (0, 0), (-1, -1), 20), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ], hAlign="LEFT")


# ---------------------------------------------------------------- content
def _story(info: PaperInfo, total_pages: int):
    st = _styles()
    questions = info.questions
    n = len(questions)
    max_opts = max((len(q.options) for q in questions), default=4)
    marks = (float(info.total_score) / n) if n else 0.0
    fmt = dict(duration=fmt_num(info.duration_minutes), total_score=fmt_num(info.total_score),
               pass_mark=fmt_num(info.pass_mark), n=n, letters=", ".join("ABCD"[:max_opts]),
               marks=fmt_num(marks), pages=total_pages, course_code=info.course_code)
    width = A4[0] - 2 * MARGIN_X

    # Long cover titles: shrink both lines so the cover + identity table stay on one page.
    sub_style = exam_style = st["cover_title"]
    widest = max(stringWidth(info.course_title, FONT_BOLD, 19), stringWidth(info.exam_name, FONT_BOLD, 19))
    if widest > width:
        longest = max(info.course_title, info.exam_name, key=lambda t: stringWidth(t, FONT_BOLD, 19))
        size = _fit_text(longest, FONT_BOLD, 16, width * 1.75, min_size=12)
        sub_style = exam_style = ParagraphStyle("ct_scaled", parent=st["cover_title"],
                                                fontSize=size, leading=round(size * 1.25, 1))

    story = [Spacer(1, 10 * mm),
             Paragraph(esc(TEXT["title"]), st["cover_title"]),
             Paragraph(esc(info.course_title), sub_style),
             Paragraph(esc(info.exam_name), exam_style),
             Spacer(1, 12 * mm),
             Paragraph(f"Course Code: {esc(info.course_code)}", st["center"]),
             Spacer(1, 10 * mm),
             Paragraph(esc(TEXT["time"].format(**fmt)), st["para"]),
             Paragraph(esc(TEXT["marks"].format(**fmt)), st["para"]),
             Paragraph(esc(TEXT["sheets"].format(**fmt)), st["para"]),
             Paragraph(esc(TEXT["comprises"].format(**fmt)), st["para"]),
             Paragraph(esc(TEXT["pages"].format(**fmt)), st["tight"]),
             Paragraph(esc(TEXT["code"].format(**fmt)), st["tight"]),
             Paragraph(esc(TEXT["return"].format(**fmt)), st["para"]),
             Spacer(1, 2 * mm),
             Paragraph(TEXT["cheat"], st["para"]),
             Spacer(1, 12 * mm),
             _identity_table(width),
             PageBreak()]

    prev_ata = None
    for q in questions:
        block = [Paragraph(esc(q.text), st["q"], bulletText=f"{q.number}.")]
        image = _question_image(q.image_path)
        if image is not None:
            block.append(image)
        for letter, option in zip("ABCD", q.options):
            block.append(Paragraph(esc(option), st["opt"], bulletText=f"{letter}."))
        block.append(Spacer(1, 9))
        if q.ata != prev_ata:
            title = f"<b>ATA {esc(q.ata)}</b>"
            if q.ata_title:
                title += f" &#8211; {esc(q.ata_title)}"
            heading = Table([[Paragraph(title, st["base"])]], colWidths=[width])
            heading.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EDEDED")),
                                         ("LINEBELOW", (0, 0), (-1, -1), 0.8, colors.black),
                                         ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                         ("LEFTPADDING", (0, 0), (-1, -1), 5)]))
            block = [heading, Spacer(1, 6)] + block
            prev_ata = q.ata
        story.append(KeepTogether(block))
    return story


def build_exam_paper(info: PaperInfo) -> bytes:
    """The exam paper as PDF bytes."""
    setup_fonts()
    # The cover says how many pages there are, and that number can change the layout
    # (e.g. 9 -> 10 pages). Build until the page count is stable (normally 2 passes).
    pages = 0
    for _ in range(4):
        buffer = io.BytesIO()
        doc = _new_doc(buffer, info)
        doc.build(_story(info, pages), canvasmaker=_numbered_canvas(info))
        if doc.page == pages:
            return buffer.getvalue()
        pages = doc.page
    return buffer.getvalue()
