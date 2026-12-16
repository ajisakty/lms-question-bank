# Design — One login session per account (short)

Status: approved by the user on 2026-12-16 (choice: "active while the page is open").

**Why:** today an account can be signed in on several computers at once (the signed cookie
only stores the account id; the server keeps no session list). The user wants one session per
account: a login with the same account elsewhere is refused. It must never end a student's
session while they are thinking during an exam.

**Rules**
- Server-side table `login_session` (account_id unique, token, created_at, last_seen_at); the
  browser cookie holds the token. Every authenticated request checks the token.
- A session is **active** while its page is open: every page pings the server every 60 s
  (`GET /api/auth/me`). It ends when: Logout; no ping for **5 minutes** (page closed, PC off);
  **1 day** after login; the Exam Manager presses **Reset login** (Accounts) or **Allow
  re-login** (exam session, also unlocks the exam device lock).
- Login with an account whose session is active on **another browser** → 409
  `ALREADY_LOGGED_IN` "This account is already signed in on another computer. Log out there
  first, or ask the Exam Manager to reset the login."
- Same browser: re-login is allowed; logging in as a different account in the same browser ends
  the previous account's session (shared PC). Extra tabs share the session.
- An ended session gets 401 "Your session has ended. Please log in again." on its next request.
- Applies to all roles. The exam device lock stays as it is.

**Approaches:** (1) reject while active + heartbeat + manager reset (chosen); (2) fixed 1-day
lock — rejected by the user after seeing the lock-out risk; (3) new login kicks the old one —
not what the user asked ("tolak").

**My calls:** 5-minute idle window (not 3, to survive short network hiccups), 60 s ping,
`last_seen_at` written at most every 30 s per session, "Allow re-login" also resets the login.
