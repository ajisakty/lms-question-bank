from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.models import Account, Role

from .conftest import EXAMINER_PASSWORD, login, make_examiner


def test_manager_creates_examiner(manager_client):
    response = manager_client.post("/api/accounts", json={"id_number": " E100 ", "name": " New Examiner ", "password": "pass1234"})
    assert response.status_code == 201
    body = response.json()
    assert body["id_number"] == "E100"
    assert body["name"] == "New Examiner"
    assert body["role"] == "examiner"
    assert body["is_active"] is True
    assert "password_hash" not in body
    assert "password" not in body
    assert body["has_password"] is True


def test_new_examiner_can_login(manager_client):
    manager_client.post("/api/accounts", json={"id_number": "E100", "name": "New Examiner", "password": "pass1234"})
    manager_client.post("/api/auth/logout")
    assert manager_client.post("/api/auth/login", json={"id_number": "E100"}).status_code == 401
    assert manager_client.post("/api/auth/login", json={"id_number": "E100", "password": "pass1234"}).status_code == 200


def test_examiner_needs_a_password_of_6_characters(manager_client):
    for password in (None, "", "12345"):
        response = manager_client.post("/api/accounts", json={"id_number": "E100", "name": "X", "password": password})
        assert response.status_code == 422
        assert "at least 6 characters" in response.json()["message"]
    assert manager_client.get("/api/accounts?role=examiner").json() == []


def test_student_gets_no_password(manager_client, session):
    response = manager_client.post("/api/accounts", json={"id_number": "S100", "name": "Stu", "role": "student", "password": "pass1234"})
    assert response.status_code == 201
    assert response.json()["has_password"] is False
    assert session.get(Account, response.json()["id"]).password_hash is None


def test_set_password_for_examiner(manager_client, session):
    """Set a password (e.g. for an examiner made before passwords existed) and reset it later.
    Resetting signs the examiner out, so an old password cannot stay in use."""
    old = make_examiner(session, "E050", "Old Examiner", password=None)
    assert manager_client.get("/api/accounts?role=examiner").json()[0]["has_password"] is False

    response = manager_client.put(f"/api/accounts/{old.id}/password", json={"password": "first-pass"})
    assert response.status_code == 200
    assert response.json()["has_password"] is True

    with TestClient(app, raise_server_exceptions=False) as examiner_browser:
        login(examiner_browser, "E050", "first-pass")
        manager_client.put(f"/api/accounts/{old.id}/password", json={"password": "second-pass"})
        assert examiner_browser.get("/api/auth/me").status_code == 401
        assert examiner_browser.post("/api/auth/login", json={"id_number": "E050", "password": "first-pass"}).status_code == 401
        login(examiner_browser, "E050", "second-pass")


def test_set_password_rules(manager_client, manager, session):
    examiner = make_examiner(session)
    student = Account(id_number="S1", name="Stu", role=Role.student)
    session.add(student)
    session.commit()
    assert manager_client.put(f"/api/accounts/{examiner.id}/password", json={"password": "123"}).status_code == 422
    assert manager_client.put(f"/api/accounts/{student.id}/password", json={"password": "pass1234"}).status_code == 422
    assert manager_client.put(f"/api/accounts/{manager.id}/password", json={"password": "pass1234"}).status_code == 422
    assert manager_client.put("/api/accounts/9999/password", json={"password": "pass1234"}).status_code == 404
    login(manager_client, "E001", EXAMINER_PASSWORD)  # unchanged after the refused attempts


def test_examiner_cannot_set_passwords(examiner_client, examiner):
    assert examiner_client.put(f"/api/accounts/{examiner.id}/password", json={"password": "pass1234"}).status_code == 403


def test_duplicate_id_number_rejected(manager_client, examiner):
    response = manager_client.post("/api/accounts", json={"id_number": "E001", "name": "Copy"})
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_empty_fields_rejected(manager_client):
    response = manager_client.post("/api/accounts", json={"id_number": "  ", "name": "X"})
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_list_filter_and_search(manager_client, examiner):
    all_accounts = manager_client.get("/api/accounts").json()
    assert {a["id_number"] for a in all_accounts} == {"M001", "E001"}

    examiners = manager_client.get("/api/accounts?role=examiner").json()
    assert [a["id_number"] for a in examiners] == ["E001"]

    found = manager_client.get("/api/accounts?search=examiner one").json()
    assert [a["id_number"] for a in found] == ["E001"]


def test_update_examiner(manager_client, examiner):
    response = manager_client.put(f"/api/accounts/{examiner.id}", json={"name": "Renamed", "is_active": False})
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["is_active"] is False


def test_cannot_edit_manager_account(manager_client, manager):
    response = manager_client.put(f"/api/accounts/{manager.id}", json={"is_active": False})
    assert response.status_code == 403


def test_update_unknown_account(manager_client):
    assert manager_client.put("/api/accounts/9999", json={"name": "X"}).status_code == 404


def test_examiner_cannot_access_accounts(examiner_client):
    response = examiner_client.get("/api/accounts")
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert examiner_client.post("/api/accounts", json={"id_number": "E2", "name": "X"}).status_code == 403


def test_accounts_requires_login(client):
    assert client.get("/api/accounts").status_code == 401
