import os
import tempfile

# Use a temporary storage folder for tests. Must be set BEFORE importing the app.
os.environ["LMS_STORAGE_DIR"] = tempfile.mkdtemp(prefix="lms_test_")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from backend.app import presence  # noqa: E402
from backend.app.cli import create_manager  # noqa: E402
from backend.app.db import engine, init_db  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import Account, Role  # noqa: E402

MANAGER_PASSWORD = "secret123"


@pytest.fixture(autouse=True)
def fresh_db():
    """Every test starts with an empty database (and student access open, see test_student_access)."""
    SQLModel.metadata.drop_all(engine)
    init_db()
    presence.set_student_access(True)
    presence.last_ip.clear()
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
    account = Account(id_number="E001", name="Examiner One", role=Role.examiner)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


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
    login(client, examiner.id_number)
    return client
