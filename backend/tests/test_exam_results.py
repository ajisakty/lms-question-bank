"""Phase 2.4: results, question analysis, Excel export."""

import io

import pytest
from openpyxl import load_workbook

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login
from .test_exam_setup import create_blueprint, create_session, full_stock, master_data  # noqa: F401 (fixtures)
from .test_exam_taking import answer, questions, start
from .test_participants import add_students


@pytest.fixture
def finished_exam(client, session, manager, full_stock):
    """13 questions (correct = A). S001: all correct. S002: 9 correct, 1 wrong (B), 3 blank. S003: never started."""
    login(client, "M001", MANAGER_PASSWORD)
    exam = create_session(client, create_blueprint(client)["id"])
    exam_id = exam["id"]
    client.post(f"/api/exam-sessions/{exam_id}/generate")
    client.post(f"/api/exam-sessions/{exam_id}/participants", json={"account_ids": add_students(session, 3)})
    client.post(f"/api/exam-sessions/{exam_id}/open")

    login(client, "S001")
    start(client, exam_id)
    for q in questions(client, exam_id):
        answer(client, exam_id, q["question_id"], "A")
    client.post(f"/api/student/exams/{exam_id}/submit")

    login(client, "S002")
    start(client, exam_id)
    items = sorted(questions(client, exam_id), key=lambda q: q["question_id"])
    for q in items[:9]:
        answer(client, exam_id, q["question_id"], "A")
    answer(client, exam_id, items[9]["question_id"], "B")
    client.post(f"/api/student/exams/{exam_id}/submit")

    login(client, "M001", MANAGER_PASSWORD)
    client.post(f"/api/exam-sessions/{exam_id}/close")
    return exam_id, [q["question_id"] for q in items]


def test_results_summary_and_rows(client, finished_exam):
    exam_id, _ = finished_exam
    data = client.get(f"/api/exam-sessions/{exam_id}/results").json()
    assert data["summary"] == {
        "participants": 3, "submitted": 2, "not_started": 1, "in_progress": 0,
        "passed": 1, "remedial": 1, "average_score": 84.5, "highest_score": 100, "lowest_score": 69,
        "pass_percent": 75,
    }
    rows = {p["id_number"]: p for p in data["participants"]}
    assert (rows["S001"]["score"], rows["S001"]["passed"], rows["S001"]["correct_count"]) == (100, True, 13)
    assert (rows["S002"]["score"], rows["S002"]["passed"], rows["S002"]["wrong_count"]) == (69, False, 4)  # 9/13 = 69.2
    assert rows["S003"]["status"] == "registered" and rows["S003"]["score"] is None


def test_question_analysis(client, finished_exam):
    exam_id, ordered_ids = finished_exam
    analysis = {q["question_id"]: q for q in client.get(f"/api/exam-sessions/{exam_id}/question-analysis").json()}
    assert len(analysis) == 13

    both_correct = analysis[ordered_ids[0]]
    assert (both_correct["submitted_count"], both_correct["correct_count"], both_correct["percent_correct"]) == (2, 2, 100.0)
    assert both_correct["option_counts"]["A"] == 2 and both_correct["option_counts"]["blank"] == 0

    one_wrong = analysis[ordered_ids[9]]
    assert (one_wrong["correct_count"], one_wrong["percent_correct"]) == (1, 50.0)
    assert one_wrong["option_counts"]["A"] == 1 and one_wrong["option_counts"]["B"] == 1

    one_blank = analysis[ordered_ids[12]]
    assert one_blank["option_counts"]["blank"] == 1
    assert "correct_answer" in one_blank  # manager can see it


def test_export_results(client, finished_exam):
    exam_id, _ = finished_exam
    response = client.get(f"/api/exam-sessions/{exam_id}/results/export")
    assert response.status_code == 200
    assert "results_JCT-0235207R_exam7.xlsx" in response.headers["content-disposition"]

    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.sheetnames == ["Results", "Question Analysis"]
    results = workbook["Results"]
    assert results["A1"].value == "AIRBUS 330 CATEGORY A + C — Examination 7"
    header_row = next(r for r in range(1, 12) if results.cell(row=r, column=1).value == "No")
    rows = {results.cell(row=r, column=2).value: [c.value for c in results[r]] for r in range(header_row + 1, header_row + 4)}
    assert rows["S001"][9:11] == [100, "PASS"]
    assert rows["S002"][9:11] == [69, "REMEDIAL"]
    assert rows["S003"][3] == "registered"
    assert workbook["Question Analysis"].max_row == 14  # header + 13 questions


def test_results_manager_only(client, finished_exam, examiner):
    exam_id, _ = finished_exam
    login(client, "S001")
    assert client.get(f"/api/exam-sessions/{exam_id}/results").status_code == 403
    login(client, "E001", EXAMINER_PASSWORD)
    assert client.get(f"/api/exam-sessions/{exam_id}/results/export").status_code == 403
