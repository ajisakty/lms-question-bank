# PLAN.md — Roadmap Pengembangan

> Baca `AGENT.md` dulu (konteks, tabel database, aturan bisnis).
> Semua nama di kode (tabel, field, endpoint, enum, label UI) pakai **Bahasa Inggris**.

## Cara Kerja

1. Kerjakan checklist **berurutan**, satu item per satu item.
2. Setiap selesai 1 item: jalankan aplikasi, cek manual di browser / `/docs`, jalankan `pytest`.
3. Kalau lulus, centang `[x]`. Kalau ada yang tidak jelas, **tanya user**, jangan menebak.
4. Prinsip: **pilih cara paling sederhana yang berfungsi.** Jangan tambah library, layer, atau fitur yang tidak diminta.

**Fase 1, 2, 2.5 dan integrasi UI Google Stitch selesai.** Berikutnya: uji coba di LAN.

---

## Persiapan

- Python **3.15** (semua library di bawah sudah dicek tersedia untuk 3.15)
- Tailwind Standalone CLI **v3.4.x** (bukan v4, karena v4 tidak memakai `tailwind.config.js`)
- Buat virtual environment: `python -m venv .venv` lalu `.venv\Scripts\activate` dan `pip install -r requirements.txt`
- `requirements.txt`:
  ```
  fastapi
  uvicorn
  sqlmodel
  python-multipart   # untuk upload file
  itsdangerous       # untuk session cookie
  pillow             # cek file gambar
  pytest
  httpx              # dibutuhkan TestClient
  pyinstaller
  ```
- Menjalankan saat development:
  ```
  python -m backend.app.cli init-db
  python -m backend.app.cli create-manager
  uvicorn backend.app.main:app --host 0.0.0.0 --port 80 --reload
  ```
- Database dibuat dengan `SQLModel.metadata.create_all()`. Tidak pakai migration tool. Kalau struktur tabel berubah saat development, hapus `storage/lms.db` lalu `init-db` ulang.

## Struktur Folder

```
lms-question-bank/
├── backend/
│   ├── app/
│   │   ├── main.py        # buat app, daftarkan router, middleware, static files
│   │   ├── config.py      # semua path & konstanta
│   │   ├── db.py          # koneksi SQLite + get_session()
│   │   ├── models.py      # semua tabel SQLModel
│   │   ├── auth.py        # hash password, get_current_user(), require_role()
│   │   ├── errors.py      # AppError + format error
│   │   ├── cli.py         # init-db, create-manager, backup
│   │   └── routers/
│   │       ├── auth.py
│   │       ├── accounts.py
│   │       ├── master.py
│   │       └── questions.py
│   └── tests/
├── frontend/
│   ├── pages/             # file HTML
│   ├── static/
│   │   ├── css/app.css    # hasil build Tailwind
│   │   ├── js/            # api.js + 1 file JS per halaman
│   │   └── fonts/, icons/
│   └── tailwind/input.css, tailwind.config.js
├── tools/tailwindcss.exe  # tidak di-commit
└── storage/               # data runtime, tidak di-commit
    ├── lms.db
    ├── secret.key
    ├── question_images/{question_id}/{uuid}.{ext}
    └── backups/
```

Catatan:
- Kalau file mulai terlalu panjang (> ~400 baris), boleh dipecah. Selain itu, jangan buat folder/file tambahan.
- Saat jalan sebagai `.exe`, folder `storage/` ada **di samping file `.exe`**. Cara cek di `config.py`:
  ```python
  if getattr(sys, "frozen", False):
      BASE_DIR = Path(sys.executable).parent
  else:
      BASE_DIR = Path(__file__).resolve().parents[2]
  ```

## Frontend (offline)

- **Tidak boleh pakai CDN** (Tailwind CDN, Google Fonts, dll). Semua file diambil dari `/static/...`.
- Build CSS di PC developer saja (PC client tidak perlu apa-apa):
  ```
  tools\tailwindcss.exe -c frontend\tailwind\tailwind.config.js -i frontend\tailwind\input.css -o frontend\static\css\app.css --minify
  ```
  Ulangi build setiap menambah class Tailwind baru, lalu commit `app.css`.
- Ambil nilai input form dengan `form.elements.nama_field` atau `document.getElementById(...)`, **jangan** `form.nama_field` — `form.name` dan `form.title` adalah properti bawaan `<form>`, bukan input.
- `api.js` berisi 1 fungsi `api(method, url, body)` untuk semua `fetch`:
  - kalau respons `401` → pindah ke halaman login
  - kalau error lain → tampilkan `message` dari respons
- Daftar halaman:

| Halaman | Untuk |
|---|---|
| `login.html` | semua |
| `question-bank.html` | dashboard + daftar soal (kartu) + modal tambah/edit/duplikat/versi baru. Examiner: soal sendiri, Exam Manager: semua soal (review) |
| `question-detail.html` | detail + gambar + riwayat + tombol aksi sesuai role |
| `excel.html` | template, import, export soal |
| `manager/generator.html` | Exam Generator: rule builder + stok live / pilih manual, preview, Reshuffle/Pick |
| `manager/exam-sessions.html`, `manager/exam-session.html` | daftar sesi, peserta, open/close, hasil |
| `manager/blueprints.html` | kelola blueprint (aturan tersimpan) |
| `manager/accounts.html`, `manager/master-data.html` | akun (examiner/student), master data aircraft & ATA |
| `student/exams.html`, `prepare.html`, `exam.html`, `finished.html` | alur ujian student |

### Prioritas saat ini: API dulu, UI seadanya
UI final akan dibuat user dengan **Google Stitch**. Sampai itu siap:
- Fokus utama: **semua endpoint API selesai + test lulus**.
- Halaman HTML cukup **sederhana & fungsional** (form + tabel polos) — hanya untuk mencoba API. Jangan habiskan waktu untuk tampilan.
- Logika JS tetap dipisah per halaman di `static/js/`, supaya nanti bisa dipakai ulang di HTML hasil Stitch.

### Langkah integrasi HTML dari Google Stitch (dikerjakan nanti)
Hasil export Stitch **tidak bisa langsung dipakai offline**. Untuk setiap file dari Stitch:
1. **Hapus** `<script src="https://cdn.tailwindcss.com...">` dan blok `<script>tailwind.config = {...}</script>`. Pindahkan isi `theme` dari blok itu ke `frontend/tailwind/tailwind.config.js`.
2. Kalau URL CDN memuat `?plugins=forms,container-queries`, aktifkan plugin yang sama di `tailwind.config.js` (`require("@tailwindcss/forms")`, dst. — sudah tersedia di Standalone CLI).
3. **Hapus** `<link>` Google Fonts & Material Symbols. Download file font `.woff2`-nya ke `static/fonts/`, lalu daftarkan dengan `@font-face` di `input.css`.
4. Ganti gambar dari `lh3.googleusercontent.com` / URL luar dengan file lokal atau hapus.
5. Tambahkan `<link rel="stylesheet" href="/static/css/app.css">` + `<script src="/static/js/api.js">` + JS halaman.
6. Ganti data contoh (dummy) dengan elemen ber-`id` yang diisi oleh JS lewat `api()`. Samakan `id` dengan yang dipakai di JS halaman lama, atau sesuaikan JS-nya.
7. Simpan di `frontend/pages/` dengan nama file yang sama (lihat tabel halaman di atas), lalu build ulang CSS.
8. Cek: buka DevTools → tab Network, pastikan **tidak ada** request ke domain luar.

---

## API (wajib diikuti)

Base URL: `http://<server-ip>/api` (port 80) · format JSON.
Semua endpoint **wajib login**, kecuali `POST /auth/login`.

### Auth
| Method | Endpoint | Body | Hasil |
|---|---|---|---|
| POST | `/auth/login` | `{ id_number, password }` | `{ id, id_number, name, role }` + cookie sesi. 409 `ALREADY_LOGGED_IN` kalau akun aktif di komputer lain |
| POST | `/auth/logout` | — | 204 |
| GET | `/auth/me` | — | user yang sedang login |

- Form login: kolom **ID Number** + kolom **Password** (keterangan: "Exam Manager and Examiners").
- `exam_manager` & `examiner` → password wajib & harus cocok (examiner tanpa password → 401 sampai Exam Manager mengisinya). `student` → password diabaikan.
- ID tidak ada / akun nonaktif / password salah → 401, pesan: `Invalid ID number or password`.
- Terlalu banyak salah dari satu komputer (5× untuk satu ID / 20× total dalam 5 menit) → 429 `TOO_MANY_ATTEMPTS`. Setiap login (berhasil/salah/ditolak) dan logout dicatat di `audit_log`.
- Sesi: `SessionMiddleware` dari Starlette, isi `request.session["account_id"]`.

### Accounts (Exam Manager)
| Method | Endpoint | Body | Hasil |
|---|---|---|---|
| GET | `/accounts` | query: `role`, `search` | list akun (tanpa password_hash) |
| POST | `/accounts` | `{ id_number, name, role, password }` | akun baru (`examiner`/`student`); `password` wajib (min. 6) untuk examiner, diabaikan untuk student |
| PUT | `/accounts/{id}` | `{ name, is_active }` | akun ter-update (hanya akun examiner/student) |
| PUT | `/accounts/{id}/password` | `{ password }` | set/reset password examiner (min. 6), sekaligus mengakhiri sesi loginnya; `AccountOut.has_password` |

Tidak ada hapus akun — pakai `is_active = false`.

### Master Data
`{type}` = `aircraft-types` / `ata-chapters` / `ata-sub-chapters` (hierarki aircraft → ATA → sub-chapter)

| Method | Endpoint | Body | Akses |
|---|---|---|---|
| GET | `/master/{type}` | query: `active_only` (default `true`), `aircraft_type` (ATA & sub), `ata_chapter` (sub) | semua user |
| POST | `/master/{type}` | `{ code, name, aircraft_type?, ata_chapter? }` — `aircraft_type` wajib untuk ATA & sub, `ata_chapter` wajib untuk sub | Exam Manager |
| PUT | `/master/{type}/{id}` | `{ name, is_active }` | Exam Manager |

### Questions
| Method | Endpoint | Body | Akses |
|---|---|---|---|
| GET | `/questions/grammar-checklist` | — → `[{key, label}]` | semua user |
| POST | `/questions` | `{ code?, question_text, options, correct_answer, aircraft_type, ata_chapter, ata_sub_chapter, level, reference?, previous_version_id? }` — selalu `draft`; `code` diabaikan untuk Examiner | Examiner, Exam Manager |
| GET | `/questions` | query: `status, aircraft_type, ata_chapter, ata_sub_chapter, level, created_by, search, page, page_size` | Examiner (miliknya saja), Exam Manager (semua) |
| GET | `/questions/{id}` | — | Examiner (miliknya), Exam Manager |
| PUT | `/questions/{id}` | sama seperti POST (tanpa `previous_version_id`) | Examiner pemilik, Exam Manager |
| DELETE | `/questions/{id}` | — | Examiner pemilik |
| POST | `/questions/{id}/image` | multipart, field `file` | Examiner pemilik, Exam Manager |
| DELETE | `/questions/{id}/image` | — | Examiner pemilik, Exam Manager |
| GET | `/questions/{id}/log` | — | Examiner (miliknya), Exam Manager |
| PUT | `/questions/{id}/approve` | `{ code, grammar_checklist }` — semua key checklist wajib; `code` wajib (versi baru: kode terkunci) | Exam Manager |
| PUT | `/questions/{id}/request-revision` | `{ revision_note }` | Exam Manager |
| PUT | `/questions/{id}/retire` | — | Exam Manager |

- `code` diisi Exam Manager (paling lambat saat approve) dan unik di antara soal yang belum `retired`; Examiner tidak pernah mengisinya. Versi baru otomatis memakai kode soal lama (lihat `AGENT.md`).
- `GET /questions` mengembalikan `{ items, total, page, page_size }`. Default `page=1`, `page_size=20`, maksimal 100.
- Setiap question di response menyertakan `image_url` (contoh `/media/question_images/15/abc.png`, atau `null`).
- Aturan status, validasi, dan gambar: lihat `AGENT.md`.

### Excel (import / export)
| Method | Endpoint | Body | Akses |
|---|---|---|---|
| GET | `/questions/import-template` | — | Examiner, Exam Manager |
| POST | `/questions/import` | multipart, field `file` (.xlsx, max 10 MB) | Examiner (→ `draft`, kolom `code` diabaikan), Exam Manager (→ `approved`, `code` wajib) |
| GET | `/questions/export` | query: filter sama seperti `GET /questions` | Examiner (miliknya), Exam Manager (semua) |

- Router Excel didaftarkan **sebelum** router questions di `main.py` (kalau tidak, `/questions/export` dibaca sebagai `/questions/{id}`).
- Import gagal → 422 dengan `details: [{ row, message }]`, tidak ada yang tersimpan.
- Aturan lengkap: `AGENT.md` bagian "Import & export Excel".

### Gambar
- File gambar disajikan lewat `StaticFiles` di `/media/question_images` → folder `storage/question_images/`.
- **Jangan pernah** mount seluruh folder `storage/` (berisi `lms.db` dan `secret.key`).

### Format Error
Semua error pakai format ini:
```json
{ "error": true, "message": "Description", "code": "VALIDATION_ERROR" }
```

| Code | HTTP |
|---|---|
| `VALIDATION_ERROR` | 422 |
| `UNAUTHORIZED` | 401 |
| `FORBIDDEN` | 403 |
| `NOT_FOUND` | 404 |
| `CONFLICT` (data duplikat) | 409 |
| `INVALID_STATUS_TRANSITION` | 409 |
| `IMAGE_TOO_LARGE` | 413 |
| `INTERNAL_ERROR` | 500 |
| `EXAM_FINISHED` (ujian student sudah di-submit) | 409 |
| `DEVICE_LOCKED` (ujian sedang terbuka di komputer lain) | 409 |

Cara: buat class `AppError(code, message, status)`, lalu daftarkan exception handler untuk `AppError`, `RequestValidationError`, dan `Exception` di `main.py`.

---

## Fase 1 — Checklist

### 1.1 Setup
- [x] Stack ditentukan
- [x] Buat folder, `requirements.txt`, `.gitignore` (`storage/`, `tools/*.exe`, `.venv/`, `__pycache__/`)
- [x] `config.py`, `db.py` (aktifkan `PRAGMA journal_mode=WAL` dan `PRAGMA foreign_keys=ON`)
- [x] `models.py`: semua tabel di `AGENT.md`
- [x] `errors.py` + exception handler
- [x] `cli.py`: `init-db` (buat tabel + `secret.key`) dan `create-manager`
- [x] Test: `init-db` jalan, `/docs` bisa dibuka

### 1.2 Login & Akun
- [x] Endpoint auth + `get_current_user()` + `require_role()`
- [x] Halaman login (redirect ke halaman sesuai role)
- [x] Endpoint & halaman Accounts
- [x] Test: login examiner, login manager (password benar/salah), akun nonaktif ditolak, examiner tidak bisa akses `/accounts`

### 1.3 Master Data
- [x] Endpoint & halaman Master Data
- [x] Test: tambah, code duplikat ditolak, nonaktifkan

### 1.4 Soal — Examiner
- [x] Tambah soal (form + endpoint), termasuk generate `code` dan insert `question_log`
- [x] List soal milik sendiri (filter + pagination + tampilkan `revision_note`)
- [x] Edit soal
- [x] Hapus soal (draft saja)
- [x] Upload & hapus gambar
- [x] Buat versi baru dari soal `approved`
- [x] Halaman detail + riwayat log
- [x] Test: validasi options, examiner tidak bisa lihat soal orang lain, edit `needs_revision` → `draft`, edit `approved` ditolak, gambar > 3 MB ditolak, file bukan gambar ditolak

### 1.5 Soal — Exam Manager
- [x] Halaman review (list semua soal + filter)
- [x] Approve, Request Revision, Retire
- [x] Test: semua transisi status sesuai tabel di `AGENT.md`, approve versi baru → soal lama `retired`, setiap aksi tercatat di `question_log`

### 1.5b Kode soal manual + Import/Export Excel (permintaan user, Des 2026)
- [x] Kode soal diisi manual & wajib, unik di antara soal non-retired, versi baru pakai kode yang sama
- [x] Download template Excel (sheet Questions + Instructions + Master Data)
- [x] Import Excel (all-or-nothing, error per baris; Exam Manager → approved, Examiner → draft)
- [x] Export Excel dengan filter
- [x] Test: kode wajib/unik/reuse setelah retired, import valid & invalid, export (hak akses, filter, teks `=` aman)

### 1.6 Deployment
- [x] CLI `backup` + backup otomatis saat server start (simpan 14 file terakhir di `storage/backups/`)
- [x] Tampilkan IP LAN server di console saat start
- [x] Build `.exe` dengan PyInstaller (`build.bat`, entry point `run_server.py`, hasil `dist/lms-server/`)
- [x] `README.md`: build CSS, build `.exe`, instalasi di PC server, buka port 8000 di Windows Firewall, restore backup

### Ditunda
- [x] Integrasi UI Google Stitch (Des 2026) — mockup di `stitch_issue_based_ui_design/` (16 layar). Tema → `tailwind.config.js`, font lokal di `static/fonts/`, logo di `static/img/logo.png`, komponen bersama (`.btn-*`, `.badge-*`, `.table`, `.segmented`, modal) di `input.css`, sidebar + `confirmDialog()` di `api.js` (tidak ada lagi `confirm()`/`prompt()` bawaan browser). Simulasi browser lulus, 0 request ke domain luar.

---

## Fase 2 — Ujian & Student (selesai)

Desain lengkap & aturan: `AGENT.md` bagian "Fase 2 — Ujian". Kerjakan berurutan, API + test dulu, UI seadanya.

### API Fase 2 (ringkas)
Semua di bawah `/api`. Aturan lengkap: `AGENT.md` bagian "Fase 2 — Ujian".

| Method | Endpoint | Akses |
|---|---|---|
| GET/POST | `/blueprints` · GET/PUT `/blueprints/{id}` | Exam Manager |
| GET/POST | `/exam-sessions` · GET/PUT/DELETE `/exam-sessions/{id}` | Exam Manager |
| POST | `/exam-sessions/{id}/generate`, `/open`, `/close` | Exam Manager |
| GET | `/exam-sessions/{id}/questions`, `/instructions` | Exam Manager |
| GET/POST | `/exam-sessions/{id}/participants` · DELETE `/participants/{pid}` · POST `/participants/{pid}/allow-relogin` (juga mengakhiri sesi login siswa) | Exam Manager |
| POST | `/accounts/{id}/reset-login` — akhiri sesi login akun (204); `GET /accounts` menyertakan `logged_in` | Exam Manager |
| GET | `/server/status` → `{ student_access, addresses, online }` · PUT `/server/student-access` `{ open }` | Exam Manager |
| GET | `/server/audit-log?search=&action=&limit=` → log audit terbaru dulu `[{ at, action, id_number, name, by_name, ip, detail }]` | Exam Manager |
| GET | `/exam-sessions/{id}/results`, `/question-analysis`, `/results/export` | Exam Manager |
| GET | `/accounts/student-import-template` · POST `/accounts/import-students` | Exam Manager |
| GET | `/student/exams` · `/student/exams/{session_id}` (persiapan) | Student |
| POST | `/student/exams/{session_id}/start` (juga untuk melanjutkan) — body `{ agreed }`, wajib `true` untuk Start pertama | Student |
| GET | `/student/exams/{session_id}/questions` (tanpa kunci jawaban) | Student |
| PUT | `/student/exams/{session_id}/answers/{question_id}` `{ selected_answer }` | Student |
| POST | `/student/exams/{session_id}/submit` | Student |

### 2.1 Blueprint & Exam Session (Exam Manager)
- [x] Tabel `exam_blueprint`, `blueprint_detail`, `exam_session`, `session_question`
- [x] CRUD blueprint (`/api/blueprints`)
- [x] CRUD exam session + generate (validasi stok, acak per baris blueprint)
- [x] Halaman Blueprints & Exam Sessions
- [x] Test: generate sukses, stok kurang → error per kombinasi, retired tidak terpilih, tidak bisa generate setelah open

### 2.2 Student & Peserta
- [x] Akun student: tambah manual + import Excel (`id_number`, `name`)
- [x] Daftarkan / hapus peserta sesi (hanya saat `draft`)
- [x] Open / Close sesi (Close → auto-submit peserta `in_progress`)
- [x] Test: open butuh generate + peserta, close auto-submit, peserta terkunci setelah open

### 2.3 Pengerjaan Ujian (Student)
- [x] Daftar ujian milik student, halaman persiapan (template catatan + tombol Start)
- [x] Start: shuffle 2 layer → `delivered_question`, `deadline_at`, `device_token`
- [x] Ambil soal (tanpa kunci jawaban!), simpan jawaban, review (nomor kosong), submit
- [x] Auto-submit saat waktu habis (browser + cek server), tolak jawaban setelah deadline
- [x] Kunci 1 perangkat + tombol "Allow re-login" untuk Exam Manager
- [x] Halaman student: daftar ujian, persiapan, ujian (navigasi nomor + timer), review, selesai
- [x] Test: shuffle per ATA, kunci jawaban tidak bocor, timeout, device lock, re-login

### 2.4 Hasil
- [x] Hitung `result` saat submit (skor FLOOR, PASS jika benar ≥ 75% soal)
- [x] Halaman hasil per sesi + export Excel
- [x] Analisis per soal (% benar)
- [x] Test: skor & PASS/REMEDIAL (contoh 32 soal: 24 benar = PASS 75, 23 benar = REMEDIAL 71)

## Fase 2.5 — Penyesuaian dari aplikasi referensi (selesai)

Keputusan user (Des 2026) setelah membandingkan dengan aplikasi referensi `bank-soal-&-generator-ujian` (HANYA referensi fitur, jangan salin kode). Detail aturan: `AGENT.md` (tabel `question`, bagian Fase 2 "Blueprint", "Exam session", "Susunan tampilan").

> ⚠️ Struktur database berubah (`question.level` jadi angka, tabel master `level` dihapus, kolom baru). Tidak ada migration tool: hapus `storage/lms.db` lalu `init-db` ulang (database user masih kosong).

### 2.5.1 Soal: level tetap + reference
- [x] `question.level` → int 1/2/3 (Easy/Medium/Hard); hapus master `level` (model, API `/master/levels`, halaman Master Data)
- [x] Kolom baru `question.reference` (opsional, referensi sumber soal) di form, detail, import/export Excel; tidak pernah dikirim ke student
- [x] Blueprint & generate memakai level 1/2/3
- [x] Test disesuaikan + test reference tidak bocor ke student

### 2.5.2 Generate seperti referensi
- [x] `blueprint_detail.label` (opsional, default `ATA 21 · Level 2`)
- [x] Endpoint cek stok live untuk daftar aturan (sebelum disimpan): `POST /api/blueprints/stock-check`
- [x] Pesan stok kurang per aturan (gaya referensi)
- [x] `exam_session.aircraft_type` + `blueprint_id` nullable
- [x] Ganti satu soal (draft): `POST /api/exam-sessions/{id}/questions/{question_id}/replace` `{ new_question_id? }` — kosong = acak
- [x] Kandidat pengganti: `GET /api/exam-sessions/{id}/questions/{question_id}/candidates`
- [x] Pilih semua soal manual: `PUT /api/exam-sessions/{id}/questions` `{ question_ids }`
- [x] Test: replace acak/manual tetap cocok aircraft+ATA+level & tidak dobel, manual pick hanya approved & aircraft sesi, terkunci setelah open

### 2.5.3 Susunan tampilan seperti referensi (gaya tetap sederhana)
- [x] Statistik soal: `GET /api/questions/stats` (total, per level, per status, per ATA — ikut filter & hak akses)
- [x] Halaman **Question Bank** (kartu statistik, filter, kartu soal, reference toggle, aksi per role) + **modal** tambah/edit/duplikat — menggantikan `examiner/questions.html`, `question-form.html`, `manager/review.html`
- [x] Halaman **Excel Import/Export** tersendiri
- [x] Halaman **Exam Generator** (mode rule-based / manual, rule builder + stok live, data sesi, preview + Reshuffle/Pick per soal)
- [x] Menu disesuaikan; halaman detail soal & detail sesi tetap
- [x] Simulasi browser (Playwright + Edge) diperbarui & lulus

## Fase 2.6 — Master data bertingkat + review grammar

> ⚠️ Struktur database berubah (`ata_chapter.aircraft_type`, tabel baru `ata_sub_chapter`, `question.ata_sub_chapter`, `question.code` nullable). Tidak ada migration tool: hapus `storage/lms.db` lalu `init-db` ulang (database user hanya berisi data uji).

- [x] ATA chapter milik aircraft (kode unik per aircraft); tabel `ata_sub_chapter` (milik ATA chapter); halaman Master Data 3 tipe + pilihan parent
- [x] `question.ata_sub_chapter` wajib; form soal berurutan Aircraft → ATA → Sub-chapter → Level (dropdown bertingkat); filter & export per sub-chapter
- [x] Generator, blueprint & pengacakan tetap per ATA chapter; ATA di blueprint/generator mengikuti aircraft
- [x] Examiner tidak mengisi kode soal; Exam Manager mengisi kode + checklist grammar saat approve (dialog Approve); checklist tercatat di `question_log`
- [x] Exam Manager bisa input/edit soal (soal baru langsung lewat dialog approve) dan membuat versi baru
- [x] Excel: kolom `ata_sub_chapter`; `code` hanya untuk import Exam Manager; sheet Master Data per kombinasi
- [x] Test backend disesuaikan + test baru (master bertingkat, approve/checklist/kode, input manager, import)

## Fase 3a — Course, materi belajar & progress (selesai)

Desain: `docs/superpowers/specs/2026-12-16-lms-courses-materials-design.md` · Rencana: `docs/superpowers/plans/2026-12-16-lms-courses-materials.md`

### API Fase 3a
| Method | Endpoint | Body / query | Akses |
|---|---|---|---|
| GET / POST | `/courses` | query `status`; body `{ aircraft_type, title, course_code, description? }` | Exam Manager |
| GET / PUT | `/courses/{id}` | sama seperti POST (aircraft terkunci kalau sudah ada materi) | Exam Manager |
| POST | `/courses/{id}/archive`, `/courses/{id}/activate` | — | Exam Manager |
| GET / POST | `/courses/{id}/students` | `{ account_ids }` | Exam Manager |
| DELETE | `/courses/{id}/students/{student_id}` | — | Exam Manager |
| GET / POST | `/courses/{id}/sessions` | `{ session_id }` (aircraft sama, 1 sesi = 1 course) | Exam Manager |
| DELETE | `/courses/{id}/sessions/{session_id}` | — | Exam Manager |
| GET | `/courses/{id}/materials` | query `include_inactive` (default `true`) | Exam Manager |
| POST | `/courses/{id}/materials` | multipart: `file`, `title`, `ata_chapter?` | Exam Manager |
| PUT | `/materials/{id}` | `{ title?, ata_chapter?, sort_order?, is_active? }` | Exam Manager |
| GET | `/materials/{id}/file` | — (Range didukung) | Exam Manager, student terdaftar di course aktif |
| GET | `/courses/{id}/progress` | — → `{ materials, sessions, students }` | Exam Manager |
| GET | `/my-courses`, `/my-courses/{id}` | — | Student |

### Checklist
- [x] Tabel `course`, `course_student`, `course_material`, `material_view`, `course_exam_session` (tanpa reset database)
- [x] API course, siswa, sesi terhubung; API materi (cek isi file, maks 200 MB, file aman + catat view); progress; My Courses
- [x] Halaman Courses + detail course (Exam Manager); My Courses + halaman course (Student)
- [x] Test backend (`test_courses.py`, `test_materials.py`, `test_course_progress.py`) + cek browser

## Fase 3b — Naskah PDF, jawaban siswa & Exam Analysis (dari `issue.md`, referensi `exam-generator/`)

Keputusan user (16 Des 2026): tambah library **reportlab**; rate kumulatif = **rata-rata rate per sesi**; Need Evaluation mulai dari **3 kali** muncul; nilai tetap **FLOOR bilangan bulat** di semua tampilan & laporan; tidak ada file kunci jawaban terpisah.

### API Fase 3b
| Method | Endpoint | Body / query | Akses |
|---|---|---|---|
| GET | `/exam-sessions/{id}/paper/A`, `/exam-sessions/{id}/paper/B` | — → PDF naskah soal (409 kalau belum ada soal) | Exam Manager |
| GET | `/exam-sessions/{id}/participants/{pid}/answers` | — → jawaban 1 siswa (urutan nomor siswa; 409 kalau belum submit) | Exam Manager |
| GET | `/exam-sessions/{id}/participants/{pid}/answers/pdf` | — → PDF lembar jawaban 1 siswa | Exam Manager |
| GET | `/exam-sessions/{id}/answers/pdf` | — → PDF semua siswa yang sudah submit | Exam Manager |
| GET | `/question-analysis` | query `search`, `aircraft_type`, `ata_chapter`, `status` (`need_evaluation`/`normal`) | Exam Manager |
| GET | `/question-analysis/detail` | query `code` → riwayat kemunculan + evaluasi + versi | Exam Manager |
| POST | `/question-analysis/evaluations` | `{ code, decision: keep\|revise, note }` (hanya status Need Evaluation) | Exam Manager |

### Checklist
- [x] reportlab + font Carlito (`frontend/static/fonts`), helper `pdf_common.py`
- [x] Naskah soal Set A/B (`exam_paper_pdf.py`, tampilan = referensi, gambar soal ikut, Set B stabil) + tombol di detail sesi
- [x] Jawaban per siswa (dialog **Answers** di tabel peserta) + PDF per siswa / semua siswa (`answer_sheet_pdf.py`)
- [x] Tabel `question_evaluation`; statistik per kode soal (`question_stats.py`); halaman **Exam Analysis** + detail + form evaluasi
- [x] Test: `test_exam_paper.py`, `test_answer_sheets.py`, `test_question_analysis.py`
- [ ] Cek di browser (export Set A/B, dialog Answers + PDF, halaman Exam Analysis + evaluasi)

## Fase 3 — LMS Penuh (lanjutan, belum dibahas)

- Kiosk mode browser (konfigurasi PC klien)

