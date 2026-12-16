"""Password hashing + login helpers used by every protected endpoint.

Usage in a router:
    user: Account = Depends(get_current_user)                  # any logged-in user
    user: Account = Depends(require_role(Role.exam_manager))   # only exam managers
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import Depends, Request
from sqlmodel import Session, select

from . import config, presence
from .db import get_session
from .errors import AppError
from .models import Account, LoginSession, Role, utcnow

SESSION_ENDED = "Your session has ended. Please log in again."

PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """Return 'pbkdf2_sha256$<iterations>$<salt>$<hash>'."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        algorithm, iterations, salt, expected = password_hash.split("$")
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(digest.hex(), expected)


# ======================= Login sessions (one per account) =======================

def login_expired(row: LoginSession, now: datetime) -> bool:
    """Ended: no ping for LOGIN_IDLE_SECONDS (page closed) or older than LOGIN_MAX_SECONDS."""
    return (now - row.last_seen_at > timedelta(seconds=config.LOGIN_IDLE_SECONDS)
            or now - row.created_at > timedelta(seconds=config.LOGIN_MAX_SECONDS))


def get_login_session(session: Session, account_id: int) -> LoginSession | None:
    return session.exec(select(LoginSession).where(LoginSession.account_id == account_id)).first()


def end_login_session(session: Session, account_id: int) -> None:
    """End the account's login (logout, Reset login, Allow re-login). Does not commit."""
    row = get_login_session(session, account_id)
    if row is not None:
        session.delete(row)


def is_logged_in(session: Session, account_id: int) -> bool:
    row = get_login_session(session, account_id)
    return row is not None and not login_expired(row, utcnow())


def get_current_user(request: Request, session: Session = Depends(get_session)) -> Account:
    """Return the logged-in account, or raise 401.

    The account is read from the database on every request, so a deactivated
    account loses access immediately. The cookie token must match the account's
    login session, which is kept alive by every request (pages ping every 60 s).
    """
    account_id = request.session.get("account_id")
    account = session.get(Account, account_id) if account_id else None
    if account is None or not account.is_active:
        request.session.clear()
        raise AppError("UNAUTHORIZED", "Please log in", 401)

    row = get_login_session(session, account.id)
    now = utcnow()
    token = request.session.get("login_token")
    if row is None or not token or not hmac.compare_digest(row.token, token) or login_expired(row, now):
        request.session.clear()
        raise AppError("UNAUTHORIZED", SESSION_ENDED, 401)
    presence.remember_ip(account.id, request.client.host if request.client else None)
    if now - row.last_seen_at > timedelta(seconds=config.LOGIN_TOUCH_SECONDS):
        row.last_seen_at = now
        session.add(row)
        session.commit()
    return account


def require_role(*roles: Role):
    """Dependency factory: only allow the given roles, otherwise 403."""

    def checker(user: Account = Depends(get_current_user)) -> Account:
        if user.role not in roles:
            raise AppError("FORBIDDEN", "You do not have access to this feature", 403)
        return user

    return checker
