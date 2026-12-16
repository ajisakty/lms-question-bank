"""Lab access (Exam Manager): open / close student sign-in and see who is online."""

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlmodel import Session, SQLModel, select

from .. import config, presence
from ..auth import login_expired, require_role
from ..db import get_session
from ..models import Account, LoginSession, ParticipantSession, ParticipantStatus, Role, utcnow

router = APIRouter(prefix="/server", tags=["lab access"], dependencies=[Depends(require_role(Role.exam_manager))])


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
    addresses: list[str]  # e.g. http://192.168.1.10:8000
    online: list[OnlineOut]


class StudentAccessIn(SQLModel):
    open: bool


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
        addresses=[f"http://{ip}:{config.PORT}" for ip in presence.lan_addresses()],
        online=online,
    )


@router.get("/status", response_model=ServerStatus)
def get_status(session: Session = Depends(get_session)):
    return server_status(session)


@router.put("/student-access", response_model=ServerStatus)
def set_student_access(data: StudentAccessIn, session: Session = Depends(get_session)):
    """Closing only refuses NEW student sign-ins; students already signed in (e.g. in an exam) keep working."""
    presence.set_student_access(data.open)
    return server_status(session)
