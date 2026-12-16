"""Answer sheet per student: what the student answered, as JSON and as PDF (proof)."""

import re

from sqlmodel import select

from backend.app.models import DeliveredQuestion

from .conftest import EXAMINER_PASSWORD, login
from .test_exam_results import finished_exam  # noqa: F401 (fixture)
from .test_exam_setup import create_blueprint, create_session, full_stock, master_data  # noqa: F401 (fixtures)


def participant_ids(client, exam_id):
    return {p["id_number"]: p["id"] for p in client.get(f"/api/exam-sessions/{exam_id}/results").json()["participants"]}


def page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page[^s]", pdf))


def test_answer_sheet_follows_the_students_order(client, session, finished_exam):
    exam_id, _ = finished_exam
    pid = participant_ids(client, exam_id)["S002"]
    sheet = client.get(f"/api/exam-sessions/{exam_id}/participants/{pid}/answers").json()

    delivered = session.exec(select(DeliveredQuestion).where(DeliveredQuestion.participant_session_id == pid)
                             .order_by(DeliveredQuestion.display_number)).all()
    assert [i["question_id"] for i in sheet["items"]] == [d.question_id for d in delivered]
    assert [i["number"] for i in sheet["items"]] == list(range(1, 14))
    assert (sheet["id_number"], sheet["course_code"], sheet["exam_number"]) == ("S002", "JCT-0235207R", "7")


def test_answer_sheet_counts(client, finished_exam):
    """S002: 9 correct, 1 wrong (B), 3 blank -> score 69 (FLOOR of 69.2), REMEDIAL."""
    exam_id, ordered_ids = finished_exam
    pid = participant_ids(client, exam_id)["S002"]
    sheet = client.get(f"/api/exam-sessions/{exam_id}/participants/{pid}/answers").json()
    assert (sheet["correct_count"], sheet["wrong_count"], sheet["blank_count"]) == (9, 1, 3)
    assert (sheet["score"], sheet["passed"], sheet["total_questions"]) == (69, False, 13)
    by_id = {i["question_id"]: i for i in sheet["items"]}
    assert by_id[ordered_ids[0]]["status"] == "correct"
    assert (by_id[ordered_ids[9]]["status"], by_id[ordered_ids[9]]["selected_answer"]) == ("wrong", "B")
    assert (by_id[ordered_ids[12]]["status"], by_id[ordered_ids[12]]["selected_answer"]) == ("blank", None)
    assert by_id[ordered_ids[12]]["correct_answer"] == "A"


def test_not_submitted_student(client, finished_exam):
    exam_id, _ = finished_exam
    pid = participant_ids(client, exam_id)["S003"]
    assert client.get(f"/api/exam-sessions/{exam_id}/participants/{pid}/answers").status_code == 409
    assert client.get(f"/api/exam-sessions/{exam_id}/participants/{pid}/answers/pdf").status_code == 409


def test_participant_of_another_session(client, finished_exam):
    exam_id, _ = finished_exam
    assert client.get(f"/api/exam-sessions/{exam_id}/participants/9999/answers").status_code == 404


def test_answer_sheet_pdf_one_student(client, finished_exam):
    exam_id, _ = finished_exam
    pid = participant_ids(client, exam_id)["S001"]
    response = client.get(f"/api/exam-sessions/{exam_id}/participants/{pid}/answers/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "answers_S001_JCT-0235207R_exam7.pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF") and page_count(response.content) == 1


def test_all_answer_sheets_each_student_on_new_page(client, session, finished_exam):
    exam_id, _ = finished_exam
    response = client.get(f"/api/exam-sessions/{exam_id}/answers/pdf")
    assert response.status_code == 200
    assert "answer_sheets_JCT-0235207R_exam7.pdf" in response.headers["content-disposition"]
    assert page_count(response.content) == 2  # 2 submitted students (S003 never started), 1 page each


def test_all_answer_sheets_none_submitted(client, finished_exam):
    exam_id, _ = finished_exam
    other = create_session(client, create_blueprint(client, name="Second")["id"])
    client.post(f"/api/exam-sessions/{other['id']}/generate")
    assert client.get(f"/api/exam-sessions/{other['id']}/answers/pdf").status_code == 409
    assert client.get("/api/exam-sessions/9999/answers/pdf").status_code == 404


def test_examiner_cannot_see_answer_sheets(client, finished_exam, examiner):
    exam_id, _ = finished_exam
    pid = participant_ids(client, exam_id)["S001"]
    login(client, examiner.id_number, EXAMINER_PASSWORD)
    assert client.get(f"/api/exam-sessions/{exam_id}/participants/{pid}/answers").status_code == 403
    assert client.get(f"/api/exam-sessions/{exam_id}/answers/pdf").status_code == 403
