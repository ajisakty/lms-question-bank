"""Exam sessions (Exam Manager only): create, generate questions, participants, open / close.

Status flow: draft -> open -> closed.
- draft: edit, generate (again), add/remove participants, delete
- open: students can start; questions and participants are locked
- closed: students still working are submitted automatically
"""

import random
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import update
from sqlmodel import Session, SQLModel, col, func, select

from .. import config
from ..audit import audit
from ..auth import end_login_session, require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    AircraftType,
    Answer,
    AuditAction,
    ExamBlueprint,
    ExamSession,
    ParticipantSession,
    ParticipantStatus,
    Question,
    QuestionStatus,
    Result,
    Role,
    SessionQuestion,
    SessionStatus,
    SubmitType,
    utcnow,
)
from .blueprints import get_details, rule_label
from .master import require_active_master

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
    blueprint_id: int | None = None   # empty = pick the questions manually
    aircraft_type: str | None = None  # required when there is no blueprint (otherwise taken from the blueprint)


class QuestionSelection(SQLModel):
    question_ids: list[int]


class ReplaceRequest(SQLModel):
    new_question_id: int | None = None  # empty = pick a random replacement


class SessionOut(SQLModel):
    id: int
    blueprint_id: int | None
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
    level: int
    option_count: int
    question_text: str


class InstructionsOut(SQLModel):
    text: str


class ParticipantAdd(SQLModel):
    account_ids: list[int]


class ParticipantOut(SQLModel):
    id: int
    account_id: int
    id_number: str
    name: str
    status: ParticipantStatus
    started_at: datetime | None
    deadline_at: datetime | None
    submitted_at: datetime | None
    submit_type: SubmitType | None
    device_locked: bool  # True = the exam is open on one browser
    score: int | None = None
    passed: bool | None = None
    correct_count: int | None = None
    wrong_count: int | None = None
    duration_seconds: int | None = None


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
    blueprint = session.get(ExamBlueprint, exam.blueprint_id) if exam.blueprint_id else None
    participants = session.exec(
        select(func.count()).select_from(ParticipantSession).where(ParticipantSession.session_id == exam.id)
    ).one()
    return SessionOut(
        **exam.model_dump(),
        blueprint_name=blueprint.name if blueprint else "",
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


def calculate_score(correct_count: int, total: int) -> tuple[int, bool]:
    """score = FLOOR(correct / total x 100); PASS when correct >= 75% of all questions."""
    score = correct_count * 100 // total
    passed = correct_count * 100 >= config.PASS_PERCENT * total
    return score, passed


def claim_status(session: Session, participant: ParticipantSession,
                 old: ParticipantStatus, new: ParticipantStatus) -> bool:
    """Move the participant from `old` to `new` in ONE conditional UPDATE, so that of two requests
    arriving at the same moment (Submit while the time runs out, Close session, a double Start)
    only one goes on. False = another request changed the status first; `participant` is then
    reloaded with the current values. Does NOT commit."""
    result = session.execute(
        update(ParticipantSession)
        .where(ParticipantSession.id == participant.id, ParticipantSession.status == old)
        .values(status=new)
    )
    if result.rowcount == 0:
        session.refresh(participant)
        return False
    participant.status = new
    return True


def finish_participant(session: Session, exam: ExamSession, participant: ParticipantSession, submit_type: SubmitType) -> bool:
    """Submit an exam and save the result. Does NOT commit.

    If the deadline has already passed, it counts as a timeout and the submit time is the deadline.
    Returns False (and changes nothing) when the exam was already submitted by another request.
    """
    if not claim_status(session, participant, ParticipantStatus.in_progress, ParticipantStatus.submitted):
        return False
    now = utcnow()
    if participant.deadline_at and now >= participant.deadline_at:
        submit_type = SubmitType.timeout
        now = participant.deadline_at

    correct = session.exec(
        select(func.count()).select_from(Answer).where(
            Answer.participant_session_id == participant.id, Answer.is_correct == True  # noqa: E712
        )
    ).one()
    score, passed = calculate_score(correct, exam.question_count)

    participant.submitted_at = now
    participant.submit_type = submit_type
    participant.device_token = None
    session.add(participant)
    session.add(Result(
        participant_session_id=participant.id,
        total_questions=exam.question_count,
        correct_count=correct,
        wrong_count=exam.question_count - correct,
        score=score,
        passed=passed,
        duration_seconds=int((now - participant.started_at).total_seconds()),
    ))
    return True


def participant_out(session: Session, participant: ParticipantSession) -> ParticipantOut:
    account = session.get(Account, participant.account_id)
    result = session.exec(select(Result).where(Result.participant_session_id == participant.id)).first()
    extra = {}
    if result:
        extra = {
            "score": result.score, "passed": result.passed, "correct_count": result.correct_count,
            "wrong_count": result.wrong_count, "duration_seconds": result.duration_seconds,
        }
    return ParticipantOut(
        **participant.model_dump(exclude={"device_token"}),
        id_number=account.id_number,
        name=account.name,
        device_locked=participant.device_token is not None,
        **extra,
    )


def get_participant(session: Session, exam: ExamSession, participant_id: int) -> ParticipantSession:
    participant = session.get(ParticipantSession, participant_id)
    if participant is None or participant.session_id != exam.id:
        raise AppError("NOT_FOUND", "Participant not found", 404)
    return participant


def question_brief(q: Question) -> SessionQuestionOut:
    return SessionQuestionOut(
        question_id=q.id, code=q.code, ata_chapter=q.ata_chapter, level=q.level,
        option_count=q.option_count, question_text=q.question_text,
    )


def save_session_questions(session: Session, exam: ExamSession, picked: list[tuple[int, str]]) -> None:
    """Replace all questions of a session. picked = [(question_id, ata_chapter)]. Does NOT commit."""
    for old in session.exec(select(SessionQuestion).where(SessionQuestion.session_id == exam.id)).all():
        session.delete(old)
    session.flush()
    for question_id, ata in picked:
        session.add(SessionQuestion(session_id=exam.id, question_id=question_id, ata_chapter=ata))
    exam.question_count = len(picked)
    exam.duration_seconds = len(picked) * config.SECONDS_PER_QUESTION
    exam.generated_at = utcnow()
    session.add(exam)


def replacement_candidates(session: Session, exam: ExamSession, old: Question) -> list[Question]:
    """Approved questions with the same aircraft + ATA + level that are not in the session yet."""
    in_session = select(SessionQuestion.question_id).where(SessionQuestion.session_id == exam.id)
    return session.exec(
        select(Question).where(
            Question.status == QuestionStatus.approved,
            Question.aircraft_type == exam.aircraft_type,
            Question.ata_chapter == old.ata_chapter,
            Question.level == old.level,
            col(Question.id).not_in(in_session),
        ).order_by(Question.code)
    ).all()


def get_session_question(session: Session, exam: ExamSession, question_id: int) -> SessionQuestion:
    row = session.exec(select(SessionQuestion).where(
        SessionQuestion.session_id == exam.id, SessionQuestion.question_id == question_id,
    )).first()
    if row is None:
        raise AppError("NOT_FOUND", "Question is not in this session", 404)
    return row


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
    fields = clean_fields(data)
    if data.blueprint_id is not None:
        blueprint = session.get(ExamBlueprint, data.blueprint_id)
        if blueprint is None or not blueprint.is_active:
            raise AppError("VALIDATION_ERROR", "Choose an active blueprint", 422)
        aircraft_type = blueprint.aircraft_type
    else:
        aircraft_type = require_active_master(session, AircraftType, data.aircraft_type, "Aircraft type")
    exam = ExamSession(**fields, blueprint_id=data.blueprint_id, aircraft_type=aircraft_type, created_by=user.id)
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
    if exam.blueprint_id is None:
        raise AppError("VALIDATION_ERROR", "This session has no blueprint. Pick the questions manually.", 422)
    details = get_details(session, exam.blueprint_id)
    if not details:
        raise AppError("VALIDATION_ERROR", "The blueprint has no rules", 422)

    picked: list[tuple[int, str]] = []  # (question_id, ata_chapter)
    shortages = []
    for row in details:
        ids = session.exec(
            select(Question.id).where(
                Question.status == QuestionStatus.approved,
                Question.aircraft_type == exam.aircraft_type,
                Question.ata_chapter == row.ata_chapter,
                Question.level == row.level,
            )
        ).all()
        if len(ids) < row.question_count:
            label = rule_label(row.label, row.ata_chapter, row.level)
            shortages.append({
                "rule": label,
                "ata_chapter": row.ata_chapter,
                "level": row.level,
                "needed": row.question_count,
                "available": len(ids),
                "message": f'Not enough questions for "{label}": need {row.question_count}, available {len(ids)}.',

            })
        else:
            picked += [(qid, row.ata_chapter) for qid in random.sample(list(ids), row.question_count)]

    if shortages:
        raise AppError(
            "VALIDATION_ERROR",
            f"{shortages[0]['message']} Ask the examiners to add questions"
            + (f" (and {len(shortages) - 1} more rule(s) below)." if len(shortages) > 1 else "."),
            422,
            details=shortages,
        )

    save_session_questions(session, exam, picked)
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
    return [question_brief(q) for q in rows]


@router.put("/{session_id}/questions", response_model=SessionOut)
def pick_questions_manually(session_id: int, data: QuestionSelection, session: Session = Depends(get_session)):
    """Manual pick: replace ALL questions of the session with the chosen ones."""
    exam = get_exam_session(session, session_id)
    require_draft(exam, "change the questions")
    ids = list(dict.fromkeys(data.question_ids))
    if not ids:
        raise AppError("VALIDATION_ERROR", "Choose at least one question", 422)
    picked = []
    for question_id in ids:
        q = session.get(Question, question_id)
        if q is None or q.status != QuestionStatus.approved:
            raise AppError("VALIDATION_ERROR", f"Question {question_id} is not an approved question", 422)
        if q.aircraft_type != exam.aircraft_type:
            raise AppError("VALIDATION_ERROR", f"Question {q.code} is not for aircraft {exam.aircraft_type}", 422)
        picked.append((q.id, q.ata_chapter))
    save_session_questions(session, exam, picked)
    session.commit()
    session.refresh(exam)
    return to_out(session, exam)


@router.get("/{session_id}/questions/{question_id}/candidates", response_model=list[SessionQuestionOut])
def list_replacement_candidates(session_id: int, question_id: int, session: Session = Depends(get_session)):
    """Questions that can replace this one (same aircraft + ATA + level, not in the session)."""
    exam = get_exam_session(session, session_id)
    get_session_question(session, exam, question_id)
    return [question_brief(q) for q in replacement_candidates(session, exam, session.get(Question, question_id))]


@router.post("/{session_id}/questions/{question_id}/replace", response_model=list[SessionQuestionOut])
def replace_question(session_id: int, question_id: int, data: ReplaceRequest, session: Session = Depends(get_session)):
    """Swap one question: a random one (Reshuffle) or a chosen one (Pick). Returns the new question list."""
    exam = get_exam_session(session, session_id)
    require_draft(exam, "change the questions")
    row = get_session_question(session, exam, question_id)
    old = session.get(Question, question_id)
    candidates = replacement_candidates(session, exam, old)

    if data.new_question_id is None:
        if not candidates:
            raise AppError(
                "VALIDATION_ERROR",
                f"No other approved question for ATA {old.ata_chapter} · Level {old.level}. Ask the examiners to add questions.",
                422,
            )
        new = random.choice(candidates)
    else:
        new = next((q for q in candidates if q.id == data.new_question_id), None)
        if new is None:
            raise AppError("VALIDATION_ERROR", "Choose an approved question with the same ATA and level that is not in the session yet", 422)

    row.question_id = new.id
    session.add(row)
    session.commit()
    return list_session_questions(session_id, session)


@router.get("/{session_id}/instructions", response_model=InstructionsOut)
def preview_instructions(session_id: int, session: Session = Depends(get_session)):
    return InstructionsOut(text=render_instructions(session, get_exam_session(session, session_id)))


# ======================= Participants =======================

def finish_expired_participants(session: Session, exam: ExamSession) -> None:
    """Submit (timeout) everyone whose time is up but whose browser never sent the submit."""
    working = session.exec(select(ParticipantSession).where(
        ParticipantSession.session_id == exam.id,
        ParticipantSession.status == ParticipantStatus.in_progress,
        ParticipantSession.deadline_at <= utcnow(),
    )).all()
    for participant in working:
        finish_participant(session, exam, participant, SubmitType.timeout)
    if working:
        session.commit()


@router.get("/{session_id}/participants", response_model=list[ParticipantOut])
def list_participants(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    finish_expired_participants(session, exam)
    participants = session.exec(
        select(ParticipantSession)
        .join(Account, Account.id == ParticipantSession.account_id)
        .where(ParticipantSession.session_id == exam.id)
        .order_by(Account.name)
    ).all()
    return [participant_out(session, p) for p in participants]


@router.post("/{session_id}/participants", response_model=list[ParticipantOut])
def add_participants(session_id: int, data: ParticipantAdd, session: Session = Depends(get_session)):
    """Register students. Students already registered are skipped."""
    exam = get_exam_session(session, session_id)
    require_draft(exam, "add participants")
    registered = set(session.exec(
        select(ParticipantSession.account_id).where(ParticipantSession.session_id == exam.id)
    ).all())

    for account_id in dict.fromkeys(data.account_ids):  # remove duplicates, keep order
        account = session.get(Account, account_id)
        if account is None or account.role != Role.student or not account.is_active:
            raise AppError("VALIDATION_ERROR", f"Account {account_id} is not an active student", 422)
        if account_id not in registered:
            session.add(ParticipantSession(session_id=exam.id, account_id=account_id))
    session.commit()
    return list_participants(session_id, session)


@router.delete("/{session_id}/participants/{participant_id}", status_code=204)
def remove_participant(session_id: int, participant_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    require_draft(exam, "remove participants")
    session.delete(get_participant(session, exam, participant_id))
    session.commit()
    return Response(status_code=204)


@router.post("/{session_id}/participants/{participant_id}/allow-relogin", response_model=ParticipantOut)
def allow_relogin(
    session_id: int,
    participant_id: int,
    request: Request,
    session: Session = Depends(get_session),
    user: Account = Depends(require_role(Role.exam_manager)),
):
    """Unlock the exam so the student can continue on another computer. The timer keeps running."""
    exam = get_exam_session(session, session_id)
    participant = get_participant(session, exam, participant_id)
    if participant.status != ParticipantStatus.in_progress:
        raise AppError("INVALID_STATUS_TRANSITION", "Only a student who is taking the exam can be unlocked", 409)
    participant.device_token = None
    end_login_session(session, participant.account_id)  # the student can sign in on the other computer
    student = session.get(Account, participant.account_id)
    audit(session, AuditAction.allow_relogin, request, by=user, id_number=student.id_number,
          detail=f"{exam.title} — Examination {exam.exam_number}")
    session.add(participant)
    session.commit()
    session.refresh(participant)
    return participant_out(session, participant)


# ======================= Open / close =======================

@router.post("/{session_id}/open", response_model=SessionOut)
def open_session(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    require_draft(exam, "open")
    if exam.question_count == 0:
        raise AppError("VALIDATION_ERROR", "Generate the questions before opening the session", 422)
    has_participants = session.exec(
        select(ParticipantSession).where(ParticipantSession.session_id == exam.id)
    ).first()
    if not has_participants:
        raise AppError("VALIDATION_ERROR", "Add at least one participant before opening the session", 422)

    exam.status = SessionStatus.open
    exam.opened_at = utcnow()
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return to_out(session, exam)


@router.post("/{session_id}/close", response_model=SessionOut)
def close_session(session_id: int, session: Session = Depends(get_session)):
    """Close the session. Students still working are submitted automatically."""
    exam = get_exam_session(session, session_id)
    if exam.status != SessionStatus.open:
        raise AppError("INVALID_STATUS_TRANSITION", f"Cannot close: the session is {exam.status.value}", 409)

    working = session.exec(select(ParticipantSession).where(
        ParticipantSession.session_id == exam.id,
        ParticipantSession.status == ParticipantStatus.in_progress,
    )).all()
    for participant in working:
        finish_participant(session, exam, participant, SubmitType.session_closed)

    exam.status = SessionStatus.closed
    exam.closed_at = utcnow()
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return to_out(session, exam)
