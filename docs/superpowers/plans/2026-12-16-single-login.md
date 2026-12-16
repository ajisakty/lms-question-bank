# One Login Session per Account Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One active login per account; a second login elsewhere is refused; sessions stay alive while a page is open.

**Architecture:** `login_session` table + token in the signed cookie; `get_current_user` validates and touches it; `api.js` pings `/auth/me` every 60 s; Exam Manager reset endpoints.

**Tech Stack:** FastAPI + SQLModel, vanilla JS, pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-single-login-design.md`

## Global Constraints
- `config.LOGIN_IDLE_SECONDS = 300`, `config.LOGIN_MAX_SECONDS = 86400`, `config.LOGIN_TOUCH_SECONDS = 30`; JS ping 60 000 ms.
- Messages exactly as in the spec. New table only (no DB reset).
- Test command: `.venv\Scripts\python -m pytest backend/tests -q`

## Review Focus
1. Student idle 20 minutes on the exam page with the page open → still logged in (pings keep it alive).
2. Same shared PC, user A logs in, then B without logout, then A again → all succeed.
3. Account deactivated while logged in → next request 401 (existing behaviour kept).

---

### Task 1: Backend
**Files:** `backend/app/config.py`, `backend/app/models.py` (`LoginSession`), `backend/app/auth.py`, `backend/app/routers/auth.py`, `backend/app/routers/accounts.py`, `backend/app/routers/exam_sessions.py`; tests `backend/tests/test_single_login.py` (+ adapt `test_exam_taking.py::test_device_lock_and_allow_relogin`).

**Produces:** `LoginSession(id, account_id unique FK, token, created_at, last_seen_at)`; `auth.end_login_session(session, account_id)`; `AccountOut.logged_in: bool`; `POST /accounts/{id}/reset-login` (Exam Manager, 204); allow-relogin also calls `end_login_session`.

- [ ] Tests: second browser refused (409 ALREADY_LOGGED_IN, message); same browser re-login ok; switch user in same browser then back ok; logout frees; idle > 5 min (set `last_seen_at` back) frees and old browser gets 401 "Your session has ended. Please log in again."; > 1 day frees; manager reset-login frees + old browser 401; `/accounts` shows `logged_in`; allow-relogin frees the student's login.
- [ ] Run → FAIL; implement; run → PASS; full suite; commit.

### Task 2: Frontend
**Files:** `frontend/static/js/api.js` (ping every 60 s after `initPage`; on 401 go to login — existing `api()` behaviour), `frontend/static/js/accounts.js` + `frontend/pages/manager/accounts.html` ("Signed in" badge + "Reset login" button), login page shows the 409 message (existing error display).
- [ ] Implement; `node --check`; rebuild CSS; browser check (second browser refused with message, Reset login frees it). Commit.

### Task 3: Docs (AGENT.md auth section, PLAN.md API rows). Commit.
