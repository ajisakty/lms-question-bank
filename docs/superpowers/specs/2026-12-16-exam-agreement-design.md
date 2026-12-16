# Design — Examination agreement before Start (short)

Status: approved by the user on 2026-12-16 ("pakai draf saja, lanjutkan").

**Why:** a student must explicitly agree to the examination rules before an exam starts.

**What the student sees (preparation page, no new page):** under the instructions a checkbox
"I have read and agree to the Examination Agreement." with a "View agreement" link. The link
opens a popup with the agreement text and an "I agree" button (ticks the box). Start stays
disabled until the box is ticked. "Continue" (exam already started) needs no new agreement.

**Rules:** the agreement text lives in `config.EXAM_AGREEMENT_TEXT` (draft written by Claude,
English, editable). The server enforces it: the first Start without `{"agreed": true}` is
rejected (422 "Please agree to the Examination Agreement first"); the moment of agreement is
stored in a new table `exam_agreement` (participant_session_id unique, agreed_at) — a new table,
so no database reset.

**Approaches:** (1) client-only checkbox — rejected, can be bypassed and leaves no record;
(2) server-enforced + recorded (chosen); (3) a separate agreement page — rejected by the user
(popup only).

**Non-goals:** showing agreement times to the Exam Manager; per-session agreement texts.
