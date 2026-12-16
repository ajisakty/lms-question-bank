"""My Courses (students): active courses they are enrolled in, materials grouped per ATA chapter
with an "opened" tick, and the exam sessions linked to the course.

Opening a material goes through GET /api/materials/{id}/file (materials.py), which records the view.
"""

from sqlmodel import Session, SQLModel, select
from fastapi import APIRouter, Depends

from ..auth import get_current_user, require_role
from ..db import get_session
from ..errors import AppError
from ..models import Account, AtaChapter, Course, CourseStatus, CourseStudent, Role
from .courses import LinkedSessionOut, linked_sessions
from .materials import MaterialOut, material_out, ordered_materials, student_in_exam, views_of

router = APIRouter(
    prefix="/my-courses",
    tags=["student courses"],
    dependencies=[Depends(require_role(Role.student))],
)


class MyCourseOut(SQLModel):
    id: int
    title: str
    course_code: str
    aircraft_type: str
    material_count: int
    opened_count: int


class MyMaterial(MaterialOut):
    opened: bool


class MaterialGroup(SQLModel):
    ata_chapter: str | None  # None = General
    ata_name: str
    materials: list[MyMaterial]


class MyCourseDetail(SQLModel):
    id: int
    title: str
    course_code: str
    aircraft_type: str
    description: str | None
    groups: list[MaterialGroup]
    exams: list[LinkedSessionOut]


def my_active_courses(session: Session, student: Account) -> list[Course]:
    return session.exec(
        select(Course)
        .join(CourseStudent, CourseStudent.course_id == Course.id)
        .where(CourseStudent.student_id == student.id, Course.status == CourseStatus.active)
        .order_by(Course.id.desc())
    ).all()


def opened_ids(session: Session, material_ids: list[int], student: Account) -> set[int]:
    return {v.material_id for v in views_of(session, material_ids, student.id)}


@router.get("", response_model=list[MyCourseOut])
def list_my_courses(session: Session = Depends(get_session), user: Account = Depends(get_current_user)):
    result = []
    for course in my_active_courses(session, user):
        ids = [m.id for m in ordered_materials(session, course.id, active_only=True)]
        result.append(MyCourseOut(
            id=course.id, title=course.title, course_code=course.course_code, aircraft_type=course.aircraft_type,
            material_count=len(ids), opened_count=len(opened_ids(session, ids, user)),
        ))
    return result


@router.get("/{course_id}", response_model=MyCourseDetail)
def my_course_detail(course_id: int, session: Session = Depends(get_session), user: Account = Depends(get_current_user)):
    course = next((c for c in my_active_courses(session, user) if c.id == course_id), None)
    if course is None:
        raise AppError("NOT_FOUND", "Course not found", 404)
    if student_in_exam(session, user):
        raise AppError("FORBIDDEN", "Materials are not available during an exam", 403)

    materials = ordered_materials(session, course.id, active_only=True)
    opened = opened_ids(session, [m.id for m in materials], user)
    names = {c.code: c.name for c in session.exec(
        select(AtaChapter).where(AtaChapter.aircraft_type == course.aircraft_type)).all()}

    groups: list[MaterialGroup] = []
    for material in materials:  # already ordered: General first, then per ATA chapter
        if not groups or groups[-1].ata_chapter != material.ata_chapter:
            name = "General" if material.ata_chapter is None else names.get(material.ata_chapter, material.ata_chapter)
            groups.append(MaterialGroup(ata_chapter=material.ata_chapter, ata_name=name, materials=[]))
        groups[-1].materials.append(MyMaterial(**material_out(material).model_dump(), opened=material.id in opened))

    return MyCourseDetail(
        id=course.id, title=course.title, course_code=course.course_code, aircraft_type=course.aircraft_type,
        description=course.description, groups=groups, exams=linked_sessions(session, course),
    )
