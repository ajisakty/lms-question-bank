"""All database tables. See AGENT.md for the meaning of each field."""

from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import JSON, Column, DateTime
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
    password_hash: str | None = None  # only for exam_manager
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


# ---------- Master data (same structure for all three) ----------

class MasterDataBase(SQLModel):
    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(unique=True, index=True)
    name: str
    is_active: bool = True


class AircraftType(MasterDataBase, table=True):
    __tablename__ = "aircraft_type"


class AtaChapter(MasterDataBase, table=True):
    __tablename__ = "ata_chapter"


class Level(MasterDataBase, table=True):
    __tablename__ = "level"


# ---------- Question ----------

class Question(SQLModel, table=True):
    __tablename__ = "question"

    id: int | None = Field(default=None, primary_key=True)
    # Typed by the user. NOT a database-unique column: it must be unique among non-retired
    # questions, and a new version shares the code of the question it replaces (see AGENT.md).
    code: str = Field(index=True)
    question_text: str
    options: dict[str, str] = Field(sa_column=Column(JSON, nullable=False))
    correct_answer: str
    option_count: int
    aircraft_type: str = Field(index=True)
    ata_chapter: str = Field(index=True)
    level: str = Field(index=True)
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
