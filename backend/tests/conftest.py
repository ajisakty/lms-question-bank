import os
import tempfile

# Use a temporary storage folder for tests. Must be set BEFORE importing the app.
os.environ["LMS_STORAGE_DIR"] = tempfile.mkdtemp(prefix="lms_test_")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from backend.app import auth, login_limits, presence  # noqa: E402
from backend.app.cli import create_manager  # noqa: E402
from backend.app.db import engine, init_db  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import Account, Role  # noqa: E402

MANAGER_PASSWORD = "secret123"
EXAMINER_PASSWORD = "examiner123"

# Real logins use 600,000 PBKDF2 rounds (slow on purpose). Tests hash many passwords, so they use
# fewer; verify_password reads the round count from the stored hash, so the logic is the same.
auth.PBKDF2_ITERATIONS = 1_000


def make_examiner(session, id_number="E001", name="Examiner One", password=EXAMINER_PASSWORD):
    account = Account(id_number=id_number, name=name, role=Role.examiner,
                      password_hash=auth.hash_password(password) if password else None)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


@pytest.fixture(autouse=True)
def fresh_db():
    """Every test starts with an empty database (and student access open, see test_student_access)."""
    SQLModel.metadata.drop_all(engine)
    init_db()
    presence.set_student_access(True)
    presence.last_ip.clear()
    login_limits.reset()
    yield


@pytest.fixture
def session():
    with Session(engine) as s:
        yield s


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def manager(session):
    return create_manager(session, "M001", "Manager One", MANAGER_PASSWORD)


@pytest.fixture
def examiner(session):
    return make_examiner(session)


def login(client, id_number, password=None):
    response = client.post("/api/auth/login", json={"id_number": id_number, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def manager_client(client, manager):
    login(client, manager.id_number, MANAGER_PASSWORD)
    return client


@pytest.fixture
def examiner_client(client, examiner):
    login(client, examiner.id_number, EXAMINER_PASSWORD)
    return client
