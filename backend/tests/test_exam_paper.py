"""Exam paper PDF: Set A / Set B (backup for an exam on paper)."""

import pytest

from backend.app.routers import exam_papers

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login
from .test_exam_setup import create_blueprint, create_session, full_stock, master_data  # noqa: F401 (fixtures)


@pytest.fixture
def generated(client, manager, full_stock):
    login(client, "M001", MANAGER_PASSWORD)
    exam = create_session(client, create_blueprint(client)["id"])
    assert client.post(f"/api/exam-sessions/{exam['id']}/generate").status_code == 200
    return exam["id"]


@pytest.fixture
def captured(monkeypatch):
    """Keep the PaperInfo given to the PDF builder instead of building a real PDF."""
    infos = []

    def fake_build(info):
        infos.append(info)
        return b"%PDF-fake"

    monkeypatch.setattr(exam_papers, "build_exam_paper", fake_build)
    return infos


def test_real_pdf_set_a(client, generated):
    response = client.get(f"/api/exam-sessions/{generated}/paper/A")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "exam_JCT-0235207R_exam7_set_A.pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")


def test_set_a_and_b_hold_the_same_questions(client, generated, captured):
    client.get(f"/api/exam-sessions/{generated}/paper/A")
    client.get(f"/api/exam-sessions/{generated}/paper/B")
    set_a, set_b = captured
    assert (set_a.model, set_b.model) == ("A", "B")
    assert len(set_a.questions) == 13
    assert sorted(q.text for q in set_a.questions) == sorted(q.text for q in set_b.questions)
    assert [q.number for q in set_b.questions] == list(range(1, 14))
    # same ATA order; the shuffle stays inside each ATA
    assert [q.ata for q in set_a.questions] == [q.ata for q in set_b.questions]
    assert set_a.questions[0].ata_title == "Standard Practices"
    assert set_a.course_code == "JCT-0235207R" and set_a.exam_name == "Examination 7"
    assert set_a.prepared_by  # name of the manager who exported
    assert set_a.duration_minutes == 13 * 1.5


def test_set_b_is_the_same_every_export(client, generated, captured):
    client.get(f"/api/exam-sessions/{generated}/paper/B")
    client.get(f"/api/exam-sessions/{generated}/paper/B")
    first, second = captured
    assert [q.text for q in first.questions] == [q.text for q in second.questions]


def test_set_b_shuffles_inside_ata():
    class Q:
        def __init__(self, n, ata):
            self.n, self.ata_chapter = n, ata
    questions = [Q(n, "20") for n in range(10)] + [Q(n, "21") for n in range(10, 20)]
    set_b = exam_papers.paper_order(questions, exam_papers.PaperSet.B, session_id=1)
    assert [q.n for q in set_b] != [q.n for q in questions]
    assert {q.n for q in set_b[:10]} == set(range(10))  # ATA 20 stays first
    assert exam_papers.paper_order(questions, exam_papers.PaperSet.A, session_id=1) == questions


def test_options_follow_the_option_count(client, generated, captured):
    client.get(f"/api/exam-sessions/{generated}/paper/A")
    counts = {len(q.options) for q in captured[0].questions}
    assert counts == {3, 4}  # full_stock has 3-option (ATA 20) and 4-option (ATA 21) questions


def test_no_questions_yet(client, manager, full_stock):
    login(client, "M001", MANAGER_PASSWORD)
    exam = create_session(client, create_blueprint(client)["id"])
    response = client.get(f"/api/exam-sessions/{exam['id']}/paper/A")
    assert response.status_code == 409


def test_unknown_set_and_session(client, generated):
    assert client.get(f"/api/exam-sessions/{generated}/paper/C").status_code == 422
    assert client.get("/api/exam-sessions/9999/paper/A").status_code == 404


def test_examiner_cannot_export(client, generated, examiner):
    login(client, examiner.id_number, EXAMINER_PASSWORD)
    assert client.get(f"/api/exam-sessions/{generated}/paper/A").status_code == 403
