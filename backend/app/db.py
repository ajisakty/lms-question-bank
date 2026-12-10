"""SQLite connection, session helper and backup."""

import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from . import config

config.ensure_storage_dirs()

engine = create_engine(
    f"sqlite:///{config.DB_PATH}",
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def init_db() -> None:
    """Create all tables (safe to run many times)."""
    from . import models  # noqa: F401  (registers the tables)

    config.ensure_storage_dirs()
    SQLModel.metadata.create_all(engine)


def get_session():
    """FastAPI dependency: one database session per request."""
    with Session(engine) as session:
        yield session


def backup_database() -> Path:
    """Copy the database to storage/backups/lms_YYYYMMDD_HHMMSS.db and keep only the newest BACKUP_KEEP files.

    Uses SQLite's backup API, which is safe while the server is running
    (a normal file copy can produce a broken file).
    """
    config.ensure_storage_dirs()
    target = config.BACKUP_DIR / f"lms_{datetime.now():%Y%m%d_%H%M%S}.db"
    source = sqlite3.connect(config.DB_PATH)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    backups = sorted(config.BACKUP_DIR.glob("lms_*.db"))
    for old in backups[: -config.BACKUP_KEEP]:
        old.unlink()
    return target
