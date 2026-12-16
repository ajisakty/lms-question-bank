"""Phase 2.3: a student taking an exam."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.models import DeliveredQuestion, ParticipantSession, SessionQuestion, utcnow

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login
from .test_exam_setup import create_blueprint, create_session, full_stock, master_data  # noqa: F401 (fixtures)
from .test_participants import add_students

TOTAL = 13  # questions in the test blueprint (5 + 3 + 5), all correct answers are "A"


@pytest.fixture
def exam_id(client, session, manager, full_stock):
    """An OPEN session with students S001 and S002 registered. The client ends logged in as S001."""
    login(client, "M001", MANAGER_PASSWORD)
    exam = create_session(client, create_blueprint(client)["id"])
    client.post(f"/api/exam-sessions/{exam['id']}/generate")
    client.post(f"/api/exam-sessions/{exam['id']}/participants", json={"account_ids": add_students(session, 2)})
    client.post(f"/api/exam-sessions/{exam['id']}/open")
    login(client, "S001")
    return exam["id"]


@pytest.fixture
def second_browser():
    with TestClient(app, raise_server_exceptions=False) as other:
        yield other


def start(client, exam_id):
    response = client.post(f"/api/student/exams/{exam_id}/start", json={"agreed": True})
    assert response.status_code == 200, response.text
    return response.json()


def questions(client, exam_id):
    response = client.get(f"/api/student/exams/{exam_id}/questions")
    assert response.status_code == 200, response.text
    return response.json()["questions"]


def answer(client, exam_id, question_id, letter):
    return client.put(f"/api/student/exams/{exam_id}/answers/{question_id}", json={"selected_answer": letter})


def participant_row(client, exam_id, id_number="S001"):
    login(client, "M001", MANAGER_PASSWORD)
    rows = client.get(f"/api/exam-sessions/{exam_id}/participants").json()
    return next(r for r in rows if r["id_number"] == id_number)


# ---------- list & preparation ----------

def test_exam_list_and_preparation(client, exam_id):
    [item] = client.get("/api/student/exams").json()
    assert item["session_id"] == exam_id
    assert item["my_status"] == "registered"

    prep = client.get(f"/api/student/exams/{exam_id}").json()
    assert prep["can_start"] is True
    assert "It comprises 13 questions" in prep["instructions"]


def test_not_registered_student_cannot_see_exam(client, session, exam_id):
    from backend.app.models import Account, Role
    session.add(Account(id_number="S999", name="Outsider", role=Role.student))
    session.commit()
    login(client, "S999")
    assert client.get("/api/student/exams").json() == []
    assert client.get(f"/api/student/exams/{exam_id}").status_code == 404
    assert client.post(f"/api/student/exams/{exam_id}/start").status_code == 404


def test_cannot_start_before_open(client, session, manager, full_stock):
    login(client, "M001", MANAGER_PASSWORD)
    exam = create_session(client, create_blueprint(client)["id"])
    client.post(f"/api/exam-sessions/{exam['id']}/generate")
    client.post(f"/api/exam-sessions/{exam['id']}/participants", json={"account_ids": add_students(session, 1)})
    login(client, "S001")
    assert client.get(f"/api/student/exams/{exam['id']}").json()["can_start"] is False  # visible, waiting
    assert client.post(f"/api/student/exams/{exam['id']}/start").status_code == 409


def test_roles(client, exam_id, examiner):
    assert client.get("/api/exam-sessions").status_code == 403  # student is not a manager
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.get("/api/student/exams").status_code == 403


# ---------- start & shuffle ----------

def test_start_shuffles_grouped_by_ata(client, session, exam_id):
    started = start(client, exam_id)
    assert TOTAL * 90 - 5 <= started["remaining_seconds"] <= TOTAL * 90

    items = questions(client, exam_id)
    assert [q["display_number"] for q in items] == list(range(1, TOTAL + 1))
    assert all("correct_answer" not in q for q in items)  # never sent to the student
    session_ids = {sq.question_id for sq in session.query(SessionQuestion).filter_by(session_id=exam_id)}
    assert {q["question_id"] for q in items} == session_ids

    # questions of one ATA are next to each other (one block per ATA)
    atas = [q["ata_chapter"] for q in items]
    blocks = [ata for i, ata in enumerate(atas) if i == 0 or atas[i - 1] != ata]
    assert sorted(blocks) == ["20", "21"]
    assert atas.count("20") == 8 and atas.count("21") == 5


def test_each_student_gets_own_order(client, session, exam_id, second_browser):
    start(client, exam_id)
    login(second_browser, "S002")
    start(second_browser, exam_id)
    orders = {}
    for participant in session.query(ParticipantSession).filter_by(session_id=exam_id):
        rows = session.query(DeliveredQuestion).filter_by(participant_session_id=participant.id).all()
        assert len(rows) == TOTAL
        orders[participant.id] = [r.question_id for r in sorted(rows, key=lambda r: r.display_number)]
    first, second = orders.values()
    assert sorted(first) == sorted(second)  # same questions for everybody


def test_start_again_in_same_browser_continues(client, exam_id):
    first = start(client, exam_id)
    again = start(client, exam_id)
    assert again["deadline_at"] == first["deadline_at"]  # timer is not reset


# ---------- answers & submit ----------

def test_answer_change_clear_and_submit(client, exam_id):
    start(client, exam_id)
    items = questions(client, exam_id)
    for q in items[:10]:
        assert answer(client, exam_id, q["question_id"], "a").status_code == 200  # lower case is fine
    answer(client, exam_id, items[10]["question_id"], "B")      # wrong
    answer(client, exam_id, items[0]["question_id"], "B")       # changed: now wrong
    answer(client, exam_id, items[1]["question_id"], None)      # cleared
    assert answer(client, exam_id, items[2]["question_id"], "E").status_code == 422
    assert answer(client, exam_id, 99999, "A").status_code == 404

    selected = {q["question_id"]: q["selected_answer"] for q in questions(client, exam_id)}
    assert selected[items[0]["question_id"]] == "B"
    assert selected[items[1]["question_id"]] is None
    assert selected[items[12]["question_id"]] is None

    assert client.post(f"/api/student/exams/{exam_id}/submit").json() == {"submitted": True}
    after = client.get(f"/api/student/exams/{exam_id}/questions")
    assert after.status_code == 409 and after.json()["code"] == "EXAM_FINISHED"
    assert answer(client, exam_id, items[3]["question_id"], "A").json()["code"] == "EXAM_FINISHED"
    assert client.post(f"/api/student/exams/{exam_id}/submit").json() == {"submitted": True}  # harmless
    prep = client.get(f"/api/student/exams/{exam_id}").json()
    assert prep["my_status"] == "submitted" and prep["can_start"] is False

    row = participant_row(client, exam_id)
    assert row["submit_type"] == "manual"
    assert (row["correct_count"], row["score"], row["passed"]) == (8, 61, False)  # 8/13


# ---------- timer ----------

def expire(session, exam_id, id_number_index=0):
    participant = session.query(ParticipantSession).filter_by(session_id=exam_id).order_by(ParticipantSession.id).all()[id_number_index]
    participant.deadline_at = utcnow() - timedelta(seconds=1)
    session.add(participant)
    session.commit()


def test_time_up_auto_submits(client, session, exam_id):
    start(client, exam_id)
    first = questions(client, exam_id)[0]
    answer(client, exam_id, first["question_id"], "A")
    expire(session, exam_id)

    response = answer(client, exam_id, first["question_id"], "B")  # too late
    assert response.status_code == 409 and response.json()["code"] == "EXAM_FINISHED"
    row = participant_row(client, exam_id)
    assert row["status"] == "submitted"
    assert row["submit_type"] == "timeout"
    assert row["correct_count"] == 1  # the late change was not saved


def test_manager_list_submits_expired_students(client, session, exam_id):
    start(client, exam_id)
    expire(session, exam_id)
    row = participant_row(client, exam_id)  # the student's browser never called back
    assert row["status"] == "submitted" and row["submit_type"] == "timeout"


# ---------- one browser only ----------

def test_device_lock_and_allow_relogin(client, exam_id, second_browser):
    """The student's PC dies mid-exam. Another computer is refused (one login per account)
    until the Exam Manager presses Allow re-login, which frees the login AND the exam lock."""
    first = start(client, exam_id)

    refused = second_browser.post("/api/auth/login", json={"id_number": "S001"})  # same student, another computer
    assert refused.status_code == 409 and refused.json()["code"] == "ALREADY_LOGGED_IN"

    with TestClient(app, raise_server_exceptions=False) as manager_browser:
        row = participant_row(manager_browser, exam_id)
        assert row["device_locked"] is True
        unlocked = manager_browser.post(f"/api/exam-sessions/{exam_id}/participants/{row['id']}/allow-relogin").json()
        assert unlocked["device_locked"] is False
        [entry] = manager_browser.get("/api/server/audit-log?action=allow_relogin").json()
        assert entry["id_number"] == "S001" and entry["by_name"] == "Manager One"
        assert entry["detail"].endswith("Examination 7")

    login(second_browser, "S001")
    moved = start(second_browser, exam_id)
    assert moved["deadline_at"] == first["deadline_at"]  # timer keeps running
    assert len(questions(second_browser, exam_id)) == TOTAL

    # the old computer is now signed out and cannot sign in while the new one is active
    assert client.get(f"/api/student/exams/{exam_id}/questions").status_code == 401
    assert client.post("/api/auth/login", json={"id_number": "S001"}).status_code == 409


def test_exam_device_lock_still_applies_after_a_new_login(client, exam_id, second_browser):
    """Logging out does not move an exam: another computer is still DEVICE_LOCKED."""
    start(client, exam_id)
    client.post("/api/auth/logout")
    login(second_browser, "S001")
    locked = second_browser.post(f"/api/student/exams/{exam_id}/start", json={"agreed": True})
    assert locked.status_code == 409 and locked.json()["code"] == "DEVICE_LOCKED"


def test_allow_relogin_only_while_working(client, exam_id):
    row = participant_row(client, exam_id)  # registered, not started
    response = client.post(f"/api/exam-sessions/{exam_id}/participants/{row['id']}/allow-relogin")
    assert response.status_code == 409


def test_reference_never_sent_to_student(client, session, exam_id):
    from backend.app.models import Question
    for question in session.query(Question).all():
        question.reference = "AMM SECRET 99"
        session.add(question)
    session.commit()
    start(client, exam_id)
    response = client.get(f"/api/student/exams/{exam_id}/questions")
    assert "AMM SECRET 99" not in response.text
    assert all("reference" not in q for q in response.json()["questions"])


# ---------- examination agreement ----------

def test_start_requires_agreement(client, session, exam_id):
    from sqlmodel import select

    from backend.app.models import ExamAgreement

    prep = client.get(f"/api/student/exams/{exam_id}").json()
    assert prep["agreement"].startswith("EXAMINATION AGREEMENT")
    assert prep["agreed"] is False

    refused = client.post(f"/api/student/exams/{exam_id}/start")
    assert refused.status_code == 422
    assert refused.json()["message"] == "Please agree to the Examination Agreement first"
    assert client.post(f"/api/student/exams/{exam_id}/start", json={"agreed": False}).status_code == 422

    assert client.post(f"/api/student/exams/{exam_id}/start", json={"agreed": True}).status_code == 200
    assert len(session.exec(select(ExamAgreement)).all()) == 1
    assert client.get(f"/api/student/exams/{exam_id}").json()["agreed"] is True


def test_continue_needs_no_new_agreement(client, session, exam_id):
    from sqlmodel import select

    from backend.app.models import ExamAgreement

    start(client, exam_id)
    again = client.post(f"/api/student/exams/{exam_id}/start")  # "Continue", no body
    assert again.status_code == 200
    assert client.post(f"/api/student/exams/{exam_id}/start", json={"agreed": True}).status_code == 200
    assert len(session.exec(select(ExamAgreement)).all()) == 1  # still one row


# ---------- two requests at the same moment ----------

def test_second_submit_at_the_same_moment_is_harmless(client, exam_id):
    """Submit, time-out and Close session can finish the same student at once. The request that
    comes second (it read the student as still in progress) must not fail with an error or save a
    second result."""
    from sqlmodel import Session, select

    from backend.app.db import engine
    from backend.app.models import ExamSession, ParticipantStatus, Result, SubmitType
    from backend.app.routers.exam_sessions import finish_participant

    start(client, exam_id)
    with Session(engine) as other_request:
        participant = other_request.exec(select(ParticipantSession).where(
            ParticipantSession.session_id == exam_id, ParticipantSession.status == ParticipantStatus.in_progress,
        )).one()  # read before the submit below: still in progress
        exam = other_request.get(ExamSession, exam_id)

        assert client.post(f"/api/student/exams/{exam_id}/submit").json() == {"submitted": True}

        assert finish_participant(other_request, exam, participant, SubmitType.session_closed) is False
        other_request.commit()
        assert participant.status == ParticipantStatus.submitted
        assert participant.submit_type.value == "manual"  # the first request's submit is kept
        assert len(other_request.exec(select(Result).where(Result.participant_session_id == participant.id)).all()) == 1


def test_second_start_at_the_same_moment_does_not_start_again(client, exam_id):
    """Double Start (double click, two tabs): only one request starts the exam and shuffles."""
    from sqlmodel import Session, select

    from backend.app.db import engine
    from backend.app.models import Account, ParticipantStatus
    from backend.app.routers.exam_sessions import claim_status

    with Session(engine) as other_request:
        participant = other_request.exec(
            select(ParticipantSession).join(Account, Account.id == ParticipantSession.account_id)
            .where(ParticipantSession.session_id == exam_id, Account.id_number == "S001")
        ).one()  # read before the start below: still registered
        assert participant.status == ParticipantStatus.registered

        start(client, exam_id)

        assert claim_status(other_request, participant, ParticipantStatus.registered, ParticipantStatus.in_progress) is False
        assert participant.status == ParticipantStatus.in_progress
        assert participant.device_token is not None  # the first request's lock is kept
        other_request.rollback()
        delivered = other_request.exec(select(DeliveredQuestion).where(
            DeliveredQuestion.participant_session_id == participant.id)).all()
        assert len(delivered) == TOTAL
