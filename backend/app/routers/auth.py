from fastapi import APIRouter, Depends, Request, Response
from sqlmodel import Session, SQLModel, select

from ..auth import get_current_user, verify_password
from ..db import get_session
from ..errors import AppError
from ..models import Account, Role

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

    request.session.clear()
    request.session["account_id"] = account.id
    return account


@router.post("/logout", status_code=204)
def logout(request: Request):
    request.session.clear()
    return Response(status_code=204)


@router.get("/me", response_model=CurrentUser)
def me(user: Account = Depends(get_current_user)):
    return user
