"""Exam sessions (Exam Manager only): create, generate questions, instructions preview.

Status flow: draft -> open -> closed (open/close and participants are added in step 2.2).
In "draft" the session can be edited, generated again and deleted.
"""

import random
from datetime import datetime

from fastapi import APIRouter, Depends, Response
from sqlmodel import Session, SQLModel, func, select

from .. import config
from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    ExamBlueprint,
    ExamSession,
    ParticipantSession,
    Question,
    QuestionStatus,
    Role,
    SessionQuestion,
    SessionStatus,
    utcnow,
)
from .blueprints import get_details

router = APIRouter(
    prefix="/exam-sessions",
    tags=["exam sessions"],
    dependencies=[Depends(require_role(Role.exam_manager))],
)


class SessionUpdate(SQLModel):
    title: str
    exam_number: str
    course_code: str


class SessionCreate(SessionUpdate):
    blueprint_id: int


class SessionOut(SQLModel):
    id: int
    blueprint_id: int
    blueprint_name: str
    aircraft_type: str
    title: str
    exam_number: str
    course_code: str
    status: SessionStatus
    question_count: int
    duration_seconds: int
    participant_count: int
    generated_at: datetime | None
    opened_at: datetime | None
    closed_at: datetime | None
    created_at: datetime


class SessionQuestionOut(SQLModel):
    question_id: int
    code: str
    ata_chapter: str
    level: str
    option_count: int
    question_text: str


class InstructionsOut(SQLModel):
    text: str


# ======================= Helpers (also used by the student pages) =======================

def get_exam_session(session: Session, session_id: int) -> ExamSession:
    exam = session.get(ExamSession, session_id)
    if exam is None:
        raise AppError("NOT_FOUND", "Exam session not found", 404)
    return exam


def require_draft(exam: ExamSession, action: str) -> None:
    if exam.status != SessionStatus.draft:
        raise AppError(
            "INVALID_STATUS_TRANSITION",
            f"Cannot {action}: the session is already {exam.status.value}",
            409,
        )


def clean_fields(data: SessionUpdate) -> dict:
    values = {
        "title": data.title.strip(),
        "exam_number": data.exam_number.strip(),
        "course_code": data.course_code.strip(),
    }
    labels = {"title": "Title", "exam_number": "Examination number", "course_code": "Course code"}
    for field, value in values.items():
        if not value:
            raise AppError("VALIDATION_ERROR", f"{labels[field]} is required", 422)
    return values


def to_out(session: Session, exam: ExamSession) -> SessionOut:
    blueprint = session.get(ExamBlueprint, exam.blueprint_id)
    participants = session.exec(
        select(func.count()).select_from(ParticipantSession).where(ParticipantSession.session_id == exam.id)
    ).one()
    return SessionOut(
        **exam.model_dump(),
        blueprint_name=blueprint.name if blueprint else "",
        aircraft_type=blueprint.aircraft_type if blueprint else "",
        participant_count=participants,
    )


def format_duration(seconds: int) -> str:
    """5400 -> '90 minutes', 2790 -> '46 minutes 30 seconds'."""
    minutes, rest = divmod(seconds, 60)
    text = f"{minutes} minute{'s' if minutes != 1 else ''}"
    return text + (f" {rest} seconds" if rest else "")


def format_marks(question_count: int) -> str:
    """Marks per question, max 3 decimals, comma as decimal separator: 32 -> '3,125', 10 -> '10'."""
    text = f"{100 / question_count:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def render_instructions(session: Session, exam: ExamSession) -> str:
    """The text shown to the student before Start (template in config.py)."""
    if exam.question_count == 0:
        raise AppError("INVALID_STATUS_TRANSITION", "Generate the questions first", 409)
    max_options = session.exec(
        select(func.max(Question.option_count))
        .join(SessionQuestion, SessionQuestion.question_id == Question.id)
        .where(SessionQuestion.session_id == exam.id)
    ).one()
    return config.EXAM_INSTRUCTIONS_TEMPLATE.format(
        title=exam.title,
        exam_number=exam.exam_number,
        course_code=exam.course_code,
        duration=format_duration(exam.duration_seconds),
        pass_percent=config.PASS_PERCENT,
        question_count=exam.question_count,
        letters="A, B, C, D" if max_options == 4 else "A, B, C",
        marks_per_question=format_marks(exam.question_count),
    )


# ======================= Endpoints =======================

@router.get("", response_model=list[SessionOut])
def list_sessions(status: SessionStatus | None = None, session: Session = Depends(get_session)):
    query = select(ExamSession)
    if status:
        query = query.where(ExamSession.status == status)
    exams = session.exec(query.order_by(ExamSession.created_at.desc(), ExamSession.id.desc())).all()
    return [to_out(session, e) for e in exams]


@router.get("/{session_id}", response_model=SessionOut)
def get_session_detail(session_id: int, session: Session = Depends(get_session)):
    return to_out(session, get_exam_session(session, session_id))


@router.post("", response_model=SessionOut, status_code=201)
def create_session(
    data: SessionCreate,
    session: Session = Depends(get_session),
    user: Account = Depends(require_role(Role.exam_manager)),
):
    blueprint = session.get(ExamBlueprint, data.blueprint_id)
    if blueprint is None or not blueprint.is_active:
        raise AppError("VALIDATION_ERROR", "Choose an active blueprint", 422)
    exam = ExamSession(**clean_fields(data), blueprint_id=blueprint.id, created_by=user.id)
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return to_out(session, exam)


@router.put("/{session_id}", response_model=SessionOut)
def update_session(session_id: int, data: SessionUpdate, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    require_draft(exam, "edit")
    for field, value in clean_fields(data).items():
        setattr(exam, field, value)
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return to_out(session, exam)


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    require_draft(exam, "delete")
    for model in (SessionQuestion, ParticipantSession):
        for row in session.exec(select(model).where(model.session_id == exam.id)).all():
            session.delete(row)
    session.flush()  # children first (foreign keys)
    session.delete(exam)
    session.commit()
    return Response(status_code=204)


@router.post("/{session_id}/generate", response_model=SessionOut)
def generate_questions(session_id: int, session: Session = Depends(get_session)):
    """Pick random approved questions for every blueprint row. All-or-nothing."""
    exam = get_exam_session(session, session_id)
    require_draft(exam, "generate")
    blueprint = session.get(ExamBlueprint, exam.blueprint_id)
    details = get_details(session, blueprint.id)
    if not details:
        raise AppError("VALIDATION_ERROR", "The blueprint has no rows", 422)

    picked: list[tuple[int, str]] = []  # (question_id, ata_chapter)
    shortages = []
    for row in details:
        ids = session.exec(
            select(Question.id).where(
                Question.status == QuestionStatus.approved,
                Question.aircraft_type == blueprint.aircraft_type,
                Question.ata_chapter == row.ata_chapter,
                Question.level == row.level,
            )
        ).all()
        if len(ids) < row.question_count:
            shortages.append({
                "ata_chapter": row.ata_chapter,
                "level": row.level,
                "needed": row.question_count,
                "available": len(ids),
                "message": f"ATA {row.ata_chapter} / level {row.level}: need {row.question_count}, available {len(ids)}",
            })
        else:
            picked += [(qid, row.ata_chapter) for qid in random.sample(list(ids), row.question_count)]

    if shortages:
        raise AppError(
            "VALIDATION_ERROR",
            "Not enough approved questions. Ask the examiners to add questions for the rows below.",
            422,
            details=shortages,
        )

    for old in session.exec(select(SessionQuestion).where(SessionQuestion.session_id == exam.id)).all():
        session.delete(old)
    session.flush()
    for question_id, ata in picked:
        session.add(SessionQuestion(session_id=exam.id, question_id=question_id, ata_chapter=ata))

    exam.question_count = len(picked)
    exam.duration_seconds = len(picked) * config.SECONDS_PER_QUESTION
    exam.generated_at = utcnow()
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return to_out(session, exam)


@router.get("/{session_id}/questions", response_model=list[SessionQuestionOut])
def list_session_questions(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    rows = session.exec(
        select(Question)
        .join(SessionQuestion, SessionQuestion.question_id == Question.id)
        .where(SessionQuestion.session_id == exam.id)
        .order_by(Question.ata_chapter, Question.level, Question.code)
    ).all()
    return [
        SessionQuestionOut(
            question_id=q.id, code=q.code, ata_chapter=q.ata_chapter, level=q.level,
            option_count=q.option_count, question_text=q.question_text,
        )
        for q in rows
    ]


@router.get("/{session_id}/instructions", response_model=InstructionsOut)
def preview_instructions(session_id: int, session: Session = Depends(get_session)):
    return InstructionsOut(text=render_instructions(session, get_exam_session(session, session_id)))
