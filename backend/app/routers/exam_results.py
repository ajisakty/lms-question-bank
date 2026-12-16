"""Exam results (Exam Manager only).

    GET /api/exam-sessions/{id}/results            -> summary + one row per participant
    GET /api/exam-sessions/{id}/question-analysis  -> per question: how many answered correctly
    GET /api/exam-sessions/{id}/results/export     -> both as Excel
    GET /api/exam-sessions/{id}/participants/{pid}/answers      -> what one student answered
    GET /api/exam-sessions/{id}/participants/{pid}/answers/pdf  -> the same as PDF (proof for the student)
    GET /api/exam-sessions/{id}/answers/pdf        -> answer sheets of all submitted students, one PDF

Results are calculated when a student submits (see finish_participant in exam_sessions.py).
Only submitted participants are counted.
"""

from datetime import datetime

from fastapi import APIRouter, Depends
from openpyxl import Workbook
from sqlmodel import Session, SQLModel, select

from .. import config
from ..answer_sheet_pdf import SheetData, SheetRow, build_answer_sheets
from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..models import (
    Account,
    Answer,
    DeliveredQuestion,
    ExamSession,
    ParticipantSession,
    ParticipantStatus,
    Question,
    Result,
    Role,
    SessionQuestion,
)
from ..pdf_common import pdf_response, safe_filename
from .exam_sessions import ParticipantOut, get_exam_session, get_participant, list_participants
from .question_excel import add_row, set_widths, xlsx_response

router = APIRouter(
    prefix="/exam-sessions",
    tags=["exam results"],
    dependencies=[Depends(require_role(Role.exam_manager))],
)


class ResultSummary(SQLModel):
    participants: int
    submitted: int
    not_started: int
    in_progress: int
    passed: int
    remedial: int
    average_score: float | None
    highest_score: int | None
    lowest_score: int | None
    pass_percent: int


class ResultsOut(SQLModel):
    summary: ResultSummary
    participants: list[ParticipantOut]


class QuestionAnalysisOut(SQLModel):
    question_id: int
    code: str
    ata_chapter: str
    level: int
    question_text: str
    correct_answer: str
    submitted_count: int       # students who submitted
    correct_count: int
    percent_correct: float | None
    option_counts: dict[str, int]  # how many chose A / B / C / D, plus "blank"


class AnswerItemOut(SQLModel):
    number: int                  # the number the student saw (their own shuffled order)
    question_id: int
    code: str
    ata_chapter: str
    question_text: str
    options: dict[str, str]
    selected_answer: str | None
    correct_answer: str
    status: str                  # correct / wrong / blank


class AnswerSheetOut(SQLModel):
    participant_id: int
    id_number: str
    name: str
    title: str
    exam_number: str
    course_code: str
    started_at: datetime | None
    submitted_at: datetime | None
    submit_type: str | None
    total_questions: int
    correct_count: int
    wrong_count: int             # answered, but wrong
    blank_count: int             # not answered
    score: int
    passed: bool
    items: list[AnswerItemOut]


# ======================= Helpers =======================

def build_summary(participants: list[ParticipantOut]) -> ResultSummary:
    scores = [p.score for p in participants if p.score is not None]
    return ResultSummary(
        participants=len(participants),
        submitted=sum(p.status == ParticipantStatus.submitted for p in participants),
        not_started=sum(p.status == ParticipantStatus.registered for p in participants),
        in_progress=sum(p.status == ParticipantStatus.in_progress for p in participants),
        passed=sum(p.passed is True for p in participants),
        remedial=sum(p.passed is False for p in participants),
        average_score=round(sum(scores) / len(scores), 1) if scores else None,
        highest_score=max(scores) if scores else None,
        lowest_score=min(scores) if scores else None,
        pass_percent=config.PASS_PERCENT,
    )


def analyse_questions(session: Session, exam: ExamSession) -> list[QuestionAnalysisOut]:
    submitted_ids = session.exec(select(ParticipantSession.id).where(
        ParticipantSession.session_id == exam.id,
        ParticipantSession.status == ParticipantStatus.submitted,
    )).all()
    answers = session.exec(select(Answer).where(Answer.participant_session_id.in_(submitted_ids))).all() if submitted_ids else []
    by_question: dict[int, list[Answer]] = {}
    for a in answers:
        by_question.setdefault(a.question_id, []).append(a)

    questions = session.exec(
        select(Question)
        .join(SessionQuestion, SessionQuestion.question_id == Question.id)
        .where(SessionQuestion.session_id == exam.id)
        .order_by(Question.ata_chapter, Question.level, Question.code)
    ).all()

    result = []
    for q in questions:
        given = [a for a in by_question.get(q.id, []) if a.selected_answer]
        counts = {key: sum(a.selected_answer == key for a in given) for key in q.options}
        counts["blank"] = len(submitted_ids) - len(given)
        correct = sum(a.is_correct for a in given)
        result.append(QuestionAnalysisOut(
            question_id=q.id, code=q.code, ata_chapter=q.ata_chapter, level=q.level,
            question_text=q.question_text, correct_answer=q.correct_answer,
            submitted_count=len(submitted_ids), correct_count=correct,
            percent_correct=round(correct * 100 / len(submitted_ids), 1) if submitted_ids else None,
            option_counts=counts,
        ))
    return result


def local_time(value: datetime | None) -> str:
    """UTC from the database -> local time of the server PC."""
    return value.astimezone().strftime("%Y-%m-%d %H:%M:%S") if value else ""


def minutes_seconds(seconds: int | None) -> str:
    if seconds is None:
        return ""
    return f"{seconds // 60}:{seconds % 60:02d}"


def answer_sheet(session: Session, exam: ExamSession, participant: ParticipantSession) -> AnswerSheetOut:
    """Every question in the order the student got it, with the student's answer and the key."""
    result = session.exec(select(Result).where(Result.participant_session_id == participant.id)).first()
    if result is None:
        raise AppError("NOT_SUBMITTED", "This student has not submitted the exam yet", 409)
    account = session.get(Account, participant.account_id)
    delivered = session.exec(
        select(DeliveredQuestion, Question)
        .join(Question, Question.id == DeliveredQuestion.question_id)
        .where(DeliveredQuestion.participant_session_id == participant.id)
        .order_by(DeliveredQuestion.display_number)
    ).all()
    chosen = {a.question_id: a.selected_answer for a in session.exec(
        select(Answer).where(Answer.participant_session_id == participant.id)).all()}

    items = []
    for row, q in delivered:
        selected = chosen.get(q.id) or None
        status = "blank" if selected is None else ("correct" if selected == q.correct_answer else "wrong")
        items.append(AnswerItemOut(
            number=row.display_number, question_id=q.id, code=q.code or "", ata_chapter=q.ata_chapter,
            question_text=q.question_text, options=q.options, selected_answer=selected,
            correct_answer=q.correct_answer, status=status,
        ))
    return AnswerSheetOut(
        participant_id=participant.id, id_number=account.id_number, name=account.name,
        title=exam.title, exam_number=exam.exam_number, course_code=exam.course_code,
        started_at=participant.started_at, submitted_at=participant.submitted_at,
        submit_type=participant.submit_type.value if participant.submit_type else None,
        total_questions=result.total_questions,
        correct_count=result.correct_count,
        wrong_count=sum(i.status == "wrong" for i in items),
        blank_count=sum(i.status == "blank" for i in items),
        score=result.score, passed=result.passed, items=items,
    )


def sheet_data(sheet: AnswerSheetOut) -> SheetData:
    submitted = local_time(sheet.submitted_at)
    if sheet.submit_type and sheet.submit_type != "manual":
        submitted += f" ({sheet.submit_type.replace('_', ' ')})"
    return SheetData(
        id_number=sheet.id_number, name=sheet.name,
        date=sheet.started_at.astimezone().strftime("%d %B %Y") if sheet.started_at else "-",
        submitted=submitted or "-", course_code=sheet.course_code,
        exam=f"{sheet.title} — Examination {sheet.exam_number}",
        correct_count=sheet.correct_count, wrong_count=sheet.wrong_count, blank_count=sheet.blank_count,
        score=sheet.score, passed=sheet.passed,
        rows=[SheetRow(i.number, i.code, i.ata_chapter, i.selected_answer, i.correct_answer, i.status)
              for i in sheet.items],
    )


def exam_file_name(exam: ExamSession, prefix: str) -> str:
    return safe_filename(f"{prefix}_{exam.course_code}_exam{exam.exam_number}")


# ======================= Endpoints =======================

@router.get("/{session_id}/results", response_model=ResultsOut)
def get_results(session_id: int, session: Session = Depends(get_session)):
    participants = list_participants(session_id, session)  # also submits students whose time is up
    return ResultsOut(summary=build_summary(participants), participants=participants)


@router.get("/{session_id}/question-analysis", response_model=list[QuestionAnalysisOut])
def get_question_analysis(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    list_participants(session_id, session)  # make sure expired students are submitted first
    return analyse_questions(session, exam)


@router.get("/{session_id}/results/export")
def export_results(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    participants = list_participants(session_id, session)
    summary = build_summary(participants)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Results"
    for line in (
        f"{exam.title} — Examination {exam.exam_number}",
        f"Course Code: {exam.course_code}",
        f"Opened: {local_time(exam.opened_at)}   Closed: {local_time(exam.closed_at)}",
        f"Questions: {exam.question_count}   Pass mark: {config.PASS_PERCENT}%",
        f"Participants: {summary.participants}   Submitted: {summary.submitted}   "
        f"Pass: {summary.passed}   Remedial: {summary.remedial}   Average score: {summary.average_score or '-'}",
    ):
        add_row(sheet, [line], bold=line.startswith(exam.title))
    add_row(sheet, [])
    add_row(sheet, ["No", "ID Number", "Name", "Status", "Started", "Submitted", "Duration (m:ss)",
                    "Correct", "Wrong", "Score", "Result", "Submit type"], bold=True)
    for number, p in enumerate(participants, start=1):
        add_row(sheet, [
            number, p.id_number, p.name, p.status.value, local_time(p.started_at), local_time(p.submitted_at),
            minutes_seconds(p.duration_seconds), p.correct_count, p.wrong_count, p.score,
            "" if p.passed is None else ("PASS" if p.passed else "REMEDIAL"),
            p.submit_type.value if p.submit_type else "",
        ])
    set_widths(sheet, {"A": 6, "B": 16, "C": 30, "D": 12, "E": 20, "F": 20, "G": 15,
                       "H": 9, "I": 9, "J": 8, "K": 11, "L": 15})

    analysis = workbook.create_sheet("Question Analysis")
    add_row(analysis, ["Code", "ATA", "Level", "Question", "Correct answer", "Submitted",
                       "Correct", "% Correct", "A", "B", "C", "D", "Blank"], bold=True)
    for q in analyse_questions(session, exam):
        add_row(analysis, [
            q.code, q.ata_chapter, q.level, q.question_text, q.correct_answer, q.submitted_count,
            q.correct_count, q.percent_correct, q.option_counts.get("A"), q.option_counts.get("B"),
            q.option_counts.get("C"), q.option_counts.get("D"), q.option_counts["blank"],
        ])
    set_widths(analysis, {"A": 18, "B": 8, "C": 8, "D": 60, "E": 15, "F": 11, "G": 9, "H": 11})

    filename = f"results_{exam.course_code}_exam{exam.exam_number}.xlsx".replace(" ", "_").replace("/", "-")
    return xlsx_response(workbook, filename)


@router.get("/{session_id}/participants/{participant_id}/answers", response_model=AnswerSheetOut)
def get_answer_sheet(session_id: int, participant_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    list_participants(session_id, session)  # make sure expired students are submitted first
    return answer_sheet(session, exam, get_participant(session, exam, participant_id))


@router.get("/{session_id}/participants/{participant_id}/answers/pdf")
def export_answer_sheet(session_id: int, participant_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    list_participants(session_id, session)
    sheet = answer_sheet(session, exam, get_participant(session, exam, participant_id))
    pdf = build_answer_sheets([sheet_data(sheet)], title=f"Answer sheet {sheet.id_number}")
    return pdf_response(pdf, exam_file_name(exam, f"answers_{safe_filename(sheet.id_number)}") + ".pdf")


@router.get("/{session_id}/answers/pdf")
def export_all_answer_sheets(session_id: int, session: Session = Depends(get_session)):
    exam = get_exam_session(session, session_id)
    list_participants(session_id, session)
    submitted = session.exec(
        select(ParticipantSession)
        .join(Account, Account.id == ParticipantSession.account_id)
        .join(Result, Result.participant_session_id == ParticipantSession.id)
        .where(ParticipantSession.session_id == exam.id)
        .order_by(Account.id_number)
    ).all()
    if not submitted:
        raise AppError("NOT_SUBMITTED", "No student has submitted this exam yet", 409)
    sheets = [sheet_data(answer_sheet(session, exam, p)) for p in submitted]
    pdf = build_answer_sheets(sheets, title=f"Answer sheets {exam.course_code}")
    return pdf_response(pdf, exam_file_name(exam, "answer_sheets") + ".pdf")
