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
MATERIAL_DIR = STORAGE_DIR / "course_materials"  # course materials (served only through the API)

FRONTEND_DIR = BUNDLE_DIR / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
PAGES_DIR = FRONTEND_DIR / "pages"

HOST = "0.0.0.0"
PORT = 80  # the browser's default port: the address is just http://<server-ip>

MAX_IMAGE_BYTES = 3 * 1024 * 1024  # 3 MB
ALLOWED_IMAGE_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}  # Pillow format -> file extension

# Course materials (Phase 3a): type is detected from the file content, not the name.
MAX_MATERIAL_BYTES = 200 * 1024 * 1024  # 200 MB (videos on the LAN)
ALLOWED_MATERIAL_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "mp4": "video/mp4",
}

BACKUP_KEEP = 14
MIN_PASSWORD_LENGTH = 6  # Exam Manager and Examiner passwords
SESSION_COOKIE_NAME = "lms_session"

# One login session per account (see AGENT.md "Login"). Pages ping /api/auth/me every 60 s,
# so a session stays alive while a page is open; it ends LOGIN_IDLE_SECONDS after the last ping.
LOGIN_IDLE_SECONDS = 5 * 60
LOGIN_MAX_SECONDS = 24 * 60 * 60   # at most one day after login
LOGIN_TOUCH_SECONDS = 30           # write last_seen_at at most this often

# Wrong sign-in attempts (see login_limits.py). Counted per computer, so a student who types the
# Exam Manager's ID number on purpose cannot lock the Exam Manager out of the server PC.
LOGIN_MAX_FAILURES_PER_ACCOUNT = 5   # wrong attempts for one ID number from one computer...
LOGIN_MAX_FAILURES_PER_IP = 20       # ...or for any ID numbers from one computer
LOGIN_LOCK_SECONDS = 5 * 60          # within this time -> that computer must wait (max. this long)

# ---------- Exams (Phase 2) ----------
SECONDS_PER_QUESTION = 90  # 1.5 minutes per question
PASS_PERCENT = 75          # PASS when correct answers >= 75% of all questions

# Exam Analysis (see question_stats.py): a question gets "Need Evaluation" when it appeared at
# least ANALYSIS_MIN_APPEARANCES times since its last evaluation and its cumulative success rate
# is below ANALYSIS_LOW_RATE (too hard / unclear) or above ANALYSIS_HIGH_RATE (too easy / leaked).
# Exactly 50 or 90 is not marked.
ANALYSIS_MIN_APPEARANCES = 3
ANALYSIS_LOW_RATE = 50
ANALYSIS_HIGH_RATE = 90

# Exam paper PDF (Set A / Set B, for an exam on paper). Footer of every page; the year is the
# year of the export.
PAPER_ORGANIZATION = "GMF AA Learning Services"
PAPER_FORM_LABEL = "GMF Form No"
PAPER_FORM_NO = ""
PAPER_ISSUE = 1

# Shown to the student before pressing Start. Placeholders are filled automatically
# (see AGENT.md "Halaman persiapan").
EXAM_INSTRUCTIONS_TEMPLATE = """Written Examination Paper
{title}
EXAMINATION {exam_number}

Course Code: {course_code}

The time allowed is {duration}. There is no additional time allowance for reading the questions.

There are a maximum of 100 marks available; the pass mark is {pass_percent}%.

It comprises {question_count} questions which require you to select the letter ({letters}) which you judge to be the best answer. You must only give one answer for each question. Each question is worth {marks_per_question} marks.

Any trainee found during an examination to be cheating or in possession of material pertaining to the examination subject other than the examination papers and associated authorized documentation shall be disqualified from the training and may not take any training for at least 12 months after the date on the incident (Refer.to : TPM Sec.2.8)"""


# The student must agree to this before the first Start (shown in a popup on the preparation page).
# Paragraphs are separated by an empty line. Draft text — edit freely.
EXAM_AGREEMENT_TEXT = """EXAMINATION AGREEMENT

By starting this examination I agree that:

1. I will answer the questions myself, without help from any other person.

2. I will not bring, open or use any material, notes, books, phones or other devices during the examination. Course materials in this application are closed while my exam is in progress.

3. I will not leave my computer or move to another computer without permission from the Exam Manager.

4. The time runs continuously from the moment I press Start. When the time is up, my answers are submitted automatically.

5. My answers cannot be changed after they are submitted.

6. Any trainee found cheating or in possession of material pertaining to the examination subject shall be disqualified from the training and may not take any training for at least 12 months after the date of the incident (Refer to: TPM Sec.2.8)."""


def ensure_storage_dirs() -> None:
    for folder in (STORAGE_DIR, IMAGE_DIR, BACKUP_DIR, MATERIAL_DIR):
        folder.mkdir(parents=True, exist_ok=True)


def get_secret_key() -> str:
    """Read the session secret key, creating it on first use."""
    ensure_storage_dirs()
    if not SECRET_KEY_PATH.exists():
        SECRET_KEY_PATH.write_text(secrets.token_hex(32), encoding="utf-8")
    return SECRET_KEY_PATH.read_text(encoding="utf-8").strip()
