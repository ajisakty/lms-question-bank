"""Courses (Exam Manager only): a training batch for one aircraft, with enrolled students,
learning materials (see materials.py) and linked exam sessions.

Rules (see AGENT.md "Fase 3a"):
- the aircraft cannot change once the course has materials (their ATA belongs to it)
- a linked exam session must be for the same aircraft, and belongs to at most one course
- archived courses are hidden from students; all data is kept
"""

from datetime import datetime

from fastapi import APIRouter, Depends, Response
from sqlmodel import Session, SQLModel, func, select

from ..auth import get_current_user, require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    AircraftType,
    Course,
    CourseExamSession,
    CourseMaterial,
    CourseStatus,
    CourseStudent,
    ExamSession,
    Role,
    SessionStatus,
)
from .master import require_active_master

router = APIRouter(
    prefix="/courses",
    tags=["courses"],
    dependencies=[Depends(require_role(Role.exam_manager))],
)


# ======================= Schemas =======================

class CourseInput(SQLModel):
    aircraft_type: str
    title: str
    course_code: str
    description: str | None = None


class CourseOut(SQLModel):
    id: int
    aircraft_type: str
    title: str
    course_code: str
    description: str | None
    status: CourseStatus
    student_count: int
    material_count: int  # active materials
    session_count: int
    created_at: datetime


class StudentOut(SQLModel):
    id: int
    id_number: str
    name: str


class StudentAdd(SQLModel):
    account_ids: list[int]


class LinkedSessionOut(SQLModel):
    id: int
    title: str
    exam_number: str
    status: SessionStatus
    aircraft_type: str


class SessionLink(SQLModel):
    session_id: int


# ======================= Helpers =======================

def get_course(session: Session, course_id: int) -> Course:
    course = session.get(Course, course_id)
    if course is None:
        raise AppError("NOT_FOUND", "Course not found", 404)
    return course


def count(session: Session, table, *conditions) -> int:
    return session.exec(select(func.count()).select_from(table).where(*conditions)).one()


def course_out(session: Session, course: Course) -> CourseOut:
    return CourseOut(
        **course.model_dump(),
        student_count=count(session, CourseStudent, CourseStudent.course_id == course.id),
        material_count=count(session, CourseMaterial, CourseMaterial.course_id == course.id,
                             CourseMaterial.is_active == True),  # noqa: E712
        session_count=count(session, CourseExamSession, CourseExamSession.course_id == course.id),
    )


def clean_input(session: Session, data: CourseInput) -> dict:
    title = data.title.strip()
    if not title:
        raise AppError("VALIDATION_ERROR", "Title is required", 422)
    return {
        "aircraft_type": require_active_master(session, AircraftType, data.aircraft_type, "Aircraft type"),
        "title": title,
        "course_code": data.course_code.strip(),
        "description": (data.description or "").strip() or None,
    }


def linked_sessions(session: Session, course: Course) -> list[ExamSession]:
    return session.exec(
        select(ExamSession)
        .join(CourseExamSession, CourseExamSession.session_id == ExamSession.id)
        .where(CourseExamSession.course_id == course.id)
        .order_by(ExamSession.id)
    ).all()


# ======================= Courses =======================

@router.get("", response_model=list[CourseOut])
def list_courses(status: CourseStatus | None = None, session: Session = Depends(get_session)):
    query = select(Course)
    if status:
        query = query.where(Course.status == status)
    return [course_out(session, c) for c in session.exec(query.order_by(Course.id.desc())).all()]


@router.post("", response_model=CourseOut, status_code=201)
def create_course(
    data: CourseInput,
    session: Session = Depends(get_session),
    user: Account = Depends(get_current_user),
):
    course = Course(**clean_input(session, data), created_by=user.id)
    session.add(course)
    session.commit()
    session.refresh(course)
    return course_out(session, course)


@router.get("/{course_id}", response_model=CourseOut)
def get_course_detail(course_id: int, session: Session = Depends(get_session)):
    return course_out(session, get_course(session, course_id))


@router.put("/{course_id}", response_model=CourseOut)
def update_course(course_id: int, data: CourseInput, session: Session = Depends(get_session)):
    course = get_course(session, course_id)
    values = clean_input(session, data)
    if values["aircraft_type"] != course.aircraft_type:
        if count(session, CourseMaterial, CourseMaterial.course_id == course.id):
            raise AppError("CONFLICT", "The aircraft cannot change: the course already has materials", 409)
        if count(session, CourseExamSession, CourseExamSession.course_id == course.id):
            raise AppError("CONFLICT", "The aircraft cannot change: the course has linked exam sessions", 409)
    for field, value in values.items():
        setattr(course, field, value)
    session.add(course)
    session.commit()
    session.refresh(course)
    return course_out(session, course)


def set_status(session: Session, course_id: int, status: CourseStatus) -> CourseOut:
    course = get_course(session, course_id)
    course.status = status
    session.add(course)
    session.commit()
    session.refresh(course)
    return course_out(session, course)


@router.post("/{course_id}/archive", response_model=CourseOut)
def archive_course(course_id: int, session: Session = Depends(get_session)):
    return set_status(session, course_id, CourseStatus.archived)


@router.post("/{course_id}/activate", response_model=CourseOut)
def activate_course(course_id: int, session: Session = Depends(get_session)):
    return set_status(session, course_id, CourseStatus.active)


# ======================= Students =======================

@router.get("/{course_id}/students", response_model=list[StudentOut])
def list_students(course_id: int, session: Session = Depends(get_session)):
    course = get_course(session, course_id)
    return session.exec(
        select(Account)
        .join(CourseStudent, CourseStudent.student_id == Account.id)
        .where(CourseStudent.course_id == course.id)
        .order_by(Account.name)
    ).all()


@router.post("/{course_id}/students", response_model=list[StudentOut])
def add_students(course_id: int, data: StudentAdd, session: Session = Depends(get_session)):
    """Enrol students. Students already enrolled are skipped."""
    course = get_course(session, course_id)
    enrolled = set(session.exec(select(CourseStudent.student_id).where(CourseStudent.course_id == course.id)).all())
    for account_id in dict.fromkeys(data.account_ids):  # remove duplicates, keep order
        account = session.get(Account, account_id)
        if account is None or account.role != Role.student or not account.is_active:
            raise AppError("VALIDATION_ERROR", f"Account {account_id} is not an active student", 422)
        if account_id not in enrolled:
            session.add(CourseStudent(course_id=course.id, student_id=account_id))
    session.commit()
    return list_students(course_id, session)


@router.delete("/{course_id}/students/{student_id}", status_code=204)
def remove_student(course_id: int, student_id: int, session: Session = Depends(get_session)):
    course = get_course(session, course_id)
    link = session.exec(
        select(CourseStudent).where(CourseStudent.course_id == course.id, CourseStudent.student_id == student_id)
    ).first()
    if link is None:
        raise AppError("NOT_FOUND", "Student is not enrolled in this course", 404)
    session.delete(link)
    session.commit()
    return Response(status_code=204)


# ======================= Linked exam sessions =======================

@router.get("/{course_id}/sessions", response_model=list[LinkedSessionOut])
def list_linked_sessions(course_id: int, session: Session = Depends(get_session)):
    return linked_sessions(session, get_course(session, course_id))


@router.post("/{course_id}/sessions", response_model=list[LinkedSessionOut])
def link_session(course_id: int, data: SessionLink, session: Session = Depends(get_session)):
    course = get_course(session, course_id)
    exam = session.get(ExamSession, data.session_id)
    if exam is None:
        raise AppError("NOT_FOUND", "Exam session not found", 404)
    if exam.aircraft_type != course.aircraft_type:
        raise AppError("VALIDATION_ERROR", "The exam session is for another aircraft", 422)
    existing = session.exec(select(CourseExamSession).where(CourseExamSession.session_id == exam.id)).first()
    if existing is not None and existing.course_id != course.id:
        raise AppError("CONFLICT", "The exam session is already linked to another course", 409)
    if existing is None:
        session.add(CourseExamSession(course_id=course.id, session_id=exam.id))
        session.commit()
    return linked_sessions(session, course)


@router.delete("/{course_id}/sessions/{session_id}", status_code=204)
def unlink_session(course_id: int, session_id: int, session: Session = Depends(get_session)):
    course = get_course(session, course_id)
    link = session.exec(
        select(CourseExamSession).where(CourseExamSession.course_id == course.id, CourseExamSession.session_id == session_id)
    ).first()
    if link is None:
        raise AppError("NOT_FOUND", "The exam session is not linked to this course", 404)
    session.delete(link)
    session.commit()
    return Response(status_code=204)
