"""Course materials: upload / edit (Exam Manager) and the secure file endpoint.

Files are stored in storage/course_materials/{course_id}/{uuid}.{ext} and are NOT a static
folder: GET /api/materials/{id}/file checks who is asking (Exam Manager, or a student
enrolled in an active course) and records the student's view (progress).
Type is detected from the file content (PDF, PNG, JPEG, WEBP, MP4), max 200 MB.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, SQLModel, func, select

from .. import config
from ..auth import get_current_user, require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    Course,
    CourseMaterial,
    CourseStatus,
    CourseStudent,
    MaterialView,
    ParticipantSession,
    ParticipantStatus,
    Result,
    Role,
    utcnow,
)
from .courses import LinkedSessionOut, get_course, linked_sessions
from .master import require_ata

router = APIRouter(tags=["course materials"])
manager_only = require_role(Role.exam_manager)

CHUNK_BYTES = 1024 * 1024


class MaterialOut(SQLModel):
    id: int
    course_id: int
    ata_chapter: str | None
    title: str
    original_name: str
    content_type: str
    size_bytes: int
    sort_order: int
    is_active: bool
    uploaded_at: datetime
    file_url: str


class ExamCell(SQLModel):
    score: int
    passed: bool


class StudentProgress(SQLModel):
    id: int
    id_number: str
    name: str
    opened_ids: list[int]
    opened_count: int
    last_opened_at: datetime | None
    exams: dict[int, ExamCell | None]  # key = exam session id; None = no result yet


class ProgressOut(SQLModel):
    materials: list[MaterialOut]  # active materials only
    sessions: list[LinkedSessionOut]
    students: list[StudentProgress]


class MaterialUpdate(SQLModel):
    title: str | None = None
    ata_chapter: str | None = None  # "" = General (no ATA)
    sort_order: int | None = None
    is_active: bool | None = None


# ======================= Helpers =======================

def material_out(material: CourseMaterial) -> MaterialOut:
    return MaterialOut(**material.model_dump(), file_url=f"/api/materials/{material.id}/file")


def detect_material_type(head: bytes) -> str | None:
    """Key of config.ALLOWED_MATERIAL_TYPES from the first bytes of the file, or None."""
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        return "mp4"
    return None


def ordered_materials(session: Session, course_id: int, active_only: bool) -> list[CourseMaterial]:
    """"General" (no ATA) first, then per ATA chapter, then the manager's order."""
    query = select(CourseMaterial).where(CourseMaterial.course_id == course_id)
    if active_only:
        query = query.where(CourseMaterial.is_active == True)  # noqa: E712
    query = query.order_by(CourseMaterial.ata_chapter.is_not(None), CourseMaterial.ata_chapter,
                           CourseMaterial.sort_order, CourseMaterial.id)
    return session.exec(query).all()


def views_of(session: Session, material_ids: list[int], student_id: int | None = None) -> list[MaterialView]:
    if not material_ids:
        return []
    query = select(MaterialView).where(MaterialView.material_id.in_(material_ids))
    if student_id is not None:
        query = query.where(MaterialView.student_id == student_id)
    return session.exec(query).all()


def student_in_exam(session: Session, student: Account) -> bool:
    """True while the student is sitting an exam (in progress, deadline not passed).
    Materials are not available then: the exam rules forbid material during the exam."""
    return session.exec(
        select(ParticipantSession).where(
            ParticipantSession.account_id == student.id,
            ParticipantSession.status == ParticipantStatus.in_progress,
            ParticipantSession.deadline_at > utcnow(),
        )
    ).first() is not None


def can_open_material(session: Session, user: Account, material: CourseMaterial) -> bool:
    """Exam Manager: always. Student: active material of an active course they are enrolled in."""
    if user.role == Role.exam_manager:
        return True
    if user.role != Role.student or not material.is_active:
        return False
    course = session.get(Course, material.course_id)
    if course is None or course.status != CourseStatus.active:
        return False
    return session.exec(
        select(CourseStudent).where(CourseStudent.course_id == course.id, CourseStudent.student_id == user.id)
    ).first() is not None


def get_material(session: Session, material_id: int) -> CourseMaterial:
    material = session.get(CourseMaterial, material_id)
    if material is None:
        raise AppError("NOT_FOUND", "Material not found", 404)
    return material


def clean_ata(session: Session, course: Course, ata_chapter: str | None) -> str | None:
    ata_chapter = (ata_chapter or "").strip()
    return require_ata(session, course.aircraft_type, ata_chapter) if ata_chapter else None


def record_view(session: Session, material: CourseMaterial, student: Account) -> None:
    """Insert the first view or bump the counter, in ONE statement (SQLite upsert), so two
    tabs opened at the same moment cannot both insert and hit the unique constraint."""
    now = utcnow()
    statement = sqlite_insert(MaterialView).values(
        material_id=material.id, student_id=student.id, first_opened_at=now, last_opened_at=now, open_count=1,
    ).on_conflict_do_update(
        index_elements=["material_id", "student_id"],
        set_={"open_count": MaterialView.open_count + 1, "last_opened_at": now},
    )
    session.execute(statement)
    session.commit()


def save_upload(file: UploadFile, course_id: int) -> tuple[str, str, int]:
    """Write the upload to storage in chunks. Returns (relative path, extension, size).
    The type is checked on the first chunk; over the size limit the partial file is removed."""
    first = file.file.read(CHUNK_BYTES)
    extension = detect_material_type(first[:16])
    if extension is None:
        raise AppError("VALIDATION_ERROR", "Only PDF, PNG, JPEG, WEBP and MP4 files are allowed", 422)

    folder = config.MATERIAL_DIR / str(course_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.{extension}"
    size = 0
    try:
        with path.open("wb") as out:
            chunk = first
            while chunk:
                size += len(chunk)
                if size > config.MAX_MATERIAL_BYTES:
                    raise AppError("FILE_TOO_LARGE", "File must be 200 MB or smaller", 413)
                out.write(chunk)
                chunk = file.file.read(CHUNK_BYTES)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return f"course_materials/{course_id}/{path.name}", extension, size


# ======================= Exam Manager =======================

@router.get("/courses/{course_id}/materials", response_model=list[MaterialOut])
def list_materials(
    course_id: int,
    include_inactive: bool = True,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    course = get_course(session, course_id)
    return [material_out(m) for m in ordered_materials(session, course.id, active_only=not include_inactive)]


@router.get("/courses/{course_id}/progress", response_model=ProgressOut)
def course_progress(
    course_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    """Per enrolled student: active materials opened + result of every linked exam session."""
    course = get_course(session, course_id)
    materials = ordered_materials(session, course.id, active_only=True)
    sessions = linked_sessions(session, course)
    students = session.exec(
        select(Account)
        .join(CourseStudent, CourseStudent.student_id == Account.id)
        .where(CourseStudent.course_id == course.id)
        .order_by(Account.name)
    ).all()

    views: dict[int, list[MaterialView]] = {}
    for v in views_of(session, [m.id for m in materials]):
        views.setdefault(v.student_id, []).append(v)
    results: dict[tuple[int, int], ExamCell] = {}
    if sessions:
        rows = session.exec(
            select(ParticipantSession, Result)
            .join(Result, Result.participant_session_id == ParticipantSession.id)
            .where(ParticipantSession.session_id.in_([s.id for s in sessions]))
        ).all()
        for participant, result in rows:
            results[(participant.account_id, participant.session_id)] = ExamCell(score=result.score, passed=result.passed)

    order = {m.id: i for i, m in enumerate(materials)}
    progress = []
    for student in students:
        own = sorted(views.get(student.id, []), key=lambda v: order[v.material_id])
        progress.append(StudentProgress(
            id=student.id,
            id_number=student.id_number,
            name=student.name,
            opened_ids=[v.material_id for v in own],
            opened_count=len(own),
            last_opened_at=max((v.last_opened_at for v in own), default=None),
            exams={s.id: results.get((student.id, s.id)) for s in sessions},
        ))
    return ProgressOut(materials=[material_out(m) for m in materials], sessions=sessions, students=progress)


@router.post("/courses/{course_id}/materials", response_model=MaterialOut, status_code=201)
def upload_material(
    course_id: int,
    file: UploadFile = File(...),
    title: str = Form(...),
    ata_chapter: str | None = Form(None),
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    course = get_course(session, course_id)
    title = title.strip()
    if not title:
        raise AppError("VALIDATION_ERROR", "Title is required", 422)
    ata = clean_ata(session, course, ata_chapter)

    # Plain `def` (not async): FastAPI runs it in a worker thread, so the slow, blocking work
    # below (writing up to 200 MB, SQLite) never freezes the server for the other computers.
    file_path, extension, size = save_upload(file, course.id)
    last = session.exec(select(func.max(CourseMaterial.sort_order)).where(CourseMaterial.course_id == course.id)).one()
    material = CourseMaterial(
        course_id=course.id,
        ata_chapter=ata,
        title=title,
        file_path=file_path,
        original_name=(file.filename or f"material.{extension}")[:200],
        content_type=config.ALLOWED_MATERIAL_TYPES[extension],
        size_bytes=size,
        sort_order=(last or 0) + 1,
        uploaded_by=user.id,
    )
    session.add(material)
    session.commit()
    session.refresh(material)
    return material_out(material)


@router.put("/materials/{material_id}", response_model=MaterialOut)
def update_material(
    material_id: int,
    data: MaterialUpdate,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    material = get_material(session, material_id)
    if data.title is not None:
        if not data.title.strip():
            raise AppError("VALIDATION_ERROR", "Title is required", 422)
        material.title = data.title.strip()
    if data.ata_chapter is not None:
        material.ata_chapter = clean_ata(session, get_course(session, material.course_id), data.ata_chapter)
    if data.sort_order is not None:
        material.sort_order = data.sort_order
    if data.is_active is not None:
        material.is_active = data.is_active
    session.add(material)
    session.commit()
    session.refresh(material)
    return material_out(material)


# ======================= File (Exam Manager + enrolled students) =======================

@router.get("/materials/{material_id}/file")
def open_material(
    material_id: int,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    material = get_material(session, material_id)
    if user.role == Role.student and not material.is_active:
        raise AppError("NOT_FOUND", "Material not found", 404)
    if not can_open_material(session, user, material):
        raise AppError("FORBIDDEN", "You are not enrolled in this course", 403)
    if user.role == Role.student and student_in_exam(session, user):
        raise AppError("FORBIDDEN", "Materials are not available during an exam", 403)
    path = config.STORAGE_DIR / material.file_path
    if not path.exists():
        raise AppError("NOT_FOUND", "The file of this material is missing on the server", 404)
    if user.role == Role.student:
        record_view(session, material, user)
    # FileResponse supports HTTP Range requests (video seeking).
    # no-store: the browser must ask again every time, so a removed student cannot re-open a cached copy.
    return FileResponse(path, media_type=material.content_type, filename=material.original_name,
                        content_disposition_type="inline", headers={"Cache-Control": "private, no-store"})
