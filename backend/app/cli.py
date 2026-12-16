"""Command line tools.

Usage (development):
    python -m backend.app.cli init-db
    python -m backend.app.cli create-manager
    python -m backend.app.cli backup

Usage (server PC, .exe):
    lms-server.exe init-db
    lms-server.exe create-manager
    lms-server.exe backup
"""

import argparse
import getpass
import sys

from sqlmodel import Session, select

from . import config
from .auth import hash_password
from .db import backup_database, engine, init_db
from .models import Account, Role

MIN_PASSWORD_LENGTH = config.MIN_PASSWORD_LENGTH


def create_manager(session: Session, id_number: str, name: str, password: str) -> Account:
    """Create an exam_manager account. Raises ValueError on invalid input."""
    id_number = id_number.strip()
    name = name.strip()
    if not id_number or not name:
        raise ValueError("ID number and name are required.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if session.exec(select(Account).where(Account.id_number == id_number)).first():
        raise ValueError(f"ID number '{id_number}' already exists.")

    account = Account(
        id_number=id_number,
        name=name,
        role=Role.exam_manager,
        password_hash=hash_password(password),
    )
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


def cmd_init_db() -> None:
    init_db()
    config.get_secret_key()
    print(f"Database ready: {config.DB_PATH}")


def cmd_create_manager() -> None:
    init_db()
    id_number = input("ID number: ")
    name = input("Name: ")
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        sys.exit("Error: passwords do not match.")

    with Session(engine) as session:
        try:
            account = create_manager(session, id_number, name, password)
        except ValueError as exc:
            sys.exit(f"Error: {exc}")
    print(f"Exam Manager '{account.name}' ({account.id_number}) created.")


def cmd_backup() -> None:
    init_db()
    print(f"Backup saved: {backup_database()}")


COMMANDS = {
    "init-db": cmd_init_db,
    "create-manager": cmd_create_manager,
    "backup": cmd_backup,
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="LMS Question Bank tools")
    parser.add_argument("command", choices=list(COMMANDS))
    args = parser.parse_args(argv)
    COMMANDS[args.command]()


if __name__ == "__main__":
    main()
