"""Taking an exam (Student only).

Flow: list -> preparation page -> start (shuffle) -> questions + answers -> submit.

Rules (AGENT.md "Mengerjakan ujian"):
- Timer per student: deadline = start + duration. The SERVER decides when time is up.
- One browser only: start() saves a random device_token in the participant row AND in the
  browser's session cookie. Requests from another browser are refused (DEVICE_LOCKED)
  until the Exam Manager presses "Allow re-login".
- The correct answer is NEVER sent to the student.
"""

import random
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from sqlmodel import Session, SQLModel, select

from .. import config
from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    Answer,
    DeliveredQuestion,
    ExamAgreement,
    ExamSession,
    ParticipantSession,
    ParticipantStatus,
    Question,
    Role,
    SessionQuestion,
    SessionStatus,
    SubmitType,
    utcnow,
)
from .exam_sessions import claim_status, finish_participant, render_instructions

router = APIRouter(prefix="/student/exams", tags=["student exams"])
student_only = require_role(Role.student)


class ExamListItem(SQLModel):
    session_id: int
    title: str
    exam_number: str
    course_code: str
    session_status: SessionStatus
    my_status: ParticipantStatus
    question_count: int
    duration_seconds: int


class ExamPreparation(ExamListItem):
    instructions: str
    can_start: bool
    agreement: str  # config.EXAM_AGREEMENT_TEXT
    agreed: bool    # the student already agreed (needed before the first Start)


class StartIn(SQLModel):
    agreed: bool = False


class StartOut(SQLModel):
    deadline_at: datetime
    remaining_seconds: int


class ExamQuestionOut(SQLModel):
    display_number: int
    question_id: int
    ata_chapter: str
    question_text: str
    options: dict[str, str]
    image_url: str | None
    selected_answer: str | None


class ExamQuestionsOut(SQLModel):
    title: str
    deadline_at: datetime
    remaining_seconds: int
    questions: list[ExamQuestionOut]


class AnswerIn(SQLModel):
    selected_answer: str | None  # null = clear the answer


# ======================= Helpers =======================

def exam_finished() -> AppError:
    return AppError("EXAM_FINISHED", "Your exam has been submitted.", 409)


def remaining_seconds(participant: ParticipantSession) -> int:
    return max(0, int((participant.deadline_at - utcnow()).total_seconds()))


def get_my_participation(session: Session, user: Account, session_id: int) -> tuple[ExamSession, ParticipantSession]:
    participant = session.exec(select(ParticipantSession).where(
        ParticipantSession.session_id == session_id, ParticipantSession.account_id == user.id,
    )).first()
    exam = session.get(ExamSession, session_id)
    if participant is None or exam is None:
        raise AppError("NOT_FOUND", "Exam not found", 404)
    return exam, participant


def finish_if_time_is_up(session: Session, exam: ExamSession, participant: ParticipantSession) -> None:
    """Server-side auto-submit when the deadline has passed."""
    if participant.status == ParticipantStatus.in_progress and utcnow() >= participant.deadline_at:
        finish_participant(session, exam, participant, SubmitType.timeout)
        session.commit()


def browser_tokens(request: Request) -> dict:
    return request.session.setdefault("exam_tokens", {})


def get_working_participant(session: Session, user: Account, session_id: int, request: Request):
    """Participant who is allowed to see questions / answer right now, from THIS browser."""
    exam, participant = get_my_participation(session, user, session_id)
    finish_if_time_is_up(session, exam, participant)
    if participant.status == ParticipantStatus.submitted:
        raise exam_finished()
    if participant.status != ParticipantStatus.in_progress:
        raise AppError("INVALID_STATUS_TRANSITION", "Press Start first", 409)
    if participant.device_token is None or browser_tokens(request).get(str(participant.id)) != participant.device_token:
        raise device_locked()
    return exam, participant


def device_locked() -> AppError:
    return AppError(
        "DEVICE_LOCKED",
        "This exam is already in progress on another computer. Ask the Exam Manager to allow re-login.",
        409,
    )


def shuffle_questions(session: Session, exam: ExamSession, participant: ParticipantSession) -> None:
    """2-layer shuffle: order of ATA groups, then order of questions inside each ATA."""
    rows = session.exec(select(SessionQuestion).where(SessionQuestion.session_id == exam.id)).all()
    groups: dict[str, list[int]] = {}
    for row in rows:
        groups.setdefault(row.ata_chapter, []).append(row.question_id)

    atas = list(groups)
    random.shuffle(atas)  # layer 1
    number = 0
    for ata_order, ata in enumerate(atas, start=1):
        question_ids = groups[ata]
        random.shuffle(question_ids)  # layer 2
        for order_in_ata, question_id in enumerate(question_ids, start=1):
            number += 1
            session.add(DeliveredQuestion(
                participant_session_id=participant.id, question_id=question_id,
                ata_order=ata_order, order_in_ata=order_in_ata, display_number=number,
            ))


# ======================= Endpoints =======================

@router.get("", response_model=list[ExamListItem])
def my_exams(session: Session = Depends(get_session), user: Account = Depends(student_only)):
    """Exams I am registered for that are ready (generated) and not closed."""
    rows = session.exec(
        select(ExamSession, ParticipantSession)
        .join(ParticipantSession, ParticipantSession.session_id == ExamSession.id)
        .where(
            ParticipantSession.account_id == user.id,
            ExamSession.status != SessionStatus.closed,
            ExamSession.question_count > 0,
        )
        .order_by(ExamSession.id.desc())
    ).all()
    return [
        ExamListItem(
            session_id=exam.id, title=exam.title, exam_number=exam.exam_number, course_code=exam.course_code,
            session_status=exam.status, my_status=participant.status,
            question_count=exam.question_count, duration_seconds=exam.duration_seconds,
        )
        for exam, participant in rows
    ]


@router.get("/{session_id}", response_model=ExamPreparation)
def preparation(session_id: int, session: Session = Depends(get_session), user: Account = Depends(student_only)):
    """Data for the preparation page (instructions + Start button)."""
    exam, participant = get_my_participation(session, user, session_id)
    finish_if_time_is_up(session, exam, participant)
    return ExamPreparation(
        session_id=exam.id, title=exam.title, exam_number=exam.exam_number, course_code=exam.course_code,
        session_status=exam.status, my_status=participant.status,
        question_count=exam.question_count, duration_seconds=exam.duration_seconds,
        instructions=render_instructions(session, exam),
        can_start=exam.status == SessionStatus.open and participant.status != ParticipantStatus.submitted,
        agreement=config.EXAM_AGREEMENT_TEXT,
        agreed=has_agreed(session, participant),
    )


def has_agreed(session: Session, participant: ParticipantSession) -> bool:
    return session.exec(
        select(ExamAgreement).where(ExamAgreement.participant_session_id == participant.id)
    ).first() is not None


@router.post("/{session_id}/start", response_model=StartOut)
def start_exam(
    session_id: int,
    request: Request,
    data: StartIn | None = None,
    session: Session = Depends(get_session),
    user: Account = Depends(student_only),
):
    """Start the exam, or continue it (same browser, or after the Exam Manager allowed re-login).
    The first Start needs {"agreed": true} (Examination Agreement); the agreement is recorded."""
    exam, participant = get_my_participation(session, user, session_id)
    finish_if_time_is_up(session, exam, participant)
    if participant.status == ParticipantStatus.submitted:
        raise exam_finished()
    if exam.status != SessionStatus.open:
        raise AppError("INVALID_STATUS_TRANSITION", "The exam is not open yet. Wait for the Exam Manager.", 409)

    tokens = browser_tokens(request)
    first_start = False
    if participant.status == ParticipantStatus.registered:
        agreed_before = has_agreed(session, participant)
        if not agreed_before and not (data and data.agreed):
            raise AppError("VALIDATION_ERROR", "Please agree to the Examination Agreement first", 422)
        # Two Start requests at once (double click, two tabs): only one starts the exam.
        first_start = claim_status(session, participant, ParticipantStatus.registered, ParticipantStatus.in_progress)
        if first_start and not agreed_before:
            session.add(ExamAgreement(participant_session_id=participant.id))

    if first_start:
        now = utcnow()
        participant.started_at = now
        participant.deadline_at = now + timedelta(seconds=exam.duration_seconds)
        participant.device_token = secrets.token_hex(16)
        shuffle_questions(session, exam, participant)
    elif participant.status != ParticipantStatus.in_progress:
        raise exam_finished()  # submitted by another request in the meantime
    elif participant.device_token is None:
        participant.device_token = secrets.token_hex(16)  # re-login allowed by the Exam Manager
    elif tokens.get(str(participant.id)) != participant.device_token:
        raise device_locked()

    tokens[str(participant.id)] = participant.device_token
    request.session["exam_tokens"] = tokens  # mark the cookie as changed
    session.add(participant)
    session.commit()
    session.refresh(participant)
    return StartOut(deadline_at=participant.deadline_at, remaining_seconds=remaining_seconds(participant))


@router.get("/{session_id}/questions", response_model=ExamQuestionsOut)
def exam_questions(
    session_id: int,
    request: Request,
    session: Session = Depends(get_session),
    user: Account = Depends(student_only),
):
    exam, participant = get_working_participant(session, user, session_id, request)
    delivered = session.exec(
        select(DeliveredQuestion, Question)
        .join(Question, Question.id == DeliveredQuestion.question_id)
        .where(DeliveredQuestion.participant_session_id == participant.id)
        .order_by(DeliveredQuestion.display_number)
    ).all()
    answers = {
        a.question_id: a.selected_answer
        for a in session.exec(select(Answer).where(Answer.participant_session_id == participant.id)).all()
    }
    return ExamQuestionsOut(
        title=f"{exam.title} — Examination {exam.exam_number}",
        deadline_at=participant.deadline_at,
        remaining_seconds=remaining_seconds(participant),
        questions=[
            ExamQuestionOut(
                display_number=d.display_number,
                question_id=q.id,
                ata_chapter=q.ata_chapter,
                question_text=q.question_text,
                options=q.options,  # correct_answer is deliberately NOT included
                image_url=f"/media/{q.image}" if q.image else None,
                selected_answer=answers.get(q.id),
            )
            for d, q in delivered
        ],
    )


@router.put("/{session_id}/answers/{question_id}")
def save_answer(
    session_id: int,
    question_id: int,
    data: AnswerIn,
    request: Request,
    session: Session = Depends(get_session),
    user: Account = Depends(student_only),
):
    """Saved every time the student picks (or clears) an option."""
    exam, participant = get_working_participant(session, user, session_id, request)
    delivered = session.exec(select(DeliveredQuestion).where(
        DeliveredQuestion.participant_session_id == participant.id, DeliveredQuestion.question_id == question_id,
    )).first()
    if delivered is None:
        raise AppError("NOT_FOUND", "Question not found in this exam", 404)

    question = session.get(Question, question_id)
    selected = data.selected_answer.strip().upper() if data.selected_answer else None
    if selected is not None and selected not in question.options:
        raise AppError("VALIDATION_ERROR", "Invalid option", 422)

    answer = session.exec(select(Answer).where(
        Answer.participant_session_id == participant.id, Answer.question_id == question_id,
    )).first() or Answer(participant_session_id=participant.id, question_id=question_id)
    answer.selected_answer = selected
    answer.is_correct = selected == question.correct_answer
    answer.answered_at = utcnow()
    session.add(answer)
    session.commit()
    return {"saved": True, "remaining_seconds": remaining_seconds(participant)}


@router.post("/{session_id}/submit")
def submit_exam(
    session_id: int,
    request: Request,
    session: Session = Depends(get_session),
    user: Account = Depends(student_only),
):
    try:
        exam, participant = get_working_participant(session, user, session_id, request)
    except AppError as error:
        if error.code == "EXAM_FINISHED":  # already submitted (e.g. time ran out): not an error for the student
            return {"submitted": True}
        raise
    finish_participant(session, exam, participant, SubmitType.manual)
    session.commit()
    return {"submitted": True}
