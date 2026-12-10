"""Phase 2.5.2: rule labels, live stock check, manual pick, replace one question."""

import pytest

from backend.app.models import QuestionStatus

from .test_exam_setup import add_questions, create_blueprint, create_session, master_data  # noqa: F401
from .test_participants import add_students


# ---------- rule label & live stock check ----------

def test_rule_label_default_and_custom(manager_client):
    bp = create_blueprint(manager_client, details=[
        {"label": "Pack system", "ata_chapter": "21", "level": 3, "question_count": 2},
        {"label": "  ", "ata_chapter": "20", "level": 1, "question_count": 1},
    ])
    assert [d["label"] for d in bp["details"]] == ["Pack system", "ATA 20 · Level 1"]


def test_stock_check(manager_client, session, examiner):
    add_questions(session, examiner, 2, "20", 1)
    add_questions(session, examiner, 4, "20", 1, status=QuestionStatus.draft)  # not counted
    rows = manager_client.post("/api/blueprints/stock-check", json={"aircraft_type": "A330", "details": [
        {"ata_chapter": "20", "level": 1, "question_count": 2},
        {"ata_chapter": "20", "level": 1, "question_count": 3, "label": "Too many"},
        {"ata_chapter": "", "level": 0, "question_count": 1},  # incomplete row while typing
    ]}).json()
    assert [(r["label"], r["available"], r["sufficient"]) for r in rows] == [
        ("ATA 20 · Level 1", 2, True), ("Too many", 2, False), ("ATA  · Level 0", 0, False),
    ]


def test_stock_check_manager_only(examiner_client):
    assert examiner_client.post("/api/blueprints/stock-check", json={"aircraft_type": "A330", "details": []}).status_code == 403


# ---------- sessions without blueprint + manual pick ----------

def manual_session(client, **changes):
    body = {"title": "MANUAL EXAM", "exam_number": "1", "course_code": "C-1", "aircraft_type": "A330", **changes}
    response = client.post("/api/exam-sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_session_without_blueprint(manager_client):
    exam = manual_session(manager_client)
    assert exam["blueprint_id"] is None and exam["aircraft_type"] == "A330"
    assert manager_client.post(f"/api/exam-sessions/{exam['id']}/generate").status_code == 422
    assert manager_client.post("/api/exam-sessions", json={
        "title": "X", "exam_number": "1", "course_code": "C", "aircraft_type": "B777"}).status_code == 422  # unknown aircraft


def test_manual_pick(manager_client, session, examiner):
    ids = add_questions(session, examiner, 3, "20", 1) + add_questions(session, examiner, 2, "21", 3, options=4)
    exam = manual_session(manager_client)
    picked = manager_client.put(f"/api/exam-sessions/{exam['id']}/questions", json={"question_ids": ids[:4] + [ids[0]]}).json()
    assert picked["question_count"] == 4  # duplicates ignored
    assert picked["duration_seconds"] == 4 * 90
    listed = manager_client.get(f"/api/exam-sessions/{exam['id']}/questions").json()
    assert sorted(q["question_id"] for q in listed) == sorted(ids[:4])
    assert "(A, B, C, D)" in manager_client.get(f"/api/exam-sessions/{exam['id']}/instructions").json()["text"]


def test_manual_pick_rules(manager_client, session, examiner):
    approved = add_questions(session, examiner, 1, "20", 1)
    draft = add_questions(session, examiner, 1, "20", 1, status=QuestionStatus.draft)
    exam = manual_session(manager_client)
    url = f"/api/exam-sessions/{exam['id']}/questions"
    assert manager_client.put(url, json={"question_ids": []}).status_code == 422
    assert manager_client.put(url, json={"question_ids": draft}).status_code == 422
    assert manager_client.put(url, json={"question_ids": [9999]}).status_code == 422

    from backend.app.models import AircraftType, Question
    session.add(AircraftType(code="B737", name="Boeing 737"))
    other = session.get(Question, approved[0])
    other_id = add_questions(session, examiner, 1, "20", 1)[0]
    q = session.get(Question, other_id)
    q.aircraft_type = "B737"
    session.add(q)
    session.commit()
    response = manager_client.put(url, json={"question_ids": [other.id, other_id]})
    assert response.status_code == 422 and "not for aircraft A330" in response.json()["message"]


def test_manual_pick_also_works_on_blueprint_session(manager_client, session, examiner):
    ids = add_questions(session, examiner, 6, "20", 1) + add_questions(session, examiner, 3, "20", 2) + add_questions(session, examiner, 5, "21", 3)
    exam = create_session(manager_client, create_blueprint(manager_client)["id"])
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    assert manager_client.put(f"/api/exam-sessions/{exam['id']}/questions", json={"question_ids": ids[:2]}).json()["question_count"] == 2


# ---------- replace one question ----------

@pytest.fixture
def generated(manager_client, session, examiner):
    """Blueprint session: ATA 20 lvl 1 = 5 of 7, ATA 20 lvl 2 = 3 of 3, ATA 21 lvl 3 = 5 of 5."""
    add_questions(session, examiner, 7, "20", 1)
    add_questions(session, examiner, 3, "20", 2)
    add_questions(session, examiner, 5, "21", 3)
    exam = create_session(manager_client, create_blueprint(manager_client)["id"])
    manager_client.post(f"/api/exam-sessions/{exam['id']}/generate")
    questions = manager_client.get(f"/api/exam-sessions/{exam['id']}/questions").json()
    return exam["id"], questions


def test_reshuffle_one(manager_client, generated):
    exam_id, questions = generated
    old = next(q for q in questions if (q["ata_chapter"], q["level"]) == ("20", 1))
    candidates = manager_client.get(f"/api/exam-sessions/{exam_id}/questions/{old['question_id']}/candidates").json()
    assert len(candidates) == 2  # 7 available - 5 used
    assert all((c["ata_chapter"], c["level"]) == ("20", 1) for c in candidates)

    after = manager_client.post(f"/api/exam-sessions/{exam_id}/questions/{old['question_id']}/replace", json={}).json()
    ids = [q["question_id"] for q in after]
    assert old["question_id"] not in ids
    assert len(ids) == len(set(ids)) == 13
    assert any(c["question_id"] in ids for c in candidates)


def test_pick_one(manager_client, generated):
    exam_id, questions = generated
    old = next(q for q in questions if (q["ata_chapter"], q["level"]) == ("20", 1))
    candidate = manager_client.get(f"/api/exam-sessions/{exam_id}/questions/{old['question_id']}/candidates").json()[0]
    url = f"/api/exam-sessions/{exam_id}/questions/{old['question_id']}/replace"

    wrong = next(q for q in questions if q["ata_chapter"] == "21")  # other ATA, already in session
    assert manager_client.post(url, json={"new_question_id": wrong["question_id"]}).status_code == 422

    after = manager_client.post(url, json={"new_question_id": candidate["question_id"]}).json()
    assert candidate["question_id"] in [q["question_id"] for q in after]


def test_reshuffle_without_candidates(manager_client, generated):
    exam_id, questions = generated
    full = next(q for q in questions if (q["ata_chapter"], q["level"]) == ("21", 3))  # all 5 used
    response = manager_client.post(f"/api/exam-sessions/{exam_id}/questions/{full['question_id']}/replace", json={})
    assert response.status_code == 422
    assert "No other approved question for ATA 21 · Level 3" in response.json()["message"]
    assert manager_client.post(f"/api/exam-sessions/{exam_id}/questions/99999/replace", json={}).status_code == 404


def test_questions_locked_after_open(manager_client, session, generated):
    exam_id, questions = generated
    manager_client.post(f"/api/exam-sessions/{exam_id}/participants", json={"account_ids": add_students(session, 1)})
    manager_client.post(f"/api/exam-sessions/{exam_id}/open")
    first = questions[0]["question_id"]
    assert manager_client.post(f"/api/exam-sessions/{exam_id}/questions/{first}/replace", json={}).status_code == 409
    assert manager_client.put(f"/api/exam-sessions/{exam_id}/questions", json={"question_ids": [first]}).status_code == 409
