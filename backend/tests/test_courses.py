"""Phase 3a: courses (training batches), enrolled students and linked exam sessions."""

import pytest

from backend.app.models import Account, AircraftType, CourseMaterial, ExamSession, Role

from .conftest import EXAMINER_PASSWORD, login


@pytest.fixture(autouse=True)
def master_data(session):
    session.add_all([AircraftType(code="A330", name="Airbus A330"), AircraftType(code="B777", name="Boeing 777")])
    session.commit()


@pytest.fixture
def students(session):
    accounts = [Account(id_number=f"S{i}", name=f"Student {i}", role=Role.student) for i in (1, 2)]
    session.add_all(accounts)
    session.commit()
    return [a.id for a in accounts]


def add_exam_session(session, manager, aircraft="A330"):
    exam = ExamSession(aircraft_type=aircraft, title=f"{aircraft} exam", exam_number="1",
                       course_code="JCT-1", created_by=manager.id)
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return exam


def new_course(client, **changes):
    data = {"aircraft_type": "A330", "title": "A330 Category A+C Batch 7", "course_code": "JCT-0235207R",
            "description": "Basic course"}
    data.update(changes)
    response = client.post("/api/courses", json=data)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_list_course(manager_client):
    course = new_course(manager_client)
    assert course["status"] == "active"
    assert (course["student_count"], course["material_count"], course["session_count"]) == (0, 0, 0)
    assert [c["id"] for c in manager_client.get("/api/courses").json()] == [course["id"]]
    assert manager_client.get(f"/api/courses/{course['id']}").json()["title"] == "A330 Category A+C Batch 7"


@pytest.mark.parametrize("changes", [{"aircraft_type": "XXXX"}, {"title": "  "}])
def test_course_requires_valid_aircraft_and_title(manager_client, changes):
    data = {"aircraft_type": "A330", "title": "T", "course_code": "C", **changes}
    assert manager_client.post("/api/courses", json=data).status_code == 422


def test_examiner_and_student_cannot_manage_courses(client, examiner, students):
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.get("/api/courses").status_code == 403
    login(client, "S1")
    assert client.get("/api/courses").status_code == 403


def test_enrol_and_remove_students(manager_client, students, examiner):
    course = new_course(manager_client)
    url = f"/api/courses/{course['id']}/students"
    s1, s2 = students
    assert len(manager_client.post(url, json={"account_ids": [s1, s2, s1]}).json()) == 2
    assert manager_client.post(url, json={"account_ids": [examiner.id]}).status_code == 422
    assert manager_client.delete(f"{url}/{s1}").status_code == 204
    assert [s["id"] for s in manager_client.get(url).json()] == [s2]
    assert manager_client.get(f"/api/courses/{course['id']}").json()["student_count"] == 1


def test_link_session_rules(manager_client, session, manager):
    course = new_course(manager_client)
    other = new_course(manager_client, title="Other batch")
    url = f"/api/courses/{course['id']}/sessions"
    a330 = add_exam_session(session, manager, "A330")
    b777 = add_exam_session(session, manager, "B777")

    assert manager_client.post(url, json={"session_id": a330.id}).status_code == 200
    assert [s["id"] for s in manager_client.get(url).json()] == [a330.id]
    wrong = manager_client.post(url, json={"session_id": b777.id})
    assert wrong.status_code == 422
    assert wrong.json()["message"] == "The exam session is for another aircraft"
    taken = manager_client.post(f"/api/courses/{other['id']}/sessions", json={"session_id": a330.id})
    assert taken.status_code == 409
    assert manager_client.delete(f"{url}/{a330.id}").status_code == 204
    assert manager_client.get(url).json() == []


def test_aircraft_locked_when_materials_exist(manager_client, session, manager):
    course = new_course(manager_client)
    session.add(CourseMaterial(course_id=course["id"], title="Notes", file_path="x", original_name="x.pdf",
                               content_type="application/pdf", size_bytes=1, uploaded_by=manager.id))
    session.commit()
    base = {"title": "Renamed", "course_code": "JCT-0235207R"}
    locked = manager_client.put(f"/api/courses/{course['id']}", json={**base, "aircraft_type": "B777"})
    assert locked.status_code == 409
    assert locked.json()["message"] == "The aircraft cannot change: the course already has materials"
    renamed = manager_client.put(f"/api/courses/{course['id']}", json={**base, "aircraft_type": "A330"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed"


def test_archive_and_activate(manager_client):
    course = new_course(manager_client)
    assert manager_client.post(f"/api/courses/{course['id']}/archive").json()["status"] == "archived"
    assert manager_client.get("/api/courses?status=active").json() == []
    assert manager_client.post(f"/api/courses/{course['id']}/activate").json()["status"] == "active"


def test_unknown_course_is_404(manager_client):
    assert manager_client.get("/api/courses/999").status_code == 404


def test_aircraft_locked_when_sessions_linked(manager_client, session, manager):
    course = new_course(manager_client)
    exam = add_exam_session(session, manager, "A330")
    manager_client.post(f"/api/courses/{course['id']}/sessions", json={"session_id": exam.id})
    response = manager_client.put(f"/api/courses/{course['id']}",
                                  json={"aircraft_type": "B777", "title": "T", "course_code": "C"})
    assert response.status_code == 409
    assert response.json()["message"] == "The aircraft cannot change: the course has linked exam sessions"
