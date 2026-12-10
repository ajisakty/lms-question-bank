"""Password hashing + login helpers used by every protected endpoint.

Usage in a router:
    user: Account = Depends(get_current_user)                  # any logged-in user
    user: Account = Depends(require_role(Role.exam_manager))   # only exam managers
"""

import hashlib
import hmac
import secrets

from fastapi import Depends, Request
from sqlmodel import Session

from .db import get_session
from .errors import AppError
from .models import Account, Role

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


def get_current_user(request: Request, session: Session = Depends(get_session)) -> Account:
    """Return the logged-in account, or raise 401.

    The account is read from the database on every request, so a deactivated
    account loses access immediately.
    """
    account_id = request.session.get("account_id")
    account = session.get(Account, account_id) if account_id else None
    if account is None or not account.is_active:
        request.session.clear()
        raise AppError("UNAUTHORIZED", "Please log in", 401)
    return account


def require_role(*roles: Role):
    """Dependency factory: only allow the given roles, otherwise 403."""

    def checker(user: Account = Depends(get_current_user)) -> Account:
        if user.role not in roles:
            raise AppError("FORBIDDEN", "You do not have access to this feature", 403)
        return user

    return checker
