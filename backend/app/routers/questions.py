"""Questions: create / edit / image (Examiner + Exam Manager), delete (Examiner)
and approve / request revision / retire (Exam Manager).

The question code is NOT typed by examiners: the Exam Manager fills it in when approving,
together with the grammar checklist (see AGENT.md "Kode soal").

Rules (status flow, validation, images) are described in AGENT.md.
Every change to a question writes exactly one row to question_log, in the same commit.
"""

import io
import shutil
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from PIL import Image
from sqlmodel import Session, SQLModel, col, func, or_, select

from .. import config
from .master import require_active_master, require_ata, require_level, require_sub_chapter
from ..auth import get_current_user, require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    GRAMMAR_CHECKLIST,
    LEVELS,
    AircraftType,
    LogAction,
    Question,
    QuestionLog,
    QuestionSource,
    QuestionStatus,
    Role,
    utcnow,
)

router = APIRouter(prefix="/questions", tags=["questions"])

examiner_only = require_role(Role.examiner)
manager_only = require_role(Role.exam_manager)
staff_only = require_role(Role.examiner, Role.exam_manager)

EDITABLE_STATUSES = (QuestionStatus.draft, QuestionStatus.needs_revision)
VALID_OPTION_KEYS = (["A", "B", "C"], ["A", "B", "C", "D"])
MAX_CODE_LENGTH = 50


# ======================= Request / response models =======================

class QuestionInput(SQLModel):
    code: str | None = None  # only used when the Exam Manager saves; ignored for examiners
    question_text: str
    options: dict[str, str]
    correct_answer: str
    aircraft_type: str
    ata_chapter: str
    ata_sub_chapter: str
    level: int
    reference: str | None = None


class QuestionCreate(QuestionInput):
    previous_version_id: int | None = None


class RevisionRequest(SQLModel):
    revision_note: str


class ApproveRequest(SQLModel):
    code: str | None = None          # required, except for a new version (its code is locked)
    grammar_checklist: list[str] = []  # must contain every key of GRAMMAR_CHECKLIST


class QuestionOut(SQLModel):
    id: int
    code: str | None
    question_text: str
    options: dict[str, str]
    correct_answer: str
    option_count: int
    aircraft_type: str
    ata_chapter: str
    ata_sub_chapter: str
    level: int
    reference: str | None
    image: str | None
    image_url: str | None
    source: QuestionSource
    status: QuestionStatus
    revision_note: str | None
    previous_version_id: int | None
    created_by: int
    created_by_name: str
    approved_by: int | None
    retired_by: int | None
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None
    retired_at: datetime | None


class QuestionPage(SQLModel):
    items: list[QuestionOut]
    total: int
    page: int
    page_size: int


class PerformedBy(SQLModel):
    id: int
    name: str


class LogOut(SQLModel):
    id: int
    action: LogAction
    performed_by: PerformedBy
    performed_at: datetime
    data_before: dict | None
    data_after: dict


# ======================= Helpers =======================

def to_out(session: Session, question: Question) -> QuestionOut:
    creator = session.get(Account, question.created_by)
    return QuestionOut(
        **question.model_dump(),
        image_url=f"/media/{question.image}" if question.image else None,
        created_by_name=creator.name if creator else "",
    )


def snapshot(question: Question) -> dict:
    """All fields of a question as plain JSON (for question_log)."""
    return question.model_dump(mode="json")


def add_log(
    session: Session,
    question: Question,
    action: LogAction,
    user: Account,
    before: dict | None,
    extra: dict | None = None,
) -> None:
    """Add a question_log row. Call this right before session.commit().

    `extra` is stored next to the snapshot in data_after (e.g. the grammar checklist of an approval).
    """
    session.add(
        QuestionLog(
            question_id=question.id,
            action=action,
            performed_by=user.id,
            data_before=before,
            data_after={**snapshot(question), **(extra or {})},
        )
    )


def validation_error(message: str) -> AppError:
    return AppError("VALIDATION_ERROR", message, 422)


def clean_input(session: Session, data: QuestionInput) -> dict:
    """Validate a question form and return cleaned values. Raises VALIDATION_ERROR.

    The code is cleaned but NOT required here (examiners never fill it in); the callers decide
    whether it is used. Code uniqueness is checked separately with check_code_available().
    """
    code = clean_code(data.code)

    question_text = data.question_text.strip()
    if not question_text:
        raise validation_error("Question text is required")

    options = {key.strip().upper(): value.strip() for key, value in data.options.items()}
    if sorted(options) not in VALID_OPTION_KEYS:
        raise validation_error("Options must have keys A, B, C (and optionally D)")
    if any(not value for value in options.values()):
        raise validation_error("Option text cannot be empty")
    if len({value.lower() for value in options.values()}) != len(options):
        raise validation_error("Options must not be duplicated")

    correct_answer = data.correct_answer.strip().upper()
    if correct_answer not in options:
        raise validation_error("Correct answer must be one of the option keys")

    aircraft_type = require_active_master(session, AircraftType, data.aircraft_type, "Aircraft type")
    ata_chapter = require_ata(session, aircraft_type, data.ata_chapter)
    ata_sub_chapter = require_sub_chapter(session, aircraft_type, ata_chapter, data.ata_sub_chapter)

    return {
        "code": code,
        "question_text": question_text,
        "options": dict(sorted(options.items())),
        "option_count": len(options),
        "correct_answer": correct_answer,
        "aircraft_type": aircraft_type,
        "ata_chapter": ata_chapter,
        "ata_sub_chapter": ata_sub_chapter,
        "level": require_level(data.level),
        "reference": (data.reference or "").strip() or None,
    }


def clean_code(value: str | None) -> str | None:
    """Strip the code; empty becomes None. Raises VALIDATION_ERROR when too long."""
    code = (value or "").strip()
    if len(code) > MAX_CODE_LENGTH:
        raise validation_error(f"Question code must be at most {MAX_CODE_LENGTH} characters")
    return code or None


def check_code_available(
    session: Session,
    code: str | None,
    question_id: int | None = None,
    previous_version_id: int | None = None,
) -> None:
    """A code must be unique among non-retired questions.

    Allowed to share the code: the question itself (question_id) and the
    question it replaces (previous_version_id). Raises CONFLICT otherwise.
    An empty code (question not approved yet) is always allowed.
    """
    if code is None:
        return
    query = select(Question).where(Question.code == code, Question.status != QuestionStatus.retired)
    for other in session.exec(query).all():
        if other.id not in (question_id, previous_version_id):
            raise AppError("CONFLICT", f"Question code '{code}' is already used by another question", 409)


def filtered_query(
    user: Account,
    status: QuestionStatus | None = None,
    aircraft_type: str | None = None,
    ata_chapter: str | None = None,
    level: int | None = None,
    created_by: int | None = None,
    search: str | None = None,
    ata_sub_chapter: str | None = None,
):
    """Question query with the list filters. Used by the list AND the Excel export."""
    if user.role == Role.examiner:
        created_by = user.id  # examiners only see their own questions

    query = select(Question)
    if status:
        query = query.where(Question.status == status)
    if aircraft_type:
        query = query.where(Question.aircraft_type == aircraft_type)
    if ata_chapter:
        query = query.where(Question.ata_chapter == ata_chapter)
    if ata_sub_chapter:
        query = query.where(Question.ata_sub_chapter == ata_sub_chapter)
    if level:
        query = query.where(Question.level == level)
    if created_by:
        query = query.where(Question.created_by == created_by)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.where(or_(col(Question.code).ilike(pattern), col(Question.question_text).ilike(pattern)))
    return query.order_by(col(Question.updated_at).desc(), col(Question.id).desc())


def get_question(session: Session, question_id: int, user: Account) -> Question:
    """Load a question the user is allowed to see. Examiners only see their own."""
    question = session.get(Question, question_id)
    if question is None:
        raise AppError("NOT_FOUND", "Question not found", 404)
    if user.role == Role.examiner and question.created_by != user.id:
        raise AppError("FORBIDDEN", "This question belongs to another examiner", 403)
    return question


def get_editable_question(session: Session, question_id: int, user: Account) -> Question:
    """Load a question the user may change: draft/needs_revision; examiners only their own."""
    question = get_question(session, question_id, user)
    if question.status not in EDITABLE_STATUSES:
        raise AppError("INVALID_STATUS_TRANSITION", f"A question with status '{question.status.value}' cannot be changed", 409)
    return question


def mark_changed(question: Question) -> None:
    """After a change: needs_revision goes back to draft (back into the review queue)."""
    question.status = QuestionStatus.draft
    question.updated_at = utcnow()


def require_status(question: Question, status: QuestionStatus, action: str) -> None:
    if question.status != status:
        raise AppError(
            "INVALID_STATUS_TRANSITION",
            f"Cannot {action} a question with status '{question.status.value}'",
            409,
        )


def approve(session: Session, question: Question, user: Account, code: str, checklist: list[str]) -> None:
    """Approve a draft question: set its code, log the grammar checklist and, for a new
    version, retire the question it replaces. Does not commit."""
    now = utcnow()
    before = snapshot(question)
    question.code = code
    question.status = QuestionStatus.approved
    question.approved_by = user.id
    question.approved_at = now
    question.updated_at = now
    add_log(session, question, LogAction.approve, user, before, extra={"grammar_checklist": checklist})

    # Approving a new version retires the old one.
    if question.previous_version_id is not None:
        previous = session.get(Question, question.previous_version_id)
        if previous is not None and previous.status == QuestionStatus.approved:
            previous_before = snapshot(previous)
            previous.status = QuestionStatus.retired
            previous.retired_by = user.id
            previous.retired_at = now
            previous.updated_at = now
            add_log(session, previous, LogAction.retire, user, previous_before)


# ======================= Examiner + Exam Manager endpoints =======================

@router.get("/grammar-checklist")
def grammar_checklist(user: Account = Depends(get_current_user)) -> list[dict]:
    """The checklist the Exam Manager ticks before approving: [{key, label}, ...]."""
    return [{"key": key, "label": label} for key, label in GRAMMAR_CHECKLIST.items()]


@router.post("", response_model=QuestionOut, status_code=201)
def create_question(
    data: QuestionCreate,
    session: Session = Depends(get_session),
    user: Account = Depends(staff_only),
):
    """Always creates a DRAFT. An Exam Manager may already give the code; the question
    becomes approved through PUT /{id}/approve (grammar checklist)."""
    values = clean_input(session, data)
    if user.role == Role.examiner:
        values["code"] = None  # examiners never set the code
    image = None

    if data.previous_version_id is not None:
        previous = session.get(Question, data.previous_version_id)
        if previous is None:
            raise AppError("NOT_FOUND", "Previous version not found", 404)
        if previous.status != QuestionStatus.approved:
            raise AppError("INVALID_STATUS_TRANSITION", "A new version can only be made from an approved question", 409)
        image = previous.image  # reuse the same image file, no copy
        values["code"] = previous.code  # a new version always keeps the same code

    check_code_available(session, values["code"], previous_version_id=data.previous_version_id)

    question = Question(
        **values,
        image=image,
        previous_version_id=data.previous_version_id,
        created_by=user.id,
    )
    session.add(question)
    session.flush()  # gives question.id, needed by the log
    add_log(session, question, LogAction.create, user, before=None)
    session.commit()
    session.refresh(question)
    return to_out(session, question)


@router.get("", response_model=QuestionPage)
def list_questions(
    status: QuestionStatus | None = None,
    aircraft_type: str | None = None,
    ata_chapter: str | None = None,
    ata_sub_chapter: str | None = None,
    level: int | None = None,
    created_by: int | None = None,
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    query = filtered_query(user, status, aircraft_type, ata_chapter, level, created_by, search, ata_sub_chapter)
    total = session.exec(select(func.count()).select_from(query.subquery())).one()
    rows = session.exec(query.offset((page - 1) * page_size).limit(page_size)).all()
    return QuestionPage(items=[to_out(session, q) for q in rows], total=total, page=page, page_size=page_size)


class QuestionStats(SQLModel):
    total: int
    by_level: dict[int, int]      # {1: .., 2: .., 3: ..}
    by_status: dict[str, int]     # {"draft": .., "needs_revision": .., "approved": .., "retired": ..}
    by_ata: dict[str, int]        # {"21": .., ...}


# NOTE: must be registered BEFORE "/{question_id}", otherwise "stats" is read as a question id.
@router.get("/stats", response_model=QuestionStats)
def question_stats(
    aircraft_type: str | None = None,
    ata_chapter: str | None = None,
    ata_sub_chapter: str | None = None,
    created_by: int | None = None,
    search: str | None = None,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    """Counts for the dashboard cards. Uses the list filters EXCEPT level and status
    (the cards themselves show the split per level and per status)."""
    query = filtered_query(user, None, aircraft_type, ata_chapter, None, created_by, search, ata_sub_chapter)
    rows = session.exec(query).all()
    by_level = {level: 0 for level in LEVELS}
    by_status = {status.value: 0 for status in QuestionStatus}
    by_ata: dict[str, int] = {}
    for q in rows:
        by_level[q.level] = by_level.get(q.level, 0) + 1
        by_status[q.status.value] += 1
        by_ata[q.ata_chapter] = by_ata.get(q.ata_chapter, 0) + 1
    return QuestionStats(total=len(rows), by_level=by_level, by_status=by_status, by_ata=dict(sorted(by_ata.items())))


@router.get("/{question_id}", response_model=QuestionOut)
def get_question_detail(
    question_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    return to_out(session, get_question(session, question_id, user))


@router.put("/{question_id}", response_model=QuestionOut)
def update_question(
    question_id: int,
    data: QuestionInput,
    session: Session = Depends(get_session),
    user: Account = Depends(staff_only),
):
    question = get_editable_question(session, question_id, user)
    values = clean_input(session, data)
    if question.previous_version_id is not None or user.role == Role.examiner:
        values["code"] = question.code  # locked for a new version; examiners never change it
    check_code_available(session, values["code"], question.id, question.previous_version_id)

    before = snapshot(question)
    for field, value in values.items():
        setattr(question, field, value)
    mark_changed(question)

    add_log(session, question, LogAction.update, user, before)
    session.commit()
    session.refresh(question)
    return to_out(session, question)


@router.delete("/{question_id}", status_code=204)
def delete_question(
    question_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(examiner_only),
):
    question = get_question(session, question_id, user)
    require_status(question, QuestionStatus.draft, "delete")

    for log in session.exec(select(QuestionLog).where(QuestionLog.question_id == question.id)).all():
        session.delete(log)
    session.flush()  # logs must be deleted BEFORE the question (foreign key)
    session.delete(question)
    session.commit()

    # Draft questions were never used, so their images can be removed completely.
    shutil.rmtree(config.IMAGE_DIR / str(question_id), ignore_errors=True)
    return Response(status_code=204)


@router.post("/{question_id}/image", response_model=QuestionOut)
def upload_image(
    question_id: int,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    user: Account = Depends(staff_only),
):
    question = get_editable_question(session, question_id, user)

    # Plain `def` (not async): FastAPI runs it in a worker thread, so the slow, blocking work
    # below (parsing, SQLite, disk writes) never freezes the server for the other computers.
    data = file.file.read(config.MAX_IMAGE_BYTES + 1)  # never read more than we allow
    if len(data) > config.MAX_IMAGE_BYTES:
        raise AppError("IMAGE_TOO_LARGE", "Image must be 3 MB or smaller", 413)

    # Check the real file content, not the file name.
    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = image.format
            image.verify()
    except Exception:
        raise validation_error("File is not a valid image")
    extension = config.ALLOWED_IMAGE_FORMATS.get(image_format)
    if extension is None:
        raise validation_error("Only JPEG, PNG and WEBP images are allowed")

    folder = config.IMAGE_DIR / str(question.id)
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{extension}"
    (folder / filename).write_bytes(data)

    # The old file is kept on disk: question_log still points to it.
    before = snapshot(question)
    question.image = f"question_images/{question.id}/{filename}"
    mark_changed(question)
    add_log(session, question, LogAction.image_upload, user, before)
    session.commit()
    session.refresh(question)
    return to_out(session, question)


@router.delete("/{question_id}/image", response_model=QuestionOut)
def remove_image(
    question_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(staff_only),
):
    question = get_editable_question(session, question_id, user)
    if not question.image:
        raise validation_error("This question has no image")

    # Only the link is removed. The file stays on disk for the history.
    before = snapshot(question)
    question.image = None
    mark_changed(question)
    add_log(session, question, LogAction.image_remove, user, before)
    session.commit()
    session.refresh(question)
    return to_out(session, question)


@router.get("/{question_id}/log", response_model=list[LogOut])
def get_question_log(
    question_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    question = get_question(session, question_id, user)
    logs = session.exec(
        select(QuestionLog).where(QuestionLog.question_id == question.id).order_by(QuestionLog.id)
    ).all()
    result = []
    for log in logs:
        account = session.get(Account, log.performed_by)
        result.append(
            LogOut(
                id=log.id,
                action=log.action,
                performed_by=PerformedBy(id=log.performed_by, name=account.name if account else ""),
                performed_at=log.performed_at,
                data_before=log.data_before,
                data_after=log.data_after,
            )
        )
    return result


# ======================= Exam Manager endpoints =======================

@router.put("/{question_id}/approve", response_model=QuestionOut)
def approve_question(
    question_id: int,
    data: ApproveRequest,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    question = get_question(session, question_id, user)
    require_status(question, QuestionStatus.draft, "approve")

    checklist = [key for key in GRAMMAR_CHECKLIST if key in set(data.grammar_checklist)]
    if len(checklist) != len(GRAMMAR_CHECKLIST):
        raise validation_error("Complete the grammar checklist before approving")

    code = clean_code(data.code)
    if question.previous_version_id is not None:
        if code is not None and code != question.code:
            raise validation_error(f"The code of a new version cannot be changed (it stays '{question.code}')")
        code = question.code
    if code is None:
        raise validation_error("Question code is required to approve")
    check_code_available(session, code, question.id, question.previous_version_id)

    approve(session, question, user, code, checklist)
    session.commit()
    session.refresh(question)
    return to_out(session, question)


@router.put("/{question_id}/request-revision", response_model=QuestionOut)
def request_revision(
    question_id: int,
    data: RevisionRequest,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    question = get_question(session, question_id, user)
    require_status(question, QuestionStatus.draft, "request revision for")
    note = data.revision_note.strip()
    if not note:
        raise validation_error("Revision note is required")

    before = snapshot(question)
    question.status = QuestionStatus.needs_revision
    question.revision_note = note
    question.updated_at = utcnow()
    add_log(session, question, LogAction.request_revision, user, before)
    session.commit()
    session.refresh(question)
    return to_out(session, question)


@router.put("/{question_id}/retire", response_model=QuestionOut)
def retire_question(
    question_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    question = get_question(session, question_id, user)
    require_status(question, QuestionStatus.approved, "retire")

    now = utcnow()
    before = snapshot(question)
    question.status = QuestionStatus.retired
    question.retired_by = user.id
    question.retired_at = now
    question.updated_at = now
    add_log(session, question, LogAction.retire, user, before)
    session.commit()
    session.refresh(question)
    return to_out(session, question)
