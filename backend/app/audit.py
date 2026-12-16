"""Write rows to the audit log (table audit_log, see models.AuditLog)."""

from fastapi import Request
from sqlmodel import Session

from .models import Account, AuditAction, AuditLog


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def audit(
    session: Session,
    action: AuditAction,
    request: Request,
    *,
    by: Account | None = None,
    id_number: str | None = None,
    detail: str | None = None,
) -> None:
    """Add one audit row. Does NOT commit (it is saved with the change it describes)."""
    session.add(AuditLog(
        action=action,
        account_id=by.id if by else None,
        id_number=id_number[:100] if id_number else None,  # typed at sign-in: keep it short
        ip=client_ip(request),
        detail=detail,
    ))
