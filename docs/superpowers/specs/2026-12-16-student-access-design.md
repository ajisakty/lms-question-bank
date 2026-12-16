# Design — Student access switch + who is online (short)

Status: approved by the user on 2026-12-16 (ideas 1 + 4; "examiner tetap bisa masuk"; keep the
console window as it is).

**Why:** the Exam Manager often runs the server only to prepare questions or courses; today any
student on the LAN can then sign in. The Exam Manager wants to decide when students may enter,
and to see who is connected.

**Rules**
- **Student access**: `Closed` / `Open`, set by the Exam Manager. Kept in server memory, so it is
  **Closed every time the server starts** (safe default, nothing to forget).
- Closed → a student login is refused: 403 `STUDENT_ACCESS_CLOSED` "Student access is closed.
  Please wait for the Exam Manager." Examiners and Exam Managers can always sign in.
- Closing does **not** sign out students already signed in (an exam in progress never breaks);
  the Exam Manager can still use Reset login per student.
- **Who is online**: every signed-in account (from `login_session`, not expired) with role, the
  IP address of its computer (remembered in memory from its last request), last activity, and
  whether the student is in an exam now.
- New Exam Manager page **Lab Access** (menu): switch, the addresses for client PCs, the online
  table (refreshes every 15 s, Reset login button per row). Every Exam Manager page shows a small
  header pill "Students: Closed/Open" linking to it.

**Approaches:** (1) in-memory switch, students only (chosen: resets to Closed at start, no DB
change); (2) switch stored in the database (survives restarts — rejected: the user wants a safe
default and forgetting to close would leave it open); (3) access tied to open exam sessions only —
rejected, students also need access to study materials.

**My calls:** closing keeps existing student sessions; IP kept in memory (a new column on
`login_session` would need a DB reset); page name "Lab Access".
