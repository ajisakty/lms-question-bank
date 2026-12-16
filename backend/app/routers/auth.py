from fastapi import APIRouter, Depends, Request, Response
from sqlmodel import Session, SQLModel, select

import secrets

from .. import config, login_limits, presence
from ..audit import audit, client_ip
from ..auth import end_login_session, get_current_user, get_login_session, login_expired, verify_password
from ..db import get_session
from ..errors import AppError
from ..models import Account, AuditAction, LoginSession, Role, utcnow

router = APIRouter(prefix="/auth", tags=["auth"])

# Roles that sign in with a password. Students sign in with their ID number only.
PASSWORD_ROLES = (Role.exam_manager, Role.examiner)


class LoginRequest(SQLModel):
    id_number: str
    password: str | None = None


class CurrentUser(SQLModel):
    id: int
    id_number: str
    name: str
    role: Role


def too_many_attempts(seconds: int) -> AppError:
    minutes = max(1, -(-seconds // 60))  # round up
    return AppError(
        "TOO_MANY_ATTEMPTS",
        f"Too many wrong sign-in attempts. Try again in {minutes} minute{'s' if minutes > 1 else ''}.",
        429,
    )


@router.post("/login", response_model=CurrentUser)
def login(data: LoginRequest, request: Request, session: Session = Depends(get_session)):
    ip = client_ip(request)
    id_number = data.id_number.strip()

    # Locked after too many wrong attempts: refused BEFORE the (slow) password check.
    wait = login_limits.seconds_locked(ip, id_number)
    if wait:
        raise too_many_attempts(wait)

    def refuse(error: AppError, action: AuditAction = AuditAction.login_refused, detail: str | None = None):
        audit(session, action, request, id_number=id_number, detail=detail or error.code)
        session.commit()
        raise error

    # Same message for every failure, so we never reveal which part was wrong.
    invalid = AppError("UNAUTHORIZED", "Invalid ID number or password", 401)

    account = session.exec(select(Account).where(Account.id_number == id_number)).first()
    password_ok = account is not None and (
        account.role not in PASSWORD_ROLES or verify_password(data.password or "", account.password_hash)
    )  # student: password is ignored. Examiner without a password yet: refused (the Exam Manager sets one)
    if account is None or not account.is_active or not password_ok:
        reason = ("unknown ID number" if account is None else "inactive account" if not account.is_active
                  else "no password set" if account.password_hash is None else "wrong password")
        if login_limits.record_failure(ip, id_number):
            audit(session, AuditAction.login_failed, request, id_number=id_number, detail=reason)
            refuse(invalid, AuditAction.login_locked,
                   f"{config.LOGIN_LOCK_SECONDS // 60} min lock after too many wrong attempts")
        refuse(invalid, AuditAction.login_failed, reason)

    login_limits.clear(ip, id_number)
    if account.role == Role.student and not presence.student_access_open:
        refuse(AppError("STUDENT_ACCESS_CLOSED", "Student access is closed. Please wait for the Exam Manager.", 403))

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
            session.rollback()  # keep the previous login of this browser: nothing changes
            refuse(AppError(
                "ALREADY_LOGGED_IN",
                "This account is already signed in on another computer. "
                "Log out there first, or ask the Exam Manager to reset the login.",
                409,
            ))
        session.delete(existing)
        session.flush()

    token = secrets.token_hex(16)
    session.add(LoginSession(account_id=account.id, token=token))
    audit(session, AuditAction.login, request, by=account, id_number=account.id_number)
    session.commit()
    request.session.clear()
    request.session["account_id"] = account.id
    request.session["login_token"] = token
    presence.remember_ip(account.id, ip)
    return account


@router.post("/logout", status_code=204)
def logout(request: Request, session: Session = Depends(get_session)):
    token = request.session.get("login_token")
    if token:
        row = session.exec(select(LoginSession).where(LoginSession.token == token)).first()
        if row is not None:
            account = session.get(Account, row.account_id)
            end_login_session(session, row.account_id)
            audit(session, AuditAction.logout, request, by=account, id_number=account.id_number if account else None)
            session.commit()
    request.session.clear()
    return Response(status_code=204)


@router.get("/me", response_model=CurrentUser)
def me(user: Account = Depends(get_current_user)):
    return user
