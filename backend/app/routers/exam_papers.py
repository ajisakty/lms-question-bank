"""Exam paper PDF, Set A and Set B (Exam Manager only).

    GET /api/exam-sessions/{id}/paper/A   -> PDF
    GET /api/exam-sessions/{id}/paper/B   -> PDF

Backup for when the students cannot use the clients: the session's questions are printed and the
exam is done on paper. Both sets hold the same questions:
- Set A: grouped per ATA, then level, then code (the order of the session's question list);
- Set B: the same ATA order, questions shuffled inside each ATA. The shuffle is seeded with the
  session id, so exporting again always gives the same Set B (the printed papers stay valid).
"""

import random
from datetime import datetime
from enum import Enum

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from .. import config
from ..auth import require_role
from ..db import get_session
from ..errors import AppError
from ..exam_paper_pdf import PaperInfo, PaperQuestion, build_exam_paper
from ..models import Account, AtaChapter, ExamSession, Question, Role, SessionQuestion
from ..pdf_common import pdf_response, safe_filename
from .exam_sessions import get_exam_session

manager_only = require_role(Role.exam_manager)

router = APIRouter(prefix="/exam-sessions", tags=["exam papers"], dependencies=[Depends(manager_only)])


class PaperSet(str, Enum):
    A = "A"
    B = "B"


def session_questions_in_order(session: Session, exam: ExamSession) -> list[Question]:
    """Set A order: the same order as the session's question list (ATA, level, code)."""
    return session.exec(
        select(Question)
        .join(SessionQuestion, SessionQuestion.question_id == Question.id)
        .where(SessionQuestion.session_id == exam.id)
        .order_by(Question.ata_chapter, Question.level, Question.code)
    ).all()


def paper_order(questions: list[Question], paper_set: PaperSet, session_id: int) -> list[Question]:
    if paper_set == PaperSet.A:
        return list(questions)
    rng = random.Random(f"{session_id}-B")
    groups: dict[str, list[Question]] = {}
    for q in questions:  # dicts keep insertion order -> the ATA order of Set A
        groups.setdefault(q.ata_chapter, []).append(q)
    ordered = []
    for group in groups.values():
        group = list(group)
        rng.shuffle(group)
        ordered.extend(group)
    return ordered


@router.get("/{session_id}/paper/{paper_set}")
def export_paper(paper_set: PaperSet, session_id: int, session: Session = Depends(get_session),
                 user: Account = Depends(manager_only)):
    exam = get_exam_session(session, session_id)
    questions = session_questions_in_order(session, exam)
    if not questions:
        raise AppError("INVALID_STATUS_TRANSITION", "Generate the questions first", 409)

    ata_names = {a.code: a.name for a in session.exec(
        select(AtaChapter).where(AtaChapter.aircraft_type == exam.aircraft_type)).all()}
    info = PaperInfo(
        course_title=exam.title,
        exam_name=f"Examination {exam.exam_number}",
        course_code=exam.course_code,
        duration_minutes=exam.duration_seconds / 60,
        pass_mark=config.PASS_PERCENT,
        model=paper_set.value,
        prepared_by=user.name,
        organization=config.PAPER_ORGANIZATION,
        form_label=config.PAPER_FORM_LABEL,
        form_no=config.PAPER_FORM_NO,
        issue=config.PAPER_ISSUE,
        year=datetime.now().year,
        questions=[
            PaperQuestion(
                number=number,
                ata=q.ata_chapter,
                ata_title=ata_names.get(q.ata_chapter, ""),
                text=q.question_text,
                options=[q.options[key] for key in "ABCD"[:q.option_count] if key in q.options],
                image_path=config.STORAGE_DIR / q.image if q.image else None,
            )
            for number, q in enumerate(paper_order(questions, paper_set, exam.id), start=1)
        ],
    )
    filename = safe_filename(f"exam_{exam.course_code}_exam{exam.exam_number}_set_{paper_set.value}") + ".pdf"
    return pdf_response(build_exam_paper(info), filename)
