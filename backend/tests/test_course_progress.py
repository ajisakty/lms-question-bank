"""Phase 3a: course progress (Exam Manager) and My Courses (student)."""

import pytest

from backend.app.models import (
    Account, AircraftType, AtaChapter, Course, CourseExamSession, CourseMaterial, CourseStatus, CourseStudent,
    ExamSession, MaterialView, ParticipantSession, ParticipantStatus, Result, Role,
)

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login


@pytest.fixture
def data(session, manager):
    session.add_all([
        AircraftType(code="A330", name="Airbus A330"),
        AtaChapter(aircraft_type="A330", code="21", name="Air Conditioning"),
        AtaChapter(aircraft_type="A330", code="32", name="Landing Gear"),
    ])
    s1 = Account(id_number="S1", name="Student One", role=Role.student)
    s2 = Account(id_number="S2", name="Student Two", role=Role.student)
    active = Course(aircraft_type="A330", title="Course A", course_code="A", created_by=manager.id)
    other = Course(aircraft_type="A330", title="Course B", course_code="B", created_by=manager.id)
    archived = Course(aircraft_type="A330", title="Course C", course_code="C", created_by=manager.id,
                      status=CourseStatus.archived)
    session.add_all([s1, s2, active, other, archived])
    session.commit()
    session.add_all([
        CourseStudent(course_id=active.id, student_id=s1.id),
        CourseStudent(course_id=active.id, student_id=s2.id),
        CourseStudent(course_id=archived.id, student_id=s1.id),
    ])
    materials = [
        CourseMaterial(course_id=active.id, ata_chapter=ata, title=title, file_path="x", original_name="x.pdf",
                       content_type="application/pdf", size_bytes=10, sort_order=i, uploaded_by=manager.id)
        for i, (ata, title) in enumerate([("32", "Gear"), ("21", "Pack"), (None, "Intro")])
    ]
    session.add_all(materials)
    session.commit()
    return {"s1": s1, "s2": s2, "active": active.id, "other": other.id, "archived": archived.id,
            "materials": [m.id for m in materials]}


def view(session, material_id, student_id):
    session.add(MaterialView(material_id=material_id, student_id=student_id))
    session.commit()


def test_progress_counts_only_active_materials(manager_client, session, data):
    gear, pack, _intro = data["materials"]
    view(session, gear, data["s1"].id)
    view(session, pack, data["s1"].id)
    material = session.get(CourseMaterial, gear)
    material.is_active = False
    session.add(material)
    session.commit()

    progress = manager_client.get(f"/api/courses/{data['active']}/progress").json()
    assert len(progress["materials"]) == 2
    rows = {row["id_number"]: row for row in progress["students"]}
    assert rows["S1"]["opened_count"] == 1
    assert rows["S1"]["opened_ids"] == [pack]
    assert rows["S1"]["last_opened_at"] is not None
    assert rows["S2"]["opened_count"] == 0 and rows["S2"]["last_opened_at"] is None


def test_progress_includes_linked_exam_results(manager_client, session, data, manager):
    exam = ExamSession(aircraft_type="A330", title="Exam", exam_number="1", course_code="A", created_by=manager.id)
    session.add(exam)
    session.commit()
    session.add(CourseExamSession(course_id=data["active"], session_id=exam.id))
    participant = ParticipantSession(session_id=exam.id, account_id=data["s1"].id, status=ParticipantStatus.submitted)
    session.add(participant)
    session.commit()
    session.add(Result(participant_session_id=participant.id, total_questions=10, correct_count=8, wrong_count=2,
                       score=80, passed=True, duration_seconds=100))
    session.commit()

    progress = manager_client.get(f"/api/courses/{data['active']}/progress").json()
    assert [s["id"] for s in progress["sessions"]] == [exam.id]
    rows = {row["id_number"]: row for row in progress["students"]}
    assert rows["S1"]["exams"] == {str(exam.id): {"score": 80, "passed": True}}
    assert rows["S2"]["exams"] == {str(exam.id): None}


def test_my_courses_lists_only_enrolled_active(client, session, data):
    view(session, data["materials"][1], data["s1"].id)
    login(client, "S1")
    courses = client.get("/api/my-courses").json()
    assert [(c["title"], c["material_count"], c["opened_count"]) for c in courses] == [("Course A", 3, 1)]


def test_my_course_detail_groups_by_ata(client, session, data):
    gear, pack, intro = data["materials"]
    view(session, pack, data["s1"].id)
    login(client, "S1")
    detail = client.get(f"/api/my-courses/{data['active']}").json()
    groups = [(g["ata_chapter"], g["ata_name"], [(m["title"], m["opened"]) for m in g["materials"]])
              for g in detail["groups"]]
    assert groups == [
        (None, "General", [("Intro", False)]),
        ("21", "Air Conditioning", [("Pack", True)]),
        ("32", "Landing Gear", [("Gear", False)]),
    ]
    assert detail["exams"] == []
    assert client.get(f"/api/my-courses/{data['archived']}").status_code == 404
    assert client.get(f"/api/my-courses/{data['other']}").status_code == 404


def test_examiner_cannot_use_my_courses(client, examiner):
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.get("/api/my-courses").status_code == 403


def test_progress_is_manager_only(client, data):
    login(client, "S1")
    assert client.get(f"/api/courses/{data['active']}/progress").status_code == 403
    login(client, "M001", MANAGER_PASSWORD)
    assert client.get(f"/api/courses/{data['active']}/progress").status_code == 200
