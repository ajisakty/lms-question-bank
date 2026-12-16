from backend.app.models import Account, Role

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login, make_examiner


def test_examiner_login_with_password(client, examiner):
    user = login(client, "E001", EXAMINER_PASSWORD)
    assert user == {"id": examiner.id, "id_number": "E001", "name": "Examiner One", "role": "examiner"}
    assert client.get("/api/auth/me").json()["id_number"] == "E001"


def test_examiner_wrong_or_missing_password(client, examiner):
    """Examiners need their password: a student who knows an examiner's ID number cannot sign in
    as that examiner (and see the questions with their correct answers)."""
    for password in ("wrong", None, ""):
        response = client.post("/api/auth/login", json={"id_number": "E001", "password": password})
        assert response.status_code == 401
        assert response.json()["message"] == "Invalid ID number or password"
    assert client.get("/api/auth/me").status_code == 401


def test_examiner_without_password_cannot_login(client, session):
    """An examiner created before passwords existed cannot sign in until the Exam Manager sets one."""
    make_examiner(session, "E050", "Old Examiner", password=None)
    for password in (None, "", "anything"):
        assert client.post("/api/auth/login", json={"id_number": "E050", "password": password}).status_code == 401


def test_student_login_ignores_password(client, session):
    session.add(Account(id_number="S900", name="Student", role=Role.student))
    session.commit()
    assert login(client, "S900", "anything")["role"] == "student"


def test_manager_login_with_password(client, manager):
    assert login(client, "M001", MANAGER_PASSWORD)["role"] == "exam_manager"


def test_manager_login_wrong_or_missing_password(client, manager):
    for password in ("wrong", None, ""):
        response = client.post("/api/auth/login", json={"id_number": "M001", "password": password})
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"
        assert response.json()["message"] == "Invalid ID number or password"


def test_unknown_id_rejected(client):
    response = client.post("/api/auth/login", json={"id_number": "NOPE"})
    assert response.status_code == 401
    assert response.json()["message"] == "Invalid ID number or password"


def test_inactive_account_rejected(client, session, examiner):
    examiner.is_active = False
    session.add(examiner)
    session.commit()
    assert client.post("/api/auth/login", json={"id_number": "E001"}).status_code == 401


def test_deactivated_account_loses_session(client, session, examiner):
    login(client, "E001", EXAMINER_PASSWORD)
    examiner.is_active = False
    session.add(examiner)
    session.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_me_requires_login(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_logout(client, examiner):
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_login_page_served(client):
    response = client.get("/", follow_redirects=True)
    assert response.status_code == 200
    assert "ID Number" in response.text


def test_login_strips_spaces(client, session):
    make_examiner(session, "E777", "Spacey")
    assert login(client, "  E777 ", EXAMINER_PASSWORD)["id_number"] == "E777"
