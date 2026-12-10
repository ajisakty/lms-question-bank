"""Phase 2.2: student accounts, participants, open / close."""

import io
from datetime import timedelta

import pytest
from openpyxl import Workbook

from backend.app.models import (
    Account,
    Answer,
    ParticipantSession,
    ParticipantStatus,
    Result,
    Role,
    SessionQuestion,
    utcnow,
)
from backend.app.routers.exam_sessions import calculate_score

from .test_exam_setup import create_blueprint, create_session, full_stock, master_data  # noqa: F401 (fixtures)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def add_students(session, count, active=True):
    students = [Account(id_number=f"S{i:03d}", name=f"Student {i}", role=Role.student, is_active=active)
                for i in range(1, count + 1)]
    session.add_all(students)
    session.commit()
    return [s.id for s in students]


def ready_session(client):
    """A generated draft session (13 questions)."""
    exam = create_session(client, create_blueprint(client)["id"])
    assert client.post(f"/api/exam-sessions/{exam['id']}/generate").status_code == 200
    return exam["id"]


def students_xlsx(rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["id_number", "name"])
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ---------- student accounts ----------

def test_create_and_edit_student(manager_client):
    student = manager_client.post("/api/accounts", json={"id_number": "S1", "name": "Ani", "role": "student"}).json()
    assert student["role"] == "student"
    assert manager_client.put(f"/api/accounts/{student['id']}", json={"name": "Ani B"}).json()["name"] == "Ani B"
    assert manager_client.post("/api/accounts", json={"id_number": "X", "name": "X", "role": "exam_manager"}).status_code == 422


def test_student_can_login_with_id_only(client, session):
    add_students(session, 1)
    response = client.post("/api/auth/login", json={"id_number": "S001"})
    assert response.status_code == 200
    assert response.json()["role"] == "student"


def test_import_students(manager_client):
    template = manager_client.get("/api/accounts/student-import-template")
    assert template.status_code == 200 and template.headers["content-type"] == XLSX

    response = manager_client.post("/api/accounts/import-students", files={
        "file": ("s.xlsx", students_xlsx([["S100", "Budi"], [None, None], [12345, "Citra"]]), XLSX)})
    assert response.json() == {"imported": 2}
    ids = [a["id_number"] for a in manager_client.get("/api/accounts?role=student").json()]
    assert sorted(ids) == ["12345", "S100"]  # numbers in Excel become text


def test_import_students_errors(manager_client, examiner):
    response = manager_client.post("/api/accounts/import-students", files={
        "file": ("s.xlsx", students_xlsx([["S1", "A"], ["S1", "B"], ["E001", "Taken"], ["S2", None]]), XLSX)})
    assert response.status_code == 422
    assert [d["row"] for d in response.json()["details"]] == [3, 4, 5]
    assert manager_client.get("/api/accounts?role=student").json() == []


# ---------- participants ----------

def test_add_and_remove_participants(manager_client, session, full_stock, examiner):
    session_id = ready_session(manager_client)
    student_ids = add_students(session, 3)

    participants = manager_client.post(f"/api/exam-sessions/{session_id}/participants",
                                       json={"account_ids": student_ids + [student_ids[0]]}).json()
    assert len(participants) == 3
    assert participants[0]["status"] == "registered"
    assert participants[0]["device_locked"] is False
    # adding again is harmless
    assert len(manager_client.post(f"/api/exam-sessions/{session_id}/participants",
                                   json={"account_ids": student_ids[:1]}).json()) == 3

    assert manager_client.delete(f"/api/exam-sessions/{session_id}/participants/{participants[0]['id']}").status_code == 204
    assert len(manager_client.get(f"/api/exam-sessions/{session_id}/participants").json()) == 2
    assert manager_client.get(f"/api/exam-sessions/{session_id}").json()["participant_count"] == 2


def test_only_active_students_can_be_added(manager_client, session, full_stock, examiner):
    session_id = ready_session(manager_client)
    inactive = add_students(session, 1, active=False)
    for account_id in (examiner.id, inactive[0], 9999):
        response = manager_client.post(f"/api/exam-sessions/{session_id}/participants", json={"account_ids": [account_id]})
        assert response.status_code == 422


# ---------- open / close ----------

def test_open_requires_questions_and_participants(manager_client, session, full_stock):
    exam = create_session(manager_client, create_blueprint(manager_client)["id"])
    assert manager_client.post(f"/api/exam-sessions/{exam['id']}/open").json()["message"] == \
        "Generate the questions before opening the session"
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    assert manager_client.post(f"/api/exam-sessions/{exam['id']}/open").status_code == 422  # no participants

    manager_client.post(f"/api/exam-sessions/{exam['id']}/participants", json={"account_ids": add_students(session, 1)})
    opened = manager_client.post(f"/api/exam-sessions/{exam['id']}/open").json()
    assert opened["status"] == "open"
    assert opened["opened_at"] is not None


def test_open_session_is_locked(manager_client, session, full_stock):
    session_id = ready_session(manager_client)
    student_ids = add_students(session, 2)
    manager_client.post(f"/api/exam-sessions/{session_id}/participants", json={"account_ids": student_ids[:1]})
    manager_client.post(f"/api/exam-sessions/{session_id}/open")

    base = f"/api/exam-sessions/{session_id}"
    for response in (
        manager_client.post(f"{base}/generate"),
        manager_client.post(f"{base}/participants", json={"account_ids": student_ids[1:]}),
        manager_client.put(base, json={"title": "X", "exam_number": "1", "course_code": "C"}),
        manager_client.delete(base),
        manager_client.post(f"{base}/open"),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "INVALID_STATUS_TRANSITION"


def start_manually(session, session_id, account_id, deadline_in_minutes):
    """Simulate a student who started the exam (the real Start comes in step 2.3)."""
    participant = session.query(ParticipantSession).filter_by(session_id=session_id, account_id=account_id).one()
    now = utcnow()
    participant.status = ParticipantStatus.in_progress
    participant.started_at = now - timedelta(minutes=5)
    participant.deadline_at = now + timedelta(minutes=deadline_in_minutes)
    participant.device_token = "abc"
    session.add(participant)
    session.commit()
    return participant


def answer_correctly(session, participant, count):
    question_ids = [sq.question_id for sq in session.query(SessionQuestion).filter_by(session_id=participant.session_id)]
    for question_id in question_ids[:count]:
        session.add(Answer(participant_session_id=participant.id, question_id=question_id, selected_answer="A", is_correct=True))
    session.commit()


def test_close_submits_students_still_working(manager_client, session, full_stock):
    session_id = ready_session(manager_client)
    working, not_started = add_students(session, 2)
    manager_client.post(f"/api/exam-sessions/{session_id}/participants", json={"account_ids": [working, not_started]})
    assert manager_client.post(f"/api/exam-sessions/{session_id}/close").status_code == 409  # still draft
    manager_client.post(f"/api/exam-sessions/{session_id}/open")

    participant = start_manually(session, session_id, working, deadline_in_minutes=10)
    answer_correctly(session, participant, 10)

    closed = manager_client.post(f"/api/exam-sessions/{session_id}/close").json()
    assert closed["status"] == "closed"

    rows = {p["account_id"]: p for p in manager_client.get(f"/api/exam-sessions/{session_id}/participants").json()}
    done = rows[working]
    assert done["status"] == "submitted"
    assert done["submit_type"] == "session_closed"
    assert done["device_locked"] is False
    assert (done["correct_count"], done["wrong_count"], done["score"], done["passed"]) == (10, 3, 76, True)  # 10/13
    assert 290 <= done["duration_seconds"] <= 310
    assert rows[not_started]["status"] == "registered"
    assert rows[not_started]["score"] is None


def test_close_after_deadline_counts_as_timeout(manager_client, session, full_stock):
    session_id = ready_session(manager_client)
    [student] = add_students(session, 1)
    manager_client.post(f"/api/exam-sessions/{session_id}/participants", json={"account_ids": [student]})
    manager_client.post(f"/api/exam-sessions/{session_id}/open")
    participant = start_manually(session, session_id, student, deadline_in_minutes=-1)  # time already up

    manager_client.post(f"/api/exam-sessions/{session_id}/close")
    row = manager_client.get(f"/api/exam-sessions/{session_id}/participants").json()[0]
    assert row["submit_type"] == "timeout"
    assert row["duration_seconds"] == 4 * 60  # started 5 min ago, deadline 1 min ago
    session.expire_all()
    assert session.query(Result).filter_by(participant_session_id=participant.id).one().score == 0


@pytest.mark.parametrize("correct, total, score, passed", [
    (24, 32, 75, True), (23, 32, 71, False), (32, 32, 100, True), (0, 32, 0, False), (3, 4, 75, True), (2, 3, 66, False),
])
def test_calculate_score(correct, total, score, passed):
    assert calculate_score(correct, total) == (score, passed)
