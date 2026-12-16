# LMS Question Bank

Offline question bank for airline training (Phase 1: Examiner + Exam Manager).
Runs on **one server PC**; client PCs only need a browser on the same LAN.

- Project context & rules: [AGENT.md](AGENT.md)
- Roadmap & API: [PLAN.md](PLAN.md)

---

## A. Install on the server PC

No Python or internet needed on the server PC.

1. Copy the folder `dist\lms-server\` (from the developer PC) to the server PC, for example `C:\lms-server\`.
2. Open **Command Prompt** in that folder and run once:
   ```
   lms-server.exe init-db
   lms-server.exe create-manager
   ```
   `create-manager` asks for the Exam Manager's ID number, name and password (min. 6 characters).
3. Allow port 80 in Windows Firewall (Command Prompt **as Administrator**, once):
   ```
   netsh advfirewall firewall add rule name="LMS Question Bank" dir=in action=allow protocol=TCP localport=80 profile=any
   ```
4. Start the server: double-click `lms-server.exe`. Keep the window open.
   The window shows the address for the client PCs, for example `http://192.168.1.10`
   (port 80 = the browser's default, so no `:8000` to type). Give the server PC a **fixed IP**
   (Windows network settings → IP assignment: Manual, or a DHCP reservation in the router), so the
   address never changes and client PCs can keep it as a browser bookmark.
   Port 80 must be free: if another program uses it (IIS, XAMPP…), the server cannot start.
5. On a client PC, open that address in the browser.

To stop the server, close the window (or press `Ctrl+C`).

### First steps in the application
1. Log in as Exam Manager (ID number + password).
   Students cannot sign in until you open **Lab Access → Open student access** (it is closed again
   every time the server starts). Examiners can always sign in.
2. **Master Data**: add aircraft types, then the ATA chapters of each aircraft, then the ATA sub-chapters of each chapter (levels are fixed: 1 Easy, 2 Medium, 3 Hard).
3. **Accounts**: add the examiners (they log in with their ID number only).
   Examiners enter questions without a question code; the Exam Manager approves each question with the
   grammar checklist and types the question code in the Approve dialog.
4. Optional — migrate existing questions: **Excel → Download Import Template**, fill it, then **Import Excel** (as Exam Manager the questions are approved immediately).
5. Make an exam: **Exam Generator** → rules (or manual pick) → Generate → **Continue: participants & open**.
6. Learning materials: **Courses** → New course (one aircraft) → upload materials (PDF, image or MP4, max 200 MB)
   per ATA chapter → enrol students → link the exam session. Students find them under **My Courses**;
   the **Progress** table shows who opened what and their exam results.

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
1. Stop the server.
2. Replace `lms-server.exe` and the `_internal\` folder with the new ones. **Do not delete `storage\`.**
3. Start the server.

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
- Database structure changed during development? Delete `storage\lms.db` and run `init-db` again (no migration tool).

### Build the server .exe
```
build.bat
```
Result: `dist\lms-server\` — copy this whole folder to the server PC (see part A).
