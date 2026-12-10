"""Excel template / import / export for questions.

    GET  /api/questions/import-template  -> empty template (+ instructions + valid master data codes)
    POST /api/questions/import           -> add many questions from the template
    GET  /api/questions/export           -> questions as Excel (same filters as the list)

Import is all-or-nothing: if any row is wrong, nothing is saved and every row error is returned.
"""

import io
from datetime import datetime

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from sqlmodel import Session, select

from ..auth import get_current_user, require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    AircraftType,
    AtaChapter,
    LogAction,
    Question,
    QuestionSource,
    QuestionStatus,
    LEVELS,
    Role,
    utcnow,
)
from .questions import QuestionInput, add_log, check_code_available, clean_input, filtered_query

router = APIRouter(prefix="/questions", tags=["questions (excel)"])

SHEET_NAME = "Questions"
COLUMNS = [
    "code", "aircraft_type", "ata_chapter", "level", "question_text",
    "option_a", "option_b", "option_c", "option_d", "correct_answer", "reference",
]
OPTIONAL_COLUMNS = {"reference"}  # files without this column can still be imported
EXPORT_EXTRA_COLUMNS = ["status", "image", "created_by", "approved_at"]  # ignored by import
MAX_IMPORT_BYTES = 10 * 1024 * 1024
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

INSTRUCTIONS = [
    "HOW TO IMPORT QUESTIONS",
    "",
    "1. Fill the 'Questions' sheet: one question per row. Do not rename or remove the header row.",
    "2. code: required, unique (max 50 characters). Must not be used by another question that is not retired.",
    "3. aircraft_type, ata_chapter: must be an ACTIVE code from the 'Master Data' sheet.",
    "   level: 1 (Easy), 2 (Medium) or 3 (Hard).",
    "4. option_a, option_b, option_c: required. option_d: optional (leave empty for 3 options).",
    "5. correct_answer: A, B, C or D (D only if option_d is filled).",
    "   reference: optional source of the question, e.g. AMM 21-51-00 (never shown to students).",
    "6. Images cannot be imported. Upload them per question after the import.",
    "7. If any row has an error, NOTHING is imported. Fix the rows listed in the error message and import again.",
    "8. Import by an Exam Manager -> questions are APPROVED. Import by an Examiner -> questions are DRAFT (need review).",
]

staff_only = require_role(Role.examiner, Role.exam_manager)


# ======================= Helpers =======================

def xlsx_response(workbook: Workbook, filename: str) -> StreamingResponse:
    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def add_row(sheet, values: list, bold: bool = False) -> None:
    """Append a row. Text starting with '=' is kept as text (never run as an Excel formula)."""
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str) and cell.value.startswith("="):
            cell.data_type = "s"
        if bold:
            cell.font = Font(bold=True)


def set_widths(sheet, widths: dict[str, int]) -> None:
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width


def cell_text(value) -> str:
    """Excel cell -> clean text. 21.0 becomes '21'."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def new_questions_sheet(workbook: Workbook, columns: list[str]):
    sheet = workbook.active
    sheet.title = SHEET_NAME
    add_row(sheet, columns, bold=True)
    set_widths(sheet, {"A": 18, "B": 14, "C": 12, "D": 10, "E": 60, "F": 30, "G": 30, "H": 30, "I": 30, "J": 15, "K": 25})
    sheet.freeze_panes = "A2"
    return sheet


# ======================= Endpoints =======================

@router.get("/import-template")
def download_template(
    session: Session = Depends(get_session),
    user: Account = Depends(staff_only),
):
    workbook = Workbook()
    new_questions_sheet(workbook, COLUMNS)

    info = workbook.create_sheet("Instructions")
    for line in INSTRUCTIONS:
        add_row(info, [line], bold=(line == INSTRUCTIONS[0]))
    set_widths(info, {"A": 110})

    master = workbook.create_sheet("Master Data")
    add_row(master, ["aircraft_type", "name", "", "ata_chapter", "name", "", "level", "name"], bold=True)
    lists = [
        [(m.code, m.name) for m in session.exec(
            select(table).where(table.is_active == True).order_by(table.code)  # noqa: E712
        ).all()]
        for table in (AircraftType, AtaChapter)
    ]
    lists.append([(str(number), name) for number, name in LEVELS.items()])  # fixed levels
    for i in range(max((len(items) for items in lists), default=0)):
        row = []
        for items in lists:
            row += [items[i][0], items[i][1], ""] if i < len(items) else ["", "", ""]
        add_row(master, row[:-1])
    set_widths(master, {"A": 15, "B": 25, "D": 15, "E": 25, "G": 15, "H": 25})

    return xlsx_response(workbook, "question_import_template.xlsx")


@router.post("/import")
async def import_questions(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    user: Account = Depends(staff_only),
):
    data = await file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise AppError("VALIDATION_ERROR", "File must be 10 MB or smaller", 422)
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise AppError("VALIDATION_ERROR", "File is not a valid Excel (.xlsx) file", 422)

    sheet = workbook[SHEET_NAME] if SHEET_NAME in workbook.sheetnames else workbook.worksheets[0]
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        raise AppError("VALIDATION_ERROR", "The file is empty", 422)

    header = [cell_text(value).lower() for value in rows[0]]
    missing = [name for name in COLUMNS if name not in header and name not in OPTIONAL_COLUMNS]
    if missing:
        raise AppError("VALIDATION_ERROR", f"Missing columns: {', '.join(missing)}. Use the import template.", 422)
    position = {name: header.index(name) for name in COLUMNS if name in header}

    # 1. Check every row first
    prepared: list[dict] = []
    errors: list[dict] = []
    code_rows: dict[str, int] = {}
    for row_number, row in enumerate(rows[1:], start=2):
        values = {name: cell_text(row[i]) if i < len(row) else "" for name, i in position.items()}
        if not any(values.values()):
            continue  # skip empty rows
        values.setdefault("reference", "")

        options = {"A": values["option_a"], "B": values["option_b"], "C": values["option_c"]}
        if values["option_d"]:
            options["D"] = values["option_d"]
        try:
            cleaned = clean_input(session, QuestionInput(
                code=values["code"],
                question_text=values["question_text"],
                options=options,
                correct_answer=values["correct_answer"],
                aircraft_type=values["aircraft_type"],
                ata_chapter=values["ata_chapter"],
                level=int(values["level"]) if values["level"].isdigit() else 0,  # checked by clean_input
                reference=values["reference"],
            ))
            code = cleaned["code"]
            if code in code_rows:
                raise AppError("CONFLICT", f"Question code '{code}' is also used in row {code_rows[code]}", 409)
            check_code_available(session, code)
            code_rows[code] = row_number
            prepared.append(cleaned)
        except AppError as exc:
            errors.append({"row": row_number, "message": exc.message})

    if errors:
        raise AppError(
            "VALIDATION_ERROR",
            f"{len(errors)} row(s) have errors. Nothing was imported.",
            422,
            details=errors,
        )
    if not prepared:
        raise AppError("VALIDATION_ERROR", "The file has no questions", 422)

    # 2. Save everything in one commit
    is_manager = user.role == Role.exam_manager
    now = utcnow()
    questions = [
        Question(
            **values,
            source=QuestionSource.imported,
            status=QuestionStatus.approved if is_manager else QuestionStatus.draft,
            approved_by=user.id if is_manager else None,
            approved_at=now if is_manager else None,
            created_by=user.id,
        )
        for values in prepared
    ]
    session.add_all(questions)
    session.flush()  # gives ids for the logs
    for question in questions:
        add_log(session, question, LogAction.import_, user, before=None)
    session.commit()

    status = QuestionStatus.approved if is_manager else QuestionStatus.draft
    return {"imported": len(questions), "status": status}


@router.get("/export")
def export_questions(
    status: QuestionStatus | None = None,
    aircraft_type: str | None = None,
    ata_chapter: str | None = None,
    level: int | None = None,
    created_by: int | None = None,
    search: str | None = None,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    workbook = Workbook()
    sheet = new_questions_sheet(workbook, COLUMNS + EXPORT_EXTRA_COLUMNS)
    set_widths(sheet, {"K": 25, "L": 15, "M": 45, "N": 25, "O": 22})

    names: dict[int, str] = {}
    query = filtered_query(user, status, aircraft_type, ata_chapter, level, created_by, search)
    for q in session.exec(query).all():
        if q.created_by not in names:
            creator = session.get(Account, q.created_by)
            names[q.created_by] = creator.name if creator else ""
        add_row(sheet, [
            q.code, q.aircraft_type, q.ata_chapter, q.level, q.question_text,
            q.options.get("A", ""), q.options.get("B", ""), q.options.get("C", ""), q.options.get("D", ""),
            q.correct_answer,
            q.reference or "",
            q.status.value,
            q.image or "",
            names[q.created_by],
            q.approved_at.strftime("%Y-%m-%d %H:%M UTC") if q.approved_at else "",
        ])

    return xlsx_response(workbook, f"questions_export_{datetime.now():%Y%m%d_%H%M}.xlsx")
