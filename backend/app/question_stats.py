"""Exam Analysis: success rate of every question code over all exam sessions.

Rules (AGENT.md "Exam Analysis"):
- Counted per question CODE: a new version of a question keeps the code, so its history continues.
- One appearance = one CLOSED exam session with the question and at least one submitted student.
- Rate of one appearance = correct / submitted students x 100 (a blank answer counts as wrong).
- Cumulative rate = the average of the rates of the appearances (every session weighs the same).
- Only appearances AFTER the last evaluation of the code count ("times appeared" starts again
  from 0); older appearances stay visible in the history.
- Need Evaluation: at least config.ANALYSIS_MIN_APPEARANCES counted appearances and a cumulative
  rate below ANALYSIS_LOW_RATE or above ANALYSIS_HIGH_RATE (exactly 50 / 90 is not marked).
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlmodel import Session, func, select

from . import config
from .models import (
    Account,
    Answer,
    ExamSession,
    ParticipantSession,
    Question,
    QuestionEvaluation,
    QuestionStatus,
    Result,
    SessionQuestion,
    SessionStatus,
)

NORMAL = "normal"
NEED_EVALUATION = "need_evaluation"


@dataclass
class Appearance:
    session_id: int
    title: str
    exam_number: str
    course_code: str
    date: datetime               # when the session was closed
    question_id: int             # the version that was in this session
    submitted: int
    correct: int
    counted: bool = True         # False = before the last evaluation

    @property
    def rate(self) -> float:
        return round(self.correct * 100 / self.submitted, 2)


@dataclass
class CodeStats:
    code: str
    question: Question           # the current version (approved if there is one)
    appearances: list[Appearance] = field(default_factory=list)       # oldest first
    evaluations: list[QuestionEvaluation] = field(default_factory=list)  # oldest first

    @property
    def counted(self) -> list[Appearance]:
        return [a for a in self.appearances if a.counted]

    @property
    def times_appeared(self) -> int:
        return len(self.counted)

    @property
    def cumulative_rate(self) -> float | None:
        rates = [a.rate for a in self.counted]
        return round(sum(rates) / len(rates), 2) if rates else None

    @property
    def last_appeared(self) -> datetime | None:
        return self.appearances[-1].date if self.appearances else None

    @property
    def last_evaluation(self) -> QuestionEvaluation | None:
        return self.evaluations[-1] if self.evaluations else None

    @property
    def status(self) -> str:
        rate = self.cumulative_rate
        if (self.times_appeared >= config.ANALYSIS_MIN_APPEARANCES and rate is not None
                and (rate < config.ANALYSIS_LOW_RATE or rate > config.ANALYSIS_HIGH_RATE)):
            return NEED_EVALUATION
        return NORMAL

    @property
    def highlight(self) -> str | None:
        """'low' (< 50%) or 'high' (> 90%): the row colour, also before the 3rd appearance."""
        rate = self.cumulative_rate
        if rate is None:
            return None
        if rate < config.ANALYSIS_LOW_RATE:
            return "low"
        if rate > config.ANALYSIS_HIGH_RATE:
            return "high"
        return None


def _current_versions(session: Session, codes: set[str]) -> dict[str, Question]:
    """Per code: the approved version, otherwise the newest one."""
    best: dict[str, Question] = {}
    for q in session.exec(select(Question).where(Question.code.in_(codes)).order_by(Question.id)).all():
        old = best.get(q.code)
        if old is None or old.status != QuestionStatus.approved or q.status == QuestionStatus.approved:
            best[q.code] = q
    return best


def collect_stats(session: Session, code: str | None = None) -> dict[str, CodeStats]:
    """Statistics of every question code that appeared in a closed session (or of one code)."""
    submitted_per_session = dict(session.exec(
        select(ParticipantSession.session_id, func.count())
        .join(Result, Result.participant_session_id == ParticipantSession.id)
        .group_by(ParticipantSession.session_id)
    ).all())

    correct_per_question = {
        (session_id, question_id): count
        for session_id, question_id, count in session.exec(
            select(ParticipantSession.session_id, Answer.question_id, func.count())
            .join(ParticipantSession, ParticipantSession.id == Answer.participant_session_id)
            .join(Result, Result.participant_session_id == ParticipantSession.id)
            .where(Answer.is_correct == True)  # noqa: E712
            .group_by(ParticipantSession.session_id, Answer.question_id)
        ).all()
    }

    query = (
        select(ExamSession, Question.id, Question.code)
        .join(SessionQuestion, SessionQuestion.session_id == ExamSession.id)
        .join(Question, Question.id == SessionQuestion.question_id)
        .where(ExamSession.status == SessionStatus.closed, Question.code.is_not(None))
        .order_by(ExamSession.closed_at, ExamSession.id)
    )
    if code is not None:
        query = query.where(Question.code == code)

    by_code: dict[str, list[Appearance]] = {}
    for exam, question_id, question_code in session.exec(query).all():
        submitted = submitted_per_session.get(exam.id, 0)
        if not submitted:
            continue
        by_code.setdefault(question_code, []).append(Appearance(
            session_id=exam.id, title=exam.title, exam_number=exam.exam_number, course_code=exam.course_code,
            date=exam.closed_at, question_id=question_id, submitted=submitted,
            correct=correct_per_question.get((exam.id, question_id), 0),
        ))
    if not by_code:
        return {}

    evaluations: dict[str, list[QuestionEvaluation]] = {}
    for ev in session.exec(select(QuestionEvaluation).where(QuestionEvaluation.question_code.in_(by_code))
                           .order_by(QuestionEvaluation.evaluated_at, QuestionEvaluation.id)).all():
        evaluations.setdefault(ev.question_code, []).append(ev)

    versions = _current_versions(session, set(by_code))
    result = {}
    for question_code, appearances in by_code.items():
        evs = evaluations.get(question_code, [])
        if evs:
            last = evs[-1].evaluated_at
            for a in appearances:
                a.counted = a.date > last
        result[question_code] = CodeStats(question_code, versions[question_code], appearances, evs)
    return result


def evaluator_names(session: Session, stats: CodeStats) -> dict[int, str]:
    ids = {ev.evaluated_by for ev in stats.evaluations}
    if not ids:
        return {}
    return {a.id: a.name for a in session.exec(select(Account).where(Account.id.in_(ids))).all()}
