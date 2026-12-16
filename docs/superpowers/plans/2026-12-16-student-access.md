# Student Access Switch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Exam Manager opens/closes student sign-in (Closed at every server start) and sees who is online.

**Architecture:** `backend/app/presence.py` holds the switch + last IP per account in memory; login checks the switch; `get_current_user` records the IP; new router `routers/server.py`; new page `manager/access.html` + header pill.

**Spec:** `docs/superpowers/specs/2026-12-16-student-access-design.md`

## Global Constraints
- Message exactly: "Student access is closed. Please wait for the Exam Manager." (403 `STUDENT_ACCESS_CLOSED`).
- No DB change. English UI. Test command: `.venv\Scripts\python -m pytest backend/tests -q`
- Tests: `conftest.py` opens student access for every test (existing tests log students in); new tests close it explicitly.

## Review Focus
1. Student in an exam when access is closed → keeps working (answers, submit).
2. Server restart → Closed again.
3. Examiner sign-in while Closed → allowed.

---

### Task 1: Backend
**Files:** create `backend/app/presence.py`, `backend/app/routers/server.py`; modify `backend/app/routers/auth.py`, `backend/app/auth.py`, `backend/app/main.py`, `backend/tests/conftest.py`; test `backend/tests/test_student_access.py`.

**Produces:**
- `presence.student_access_open: bool = False`, `presence.last_ip: dict[int, str]`, `presence.set_student_access(open: bool)`, `presence.remember_ip(account_id, ip)`.
- `GET /api/server/status` (Exam Manager) → `{student_access: "open"|"closed", addresses: [str], online: [{id, id_number, name, role, ip, last_seen_at, in_exam}]}`.
- `PUT /api/server/student-access {open: bool}` (Exam Manager) → same status.
- `main.lan_addresses()` moved/re-exported for reuse (`from .main import lan_addresses` would be circular → move to `presence.py`, keep `main.lan_addresses` name working for `test_deployment`).

- [ ] Tests: default closed after `presence.set_student_access(False)` → student login 403 with message; examiner + manager login OK while closed; open → student login OK; closing keeps a signed-in student working (`/auth/me` 200) and an exam in progress can still be answered; status lists online accounts with ip `testclient` and `in_exam`; only manager can read/change (403 examiner).
- [ ] Run → FAIL; implement; run → PASS; full suite; commit.

### Task 2: Frontend
**Files:** create `frontend/pages/manager/access.html`, `frontend/static/js/access.js`; modify `frontend/static/js/api.js` (menu item "Lab Access" after "Accounts", icon; header pill for exam_manager in `initPage`).
- [ ] Page: big switch card (state, Open/Close button with confirm when closing), client addresses, online table (ID, name, role badge, IP, last activity, "In exam" badge, Reset login), refresh every 15 s.
- [ ] `node --check`, rebuild CSS, browser check (closed → student refused with message on login page; open → student enters; online list shows them). Commit.

### Task 3: Docs (AGENT.md, PLAN.md, README first steps: "open Student access before students sign in"). Commit.
