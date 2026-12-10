"""Master data: aircraft types and ATA chapters.

Question levels are NOT master data: they are fixed (1 Easy, 2 Medium, 3 Hard, see models.LEVELS).

All three tables have the same structure, so one set of endpoints handles them:
    /api/master/aircraft-types
    /api/master/ata-chapters
"""

import re

from fastapi import APIRouter, Depends
from sqlmodel import Session, SQLModel, select

from ..auth import get_current_user, require_role
from ..db import get_session
from ..errors import AppError
from ..models import LEVELS, Account, AircraftType, AtaChapter, Role

router = APIRouter(prefix="/master", tags=["master data"])

MASTER_TABLES = {
    "aircraft-types": AircraftType,
    "ata-chapters": AtaChapter,
}

# Uppercase letters, digits, "_" and "-" only.
CODE_PATTERN = re.compile(r"^[A-Z0-9_-]+$")


class MasterCreate(SQLModel):
    code: str
    name: str


class MasterUpdate(SQLModel):
    name: str | None = None
    is_active: bool | None = None


class MasterOut(SQLModel):
    id: int
    code: str
    name: str
    is_active: bool


def get_table(master_type: str):
    table = MASTER_TABLES.get(master_type)
    if table is None:
        raise AppError("NOT_FOUND", f"Unknown master data type '{master_type}'", 404)
    return table


@router.get("/{master_type}", response_model=list[MasterOut])
def list_master(
    master_type: str,
    active_only: bool = True,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    table = get_table(master_type)
    query = select(table)
    if active_only:
        query = query.where(table.is_active == True)  # noqa: E712
    return session.exec(query.order_by(table.code)).all()


@router.post("/{master_type}", response_model=MasterOut, status_code=201)
def create_master(
    master_type: str,
    data: MasterCreate,
    session: Session = Depends(get_session),
    user: Account = Depends(require_role(Role.exam_manager)),
):
    table = get_table(master_type)
    code = data.code.strip().upper()
    name = data.name.strip()

    if not CODE_PATTERN.match(code):
        raise AppError("VALIDATION_ERROR", "Code may only contain letters, numbers, _ and -", 422)
    if not name:
        raise AppError("VALIDATION_ERROR", "Name is required", 422)
    if session.exec(select(table).where(table.code == code)).first():
        raise AppError("CONFLICT", f"Code '{code}' already exists", 409)

    item = table(code=code, name=name)
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.put("/{master_type}/{item_id}", response_model=MasterOut)
def update_master(
    master_type: str,
    item_id: int,
    data: MasterUpdate,
    session: Session = Depends(get_session),
    user: Account = Depends(require_role(Role.exam_manager)),
):
    table = get_table(master_type)
    item = session.get(table, item_id)
    if item is None:
        raise AppError("NOT_FOUND", "Item not found", 404)

    if data.name is not None:
        if not data.name.strip():
            raise AppError("VALIDATION_ERROR", "Name is required", 422)
        item.name = data.name.strip()
    if data.is_active is not None:
        item.is_active = data.is_active

    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def require_active_master(session: Session, table, code: str, label: str) -> str:
    """Return the code if it exists and is active, otherwise raise VALIDATION_ERROR."""
    code = (code or "").strip()
    item = session.exec(select(table).where(table.code == code)).first()
    if item is None or not item.is_active:
        raise AppError("VALIDATION_ERROR", f"{label} '{code}' is not available", 422)
    return code


def require_level(value) -> int:
    """Level must be 1, 2 or 3. Returns it as int, otherwise raises VALIDATION_ERROR."""
    try:
        level = int(value)
    except (TypeError, ValueError):
        level = 0
    if level not in LEVELS:
        raise AppError("VALIDATION_ERROR", "Level must be 1 (Easy), 2 (Medium) or 3 (Hard)", 422)
    return level
