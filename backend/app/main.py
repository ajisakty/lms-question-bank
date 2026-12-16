"""FastAPI application entry point.

Run (development):
    uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload
"""

import logging
import socket
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config
from .db import backup_database, init_db
from .errors import register_error_handlers
from .routers import (
    accounts,
    auth,
    blueprints,
    courses,
    exam_results,
    exam_sessions,
    master,
    materials,
    question_excel,
    questions,
    student_courses,
    student_exams,
)

logger = logging.getLogger("lms")


def lan_addresses() -> list[str]:
    """IPv4 addresses of this PC on the local network (without 127.x.x.x)."""
    try:
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return sorted({ip for ip in addresses if not ip.startswith("127.")})


def print_startup_info(backup_file) -> None:
    lines = ["", "=" * 60, " LMS Question Bank is running", ""]
    addresses = lan_addresses()
    if addresses:
        lines.append(" Open this address in the browser on the client PCs:")
        lines += [f"   http://{ip}:{config.PORT}" for ip in addresses]
    else:
        lines.append(" No LAN address found. Check the network cable / settings.")
    lines += [f" On this PC: http://localhost:{config.PORT}", ""]
    lines.append(f" Database backup: {backup_file}" if backup_file else " WARNING: database backup failed!")
    lines += ["=" * 60, ""]
    print("\n".join(lines), flush=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        backup_file = backup_database()
    except Exception:
        logger.exception("Database backup failed")
        backup_file = None
    print_startup_info(backup_file)
    yield


app = FastAPI(title="LMS Question Bank", lifespan=lifespan)

register_error_handlers(app)

app.add_middleware(
    SessionMiddleware,
    secret_key=config.get_secret_key(),
    session_cookie=config.SESSION_COOKIE_NAME,
    same_site="lax",
    https_only=False,  # LAN only, plain HTTP
)

# ---------- API ----------
app.include_router(auth.router, prefix="/api")
app.include_router(accounts.router, prefix="/api")
app.include_router(master.router, prefix="/api")
# question_excel MUST come before questions: otherwise "/questions/export" is read as "/questions/{question_id}".
app.include_router(question_excel.router, prefix="/api")
app.include_router(questions.router, prefix="/api")
app.include_router(blueprints.router, prefix="/api")
app.include_router(exam_sessions.router, prefix="/api")
app.include_router(exam_results.router, prefix="/api")
app.include_router(student_exams.router, prefix="/api")
app.include_router(courses.router, prefix="/api")
app.include_router(materials.router, prefix="/api")
app.include_router(student_courses.router, prefix="/api")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/login.html")


# ---------- Static files ----------
class RevalidatedStaticFiles(StaticFiles):
    """Serves files with "Cache-Control: no-cache": the browser keeps its copy but
    asks the server every time (a cheap 304 via ETag on the LAN). Without it, browsers
    reuse old HTML/CSS/JS for hours after an update and show a broken mix of versions."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


# Only the image folder is exposed, NEVER the whole storage/ folder (it contains lms.db and secret.key).
config.ensure_storage_dirs()
app.mount("/static", RevalidatedStaticFiles(directory=config.STATIC_DIR), name="static")
app.mount("/media/question_images", StaticFiles(directory=config.IMAGE_DIR), name="media")
# HTML pages, e.g. /login.html, /manager/accounts.html. Must be mounted LAST.
app.mount("/", RevalidatedStaticFiles(directory=config.PAGES_DIR, html=True), name="pages")
