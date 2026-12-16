# Mobile Student Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** student pages readable and usable at 390 px; desktop unchanged.
**Spec:** `docs/superpowers/specs/2026-12-16-mobile-student-design.md`

## Global Constraints
- Only responsive Tailwind classes (`sm:` = 640 px and up keeps today's look). No JS logic changes except none needed.
- Verify with headless Chrome at 390×844 and 1440×900 (desktop screenshots must match the current layout).

### Task 1: Student header (exams, prepare, courses, course pages) — two rows below `sm`. Commit.
### Task 2: Exam page order + padding (exam.html), prepare/course/finished/login padding. Rebuild CSS, screenshots both sizes, backend suite still green. Commit.
