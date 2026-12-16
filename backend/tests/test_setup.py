import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import inspect, text

from backend.app.auth import hash_password, verify_password
from backend.app.cli import create_manager
from backend.app.db import engine
from backend.app.errors import AppError, register_error_handlers
from backend.app.models import Role


def test_all_tables_created():
    tables = set(inspect(engine).get_table_names())
    assert {"account", "aircraft_type", "ata_chapter", "question", "question_log"} <= tables
    assert {"course", "course_student", "course_material", "material_view", "course_exam_session"} <= tables


def test_sqlite_pragmas():
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_docs_available(client):
    assert client.get("/docs").status_code == 200


def test_unknown_url_uses_error_format(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"error": True, "message": "Not Found", "code": "NOT_FOUND"}


def test_storage_files_are_not_public(client):
    assert client.get("/media/lms.db").status_code == 404
    assert client.get("/media/secret.key").status_code == 404


# ---------- error handlers (tested on a small separate app) ----------

class Item(BaseModel):
    name: str


def make_error_app() -> TestClient:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/app-error")
    def app_error():
        raise AppError("INVALID_STATUS_TRANSITION", "Already approved", 409)

    @app.post("/validate")
    def validate(item: Item):
        return item

    @app.get("/crash")
    def crash():
        raise RuntimeError("boom")

    return TestClient(app, raise_server_exceptions=False)


def test_app_error_format():
    response = make_error_app().get("/app-error")
    assert response.status_code == 409
    assert response.json() == {
        "error": True,
        "message": "Already approved",
        "code": "INVALID_STATUS_TRANSITION",
    }


def test_validation_error_format():
    response = make_error_app().post("/validate", json={})
    body = response.json()
    assert response.status_code == 422
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"][0]["field"] == "name"


def test_unexpected_error_hides_details():
    response = make_error_app().get("/crash")
    assert response.status_code == 500
    assert response.json() == {"error": True, "message": "Internal server error", "code": "INTERNAL_ERROR"}


# ---------- password + create-manager ----------

def test_password_hash_roundtrip():
    hashed = hash_password("secret123")
    assert hashed != "secret123"
    assert verify_password("secret123", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("secret123", None)


def test_create_manager(session):
    account = create_manager(session, " M001 ", "Manager One", "secret123")
    assert account.id_number == "M001"
    assert account.role == Role.exam_manager
    assert verify_password("secret123", account.password_hash)


def test_create_manager_rejects_duplicate_and_short_password(session):
    create_manager(session, "M001", "Manager One", "secret123")
    with pytest.raises(ValueError):
        create_manager(session, "M001", "Someone Else", "secret123")
    with pytest.raises(ValueError):
        create_manager(session, "M002", "Manager Two", "123")
