"""Account management — Exam Manager only. Exam Managers can only create/edit Examiner accounts."""

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlmodel import Session, SQLModel, col, or_, select

from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..models import Account, Role

router = APIRouter(
    prefix="/accounts",
    tags=["accounts"],
    dependencies=[Depends(require_role(Role.exam_manager))],
)


class AccountCreate(SQLModel):
    id_number: str
    name: str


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


def clean_text(value: str, field: str) -> str:
    value = value.strip()
    if not value:
        raise AppError("VALIDATION_ERROR", f"{field} is required", 422)
    return value


@router.get("", response_model=list[AccountOut])
def list_accounts(
    role: Role | None = None,
    search: str | None = None,
    session: Session = Depends(get_session),
):
    query = select(Account)
    if role:
        query = query.where(Account.role == role)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(col(Account.id_number).ilike(pattern), col(Account.name).ilike(pattern)))
    return session.exec(query.order_by(Account.name)).all()


@router.post("", response_model=AccountOut, status_code=201)
def create_account(data: AccountCreate, session: Session = Depends(get_session)):
    id_number = clean_text(data.id_number, "ID number")
    name = clean_text(data.name, "Name")

    if session.exec(select(Account).where(Account.id_number == id_number)).first():
        raise AppError("CONFLICT", f"ID number '{id_number}' already exists", 409)

    account = Account(id_number=id_number, name=name, role=Role.examiner)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


@router.put("/{account_id}", response_model=AccountOut)
def update_account(account_id: int, data: AccountUpdate, session: Session = Depends(get_session)):
    account = session.get(Account, account_id)
    if account is None:
        raise AppError("NOT_FOUND", "Account not found", 404)
    if account.role != Role.examiner:
        raise AppError("FORBIDDEN", "Only examiner accounts can be edited here", 403)

    if data.name is not None:
        account.name = clean_text(data.name, "Name")
    if data.is_active is not None:
        account.is_active = data.is_active

    session.add(account)
    session.commit()
    session.refresh(account)
    return account
