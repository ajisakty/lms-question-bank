"""Account management — Exam Manager only.

Exam Managers create/edit Examiner and Student accounts (never other Exam Manager accounts:
those are made with the create-manager command). Students can also be imported from Excel.
"""

import io
from datetime import datetime

from fastapi import APIRouter, Depends, File, Response, UploadFile
from openpyxl import Workbook, load_workbook
from sqlmodel import Session, SQLModel, col, or_, select

from ..auth import end_login_session, login_expired, require_role
from ..db import get_session
from ..errors import AppError
from ..models import Account, LoginSession, Role, utcnow
from .question_excel import add_row, cell_text, set_widths, xlsx_response

router = APIRouter(
    prefix="/accounts",
    tags=["accounts"],
    dependencies=[Depends(require_role(Role.exam_manager))],
)

MANAGEABLE_ROLES = (Role.examiner, Role.student)
STUDENT_COLUMNS = ["id_number", "name"]
MAX_IMPORT_BYTES = 5 * 1024 * 1024


class AccountCreate(SQLModel):
    id_number: str
    name: str
    role: Role = Role.examiner


class AccountUpdate(SQLModel):
    name: str | None = None
    is_active: bool | None = None


class AccountOut(SQLModel):
    id: int
    id_number: str
    name: str
    role: Role
    is_active: bool
    created_at: datetime
    logged_in: bool = False  # has an active login session right now


def logged_in_ids(session: Session) -> set[int]:
    now = utcnow()
    return {row.account_id for row in session.exec(select(LoginSession)).all() if not login_expired(row, now)}


def clean_text(value: str, field: str) -> str:
    value = value.strip()
    if not value:
        raise AppError("VALIDATION_ERROR", f"{field} is required", 422)
    return value


def id_number_taken(session: Session, id_number: str) -> bool:
    return session.exec(select(Account).where(Account.id_number == id_number)).first() is not None


@router.get("", response_model=list[AccountOut])
def list_accounts(
    role: Role | None = None,
    search: str | None = None,
    active_only: bool = False,
    session: Session = Depends(get_session),
):
    query = select(Account)
    if role:
        query = query.where(Account.role == role)
    if active_only:
        query = query.where(Account.is_active == True)  # noqa: E712
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(col(Account.id_number).ilike(pattern), col(Account.name).ilike(pattern)))
    online = logged_in_ids(session)
    return [AccountOut(**a.model_dump(), logged_in=a.id in online) for a in session.exec(query.order_by(Account.name)).all()]


@router.post("/{account_id}/reset-login", status_code=204)
def reset_login(account_id: int, session: Session = Depends(get_session)):
    """End the account's login session, e.g. after its PC crashed, so it can sign in elsewhere."""
    if session.get(Account, account_id) is None:
        raise AppError("NOT_FOUND", "Account not found", 404)
    end_login_session(session, account_id)
    session.commit()
    return Response(status_code=204)


@router.post("", response_model=AccountOut, status_code=201)
def create_account(data: AccountCreate, session: Session = Depends(get_session)):
    if data.role not in MANAGEABLE_ROLES:
        raise AppError("VALIDATION_ERROR", "Role must be examiner or student", 422)
    id_number = clean_text(data.id_number, "ID number")
    name = clean_text(data.name, "Name")
    if id_number_taken(session, id_number):
        raise AppError("CONFLICT", f"ID number '{id_number}' already exists", 409)

    account = Account(id_number=id_number, name=name, role=data.role)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


@router.put("/{account_id}", response_model=AccountOut)
def update_account(account_id: int, data: AccountUpdate, session: Session = Depends(get_session)):
    account = session.get(Account, account_id)
    if account is None:
        raise AppError("NOT_FOUND", "Account not found", 404)
    if account.role not in MANAGEABLE_ROLES:
        raise AppError("FORBIDDEN", "Exam Manager accounts cannot be edited here", 403)

    if data.name is not None:
        account.name = clean_text(data.name, "Name")
    if data.is_active is not None:
        account.is_active = data.is_active

    session.add(account)
    session.commit()
    session.refresh(account)
    return account


# ======================= Student import (Excel) =======================

@router.get("/student-import-template")
def student_import_template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Students"
    add_row(sheet, STUDENT_COLUMNS, bold=True)
    set_widths(sheet, {"A": 20, "B": 40})
    sheet.freeze_panes = "A2"
    return xlsx_response(workbook, "student_import_template.xlsx")


@router.post("/import-students")
async def import_students(file: UploadFile = File(...), session: Session = Depends(get_session)):
    """Create student accounts from Excel. All-or-nothing, errors per row."""
    data = await file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise AppError("VALIDATION_ERROR", "File must be 5 MB or smaller", 422)
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise AppError("VALIDATION_ERROR", "File is not a valid Excel (.xlsx) file", 422)

    rows = list(workbook.worksheets[0].iter_rows(values_only=True))
    header = [cell_text(value).lower() for value in rows[0]] if rows else []
    missing = [name for name in STUDENT_COLUMNS if name not in header]
    if missing:
        raise AppError("VALIDATION_ERROR", f"Missing columns: {', '.join(missing)}. Use the import template.", 422)
    position = {name: header.index(name) for name in STUDENT_COLUMNS}

    students: list[Account] = []
    errors: list[dict] = []
    seen: dict[str, int] = {}
    for row_number, row in enumerate(rows[1:], start=2):
        values = {name: cell_text(row[i]) if i < len(row) else "" for name, i in position.items()}
        if not any(values.values()):
            continue
        if not values["id_number"] or not values["name"]:
            errors.append({"row": row_number, "message": "ID number and name are required"})
        elif values["id_number"] in seen:
            errors.append({"row": row_number, "message": f"ID number '{values['id_number']}' is also used in row {seen[values['id_number']]}"})
        elif id_number_taken(session, values["id_number"]):
            errors.append({"row": row_number, "message": f"ID number '{values['id_number']}' already exists"})
        else:
            seen[values["id_number"]] = row_number
            students.append(Account(id_number=values["id_number"], name=values["name"], role=Role.student))

    if errors:
        raise AppError("VALIDATION_ERROR", f"{len(errors)} row(s) have errors. Nothing was imported.", 422, details=errors)
    if not students:
        raise AppError("VALIDATION_ERROR", "The file has no students", 422)

    session.add_all(students)
    session.commit()
    return {"imported": len(students)}
