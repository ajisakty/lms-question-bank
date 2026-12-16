"""Exam Analysis: success rate per question code over all closed sessions, evaluation, reset."""

from datetime import timedelta
from itertools import count

import pytest

from backend.app.models import (Account, Answer, ExamSession, ParticipantSession, ParticipantStatus,
                                Question, QuestionStatus, Result, Role, SessionQuestion, SessionStatus, utcnow)

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login

_student_no = count(1)
_day = count(1)


def make_question(session, manager, code, status=QuestionStatus.approved, ata="21"):
    q = Question(code=code, question_text=f"Text of {code}", options={"A": "a", "B": "b", "C": "c"},
                 correct_answer="A", option_count=3, aircraft_type="A330", ata_chapter=ata,
                 ata_sub_chapter=f"{ata}-00", level=1, status=status, created_by=manager.id)
    session.add(q)
    session.commit()
    session.refresh(q)
    return q


def closed_session(session, manager, results: list, submitted: int, status=SessionStatus.closed, closed_at=None):
    """A session with the given questions. results = [(question, how many of the `submitted`
    students answered it correctly)]. Every session is closed one day after the previous one."""
    closed_at = closed_at or utcnow() - timedelta(days=100) + timedelta(days=next(_day))
    exam = ExamSession(aircraft_type="A330", title="AIRBUS 330", exam_number=str(next(_day)),
                       course_code="JCT-1", status=status, question_count=len(results),
                       closed_at=closed_at if status == SessionStatus.closed else None, created_by=manager.id)
    session.add(exam)
    session.flush()
    for q, _ in results:
        session.add(SessionQuestion(session_id=exam.id, question_id=q.id, ata_chapter=q.ata_chapter))
    for i in range(submitted):
        student = Account(id_number=f"S{next(_student_no):04}", name="Student", role=Role.student)
        session.add(student)
        session.flush()
        p = ParticipantSession(session_id=exam.id, account_id=student.id, status=ParticipantStatus.submitted)
        session.add(p)
        session.flush()
        session.add(Result(participant_session_id=p.id, total_questions=len(results), correct_count=0,
                           wrong_count=0, score=0, passed=False, duration_seconds=60))
        for q, correct in results:
            if i < correct:
                session.add(Answer(participant_session_id=p.id, question_id=q.id, selected_answer="A", is_correct=True))
            elif i < correct + 1:  # one wrong answer; the rest leave it blank
                session.add(Answer(participant_session_id=p.id, question_id=q.id, selected_answer="B", is_correct=False))
    session.commit()
    return exam


@pytest.fixture
def mclient(client, manager):
    login(client, "M001", MANAGER_PASSWORD)
    return client


def rows(client, **params):
    return {r["code"]: r for r in client.get("/api/question-analysis", params=params).json()}


def test_rate_is_the_average_of_the_session_rates(mclient, session, manager):
    q = make_question(session, manager, "A001")
    closed_session(session, manager, [(q, 5)], submitted=10)   # 50%
    closed_session(session, manager, [(q, 4)], submitted=4)    # 100%
    row = rows(mclient)["A001"]
    assert row["cumulative_rate"] == 75.0  # (50 + 100) / 2, not 9/14
    assert (row["times_appeared"], row["total_appearances"], row["status"]) == (2, 2, "normal")


def test_need_evaluation_only_from_the_third_appearance(mclient, session, manager):
    hard = make_question(session, manager, "HARD")
    closed_session(session, manager, [(hard, 1)], submitted=10)
    closed_session(session, manager, [(hard, 2)], submitted=10)
    row = rows(mclient)["HARD"]
    assert (row["status"], row["highlight"]) == ("normal", "low")  # coloured, but not yet 3 times
    closed_session(session, manager, [(hard, 3)], submitted=10)
    assert rows(mclient)["HARD"]["status"] == "need_evaluation"


def test_exactly_50_and_90_are_not_marked(mclient, session, manager):
    fifty, ninety, easy = (make_question(session, manager, c) for c in ("FIFTY", "NINETY", "EASY"))
    for _ in range(3):
        closed_session(session, manager, [(fifty, 5), (ninety, 9), (easy, 10)], submitted=10)
    data = rows(mclient)
    assert (data["FIFTY"]["status"], data["FIFTY"]["highlight"]) == ("normal", None)
    assert (data["NINETY"]["status"], data["NINETY"]["highlight"]) == ("normal", None)
    assert (data["EASY"]["status"], data["EASY"]["highlight"]) == ("need_evaluation", "high")
    assert list(data)[0] == "EASY"  # Need Evaluation rows come first


def test_only_closed_sessions_with_submitted_students_count(mclient, session, manager):
    q = make_question(session, manager, "B001")
    closed_session(session, manager, [(q, 2)], submitted=4)
    closed_session(session, manager, [(q, 0)], submitted=4, status=SessionStatus.open)
    closed_session(session, manager, [(q, 0)], submitted=0)
    row = rows(mclient)["B001"]
    assert (row["times_appeared"], row["cumulative_rate"]) == (1, 50.0)


def test_question_that_never_appeared_is_not_listed(mclient, session, manager):
    make_question(session, manager, "NEVER")
    assert "NEVER" not in rows(mclient)
    assert mclient.get("/api/question-analysis/detail", params={"code": "NEVER"}).status_code == 404


def test_evaluation_resets_the_count_but_keeps_the_history(mclient, session, manager):
    q = make_question(session, manager, "C001")
    for _ in range(3):
        closed_session(session, manager, [(q, 10)], submitted=10)  # 100% -> too easy

    response = mclient.post("/api/question-analysis/evaluations",
                            json={"code": "C001", "decision": "keep", "note": "Checked: not leaked, basic knowledge"})
    assert response.status_code == 201, response.text
    assert (response.json()["status"], response.json()["times_appeared"]) == ("normal", 0)
    assert response.json()["cumulative_rate"] is None

    closed_session(session, manager, [(q, 6)], submitted=10, closed_at=utcnow() + timedelta(minutes=1))
    detail = mclient.get("/api/question-analysis/detail", params={"code": "C001"}).json()
    assert (detail["times_appeared"], detail["total_appearances"], detail["cumulative_rate"]) == (1, 4, 60.0)
    assert [a["counted"] for a in detail["appearances"]] == [True, False, False, False]  # newest first
    evaluation = detail["evaluations"][0]
    assert (evaluation["decision"], evaluation["rate_at_evaluation"], evaluation["appearances_at_evaluation"]) == ("keep", 100.0, 3)
    assert evaluation["evaluated_by_name"] == manager.name


def test_evaluation_rules(mclient, session, manager):
    q = make_question(session, manager, "D001")
    closed_session(session, manager, [(q, 5)], submitted=10)
    body = {"code": "D001", "decision": "revise", "note": "x"}
    assert mclient.post("/api/question-analysis/evaluations", json=body).status_code == 409  # still normal
    for _ in range(2):
        closed_session(session, manager, [(q, 0)], submitted=10)
    assert mclient.post("/api/question-analysis/evaluations", json={**body, "note": "  "}).status_code == 422
    assert mclient.post("/api/question-analysis/evaluations", json={**body, "decision": "delete"}).status_code == 422
    assert mclient.post("/api/question-analysis/evaluations", json={**body, "code": "NOPE"}).status_code == 404
    assert mclient.post("/api/question-analysis/evaluations", json=body).status_code == 201


def test_new_version_with_the_same_code_continues_the_history(mclient, session, manager):
    old = make_question(session, manager, "E001", status=QuestionStatus.retired)
    new = make_question(session, manager, "E001")
    closed_session(session, manager, [(old, 2)], submitted=10)
    closed_session(session, manager, [(new, 4)], submitted=10)
    detail = mclient.get("/api/question-analysis/detail", params={"code": "E001"}).json()
    assert detail["question_id"] == new.id  # the approved version is shown
    assert [a["question_id"] for a in detail["appearances"]] == [new.id, old.id]
    assert {v["question_id"] for v in detail["versions"]} == {old.id, new.id}
    assert detail["cumulative_rate"] == 30.0


def test_filters(mclient, session, manager):
    a = make_question(session, manager, "F001", ata="21")
    b = make_question(session, manager, "F002", ata="36")
    for _ in range(3):
        closed_session(session, manager, [(a, 10), (b, 6)], submitted=10)
    assert set(rows(mclient, ata_chapter="36")) == {"F002"}
    assert set(rows(mclient, status="need_evaluation")) == {"F001"}
    assert set(rows(mclient, search="f002")) == {"F002"}
    assert set(rows(mclient, search="Text of F001")) == {"F001"}


def test_examiner_cannot_use_exam_analysis(client, examiner):
    login(client, examiner.id_number, EXAMINER_PASSWORD)
    assert client.get("/api/question-analysis").status_code == 403
    assert client.post("/api/question-analysis/evaluations", json={"code": "x", "decision": "keep", "note": "x"}).status_code == 403
