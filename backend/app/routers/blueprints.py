"""Exam blueprints (Exam Manager only).

A blueprint = one aircraft type + rows of (ATA chapter, level, number of questions).
Example: A330 -> ATA 20 / level 1 = 5, ATA 20 / level 2 = 3, ATA 21 / level 4 = 5.
Blueprints are never deleted, only deactivated.
"""

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlmodel import Session, SQLModel, func, select

from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    AircraftType,
    AtaChapter,
    BlueprintDetail,
    ExamBlueprint,
    Question,
    QuestionStatus,
    Role,
)
from .master import require_active_master, require_level

router = APIRouter(
    prefix="/blueprints",
    tags=["blueprints"],
    dependencies=[Depends(require_role(Role.exam_manager))],
)


class DetailInput(SQLModel):
    label: str | None = None
    ata_chapter: str
    level: int
    question_count: int


class BlueprintInput(SQLModel):
    name: str
    aircraft_type: str
    details: list[DetailInput]
    is_active: bool = True


class DetailOut(SQLModel):
    label: str
    ata_chapter: str
    level: int
    question_count: int
    available: int  # approved questions in the bank for this row


class BlueprintOut(SQLModel):
    id: int
    name: str
    aircraft_type: str
    is_active: bool
    total_questions: int
    details: list[DetailOut]
    created_at: datetime


# ======================= Helpers =======================

def count_available(session: Session, aircraft_type: str, ata_chapter: str, level: int) -> int:
    """Number of approved (not retired) questions for one combination."""
    return session.exec(
        select(func.count()).select_from(Question).where(
            Question.status == QuestionStatus.approved,
            Question.aircraft_type == aircraft_type,
            Question.ata_chapter == ata_chapter,
            Question.level == level,
        )
    ).one()


def rule_label(label: str | None, ata_chapter: str, level: int) -> str:
    """Name of a rule: the label typed by the user, or "ATA 21 · Level 2"."""
    return label or f"ATA {ata_chapter} · Level {level}"


def get_details(session: Session, blueprint_id: int) -> list[BlueprintDetail]:
    return session.exec(
        select(BlueprintDetail).where(BlueprintDetail.blueprint_id == blueprint_id).order_by(BlueprintDetail.id)
    ).all()


def to_out(session: Session, blueprint: ExamBlueprint) -> BlueprintOut:
    details = get_details(session, blueprint.id)
    return BlueprintOut(
        **blueprint.model_dump(),
        total_questions=sum(d.question_count for d in details),
        details=[
            DetailOut(
                label=rule_label(d.label, d.ata_chapter, d.level),
                ata_chapter=d.ata_chapter,
                level=d.level,
                question_count=d.question_count,
                available=count_available(session, blueprint.aircraft_type, d.ata_chapter, d.level),
            )
            for d in details
        ],
    )


def get_blueprint(session: Session, blueprint_id: int) -> ExamBlueprint:
    blueprint = session.get(ExamBlueprint, blueprint_id)
    if blueprint is None:
        raise AppError("NOT_FOUND", "Blueprint not found", 404)
    return blueprint


def clean_input(session: Session, data: BlueprintInput) -> tuple[str, str, list[DetailInput]]:
    """Validate a blueprint form. Returns (name, aircraft_type, details)."""
    name = data.name.strip()
    if not name:
        raise AppError("VALIDATION_ERROR", "Name is required", 422)
    aircraft_type = require_active_master(session, AircraftType, data.aircraft_type, "Aircraft type")
    if not data.details:
        raise AppError("VALIDATION_ERROR", "Add at least one ATA chapter / level row", 422)

    details = []
    seen = set()
    for row in data.details:
        ata = require_active_master(session, AtaChapter, row.ata_chapter, "ATA chapter")
        level = require_level(row.level)
        if row.question_count < 1:
            raise AppError("VALIDATION_ERROR", f"ATA {ata} / level {level}: number of questions must be at least 1", 422)
        if (ata, level) in seen:
            raise AppError("VALIDATION_ERROR", f"ATA {ata} / level {level} is listed twice", 422)
        seen.add((ata, level))
        label = (row.label or "").strip() or None
        details.append(DetailInput(label=label, ata_chapter=ata, level=level, question_count=row.question_count))
    return name, aircraft_type, details


def save_details(session: Session, blueprint_id: int, details: list[DetailInput]) -> None:
    """Replace all rows of a blueprint."""
    for old in get_details(session, blueprint_id):
        session.delete(old)
    session.flush()
    for row in details:
        session.add(BlueprintDetail(blueprint_id=blueprint_id, **row.model_dump()))


# ======================= Endpoints =======================

class StockCheckInput(SQLModel):
    aircraft_type: str
    details: list[DetailInput]


class StockCheckRow(SQLModel):
    label: str
    ata_chapter: str
    level: int
    question_count: int
    available: int
    sufficient: bool


@router.post("/stock-check", response_model=list[StockCheckRow])
def stock_check(data: StockCheckInput, session: Session = Depends(get_session)):
    """Live stock counter for the rule builder: approved questions per rule, before saving.

    Incomplete rows are not an error here: they simply have 0 available.
    """
    result = []
    for row in data.details:
        available = count_available(session, data.aircraft_type, row.ata_chapter, row.level) if row.ata_chapter else 0
        result.append(StockCheckRow(
            label=rule_label((row.label or "").strip() or None, row.ata_chapter, row.level),
            ata_chapter=row.ata_chapter,
            level=row.level,
            question_count=row.question_count,
            available=available,
            sufficient=available >= row.question_count > 0,
        ))
    return result


@router.get("", response_model=list[BlueprintOut])
def list_blueprints(active_only: bool = False, session: Session = Depends(get_session)):
    query = select(ExamBlueprint)
    if active_only:
        query = query.where(ExamBlueprint.is_active == True)  # noqa: E712
    return [to_out(session, b) for b in session.exec(query.order_by(ExamBlueprint.name)).all()]


@router.get("/{blueprint_id}", response_model=BlueprintOut)
def get_blueprint_detail(blueprint_id: int, session: Session = Depends(get_session)):
    return to_out(session, get_blueprint(session, blueprint_id))


@router.post("", response_model=BlueprintOut, status_code=201)
def create_blueprint(
    data: BlueprintInput,
    session: Session = Depends(get_session),
    user: Account = Depends(require_role(Role.exam_manager)),
):
    name, aircraft_type, details = clean_input(session, data)
    blueprint = ExamBlueprint(name=name, aircraft_type=aircraft_type, is_active=data.is_active, created_by=user.id)
    session.add(blueprint)
    session.flush()
    save_details(session, blueprint.id, details)
    session.commit()
    session.refresh(blueprint)
    return to_out(session, blueprint)


@router.put("/{blueprint_id}", response_model=BlueprintOut)
def update_blueprint(blueprint_id: int, data: BlueprintInput, session: Session = Depends(get_session)):
    """Changing a blueprint only affects sessions generated AFTER the change."""
    blueprint = get_blueprint(session, blueprint_id)
    name, aircraft_type, details = clean_input(session, data)
    blueprint.name = name
    blueprint.aircraft_type = aircraft_type
    blueprint.is_active = data.is_active
    session.add(blueprint)
    save_details(session, blueprint.id, details)
    session.commit()
    session.refresh(blueprint)
    return to_out(session, blueprint)
