# Phase 3a — Courses, Learning Materials and Progress Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Exam Manager creates courses (training batches) per aircraft, enrols students, uploads materials per ATA chapter and links exam sessions; students open materials in the browser; the Exam Manager sees progress (materials opened + linked exam results).

**Architecture:** Five new SQLModel tables (no change to existing tables → no DB reset). Two new routers: `courses.py` (Exam Manager: courses, students, materials, linked sessions, progress) and `student_courses.py` (student: my courses, course page). Material files are stored under `storage/course_materials/` and served only through an authenticated endpoint that records the student's view. Four new pages in the existing Stitch/Tailwind style.

**Tech Stack:** FastAPI + SQLModel + SQLite, Starlette `FileResponse` (supports HTTP Range → video seeking), vanilla JS + Tailwind standalone CLI, pytest + TestClient.

**Spec:** `docs/superpowers/specs/2026-12-16-lms-courses-materials-design.md`

## Global Constraints

- English names everywhere in code, UI labels and messages (AGENT.md naming rule).
- Offline only: no CDN, no new Python/JS dependency. PDF/image/video are shown natively by the browser.
- Allowed material types: PDF, PNG, JPEG, WEBP, MP4 — checked by **file content**, not extension. Max **200 MB** per file.
- Files live in `storage/course_materials/{course_id}/{uuid}.{ext}`; never mounted as static files.
- Only students enrolled in an **active** course see it and its materials; archived courses vanish for students, data stays for the Exam Manager.
- Progress = material opened at least once (no reading time).
- Materials are never deleted, only deactivated (progress history stays). Files stay on disk.
- Course aircraft cannot change once the course has materials. Linked exam sessions must have the same aircraft. A session belongs to at most one course.
- Errors use the existing `AppError(code, message, status)` (`VALIDATION_ERROR` 422, `NOT_FOUND` 404, `FORBIDDEN` 403, `CONFLICT` 409).
- After changing Tailwind classes: `tools\tailwindcss.exe -c frontend\tailwind\tailwind.config.js -i frontend\tailwind\input.css -o frontend\static\css\app.css --minify`.
- Test command: `.venv\Scripts\python -m pytest backend/tests -q`

## Review Focus

1. **A student removed from a course (or the course archived) re-opens a bookmarked material URL** → must get 403, not the file. Test in Task 3.
2. **A file renamed to `.pdf` that is really an `.exe`/zip** → rejected with "Only PDF, PNG, JPEG, WEBP and MP4 files are allowed", nothing written to disk. Test in Task 3.
3. **Upload bigger than 200 MB** → 413 and the partial file is removed (no half files filling the server disk). Test in Task 3 (monkeypatch the limit small).
4. **Video seeking** → `Range: bytes=0-9` returns 206 with 10 bytes. Test in Task 3.
5. **A deactivated material** → hidden from students and its file returns 404 to them, but still counted nowhere in "n / total" (total = active materials only). Test in Task 4.

---

### Task 1: Data model and storage folder

**Files:**
- Modify: `backend/app/models.py` (new section "Phase 3a — Courses")
- Modify: `backend/app/config.py`
- Test: `backend/tests/test_setup.py`

**Interfaces:**
- Produces (models.py):
  - `class CourseStatus(str, Enum)`: `active`, `archived`
  - `Course` (table `course`): `id, aircraft_type: str (index), title: str, course_code: str, description: str | None, status: CourseStatus = active, created_by: int FK account, created_at`
  - `CourseStudent` (`course_student`, unique `(course_id, student_id)`): `id, course_id FK, student_id FK account, added_at`
  - `CourseMaterial` (`course_material`): `id, course_id FK (index), ata_chapter: str | None, title: str, file_path: str, original_name: str, content_type: str, size_bytes: int, sort_order: int = 0, is_active: bool = True, uploaded_by FK account, uploaded_at`
  - `MaterialView` (`material_view`, unique `(material_id, student_id)`): `id, material_id FK, student_id FK, first_opened_at, last_opened_at, open_count: int = 1`
  - `CourseExamSession` (`course_exam_session`, `session_id` unique): `id, course_id FK, session_id FK exam_session`
- Produces (config.py): `MATERIAL_DIR = STORAGE_DIR / "course_materials"`, `MAX_MATERIAL_BYTES = 200 * 1024 * 1024`, `ALLOWED_MATERIAL_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "mp4": "video/mp4"}`; `MATERIAL_DIR` added to `ensure_storage_dirs()`.

- [ ] **Step 1: Write the failing test** — extend the table-name assertion in `test_setup.py`:

```python
assert {"course", "course_student", "course_material", "material_view", "course_exam_session"} <= tables
```

- [ ] **Step 2:** Run `.venv\Scripts\python -m pytest backend/tests/test_setup.py -q` → FAIL (tables missing).
- [ ] **Step 3:** Add the models and config values above (datetimes with `sa_type=UTCDateTime`, `default_factory=utcnow`, like existing tables).
- [ ] **Step 4:** Run the same test → PASS; run the full suite → all pass.
- [ ] **Step 5: Commit** `git commit -m "Phase 3a: course, material and progress tables"`

### Task 2: Courses, students and linked sessions (Exam Manager API)

**Files:**
- Create: `backend/app/routers/courses.py` (router `prefix="/courses"`, all endpoints `require_role(Role.exam_manager)`)
- Modify: `backend/app/main.py` (`app.include_router(courses.router, prefix="/api")`, before the static mounts)
- Test: `backend/tests/test_courses.py`

**Interfaces:**
- Consumes: `require_active_master(session, AircraftType, code, "Aircraft type")` from `routers/master.py`; models from Task 1.
- Produces:
  - Schemas: `CourseInput {aircraft_type, title, course_code, description?}`, `CourseOut {id, aircraft_type, title, course_code, description, status, student_count, material_count, session_count, created_at}`, `StudentOut {id, id_number, name}`, `LinkedSessionOut {id, title, exam_number, status, aircraft_type}`
  - `get_course(session, course_id) -> Course` (404 "Course not found") — reused by Tasks 3–4.
  - Endpoints:
    - `GET /courses?status=` → `list[CourseOut]` (newest first)
    - `POST /courses` (201), `GET /courses/{id}`, `PUT /courses/{id}` (`CourseInput`; changing `aircraft_type` when active materials exist → 409 "The aircraft cannot change: the course already has materials")
    - `POST /courses/{id}/archive`, `POST /courses/{id}/activate` → `CourseOut`
    - `GET /courses/{id}/students` → `list[StudentOut]` by name; `POST /courses/{id}/students {account_ids: list[int]}` (skip already enrolled; non-student/inactive → 422 like `add_participants`); `DELETE /courses/{id}/students/{student_id}` (204)
    - `GET /courses/{id}/sessions` → `list[LinkedSessionOut]`; `POST /courses/{id}/sessions {session_id}` (different aircraft → 422 "The exam session is for another aircraft"; already linked to another course → 409); `DELETE /courses/{id}/sessions/{session_id}` (204)

- [ ] **Step 1: Write the failing tests** in `test_courses.py` (fixtures: `manager_client`, an `A330` and `B777` aircraft, two students, one A330 exam session created directly as `ExamSession(...)`):
  - `test_create_and_list_course` — POST returns 201 with `student_count == 0`, `status == "active"`; GET list contains it.
  - `test_course_requires_valid_aircraft_and_title` — unknown aircraft → 422; empty title → 422.
  - `test_examiner_and_student_cannot_manage_courses` — 403 for both on `GET /api/courses`.
  - `test_enrol_and_remove_students` — add `[s1, s2, s1]` → 2 students; an examiner id → 422; DELETE → 1 left.
  - `test_link_session_rules` — A330 session links (200, listed); B777 session → 422; same session on a second course → 409; unlink → 204.
  - `test_aircraft_locked_when_materials_exist` — insert a `CourseMaterial` row directly, PUT with `aircraft_type="B777"` → 409; PUT changing only the title → 200.
  - `test_archive_and_activate` — archive → `status == "archived"`, activate → `"active"`.
- [ ] **Step 2:** Run `pytest backend/tests/test_courses.py -q` → FAIL (404 routes).
- [ ] **Step 3:** Implement `routers/courses.py` and register it.
- [ ] **Step 4:** Run the test file → PASS; full suite → PASS.
- [ ] **Step 5: Commit** `git commit -m "Phase 3a: courses API (students, linked exam sessions)"`

### Task 3: Materials — upload, edit, secure file serving

**Files:**
- Create: `backend/app/routers/materials.py` (router `prefix=""`; upload/edit under `/courses/{id}/materials`, file under `/materials/{id}/file`)
- Modify: `backend/app/main.py` (include router)
- Test: `backend/tests/test_materials.py`

**Interfaces:**
- Consumes: `get_course` (Task 2), config values (Task 1).
- Produces:
  - `MaterialOut {id, course_id, ata_chapter, title, original_name, content_type, size_bytes, sort_order, is_active, uploaded_at, file_url}` where `file_url = f"/api/materials/{id}/file"`.
  - `detect_material_type(head: bytes) -> str | None` — returns a key of `ALLOWED_MATERIAL_TYPES` from the first 16 bytes: `%PDF-` → pdf, `\x89PNG\r\n\x1a\n` → png, `\xff\xd8\xff` → jpg, `RIFF....WEBP` → webp, bytes 4–8 `ftyp` → mp4.
  - `can_open_material(session, user, material) -> bool` — manager: always; student: material active AND course active AND enrolled; others: False. Reused by Task 4.
  - Endpoints (manager only unless noted):
    - `GET /courses/{id}/materials?include_inactive=true` → `list[MaterialOut]` ordered by `ata_chapter` (NULL first = "General"), `sort_order`, `id`
    - `POST /courses/{id}/materials` multipart: `file`, `title` (required), `ata_chapter` (optional; when given → `require_ata(session, course.aircraft_type, ata)`) → 201 `MaterialOut`; `sort_order` = max in that course + 1
    - `PUT /materials/{id} {title?, ata_chapter?, sort_order?, is_active?}` → `MaterialOut`
    - `GET /materials/{id}/file` (any logged-in user, checked with `can_open_material`; 403 "You are not enrolled in this course" / 404 when inactive for students) → `FileResponse(path, media_type=content_type, filename=original_name, content_disposition_type="inline")`; for a student also upsert `MaterialView` (first view creates, later views bump `open_count` + `last_opened_at`).
  - Upload writes in 1 MB chunks to the final path while counting bytes; type is checked on the first chunk before writing; over the limit → delete the partial file, 413 `FILE_TOO_LARGE` "File must be 200 MB or smaller".

- [ ] **Step 1: Write the failing tests** in `test_materials.py` (fixture: A330 with ATA 21 + 32, an active course with student S1 enrolled, student S2 not enrolled):
  - `test_upload_pdf_and_list` — upload `b"%PDF-1.4 test"` as `notes.pdf`, ata `21` → 201, `content_type == "application/pdf"`, file exists under `config.MATERIAL_DIR / str(course_id)`.
  - `test_upload_rejects_fake_file` — `b"MZ\x90\x00..."` named `fake.pdf` → 422 "Only PDF, PNG, JPEG, WEBP and MP4 files are allowed"; course folder has no new file.
  - `test_upload_too_large` — `monkeypatch.setattr(config, "MAX_MATERIAL_BYTES", 10)`, upload 20 bytes of PDF → 413; no file left.
  - `test_upload_ata_must_belong_to_course_aircraft` — ata `24` (not defined for A330) → 422.
  - `test_enrolled_student_opens_file_and_view_is_recorded` — S1 GET file twice → 200, body equals upload; one `MaterialView` row with `open_count == 2`.
  - `test_not_enrolled_or_removed_or_archived_gets_403` — S2 → 403; enrol then remove S1 → 403; S1 enrolled but course archived → 403.
  - `test_inactive_material_hidden_from_student` — PUT `is_active=false`; S1 file → 404; manager file → 200.
  - `test_range_request_for_video` — upload bytes `b"\x00\x00\x00\x18ftypmp42" + b"x"*100` as `clip.mp4`; GET with `Range: bytes=0-9` → 206, 10 bytes.
- [ ] **Step 2:** Run the file → FAIL.
- [ ] **Step 3:** Implement `routers/materials.py` and register it.
- [ ] **Step 4:** Run the file → PASS; full suite → PASS.
- [ ] **Step 5: Commit** `git commit -m "Phase 3a: course materials upload and secure file serving"`

### Task 4: Progress (manager) and My Courses (student) API

**Files:**
- Modify: `backend/app/routers/courses.py` (progress endpoint)
- Create: `backend/app/routers/student_courses.py` (router `prefix="/my-courses"`, `require_role(Role.student)`)
- Modify: `backend/app/main.py` (include router)
- Test: `backend/tests/test_course_progress.py`

**Interfaces:**
- Consumes: Tasks 1–3 (`get_course`, `MaterialOut`, models). Exam results: `ParticipantSession` + `Result` (models.py) for the course's linked sessions.
- Produces:
  - `GET /courses/{id}/progress` → `ProgressOut {materials: list[MaterialOut] (active only), sessions: list[LinkedSessionOut], students: list[StudentProgress]}` with `StudentProgress {id, id_number, name, opened_ids: list[int], opened_count: int, last_opened_at: datetime | None, exams: dict[int, ExamCell | None]}` and `ExamCell {score: int, passed: bool}` keyed by session id (None = no result yet).
  - `GET /my-courses` → `list[MyCourseOut {id, title, course_code, aircraft_type, material_count, opened_count}]` — active courses the student is enrolled in.
  - `GET /my-courses/{id}` → `MyCourseDetail {id, title, course_code, aircraft_type, description, groups: list[MaterialGroup], exams: list[LinkedSessionOut]}`; `MaterialGroup {ata_chapter: str | None, ata_name: str, materials: list[MyMaterial]}`; `MyMaterial = MaterialOut fields + opened: bool`. `ata_name` from `AtaChapter` of the course aircraft, `"General"` for None. Not enrolled / archived → 404 "Course not found".

- [ ] **Step 1: Write the failing tests** in `test_course_progress.py`:
  - `test_progress_counts_only_active_materials` — 3 materials, S1 opens 2, one of those then deactivated → S1 `opened_count == 1`, `len(materials) == 2`.
  - `test_progress_includes_linked_exam_results` — linked session with a `ParticipantSession` + `Result(score=80, passed=True)` for S1 → `exams[session_id] == {"score": 80, "passed": True}`; S2 → `None`.
  - `test_my_courses_lists_only_enrolled_active` — S1 sees course A (active) not course B (not enrolled) nor C (archived); counts `material_count`/`opened_count` correct.
  - `test_my_course_detail_groups_by_ata` — groups ordered `General`, `21`, `32`; `opened` true only for the opened material; archived course → 404.
  - `test_examiner_cannot_use_my_courses` — 403.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the endpoints.
- [ ] **Step 4:** Run → PASS; full suite → PASS.
- [ ] **Step 5: Commit** `git commit -m "Phase 3a: course progress and student My Courses API"`

### Task 5: Exam Manager pages — Courses list and Course detail

**Files:**
- Create: `frontend/pages/manager/courses.html`, `frontend/static/js/courses.js`
- Create: `frontend/pages/manager/course.html`, `frontend/static/js/course.js`
- Modify: `frontend/static/js/api.js` (`NAV_LINKS.exam_manager`: add `["Courses", "/manager/courses.html", "courses", ["/manager/course.html"]]` after "Exam Sessions"; add a `courses` icon (book) to the icon map)

**Interfaces:**
- Consumes: Task 2–4 endpoints; existing helpers `api`, `initPage("exam_manager")`, `fillMasterSelect`, `confirmDialog`, `showMessage`, `showErrorWithDetails`, `emptyRow`, `formatShortDate`, `sessionBadge`, `escapeHtml`, `getParam`.
- Page content (copy the header/sidebar markup and classes from `manager/exam-sessions.html`):
  - **courses.html**: title "Courses" + primary "New course" (inline card form: Aircraft select, Title, Course Code, Description) ; status segmented filter All/Active/Archived; table Title · Course Code · Aircraft · Students · Materials · Exams · Status badge · "Open" link to `course.html?id=`.
  - **course.html** (`?id=`), sections in this order:
    1. Header: title + status badge; buttons Archive/Activate (confirm dialog); editable Title / Course Code / Description + Save; aircraft shown read-only once materials exist.
    2. **Materials**: upload form (Title, ATA select = `fillMasterSelect(..., "ata-chapters", "General (no ATA)", true, {aircraft_type})`, file input `accept=".pdf,.png,.jpg,.jpeg,.webp,.mp4"`, client-side 200 MB check); list grouped by ATA with type badge (PDF/Image/Video), size, Open link (`file_url`, new tab), Up/Down (PUT `sort_order` swap), Deactivate/Activate.
    3. **Students**: same pattern as participants in `exam-session.js` (search box + checkbox list of active students from `GET /accounts?role=student` + "Add selected"; table with Remove).
    4. **Exam sessions**: select of sessions with the same aircraft not yet linked (`GET /exam-sessions`) + Link; table with title, status badge, Unlink.
    5. **Progress**: table — ID Number, Name, Materials `n / total` with a small bar, Last activity, one column per linked session (score + PASS/REMEDIAL badge, "—" when none); clicking a row expands per-material ticks.

- [ ] **Step 1:** Build `courses.html` + `courses.js`; rebuild CSS.
- [ ] **Step 2:** Build `course.html` + `course.js`; rebuild CSS.
- [ ] **Step 3: Browser check** (isolated server on port 8010 with a scratch `LMS_STORAGE_DIR`, headless Chrome screenshots): create a course, upload a PDF and an MP4, enrol 2 students, link a session; screenshots look like the other Stitch pages and have no console errors.
- [ ] **Step 4: Commit** `git commit -m "Phase 3a: Exam Manager course pages"`

### Task 6: Student pages — My Courses and course page

**Files:**
- Create: `frontend/pages/student/courses.html`, `frontend/static/js/student-courses.js`
- Create: `frontend/pages/student/course.html`, `frontend/static/js/student-course.js`
- Modify: `frontend/static/js/api.js` (`NAV_LINKS.student = [["My Courses", "/student/courses.html", null, ["/student/course.html"]], ["My Exams", "/student/exams.html"]]`; `homePageFor("student")` stays `/student/exams.html`)

**Interfaces:**
- Consumes: `GET /my-courses`, `GET /my-courses/{id}`; header markup from `student/exams.html`.
- Page content:
  - **courses.html**: cards — title, `course_code · aircraft`, progress bar + "n of m materials opened", "Open" button; empty state "You are not enrolled in any course yet."
  - **course.html** (`?id=`): title + description; per group a heading "ATA 21 — Air Conditioning" (or "General"); rows with type icon, title, size, a green tick + "Opened" when `opened`; clicking opens `file_url` in a new tab and marks the row opened locally; "Exams in this course" list with links to `/student/exams.html`.

- [ ] **Step 1:** Build both pages; rebuild CSS.
- [ ] **Step 2: Browser check** as student S1: course card shows `0 of 2`; open the PDF (new tab shows it); back on the page the tick shows and the card shows `1 of 2`; manager Progress shows `1 / 2` for S1.
- [ ] **Step 3: Commit** `git commit -m "Phase 3a: student My Courses pages"`

### Task 7: Docs and wrap-up

**Files:**
- Modify: `AGENT.md` (Phase 3a section: tables, rules from Global Constraints, roles), `PLAN.md` (API table for `/courses`, `/materials`, `/my-courses`; checklist "Fase 3a" ticked; folder list), `README.md` (first steps: create a course, upload materials, enrol students; backup note: `storage\course_materials\` must be copied too — backups do not include files)

- [ ] **Step 1:** Update the three documents.
- [ ] **Step 2:** Full test suite → all pass; `node --check` on every changed JS file → no output.
- [ ] **Step 3: Commit** `git commit -m "Phase 3a: docs"`
