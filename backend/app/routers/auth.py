from fastapi import APIRouter, Depends, Request, Response
from sqlmodel import Session, SQLModel, select

import secrets

from .. import presence
from ..auth import end_login_session, get_current_user, get_login_session, login_expired, verify_password
from ..db import get_session
from ..errors import AppError
from ..models import Account, LoginSession, Role, utcnow

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(SQLModel):
    id_number: str
    password: str | None = None


class CurrentUser(SQLModel):
    id: int
    id_number: str
    name: str
    role: Role


@router.post("/login", response_model=CurrentUser)
def login(data: LoginRequest, request: Request, session: Session = Depends(get_session)):
    # Same message for every failure, so we never reveal which part was wrong.
    invalid = AppError("UNAUTHORIZED", "Invalid ID number or password", 401)

    account = session.exec(select(Account).where(Account.id_number == data.id_number.strip())).first()
    if account is None or not account.is_active:
        raise invalid
    if account.role == Role.exam_manager and not verify_password(data.password or "", account.password_hash):
        raise invalid
    # examiner / student: password is ignored
    if account.role == Role.student and not presence.student_access_open:
        raise AppError("STUDENT_ACCESS_CLOSED", "Student access is closed. Please wait for the Exam Manager.", 403)

    # This browser's previous login (same account again, or another user on a shared PC) ends.
    browser_token = request.session.get("login_token")
    if browser_token:
        previous = session.exec(select(LoginSession).where(LoginSession.token == browser_token)).first()
        if previous is not None:
            session.delete(previous)
            session.flush()

    # One login per account: refuse while it is active on another computer.
    existing = get_login_session(session, account.id)
    if existing is not None:
        if not login_expired(existing, utcnow()):
            raise AppError(
                "ALREADY_LOGGED_IN",
                "This account is already signed in on another computer. "
                "Log out there first, or ask the Exam Manager to reset the login.",
                409,
            )
        session.delete(existing)
        session.flush()

    token = secrets.token_hex(16)
    session.add(LoginSession(account_id=account.id, token=token))
    session.commit()
    request.session.clear()
    request.session["account_id"] = account.id
    request.session["login_token"] = token
    presence.remember_ip(account.id, request.client.host if request.client else None)
    return account


@router.post("/logout", status_code=204)
def logout(request: Request, session: Session = Depends(get_session)):
    token = request.session.get("login_token")
    if token:
        row = session.exec(select(LoginSession).where(LoginSession.token == token)).first()
        if row is not None:
            end_login_session(session, row.account_id)
            session.commit()
    request.session.clear()
    return Response(status_code=204)


@router.get("/me", response_model=CurrentUser)
def me(user: Account = Depends(get_current_user)):
    return user
