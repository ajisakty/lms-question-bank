# Examination Agreement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Students must tick an examination agreement (text in a popup) before Start; the server enforces and records it.

**Architecture:** New table `exam_agreement`; `POST /student/exams/{id}/start` accepts `{agreed}`; preparation data returns the agreement text; prepare page gets a checkbox + popup.

**Tech Stack:** FastAPI + SQLModel, vanilla JS + Tailwind, pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-exam-agreement-design.md`

## Global Constraints
- English in code/UI. No DB reset (new table only). Popup on the same page.
- Error: 422 `VALIDATION_ERROR` "Please agree to the Examination Agreement first".
- Test command: `.venv\Scripts\python -m pytest backend/tests -q`

## Review Focus
1. Student continues an exam already started (status in_progress) without the flag → allowed (no second agreement).
2. Re-login allowed by the Exam Manager on another PC → Start works without agreeing again.
3. Start pressed twice quickly after agreeing → only one `exam_agreement` row (unique), no 500.

---

### Task 1: Backend — agreement text, table, enforced Start

**Files:** Modify `backend/app/config.py`, `backend/app/models.py`, `backend/app/routers/student_exams.py`; Test `backend/tests/test_exam_taking.py`

**Interfaces — Produces:**
- `config.EXAM_AGREEMENT_TEXT: str`
- `ExamAgreement` (table `exam_agreement`): `id, participant_session_id: int FK participant_session (unique), agreed_at: datetime`
- `ExamPreparation` gains `agreement: str`, `agreed: bool` (True when a row exists)
- `POST /student/exams/{id}/start` body `StartIn {agreed: bool = False}` (body optional)

- [ ] Step 1: tests — `test_start_requires_agreement` (no body → 422 with the message; `{"agreed": true}` → 200; one `ExamAgreement` row; preparation shows `agreed: true` and non-empty `agreement`); `test_continue_needs_no_new_agreement` (start with agreement, then start again without body → 200); existing `start()` helper sends `{"agreed": True}`.
- [ ] Step 2: run → FAIL.
- [ ] Step 3: implement; the row is created only when status is `registered` and no row exists.
- [ ] Step 4: full suite → PASS. Commit.

### Task 2: Prepare page — checkbox + popup

**Files:** Modify `frontend/pages/student/prepare.html`, `frontend/static/js/student-prepare.js`

- [ ] Step 1: checkbox row above Start ("I have read and agree to the Examination Agreement." + "View agreement" button); hidden when `my_status == in_progress` or `agreed`.
- [ ] Step 2: popup (same style as `confirmDialog`): title "Examination Agreement", text with paragraphs, buttons "Close" and "I agree" (ticks the box, closes). Start enabled only when `can_start && (ticked || already agreed || in progress)`; POST sends `{agreed: true}`.
- [ ] Step 3: rebuild CSS, `node --check`, browser check (screenshots: unchecked/disabled, popup, checked/enabled; Start works). Commit.

### Task 3: Docs — AGENT.md (Phase 2 "Halaman persiapan"), PLAN.md API row. Commit.
