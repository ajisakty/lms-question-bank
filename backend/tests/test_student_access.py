"""Student access switch (Closed at every server start) and the list of who is online."""

import pytest
from fastapi.testclient import TestClient

from backend.app import presence
from backend.app.main import app

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login
from .test_exam_setup import full_stock, master_data  # noqa: F401 (fixtures)
from .test_exam_taking import exam_id, start  # noqa: F401 (fixture)

CLOSED = "Student access is closed. Please wait for the Exam Manager."


@pytest.fixture
def closed():
    presence.set_student_access(False)


@pytest.fixture
def manager_browser(manager):
    with TestClient(app, raise_server_exceptions=False) as browser:
        login(browser, "M001", MANAGER_PASSWORD)
        yield browser


def test_server_starts_closed():
    """The module default (what a fresh server process starts with) is Closed."""
    import importlib

    fresh = importlib.reload(presence)
    try:
        assert fresh.student_access_open is False
    finally:
        fresh.set_student_access(True)  # back to the test default from conftest


def test_student_login_refused_while_closed(client, session, closed):
    from backend.app.models import Account, Role

    session.add(Account(id_number="S1", name="Student", role=Role.student))
    session.commit()
    response = client.post("/api/auth/login", json={"id_number": "S1"})
    assert response.status_code == 403
    assert response.json()["code"] == "STUDENT_ACCESS_CLOSED"
    assert response.json()["message"] == CLOSED


def test_staff_can_sign_in_while_closed(client, examiner, manager, closed):
    login(client, "E001", EXAMINER_PASSWORD)
    login(client, "M001", MANAGER_PASSWORD)


def test_manager_opens_and_closes(manager_browser, client, session):
    from backend.app.models import Account, Role

    session.add(Account(id_number="S1", name="Student", role=Role.student))
    session.commit()
    closed = manager_browser.put("/api/server/student-access", json={"open": False}).json()
    assert closed["student_access"] == "closed"
    assert client.post("/api/auth/login", json={"id_number": "S1"}).status_code == 403
    opened = manager_browser.put("/api/server/student-access", json={"open": True}).json()
    assert opened["student_access"] == "open"
    assert client.post("/api/auth/login", json={"id_number": "S1"}).status_code == 200


def test_closing_keeps_a_student_in_an_exam(client, exam_id, manager_browser):  # noqa: F811
    start(client, exam_id)  # student S001 is taking the exam
    manager_browser.put("/api/server/student-access", json={"open": False})
    assert client.get("/api/auth/me").status_code == 200
    questions = client.get(f"/api/student/exams/{exam_id}/questions").json()["questions"]
    answer = client.put(f"/api/student/exams/{exam_id}/answers/{questions[0]['question_id']}", json={"selected_answer": "A"})
    assert answer.status_code == 200


def test_status_lists_who_is_online(client, exam_id, manager_browser):  # noqa: F811
    start(client, exam_id)
    status = manager_browser.get("/api/server/status").json()
    assert status["student_access"] == "open"
    assert isinstance(status["addresses"], list)
    online = {row["id_number"]: row for row in status["online"]}
    assert set(online) == {"S001", "M001"}
    assert online["S001"]["role"] == "student"
    assert online["S001"]["ip"] == "testclient"
    assert online["S001"]["in_exam"] is True
    assert online["M001"]["in_exam"] is False
    assert online["S001"]["last_seen_at"] is not None


def test_only_manager_can_use_server_endpoints(client, examiner):
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.get("/api/server/status").status_code == 403
    assert client.put("/api/server/student-access", json={"open": True}).status_code == 403


def test_ip_is_known_right_after_login(client, session, manager_browser):
    from backend.app.models import Account, Role

    session.add(Account(id_number="S1", name="Student", role=Role.student))
    session.commit()
    login(client, "S1")  # no other request yet
    online = {row["id_number"]: row for row in manager_browser.get("/api/server/status").json()["online"]}
    assert online["S1"]["ip"] == "testclient"
