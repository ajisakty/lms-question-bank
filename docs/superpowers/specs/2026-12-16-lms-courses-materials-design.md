# Design — Phase 3a: Courses, learning materials and progress

Status: approved by the user on 2026-12-16 (short design, agreed in conversation).

## Intent and why

The app now covers the question bank (phase 1) and exams (phase 2). The next step
toward a full offline LMS is letting students **study before the exam** inside the same
app: the Exam Manager publishes the training material of a training batch, students
open it in the browser on the LAN, and the Exam Manager sees who has opened what,
next to the exam results of that batch.

Success: for one batch (e.g. "A330 Category A+C, Batch 7") the Exam Manager can upload
the modules, enrol the students, link the exam session, and see one progress table;
students find everything under "My Courses" without installing anything.

## Goals

- **Course** (one training batch): created by the Exam Manager, bound to ONE aircraft
  type, with its own list of enrolled students.
- **Materials**: files uploaded by the Exam Manager into a course, grouped per ATA
  chapter of that aircraft; students open them in the browser (no download needed).
- **Student page "My Courses"** next to "My Exams": materials per ATA chapter with a
  tick on the ones already opened.
- **Progress**: per course, a table of students × materials opened, plus the results of
  the exam sessions linked to the course.

## Non-goals (this phase)

- Kiosk mode (PC client configuration) — a separate later phase.
- Instructor role, schedules/attendance, quizzes inside materials, discussions, SCORM.
- Measuring reading time or "finished reading" — progress = **opened at least once**.

## Anti-goals

- Anything that needs internet or a CDN (PDF viewer, video player): only what the
  browser does natively.
- Materials readable by people who are not enrolled (they must not be a public
  static folder like question images).
- Breaking existing exam flows: linking a session to a course is optional.

## Constraints (from AGENT.md / PLAN.md)

FastAPI + SQLModel + SQLite, vanilla JS + Tailwind (local build), English names in code,
no migration tool (new tables via `create_all`; a new column on an existing table
means resetting `storage/lms.db`), files stored under `storage/`, every list has an
empty state, destructive actions confirm.

## Approaches

1. **Course as a container (chosen).** Course → enrolled students + materials (per ATA)
   + linked exam sessions. Matches how training runs (a batch), and gives a natural
   place for progress. More tables than option 2.
2. **Global library per aircraft/ATA, no enrolment.** Simplest, but every student sees
   everything and progress cannot be shown per batch.
3. **Materials attached to exam sessions.** No new concept, but study material would
   only exist while an exam exists, and one batch often has several exams.

The user agreed to option 1.

## Design

### Data (new tables)

- `course`: id, aircraft_type, title, course_code (e.g. `JCT-0235207R`, same meaning as
  `exam_session.course_code`, not unique), description (optional), status
  `active` / `archived`, created_by, created_at.
- `course_student`: course_id, student_id (account, role student), added_at; unique pair.
- `course_material`: id, course_id, ata_chapter (must belong to the course aircraft;
  NULL = "General"), title, file path, original file name, content type, size, sort
  order, is_active, uploaded_by, uploaded_at.
- `material_view`: material_id, student_id, first_opened_at, last_opened_at,
  open_count; unique pair.
- `course_exam_session`: course_id, session_id (unique: a session belongs to at most
  one course). A link table instead of a new `exam_session.course_id` column, so the
  existing database does **not** need a reset (`create_all` only adds new tables).

### Files

- Allowed: **PDF, PNG, JPEG, WEBP, MP4** (checked by content, like question images;
  PDF by `%PDF` header, MP4 by `ftyp` box). Max **200 MB** per file (videos on LAN).
- Stored in `storage/course_materials/{course_id}/{uuid}.{ext}`, NOT exposed as static
  files: served by `GET /api/materials/{id}/file`, which checks that the user is the
  Exam Manager or an enrolled student of an **active** course, records the view for
  students, and streams the file with its content type (inline, Range requests so
  video seeking works).
- Removing a material = deactivate (keeps progress history); the file stays.

### Exam Manager screens

- **Courses** list (menu item): title, course code, aircraft, students, materials,
  status; "New course".
- **Course detail**: edit data / archive; **Students** (search + checkbox + add/remove,
  same pattern as exam participants); **Materials** grouped by ATA (upload with title +
  ATA, reorder up/down, deactivate); **Exam sessions** linked (choose from sessions of
  the same aircraft); **Progress** table: one row per student — materials opened
  `n / total`, last activity, and score/result per linked exam; click a student to see
  per-material ticks.

### Student screens

- Menu: **My Courses** + **My Exams**.
- My Courses: cards for active courses they are enrolled in (title, aircraft, progress
  bar `n / total opened`).
- Course page: materials grouped by ATA chapter, each with type icon, title and a tick
  when opened; clicking opens the file in a new tab (PDF/image/video shown natively by
  the browser). Linked exams are listed with a link to My Exams.

### Rules

- Only students enrolled in an **active** course can see it and its materials;
  archived courses disappear for students but keep all data for the Exam Manager.
- Course aircraft cannot change once it has materials (their ATA belongs to it).
- Linking an exam session to a course requires the same aircraft.

## Left to the builder (my calls, can be changed)

- Exact limits (200 MB, file types) and the "General" group for materials without ATA.
- UI details follow the existing Stitch style (cards, tables, badges, `confirmDialog`).
- Tests: pytest for every rule above (access control, file validation, progress
  counting, linking rules); browser check of the main flows.
