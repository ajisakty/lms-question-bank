"""Security review: wrong sign-in attempts are limited, and sign-ins / access changes are audited."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from backend.app import config, login_limits
from backend.app.main import app
from backend.app.models import Account, AuditLog, Role

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login


@pytest.fixture
def clock(monkeypatch):
    """Fake time for the lock: clock.now += seconds."""
    class Clock:
        now = 1000.0
    fake = Clock()
    monkeypatch.setattr(login_limits, "clock", lambda: fake.now)
    return fake


def computer(ip):
    """A browser on another lab computer (another IP address)."""
    return TestClient(app, raise_server_exceptions=False, client=(ip, 50000))


def try_login(client, id_number, password=None):
    return client.post("/api/auth/login", json={"id_number": id_number, "password": password})


def actions(session):
    session.expire_all()
    return [(r.action.value, r.id_number) for r in session.exec(select(AuditLog).order_by(AuditLog.id)).all()]


# ---------- limit on wrong attempts ----------

def test_five_wrong_passwords_lock_this_id_on_this_computer(client, manager, clock):
    for _ in range(config.LOGIN_MAX_FAILURES_PER_ACCOUNT):
        assert try_login(client, "M001", "wrong").status_code == 401

    locked = try_login(client, "M001", MANAGER_PASSWORD)  # even the right password waits
    assert locked.status_code == 429
    assert locked.json()["code"] == "TOO_MANY_ATTEMPTS"
    assert locked.json()["message"] == "Too many wrong sign-in attempts. Try again in 5 minutes."

    clock.now += config.LOGIN_LOCK_SECONDS - 60  # 60 s left
    assert "Try again in 1 minute." in try_login(client, "M001", MANAGER_PASSWORD).json()["message"]
    clock.now += 60
    assert try_login(client, "M001", MANAGER_PASSWORD).status_code == 200


def test_lock_is_per_computer(client, manager, clock):
    """A student who types the Exam Manager's ID with wrong passwords on a lab PC must not lock the
    Exam Manager out of the server PC."""
    with computer("10.0.0.21") as lab_pc:
        for _ in range(config.LOGIN_MAX_FAILURES_PER_ACCOUNT):
            try_login(lab_pc, "M001", "guess")
        assert try_login(lab_pc, "M001", MANAGER_PASSWORD).status_code == 429
    with computer("10.0.0.1") as server_pc:
        assert try_login(server_pc, "M001", MANAGER_PASSWORD).status_code == 200


def test_successful_login_clears_the_count(client, examiner, clock):
    for _ in range(config.LOGIN_MAX_FAILURES_PER_ACCOUNT - 1):
        try_login(client, "E001", "typo")
    login(client, "E001", EXAMINER_PASSWORD)
    client.post("/api/auth/logout")
    for _ in range(config.LOGIN_MAX_FAILURES_PER_ACCOUNT - 1):
        assert try_login(client, "E001", "typo").status_code == 401
    login(client, "E001", EXAMINER_PASSWORD)


def test_many_id_numbers_from_one_computer_are_limited(client, session, clock):
    """Trying many ID numbers (or passwords for many accounts) from one PC locks that PC."""
    session.add(Account(id_number="S1", name="Student", role=Role.student))
    session.commit()
    for i in range(config.LOGIN_MAX_FAILURES_PER_IP):
        assert try_login(client, f"X{i}").status_code == 401
    assert try_login(client, "S1").status_code == 429  # a real student ID too, from this PC
    with computer("10.0.0.22") as other_pc:
        assert try_login(other_pc, "S1").status_code == 200


def test_refused_but_right_credentials_do_not_count(client, session, clock):
    """Student access closed is not a wrong attempt: students waiting for the Exam Manager can retry."""
    from backend.app import presence
    session.add(Account(id_number="S1", name="Student", role=Role.student))
    session.commit()
    presence.set_student_access(False)
    for _ in range(config.LOGIN_MAX_FAILURES_PER_ACCOUNT + 2):
        assert try_login(client, "S1").status_code == 403
    presence.set_student_access(True)
    assert try_login(client, "S1").status_code == 200


# ---------- audit log ----------

def test_sign_ins_are_audited(client, session, manager, examiner, clock):
    try_login(client, "E001", "wrong")
    try_login(client, "NOBODY")
    login(client, "E001", EXAMINER_PASSWORD)
    client.post("/api/auth/logout")

    rows = session.exec(select(AuditLog).order_by(AuditLog.id)).all()
    assert [(r.action.value, r.id_number, r.detail) for r in rows] == [
        ("login_failed", "E001", "wrong password"),
        ("login_failed", "NOBODY", "unknown ID number"),
        ("login", "E001", None),
        ("logout", "E001", None),
    ]
    assert all(r.ip == "testclient" for r in rows)
    assert rows[2].account_id == examiner.id
    assert rows[0].account_id is None  # not signed in


def test_lock_is_audited_once(client, manager, session, clock):
    for _ in range(config.LOGIN_MAX_FAILURES_PER_ACCOUNT + 3):
        try_login(client, "M001", "wrong")
    assert actions(session).count(("login_locked", "M001")) == 1
    # attempts while locked are refused before any database work: not logged one by one
    assert actions(session).count(("login_failed", "M001")) == config.LOGIN_MAX_FAILURES_PER_ACCOUNT


def test_refused_sign_ins_are_audited(client, session, clock):
    from backend.app import presence
    session.add(Account(id_number="S1", name="Student", role=Role.student))
    session.commit()
    presence.set_student_access(False)
    try_login(client, "S1")
    presence.set_student_access(True)
    login(client, "S1")
    with computer("10.0.0.23") as other_pc:
        assert try_login(other_pc, "S1").status_code == 409
    assert actions(session) == [("login_refused", "S1"), ("login", "S1"), ("login_refused", "S1")]
    details = [r.detail for r in session.exec(select(AuditLog).order_by(AuditLog.id)).all()]
    assert details == ["STUDENT_ACCESS_CLOSED", None, "ALREADY_LOGGED_IN"]
    assert client.get("/api/auth/me").status_code == 200  # the first computer stays signed in


def test_manager_actions_are_audited_and_listed(manager_client, session, manager, examiner):
    manager_client.put("/api/server/student-access", json={"open": False})
    manager_client.put("/api/server/student-access", json={"open": False})  # no change: not logged again
    manager_client.put("/api/server/student-access", json={"open": True})
    manager_client.put(f"/api/accounts/{examiner.id}/password", json={"password": "new-pass1"})
    manager_client.post(f"/api/accounts/{examiner.id}/reset-login")

    log = manager_client.get("/api/server/audit-log").json()  # newest first
    assert [(e["action"], e["id_number"], e["by_name"]) for e in log] == [
        ("reset_login", "E001", "Manager One"),
        ("password_set", "E001", "Manager One"),
        ("student_access_open", None, "Manager One"),
        ("student_access_close", None, "Manager One"),
        ("login", "M001", "Manager One"),
    ]
    assert log[0]["name"] == "Examiner One"

    only = manager_client.get("/api/server/audit-log?action=password_set").json()
    assert [e["action"] for e in only] == ["password_set"]
    found = manager_client.get("/api/server/audit-log?search=E00").json()
    assert {e["id_number"] for e in found} == {"E001"}
    assert len(manager_client.get("/api/server/audit-log?limit=2").json()) == 2


def test_audit_log_is_manager_only(examiner_client):
    assert examiner_client.get("/api/server/audit-log").status_code == 403
