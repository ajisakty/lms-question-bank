"""One login session per account: a second login elsewhere is refused while the first is active."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from backend.app.main import app
from backend.app.models import Account, LoginSession, Role, utcnow

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login

ALREADY = "This account is already signed in on another computer. Log out there first, or ask the Exam Manager to reset the login."
ENDED = "Your session has ended. Please log in again."


@pytest.fixture
def other_browser():
    with TestClient(app, raise_server_exceptions=False) as browser:
        yield browser


@pytest.fixture
def student(session):
    account = Account(id_number="S1", name="Student One", role=Role.student)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


def post_login(client, id_number, password=None):
    return client.post("/api/auth/login", json={"id_number": id_number, "password": password})


def age_session(session, account_id, **delta):
    row = session.exec(select(LoginSession).where(LoginSession.account_id == account_id)).one()
    row.last_seen_at = utcnow() - timedelta(**delta)
    if "days" in delta:
        row.created_at = utcnow() - timedelta(**delta)
    session.add(row)
    session.commit()


def test_second_browser_is_refused(client, other_browser, student):
    login(client, "S1")
    refused = post_login(other_browser, "S1")
    assert refused.status_code == 409
    assert refused.json()["code"] == "ALREADY_LOGGED_IN"
    assert refused.json()["message"] == ALREADY
    assert client.get("/api/auth/me").status_code == 200  # the first one keeps working


def test_same_browser_can_log_in_again(client, student):
    login(client, "S1")
    assert post_login(client, "S1").status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_switching_user_on_a_shared_pc(client, other_browser, student, examiner):
    login(client, "S1")
    login(client, "E001", EXAMINER_PASSWORD)  # no logout: the student's session ends
    assert post_login(other_browser, "S1").status_code == 200
    login(other_browser, "S1")
    assert post_login(client, "S1").status_code == 409  # now active on the other browser


def test_logout_frees_the_account(client, other_browser, student):
    login(client, "S1")
    client.post("/api/auth/logout")
    assert post_login(other_browser, "S1").status_code == 200


def test_closed_page_frees_after_idle_window(client, other_browser, session, student):
    login(client, "S1")
    age_session(session, student.id, seconds=299)
    assert post_login(other_browser, "S1").status_code == 409  # still within 5 minutes
    age_session(session, student.id, seconds=301)
    assert post_login(other_browser, "S1").status_code == 200
    ended = client.get("/api/auth/me")
    assert ended.status_code == 401 and ended.json()["message"] == ENDED


def test_open_page_stays_alive(client, other_browser, session, student):
    """A student thinking for a long time: the page pings /auth/me, which keeps the session."""
    login(client, "S1")
    for _ in range(4):  # 4 x 4 minutes idle, but a ping in between each time
        age_session(session, student.id, minutes=4)
        assert client.get("/api/auth/me").status_code == 200
    assert post_login(other_browser, "S1").status_code == 409


def test_session_ends_after_one_day(client, other_browser, session, student):
    login(client, "S1")
    age_session(session, student.id, days=1, seconds=1)
    assert client.get("/api/auth/me").status_code == 401
    assert post_login(other_browser, "S1").status_code == 200


def test_manager_resets_login(client, other_browser, student, manager):
    login(other_browser, "S1")
    login(client, "M001", MANAGER_PASSWORD)
    listed = {a["id_number"]: a for a in client.get("/api/accounts?role=student").json()}
    assert listed["S1"]["logged_in"] is True
    assert client.post(f"/api/accounts/{student.id}/reset-login").status_code == 204
    assert {a["id_number"]: a for a in client.get("/api/accounts?role=student").json()}["S1"]["logged_in"] is False
    ended = other_browser.get("/api/auth/me")
    assert ended.status_code == 401 and ended.json()["message"] == ENDED


def test_only_manager_can_reset_login(client, student, examiner):
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.post(f"/api/accounts/{student.id}/reset-login").status_code == 403


def test_deactivated_account_is_logged_out(client, session, student):
    login(client, "S1")
    student.is_active = False
    session.add(student)
    session.commit()
    assert client.get("/api/auth/me").status_code == 401
