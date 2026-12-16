"""All database tables. See AGENT.md for the meaning of each field."""

from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import JSON, Column, DateTime, UniqueConstraint
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Stores datetimes as UTC and always returns timezone-aware UTC values."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is not None:
            value = value.replace(tzinfo=timezone.utc)
        return value


# ---------- Enums ----------

class Role(str, Enum):
    examiner = "examiner"
    exam_manager = "exam_manager"
    student = "student"


class QuestionStatus(str, Enum):
    draft = "draft"
    needs_revision = "needs_revision"
    approved = "approved"
    retired = "retired"


class QuestionSource(str, Enum):
    manual = "manual"      # typed in the form
    imported = "imported"  # from an Excel import


class LogAction(str, Enum):
    create = "create"
    import_ = "import"
    update = "update"
    image_upload = "image_upload"
    image_remove = "image_remove"
    approve = "approve"
    request_revision = "request_revision"
    retire = "retire"


# ---------- Account ----------

class Account(SQLModel, table=True):
    __tablename__ = "account"

    id: int | None = Field(default=None, primary_key=True)
    id_number: str = Field(unique=True, index=True)
    name: str
    role: Role
    password_hash: str | None = None  # exam_manager and examiner (students have none)
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class LoginSession(SQLModel, table=True):
    """The ONE active login of an account. The browser cookie holds the token."""

    __tablename__ = "login_session"

    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id", unique=True)
    token: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    last_seen_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


# ---------- Master data ----------
# Aircraft type -> ATA chapters (per aircraft) -> ATA sub-chapters (per ATA chapter).
# Codes are stored as plain strings in other tables (no foreign keys), see AGENT.md.

class MasterDataBase(SQLModel):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    is_active: bool = True


class AircraftType(MasterDataBase, table=True):
    __tablename__ = "aircraft_type"

    code: str = Field(unique=True, index=True)


class AtaChapter(MasterDataBase, table=True):
    """An ATA chapter belongs to ONE aircraft type; the same code (e.g. "21") may exist per aircraft."""

    __tablename__ = "ata_chapter"
    __table_args__ = (UniqueConstraint("aircraft_type", "code"),)

    aircraft_type: str = Field(index=True)
    code: str = Field(index=True)


class AtaSubChapter(MasterDataBase, table=True):
    """A sub-chapter (e.g. "21-50") belongs to one ATA chapter of one aircraft type."""

    __tablename__ = "ata_sub_chapter"
    __table_args__ = (UniqueConstraint("aircraft_type", "ata_chapter", "code"),)

    aircraft_type: str = Field(index=True)
    ata_chapter: str = Field(index=True)
    code: str = Field(index=True)


# Question level = difficulty, a FIXED list (not master data).
LEVELS = {1: "Easy", 2: "Medium", 3: "Hard"}


# The Exam Manager must tick ALL of these before a question is approved (see AGENT.md).
GRAMMAR_CHECKLIST = {
    "spelling_grammar": "Spelling and grammar of the question are correct",
    "options_grammar": "Grammar of all answer options is correct",
    "clear_unambiguous": "The question is clear and not ambiguous",
    "single_correct": "Exactly one option is the correct answer",
    "technical_terms": "Technical terms and reference match the manual",
}


# ---------- Question ----------

class Question(SQLModel, table=True):
    __tablename__ = "question"

    id: int | None = Field(default=None, primary_key=True)
    # Filled in by the Exam Manager when approving (examiners never type it), so it is empty
    # (None) while draft / needs_revision. NOT a database-unique column: it must be unique among
    # non-retired questions, and a new version shares the code of the question it replaces (see AGENT.md).
    code: str | None = Field(default=None, index=True)
    question_text: str
    options: dict[str, str] = Field(sa_column=Column(JSON, nullable=False))
    correct_answer: str
    option_count: int
    aircraft_type: str = Field(index=True)
    ata_chapter: str = Field(index=True)
    ata_sub_chapter: str = Field(index=True)
    level: int = Field(index=True)  # 1 = Easy, 2 = Medium, 3 = Hard (see LEVELS)
    reference: str | None = None    # source reference, e.g. "AMM 21-51-00". Never sent to students.
    image: str | None = None
    source: QuestionSource = QuestionSource.manual
    status: QuestionStatus = Field(default=QuestionStatus.draft, index=True)
    revision_note: str | None = None
    previous_version_id: int | None = Field(default=None, foreign_key="question.id")

    created_by: int = Field(foreign_key="account.id")
    approved_by: int | None = Field(default=None, foreign_key="account.id")
    retired_by: int | None = Field(default=None, foreign_key="account.id")

    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    updated_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    approved_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    retired_at: datetime | None = Field(default=None, sa_type=UTCDateTime)


# ---------- Question log (audit trail) ----------

class QuestionLog(SQLModel, table=True):
    __tablename__ = "question_log"

    id: int | None = Field(default=None, primary_key=True)
    question_id: int = Field(foreign_key="question.id", index=True)
    action: LogAction
    performed_by: int = Field(foreign_key="account.id")
    performed_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    data_before: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    data_after: dict = Field(sa_column=Column(JSON, nullable=False))


# =====================================================================
# Phase 2 — exams. See AGENT.md section "Fase 2 — Ujian".
# =====================================================================

class SessionStatus(str, Enum):
    draft = "draft"
    open = "open"
    closed = "closed"


class ParticipantStatus(str, Enum):
    registered = "registered"
    in_progress = "in_progress"
    submitted = "submitted"


class SubmitType(str, Enum):
    manual = "manual"                  # student pressed Submit
    timeout = "timeout"                # time is up
    session_closed = "session_closed"  # Exam Manager closed the session


class ExamBlueprint(SQLModel, table=True):
    __tablename__ = "exam_blueprint"

    id: int | None = Field(default=None, primary_key=True)
    name: str
    aircraft_type: str
    is_active: bool = True
    created_by: int = Field(foreign_key="account.id")
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class BlueprintDetail(SQLModel, table=True):
    __tablename__ = "blueprint_detail"

    id: int | None = Field(default=None, primary_key=True)
    blueprint_id: int = Field(foreign_key="exam_blueprint.id", index=True)
    label: str | None = None  # optional name of the rule; default shown as "ATA 21 · Level 2"
    ata_chapter: str
    level: int
    question_count: int


class ExamSession(SQLModel, table=True):
    __tablename__ = "exam_session"

    id: int | None = Field(default=None, primary_key=True)
    blueprint_id: int | None = Field(default=None, foreign_key="exam_blueprint.id")  # None = questions picked manually
    aircraft_type: str  # one exam = one aircraft
    title: str          # e.g. AIRBUS 330 CATEGORY A + C
    exam_number: str    # e.g. 7
    course_code: str    # e.g. JCT-0235207R (not unique)
    status: SessionStatus = SessionStatus.draft
    question_count: int = 0
    duration_seconds: int = 0
    generated_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    opened_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    closed_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    created_by: int = Field(foreign_key="account.id")
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class SessionQuestion(SQLModel, table=True):
    __tablename__ = "session_question"

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="exam_session.id", index=True)
    question_id: int = Field(foreign_key="question.id")
    ata_chapter: str  # copy, used to group questions when shuffling


class ParticipantSession(SQLModel, table=True):
    __tablename__ = "participant_session"
    __table_args__ = (UniqueConstraint("session_id", "account_id"),)

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="exam_session.id", index=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    status: ParticipantStatus = ParticipantStatus.registered
    started_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    deadline_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    submitted_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    submit_type: SubmitType | None = None
    device_token: str | None = None  # locks the exam to one browser


class DeliveredQuestion(SQLModel, table=True):
    __tablename__ = "delivered_question"

    id: int | None = Field(default=None, primary_key=True)
    participant_session_id: int = Field(foreign_key="participant_session.id", index=True)
    question_id: int = Field(foreign_key="question.id")
    ata_order: int
    order_in_ata: int
    display_number: int


class Answer(SQLModel, table=True):
    __tablename__ = "answer"
    __table_args__ = (UniqueConstraint("participant_session_id", "question_id"),)

    id: int | None = Field(default=None, primary_key=True)
    participant_session_id: int = Field(foreign_key="participant_session.id", index=True)
    question_id: int = Field(foreign_key="question.id")
    selected_answer: str | None = None
    is_correct: bool = False
    answered_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class ExamAgreement(SQLModel, table=True):
    """The student agreed to config.EXAM_AGREEMENT_TEXT before the first Start."""

    __tablename__ = "exam_agreement"

    id: int | None = Field(default=None, primary_key=True)
    participant_session_id: int = Field(foreign_key="participant_session.id", unique=True)
    agreed_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Result(SQLModel, table=True):
    __tablename__ = "result"

    id: int | None = Field(default=None, primary_key=True)
    participant_session_id: int = Field(foreign_key="participant_session.id", unique=True)
    total_questions: int
    correct_count: int
    wrong_count: int
    score: int
    passed: bool
    duration_seconds: int


# =====================================================================
# Phase 3a — Courses (training batches), learning materials and progress
# =====================================================================

class CourseStatus(str, Enum):
    active = "active"
    archived = "archived"  # hidden from students, data kept


class Course(SQLModel, table=True):
    """One training batch, e.g. "A330 Category A+C, Batch 7". Bound to ONE aircraft type."""

    __tablename__ = "course"

    id: int | None = Field(default=None, primary_key=True)
    aircraft_type: str = Field(index=True)
    title: str
    course_code: str  # same meaning as exam_session.course_code (not unique)
    description: str | None = None
    status: CourseStatus = CourseStatus.active
    created_by: int = Field(foreign_key="account.id")
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class CourseStudent(SQLModel, table=True):
    __tablename__ = "course_student"
    __table_args__ = (UniqueConstraint("course_id", "student_id"),)

    id: int | None = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="course.id", index=True)
    student_id: int = Field(foreign_key="account.id", index=True)
    added_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class CourseMaterial(SQLModel, table=True):
    """An uploaded file (PDF / image / MP4). Never deleted, only deactivated (keeps progress)."""

    __tablename__ = "course_material"

    id: int | None = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="course.id", index=True)
    ata_chapter: str | None = None  # an ATA chapter of the course aircraft; None = "General"
    title: str
    file_path: str        # relative to storage/, e.g. course_materials/3/<uuid>.pdf
    original_name: str
    content_type: str
    size_bytes: int
    sort_order: int = 0
    is_active: bool = True
    uploaded_by: int = Field(foreign_key="account.id")
    uploaded_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class MaterialView(SQLModel, table=True):
    """Progress: a student opened a material (at least once)."""

    __tablename__ = "material_view"
    __table_args__ = (UniqueConstraint("material_id", "student_id"),)

    id: int | None = Field(default=None, primary_key=True)
    material_id: int = Field(foreign_key="course_material.id", index=True)
    student_id: int = Field(foreign_key="account.id", index=True)
    first_opened_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    last_opened_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    open_count: int = 1


class CourseExamSession(SQLModel, table=True):
    """Links an exam session to a course (a session belongs to at most one course)."""

    __tablename__ = "course_exam_session"

    id: int | None = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="course.id", index=True)
    session_id: int = Field(foreign_key="exam_session.id", unique=True)


# ---------- Audit log (security) ----------

class AuditAction(str, Enum):
    login = "login"
    login_failed = "login_failed"      # wrong ID number or password
    login_locked = "login_locked"      # this wrong attempt started a lock (too many wrong attempts)
    login_refused = "login_refused"    # right credentials, but refused (see detail)
    logout = "logout"
    reset_login = "reset_login"        # Exam Manager signed an account out (Accounts / Lab Access)
    allow_relogin = "allow_relogin"    # Exam Manager unlocked a student's exam for another computer
    password_set = "password_set"      # Exam Manager set / reset an examiner's password
    student_access_open = "student_access_open"
    student_access_close = "student_access_close"


class AuditLog(SQLModel, table=True):
    """Who signed in / was signed out / changed access, from which computer. Never edited or deleted
    by the application, so it can be checked after a suspected cheating or misuse."""

    __tablename__ = "audit_log"

    id: int | None = Field(default=None, primary_key=True)
    at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, index=True)
    action: AuditAction
    account_id: int | None = Field(default=None, foreign_key="account.id")  # who did it (None = not signed in)
    id_number: str | None = None  # the account it is about: the ID typed at sign-in, or the account acted on
    ip: str | None = None         # computer that sent the request
    detail: str | None = None


# ---------- Exam Analysis: evaluation of a question (see question_stats.py) ----------

class EvaluationDecision(str, Enum):
    keep = "keep"        # the question is fine as it is
    revise = "revise"    # the question will be changed (new version through the normal revision flow)


class QuestionEvaluation(SQLModel, table=True):
    """The Exam Manager evaluated a question (by code) that was too easy (>90%) or too hard (<50%).
    Counting starts again from 0 after the evaluation; earlier appearances stay in the history."""

    __tablename__ = "question_evaluation"

    id: int | None = Field(default=None, primary_key=True)
    question_code: str = Field(index=True)
    question_id: int = Field(foreign_key="question.id")  # the version that was current when evaluated
    evaluated_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    evaluated_by: int = Field(foreign_key="account.id")
    decision: EvaluationDecision
    note: str
    rate_at_evaluation: float | None = None       # cumulative rate (%) shown when evaluating
    appearances_at_evaluation: int = 0            # times appeared since the previous evaluation
