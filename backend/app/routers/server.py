"""Lab access (Exam Manager): open / close student sign-in, see who is online, and the audit log."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlmodel import Session, SQLModel, col, or_, select

from .. import presence
from ..audit import audit
from ..auth import login_expired, require_role
from ..db import get_session
from ..models import (
    Account,
    AuditAction,
    AuditLog,
    LoginSession,
    ParticipantSession,
    ParticipantStatus,
    Role,
    utcnow,
)

manager_only = require_role(Role.exam_manager)
router = APIRouter(prefix="/server", tags=["lab access"], dependencies=[Depends(manager_only)])


class OnlineOut(SQLModel):
    id: int
    id_number: str
    name: str
    role: Role
    ip: str | None
    last_seen_at: datetime
    in_exam: bool


class ServerStatus(SQLModel):
    student_access: str  # "open" | "closed"
    addresses: list[str]  # e.g. http://192.168.1.10
    online: list[OnlineOut]


class StudentAccessIn(SQLModel):
    open: bool


class AuditOut(SQLModel):
    id: int
    at: datetime
    action: AuditAction
    id_number: str | None  # the account it is about
    name: str | None       # its name, when that ID number exists
    by_name: str | None    # who did it (None = not signed in, e.g. a wrong sign-in)
    ip: str | None
    detail: str | None


def server_status(session: Session) -> ServerStatus:
    now = utcnow()
    working = set(session.exec(
        select(ParticipantSession.account_id).where(
            ParticipantSession.status == ParticipantStatus.in_progress, ParticipantSession.deadline_at > now)
    ).all())
    rows = session.exec(select(LoginSession, Account).join(Account, Account.id == LoginSession.account_id)).all()
    online = [
        OnlineOut(id=account.id, id_number=account.id_number, name=account.name, role=account.role,
                  ip=presence.last_ip.get(account.id), last_seen_at=login.last_seen_at, in_exam=account.id in working)
        for login, account in rows
        if not login_expired(login, now)
    ]
    online.sort(key=lambda o: (o.role != Role.exam_manager, o.role != Role.examiner, o.name))
    return ServerStatus(
        student_access="open" if presence.student_access_open else "closed",
        addresses=[presence.server_url(ip) for ip in presence.lan_addresses()],
        online=online,
    )


@router.get("/status", response_model=ServerStatus)
def get_status(session: Session = Depends(get_session)):
    return server_status(session)


@router.put("/student-access", response_model=ServerStatus)
def set_student_access(
    data: StudentAccessIn,
    request: Request,
    session: Session = Depends(get_session),
    user: Account = Depends(manager_only),
):
    """Closing only refuses NEW student sign-ins; students already signed in (e.g. in an exam) keep working."""
    if data.open != presence.student_access_open:
        action = AuditAction.student_access_open if data.open else AuditAction.student_access_close
        audit(session, action, request, by=user)
        session.commit()
    presence.set_student_access(data.open)
    return server_status(session)


@router.get("/audit-log", response_model=list[AuditOut])
def audit_log(
    search: str | None = None,
    action: AuditAction | None = None,
    limit: int = Query(200, ge=1, le=2000),
    session: Session = Depends(get_session),
):
    """Newest first. `search` matches the ID number or the computer (IP)."""
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action == action)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.where(or_(col(AuditLog.id_number).ilike(pattern), col(AuditLog.ip).ilike(pattern)))
    rows = session.exec(query.order_by(AuditLog.id.desc()).limit(limit)).all()

    ids = {r.account_id for r in rows if r.account_id}
    id_numbers = {r.id_number for r in rows if r.id_number}
    accounts = session.exec(select(Account).where(
        or_(col(Account.id).in_(ids), col(Account.id_number).in_(id_numbers)))).all() if rows else []
    name_by_id = {a.id: a.name for a in accounts}
    name_by_number = {a.id_number: a.name for a in accounts}
    return [
        AuditOut(id=r.id, at=r.at, action=r.action, id_number=r.id_number, name=name_by_number.get(r.id_number),
                 by_name=name_by_id.get(r.account_id), ip=r.ip, detail=r.detail)
        for r in rows
    ]
