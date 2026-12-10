"""All paths and constants used by the application."""

import os
import secrets
import sys
from pathlib import Path

# BASE_DIR   = folder that holds runtime data (storage/). Next to the .exe when frozen.
# BUNDLE_DIR = folder that holds bundled read-only files (frontend/).
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parents[2]
    BUNDLE_DIR = BASE_DIR

# LMS_STORAGE_DIR can override the storage location (used by tests).
STORAGE_DIR = Path(os.environ.get("LMS_STORAGE_DIR", BASE_DIR / "storage"))
DB_PATH = STORAGE_DIR / "lms.db"
SECRET_KEY_PATH = STORAGE_DIR / "secret.key"
IMAGE_DIR = STORAGE_DIR / "question_images"
BACKUP_DIR = STORAGE_DIR / "backups"

FRONTEND_DIR = BUNDLE_DIR / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
PAGES_DIR = FRONTEND_DIR / "pages"

HOST = "0.0.0.0"
PORT = 8000

MAX_IMAGE_BYTES = 3 * 1024 * 1024  # 3 MB
ALLOWED_IMAGE_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}  # Pillow format -> file extension

BACKUP_KEEP = 14
SESSION_COOKIE_NAME = "lms_session"


def ensure_storage_dirs() -> None:
    for folder in (STORAGE_DIR, IMAGE_DIR, BACKUP_DIR):
        folder.mkdir(parents=True, exist_ok=True)


def get_secret_key() -> str:
    """Read the session secret key, creating it on first use."""
    ensure_storage_dirs()
    if not SECRET_KEY_PATH.exists():
        SECRET_KEY_PATH.write_text(secrets.token_hex(32), encoding="utf-8")
    return SECRET_KEY_PATH.read_text(encoding="utf-8").strip()
