"""Exam Analysis page (Exam Manager only): success rate per question code over all sessions.

    GET  /api/question-analysis?search=&aircraft_type=&ata_chapter=&status=   -> one row per code
    GET  /api/question-analysis/detail?code=                                   -> history + evaluations
    POST /api/question-analysis/evaluations   {code, decision, note}           -> evaluate a question

The rules are in question_stats.py. The code goes in the query string (not the path), so a code
with "/" in it still works.
"""

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlmodel import Session, SQLModel, select

from .. import config
from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..models import Account, EvaluationDecision, Question, QuestionEvaluation, Role
from ..question_stats import NEED_EVALUATION, CodeStats, collect_stats, evaluator_names

manager_only = require_role(Role.exam_manager)

router = APIRouter(prefix="/question-analysis", tags=["exam analysis"], dependencies=[Depends(manager_only)])


class AnalysisRowOut(SQLModel):
    code: str
    question_id: int             # current version
    question_status: str
    aircraft_type: str
    ata_chapter: str
    level: int
    question_text: str
    times_appeared: int          # since the last evaluation
    total_appearances: int       # all time
    cumulative_rate: float | None
    last_appeared: datetime | None
    last_evaluated_at: datetime | None
    status: str                  # normal / need_evaluation
    highlight: str | None        # low (< 50%) / high (> 90%)


class AppearanceOut(SQLModel):
    session_id: int
    title: str
    exam_number: str
    course_code: str
    date: datetime
    question_id: int
    submitted: int
    correct: int
    rate: float
    counted: bool                # False = before the last evaluation (history only)


class EvaluationOut(SQLModel):
    id: int
    evaluated_at: datetime
    evaluated_by_name: str
    question_id: int
    decision: EvaluationDecision
    note: str
    rate_at_evaluation: float | None
    appearances_at_evaluation: int


class VersionOut(SQLModel):
    question_id: int
    status: str


class AnalysisDetailOut(AnalysisRowOut):
    options: dict[str, str]
    correct_answer: str
    appearances: list[AppearanceOut]    # newest first
    evaluations: list[EvaluationOut]    # newest first
    versions: list[VersionOut]          # every version with this code, newest first
    min_appearances: int
    low_rate: int
    high_rate: int


class EvaluationIn(SQLModel):
    code: str
    decision: EvaluationDecision
    note: str


def row_out(stats: CodeStats) -> AnalysisRowOut:
    q = stats.question
    last = stats.last_evaluation
    return AnalysisRowOut(
        code=stats.code, question_id=q.id, question_status=q.status.value, aircraft_type=q.aircraft_type,
        ata_chapter=q.ata_chapter, level=q.level, question_text=q.question_text,
        times_appeared=stats.times_appeared, total_appearances=len(stats.appearances),
        cumulative_rate=stats.cumulative_rate, last_appeared=stats.last_appeared,
        last_evaluated_at=last.evaluated_at if last else None,
        status=stats.status, highlight=stats.highlight,
    )


def get_stats(session: Session, code: str) -> CodeStats:
    stats = collect_stats(session, code=code.strip()).get(code.strip())
    if stats is None:
        raise AppError("NOT_FOUND", "This question code has not appeared in a closed exam session yet", 404)
    return stats


@router.get("", response_model=list[AnalysisRowOut])
def list_analysis(search: str = "", aircraft_type: str = "", ata_chapter: str = "", status: str = "",
                  session: Session = Depends(get_session)):
    rows = [row_out(s) for s in collect_stats(session).values()]
    needle = search.strip().lower()
    rows = [r for r in rows
            if (not needle or needle in r.code.lower() or needle in r.question_text.lower())
            and (not aircraft_type or r.aircraft_type == aircraft_type)
            and (not ata_chapter or r.ata_chapter == ata_chapter)
            and (not status or r.status == status)]
    # Need Evaluation first, then the most extreme rates, then by code
    rows.sort(key=lambda r: (r.status != NEED_EVALUATION,
                             -abs((r.cumulative_rate if r.cumulative_rate is not None else 70) - 70), r.code))
    return rows


@router.get("/detail", response_model=AnalysisDetailOut)
def analysis_detail(code: str, session: Session = Depends(get_session)):
    stats = get_stats(session, code)
    names = evaluator_names(session, stats)
    versions = session.exec(select(Question).where(Question.code == stats.code).order_by(Question.id.desc())).all()
    return AnalysisDetailOut(
        **row_out(stats).model_dump(),
        options=stats.question.options, correct_answer=stats.question.correct_answer,
        appearances=[AppearanceOut(**a.__dict__, rate=a.rate) for a in reversed(stats.appearances)],
        evaluations=[EvaluationOut(**ev.model_dump(exclude={"question_code", "evaluated_by"}),
                                   evaluated_by_name=names.get(ev.evaluated_by, ""))
                     for ev in reversed(stats.evaluations)],
        versions=[VersionOut(question_id=v.id, status=v.status.value) for v in versions],
        min_appearances=config.ANALYSIS_MIN_APPEARANCES,
        low_rate=config.ANALYSIS_LOW_RATE, high_rate=config.ANALYSIS_HIGH_RATE,
    )


@router.post("/evaluations", response_model=AnalysisRowOut, status_code=201)
def evaluate(data: EvaluationIn, session: Session = Depends(get_session), user: Account = Depends(manager_only)):
    note = data.note.strip()
    if not note:
        raise AppError("VALIDATION_ERROR", "Write a note: what was checked and what was decided", 422)
    stats = get_stats(session, data.code)
    if stats.status != NEED_EVALUATION:
        raise AppError("INVALID_STATUS_TRANSITION", "Only a question with status Need Evaluation can be evaluated", 409)
    session.add(QuestionEvaluation(
        question_code=stats.code, question_id=stats.question.id, evaluated_by=user.id,
        decision=data.decision, note=note,
        rate_at_evaluation=stats.cumulative_rate, appearances_at_evaluation=stats.times_appeared,
    ))
    session.commit()
    return row_out(get_stats(session, stats.code))
