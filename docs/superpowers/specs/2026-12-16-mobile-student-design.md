# Design — Student pages usable on phones (short)

Status: approved by the user on 2026-12-16 (scope: students only).

**Why:** students may open the app on a phone (hotspot / LAN). At 390 px the student header
overlaps (logo, menu, name, Logout on top of each other) and the exam page shows the question
navigator before the question.

**Below the `sm` breakpoint (640 px) only — desktop stays exactly as it is:**
- Student header in two rows: row 1 logo + name/ID + icon-only Logout; row 2 the menu
  (My Courses, My Exams).
- Exam page: question card first, then Previous/Next, then the navigator + Review & Submit;
  timer header stays sticky; less padding so the text is wider.
- Less padding on the preparation page, course cards and course page; login and finished pages
  checked.
- Staff pages are out of scope.

**Approaches:** (1) Tailwind responsive classes on the existing markup (chosen, no new files);
(2) separate mobile pages (rejected: duplicated logic); (3) a CSS framework change (rejected).
