"""Shared helpers for the PDF files (exam paper, answer sheets). Uses reportlab.

Fonts: Carlito (free, same widths as Calibri) from frontend/static/fonts, so the PDF looks the
same on every PC and is bundled in the .exe with the rest of frontend/static.
"""

import threading
from xml.sax.saxutils import escape

from fastapi.responses import Response
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont

from . import config
from .errors import AppError

FONT = "ExamFont"
FONT_BOLD = "ExamFont-Bold"
FONT_FILES = {
    "ExamFont": "Carlito-Regular.ttf",
    "ExamFont-Bold": "Carlito-Bold.ttf",
    "ExamFont-Italic": "Carlito-Italic.ttf",
    "ExamFont-BoldItalic": "Carlito-BoldItalic.ttf",
}
LOGO_PATH = config.STATIC_DIR / "img" / "logo.png"

_fonts_lock = threading.Lock()
_fonts_ready = False


def setup_fonts() -> None:
    """Register the Carlito family once (endpoints run in worker threads, hence the lock)."""
    global _fonts_ready
    with _fonts_lock:
        if _fonts_ready:
            return
        folder = config.STATIC_DIR / "fonts"
        missing = [name for name in FONT_FILES.values() if not (folder / name).is_file()]
        if missing:
            raise AppError("PDF_FONT_MISSING", f"PDF font files are missing in {folder}: {', '.join(missing)}", 500)
        for font_name, file_name in FONT_FILES.items():
            pdfmetrics.registerFont(TTFont(font_name, str(folder / file_name)))
        registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD,
                           italic="ExamFont-Italic", boldItalic="ExamFont-BoldItalic")
        _fonts_ready = True


def esc(value) -> str:
    """Text for a reportlab Paragraph: < > & are shown as they are, new lines become <br/>."""
    return escape("" if value is None else str(value)).replace("\n", "<br/>")


def safe_filename(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in text.strip())


def pdf_response(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
