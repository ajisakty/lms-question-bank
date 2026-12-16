"""Phase 2.1: blueprints, exam sessions, generate, instructions."""

import itertools

import pytest

from backend.app.models import AircraftType, AtaChapter, Question, QuestionStatus
from backend.app.routers.exam_sessions import format_duration, format_marks

_counter = itertools.count(1)


@pytest.fixture(autouse=True)
def master_data(session):
    session.add_all([
        AircraftType(code="A330", name="Airbus A330"),
        AtaChapter(aircraft_type="A330", code="20", name="Standard Practices"),
        AtaChapter(aircraft_type="A330", code="21", name="Air Conditioning"),
    ])
    session.commit()


def add_questions(session, examiner, count, ata, level, status=QuestionStatus.approved, options=3):
    letters = ["A", "B", "C", "D"][:options]
    ids = []
    for _ in range(count):
        n = next(_counter)
        q = Question(
            code=f"Q{n}", question_text=f"Question {n}", options={k: f"{k}{n}" for k in letters},
            correct_answer="A", option_count=options, aircraft_type="A330", ata_chapter=ata, ata_sub_chapter=f"{ata}-00", level=level,
            status=status, created_by=examiner.id,
        )
        session.add(q)
        session.flush()
        ids.append(q.id)
    session.commit()
    return ids


BLUEPRINT = {
    "name": "A330 Cat A+C",
    "aircraft_type": "A330",
    "details": [
        {"ata_chapter": "20", "level": 1, "question_count": 5},
        {"ata_chapter": "20", "level": 2, "question_count": 3},
        {"ata_chapter": "21", "level": 3, "question_count": 5},
    ],
}


def create_blueprint(client, **changes):
    response = client.post("/api/blueprints", json={**BLUEPRINT, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def create_session(client, blueprint_id, **changes):
    body = {"blueprint_id": blueprint_id, "title": "AIRBUS 330 CATEGORY A + C", "exam_number": "7",
            "course_code": "JCT-0235207R", **changes}
    response = client.post("/api/exam-sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def full_stock(session, examiner):
    """Enough approved questions for BLUEPRINT (+ some extra and some not usable)."""
    add_questions(session, examiner, 6, "20", 1)
    add_questions(session, examiner, 3, "20", 2)
    add_questions(session, examiner, 7, "21", 3, options=4)
    add_questions(session, examiner, 5, "20", 1, status=QuestionStatus.retired)
    add_questions(session, examiner, 5, "20", 1, status=QuestionStatus.draft)


# ---------- blueprints ----------

def test_create_blueprint_shows_stock(manager_client, full_stock):
    bp = create_blueprint(manager_client)
    assert bp["total_questions"] == 13
    assert [(d["ata_chapter"], d["level"], d["question_count"], d["available"]) for d in bp["details"]] == [
        ("20", 1, 5, 6), ("20", 2, 3, 3), ("21", 3, 5, 7),
    ]


@pytest.mark.parametrize("changes", [
    {"name": " "},
    {"aircraft_type": "B737"},
    {"details": []},
    {"details": [{"ata_chapter": "99", "level": 1, "question_count": 1}]},
    {"details": [{"ata_chapter": "20", "level": 1, "question_count": 0}]},
    {"details": [{"ata_chapter": "20", "level": 4, "question_count": 1}]},  # level must be 1-3
    {"details": [{"ata_chapter": "20", "level": 1, "question_count": 1},
                 {"ata_chapter": "20", "level": 1, "question_count": 2}]},
])
def test_invalid_blueprint(manager_client, changes):
    response = manager_client.post("/api/blueprints", json={**BLUEPRINT, **changes})
    assert response.status_code == 422


def test_update_and_deactivate_blueprint(manager_client):
    bp = create_blueprint(manager_client)
    updated = manager_client.put(f"/api/blueprints/{bp['id']}", json={
        **BLUEPRINT, "name": "Renamed", "is_active": False,
        "details": [{"ata_chapter": "21", "level": 3, "question_count": 2}],
    }).json()
    assert updated["name"] == "Renamed"
    assert updated["is_active"] is False
    assert updated["total_questions"] == 2
    assert manager_client.get("/api/blueprints?active_only=true").json() == []


def test_blueprints_manager_only(examiner_client):
    assert examiner_client.get("/api/blueprints").status_code == 403
    assert examiner_client.get("/api/exam-sessions").status_code == 403


# ---------- exam sessions ----------

def test_create_session(manager_client):
    bp = create_blueprint(manager_client)
    exam = create_session(manager_client, bp["id"])
    assert exam["status"] == "draft"
    assert exam["blueprint_name"] == "A330 Cat A+C"
    assert exam["aircraft_type"] == "A330"
    assert exam["question_count"] == 0
    assert exam["participant_count"] == 0
    # course code may repeat
    create_session(manager_client, bp["id"])


def test_session_requires_fields_and_active_blueprint(manager_client):
    bp = create_blueprint(manager_client)
    assert manager_client.post("/api/exam-sessions", json={
        "blueprint_id": bp["id"], "title": "", "exam_number": "7", "course_code": "X"}).status_code == 422
    manager_client.put(f"/api/blueprints/{bp['id']}", json={**BLUEPRINT, "is_active": False})
    assert manager_client.post("/api/exam-sessions", json={
        "blueprint_id": bp["id"], "title": "T", "exam_number": "7", "course_code": "X"}).status_code == 422


def test_generate(manager_client, full_stock, session):
    bp = create_blueprint(manager_client)
    exam = create_session(manager_client, bp["id"])
    generated = manager_client.post(f"/api/exam-sessions/{exam['id']}/generate").json()
    assert generated["question_count"] == 13
    assert generated["duration_seconds"] == 13 * 90
    assert generated["generated_at"] is not None

    questions = manager_client.get(f"/api/exam-sessions/{exam['id']}/questions").json()
    counts = {}
    for q in questions:
        counts[(q["ata_chapter"], q["level"])] = counts.get((q["ata_chapter"], q["level"]), 0) + 1
        assert session.get(Question, q["question_id"]).status == QuestionStatus.approved  # never retired/draft
    assert counts == {("20", 1): 5, ("20", 2): 3, ("21", 3): 5}
    assert len({q["question_id"] for q in questions}) == 13  # no duplicates


def test_generate_again_replaces_questions(manager_client, full_stock):
    bp = create_blueprint(manager_client)
    exam = create_session(manager_client, bp["id"])
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    assert len(manager_client.get(f"/api/exam-sessions/{exam['id']}/questions").json()) == 13


def test_generate_not_enough_questions(manager_client, session, examiner):
    add_questions(session, examiner, 6, "20", 1)
    add_questions(session, examiner, 1, "20", 2)
    bp = create_blueprint(manager_client)
    exam = create_session(manager_client, bp["id"])
    response = manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    assert response.status_code == 422
    body = response.json()
    assert [d["message"] for d in body["details"]] == [
        'Not enough questions for "ATA 20 · Level 2": need 3, available 1.',
        'Not enough questions for "ATA 21 · Level 3": need 5, available 0.',
    ]
    assert body["message"] == ('Not enough questions for "ATA 20 · Level 2": need 3, available 1. '
                               "Ask the examiners to add questions (and 1 more rule(s) below).")
    assert manager_client.get(f"/api/exam-sessions/{exam['id']}").json()["question_count"] == 0


def test_edit_and_delete_draft_session(manager_client, full_stock):
    bp = create_blueprint(manager_client)
    exam = create_session(manager_client, bp["id"])
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    edited = manager_client.put(f"/api/exam-sessions/{exam['id']}", json={
        "title": "NEW TITLE", "exam_number": "8", "course_code": "JCT-1"}).json()
    assert (edited["title"], edited["exam_number"], edited["course_code"]) == ("NEW TITLE", "8", "JCT-1")
    assert manager_client.delete(f"/api/exam-sessions/{exam['id']}").status_code == 204
    assert manager_client.get(f"/api/exam-sessions/{exam['id']}").status_code == 404


def test_instructions(manager_client, full_stock, session, examiner):
    bp = create_blueprint(manager_client)
    exam = create_session(manager_client, bp["id"])
    assert manager_client.get(f"/api/exam-sessions/{exam['id']}/instructions").status_code == 409  # not generated
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    text = manager_client.get(f"/api/exam-sessions/{exam['id']}/instructions").json()["text"]
    assert "AIRBUS 330 CATEGORY A + C" in text
    assert "EXAMINATION 7" in text
    assert "Course Code: JCT-0235207R" in text
    assert "The time allowed is 19 minutes 30 seconds." in text  # 13 x 1.5 min
    assert "the pass mark is 75%" in text
    assert "It comprises 13 questions" in text
    assert "(A, B, C, D)" in text  # ATA 21 questions have 4 options
    assert "worth 7,692 marks" in text


def test_instructions_three_options_only(manager_client, session, examiner):
    add_questions(session, examiner, 2, "20", 1)
    bp = create_blueprint(manager_client, details=[{"ata_chapter": "20", "level": 1, "question_count": 2}])
    exam = create_session(manager_client, bp["id"])
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    text = manager_client.get(f"/api/exam-sessions/{exam['id']}/instructions").json()["text"]
    assert "(A, B, C)" in text
    assert "worth 50 marks" in text


@pytest.mark.parametrize("count, expected", [(32, "3,125"), (10, "10"), (3, "33,333"), (8, "12,5")])
def test_format_marks(count, expected):
    assert format_marks(count) == expected


@pytest.mark.parametrize("seconds, expected", [(2880, "48 minutes"), (2790, "46 minutes 30 seconds"), (90, "1 minute 30 seconds")])
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected
