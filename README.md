# LMS Question Bank

Offline question bank for airline training (Phase 1: Examiner + Exam Manager).
Runs on **one server PC**; client PCs only need a browser on the same LAN.

- Project context & rules: [AGENT.md](AGENT.md)
- Roadmap & API: [PLAN.md](PLAN.md)

---

## A. Install on the server PC

No Python or internet needed on the server PC. You only need the folder `dist\lms-server\`
(made on the developer PC with `build.bat`, see part B). It contains `lms-server.exe` and `_internal\`.

**Short version (first install):**

| Step | What to do | How often |
|---|---|---|
| 1 | Copy `dist\lms-server\` to the server PC, e.g. `C:\lms-server\` | once |
| 2 | `lms-server.exe create-manager` → first Exam Manager account | once |
| 3 | Firewall rule for port 80 (lab network only) | once |
| 4 | Fixed IP for the server PC | once |
| 5 | Double-click `lms-server.exe` → open the shown address on the client PCs | every day |

Updating an existing server? See [Update to a new version](#update-to-a-new-version) instead.

### Step by step
1. Copy the whole folder `dist\lms-server\` (from the developer PC, e.g. with a USB drive) to the
   server PC, for example to `C:\lms-server\`. Keep `lms-server.exe` and `_internal\` together.
2. Create the first Exam Manager account. Open the folder in Explorer, type `cmd` in the address bar
   and press Enter (a Command Prompt opens in that folder), then run:
   ```
   lms-server.exe create-manager
   ```
   It asks for the Exam Manager's ID number, name and password (min. 6 characters). The database and
   the `storage\` folder are created automatically. (`lms-server.exe init-db` only creates the empty
   database and shows where it is; you do not need it.)
3. Allow port 80 in Windows Firewall **for the lab network only** (Command Prompt **as Administrator**, once):
   ```
   netsh advfirewall firewall add rule name="LMS Question Bank" dir=in action=allow protocol=TCP localport=80 profile=any remoteip=192.168.1.0/24
   ```
   Replace `192.168.1.0/24` with **your lab network**: take the server PC's fixed IP (step 4), keep the
   first three numbers and end with `.0/24` (server `10.10.5.20` → `10.10.5.0/24`). This works when the
   subnet mask is `255.255.255.0` (the usual one); otherwise ask whoever set up the network.
   - `remoteip` = only computers of the lab network can open the application. If the server PC is also
     connected to another network (Wi-Fi, office network), computers there are blocked.
   - `profile=any` is on purpose: Windows usually calls a cable network without internet an
     "Unidentified network" (Public profile). With `profile=private` the client PCs would be blocked.
   - Made the rule before, without `remoteip`? Change it:
     `netsh advfirewall firewall set rule name="LMS Question Bank" new remoteip=192.168.1.0/24`
   - Check: `netsh advfirewall firewall show rule name="LMS Question Bank"` → `RemoteIP: 192.168.1.0/24`.
   - If Windows ever shows *"Windows Defender Firewall has blocked some features of this app"* for
     `lms-server.exe`, press **Cancel**: "Allow access" makes an extra rule for ALL computers. Already
     pressed it? Open `wf.msc` → Inbound Rules and delete the rules named `lms-server`.
   - Safest of all: do not connect the server PC to any other network while it runs the application.
4. Start the server: double-click `lms-server.exe`. Keep the window open (minimise it, do not close it).
   The window shows the address for the client PCs, for example `http://192.168.1.10`
   (port 80 = the browser's default, so no `:8000` to type). Give the server PC a **fixed IP**
   (Windows network settings → IP assignment: Manual, or a DHCP reservation in the router), so the
   address never changes and client PCs can keep it as a browser bookmark.
   Port 80 must be free: if another program uses it (IIS, XAMPP…), the server cannot start.
5. On a client PC, open that address in the browser and save it as a bookmark.

To stop the server, close the window (or press `Ctrl+C`). Every day after that: double-click
`lms-server.exe`, nothing else.

**Problems at start:**
- The window closes at once / *"address already in use"*: another program uses port 80 (IIS, XAMPP,
  Skype…). Stop that program and start `lms-server.exe` again.
- Client PCs cannot open the address: check the firewall rule (step 3), that the client is on the
  same lab network, and that you typed the address shown in the server window.
- The server PC itself works with `http://localhost`, but clients do not: almost always the firewall.

### First steps in the application
1. Log in as Exam Manager (ID number + password).
   Students cannot sign in until you open **Lab Access → Open student access** (it is closed again
   every time the server starts). Examiners can always sign in.
2. **Master Data**: add aircraft types, then the ATA chapters of each aircraft, then the ATA sub-chapters of each chapter (levels are fixed: 1 Easy, 2 Medium, 3 Hard).
3. **Accounts**: add the examiners with a password (min. 6 characters) and give it to them in person.
   Examiners log in with ID number + password; students with their ID number only.
   Forgotten password: **Accounts → Reset password** (this also signs the examiner out).
   Examiners enter questions without a question code; the Exam Manager approves each question with the
   grammar checklist and types the question code in the Approve dialog.
4. Optional — migrate existing questions: **Excel → Download Import Template**, fill it, then **Import Excel** (as Exam Manager the questions are approved immediately).
5. Make an exam: **Exam Generator** → rules (or manual pick) → Generate → **Continue: participants & open**.
6. Learning materials: **Courses** → New course (one aircraft) → upload materials (PDF, image or MP4, max 200 MB)
   per ATA chapter → enrol students → link the exam session. Students find them under **My Courses**;
   the **Progress** table shows who opened what and their exam results.
7. **Exam on paper** (clients cannot be used): open the exam session → **Export PDF Set A** and
   **Export PDF Set B**. Both sets hold the same questions; Set B is shuffled inside each ATA and is
   the same every time you export it, so papers printed earlier stay valid.
8. **Proof of a student's answers**: in the exam session, press **Answers** next to a submitted
   student (numbers as the student saw them) → **Download PDF**, or **Export All Answer Sheets (PDF)**
   for every submitted student in one file.
9. **Exam Analysis** (menu): success rate of every question over all closed sessions. A question that
   appeared at least 3 times with fewer than 50% or more than 90% correct gets **Need Evaluation**:
   open it, check it (too hard / unclear, or too easy / leaked), choose *Keep* or *Revise* and write a
   note. After that its count starts again from 0; the history stays visible.

### Security: sign-in limit and activity log
- A computer that types a wrong password **5 times for one ID number** (or **20 wrong sign-ins in total**)
  must wait **5 minutes** (*"Too many wrong sign-in attempts. Try again in … minutes."*). Only that
  computer waits: the Exam Manager can still sign in on the server PC. Restarting the server clears every lock.
- **Lab Access → Activity log** shows sign-ins (also wrong and refused ones), sign-outs, Reset login,
  Allow re-login, passwords set and student access opened/closed, with time and computer (IP).
  Search by ID number or IP, e.g. after a suspected cheating. The log is kept in the database (`audit_log`).

### Data & backup
All data is in the `storage\` folder next to `lms-server.exe`:

| Path | Content |
|---|---|
| `storage\lms.db` | database |
| `storage\question_images\` | question images |
| `storage\course_materials\` | course materials (PDF, images, videos) |
| `storage\backups\` | automatic database backups |
| `storage\secret.key` | login session key — do not share |

- A database backup is made **every time the server starts**; the newest 14 are kept.
- Manual backup at any time: `lms-server.exe backup`
- For safety, also copy the whole `storage\` folder to a USB drive regularly (backups do not include images or course materials).

### Restore a backup
1. Stop the server.
2. In `storage\`, delete `lms.db`, `lms.db-wal` and `lms.db-shm`.
3. Copy the chosen file from `storage\backups\` to `storage\` and rename it to `lms.db`.
4. Start the server again.

### Update to a new version
1. Stop the server (close its window).
2. Optional but wise: copy the whole `storage\` folder to a USB drive first.
3. Replace `lms-server.exe` and the `_internal\` folder with the new ones (delete the old `_internal\`
   first, then copy the new one). **Do not delete `storage\`.**
4. Start the server. New tables (e.g. for Exam Analysis) are added automatically; existing data stays.
   No `create-manager` or `init-db` needed: the existing accounts keep working.

> **Updating from a version where examiners had no password:** existing examiners cannot sign in
> until the Exam Manager opens **Accounts** and presses **Set password** on each of them
> (they show a "No password" badge).

---

## B. Development (developer PC)

Requirements: Python 3.15, Git. Tailwind CLI v3.4.x saved as `tools\tailwindcss.exe`
(download `tailwindcss-windows-x64.exe` from the tailwindlabs/tailwindcss GitHub releases).

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python -m backend.app.cli init-db
python -m backend.app.cli create-manager
uvicorn backend.app.main:app --host 0.0.0.0 --port 80 --reload
```

- App: http://localhost · API docs: http://localhost/docs
- Tests: `pytest backend/tests`
- After changing Tailwind classes in HTML/JS, rebuild the CSS:
  ```
  tools\tailwindcss.exe -c frontend\tailwind\tailwind.config.js -i frontend\tailwind\input.css -o frontend\static\css\app.css --minify
  ```
- New library: **reportlab** (PDF). After pulling this version run `pip install -r requirements.txt`
  again before `build.bat`, otherwise the .exe cannot make PDFs. The PDF font (Carlito) is in
  `frontend\static\fonts` and is bundled automatically.
- Database structure changed during development? Delete `storage\lms.db` and run `init-db` again (no migration tool).

### Build the server .exe
```
build.bat
```
Result: `dist\lms-server\` — copy this whole folder to the server PC (see part A).
