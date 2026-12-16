# AGENT.md — Konteks Project: LMS Question Bank (Fase 1)

Dokumen ini adalah konteks untuk AI coding agent (Antigravity/Claude Code) yang mengerjakan project ini. Baca seluruh file ini **dan** `PLAN.md` sebelum mulai coding.

> **Konvensi penamaan:** seluruh entitas project (nama tabel, nama field, nama endpoint, label status, enum, label UI) ditulis dalam **Bahasa Inggris**, karena project berpotensi dipakai/dikembangkan oleh orang luar negeri. Penjelasan naratif di dokumen ini boleh Bahasa Indonesia, tapi apa pun yang masuk ke kode WAJIB Bahasa Inggris.

> **Pembagian dokumen:** `AGENT.md` = konteks, arsitektur, skema database, aturan bisnis. `PLAN.md` = struktur folder, spesifikasi API, checklist pekerjaan. Kalau ada yang terlihat bertentangan, **tanyakan ke user** — jangan menebak.

## Ringkasan Project

Project ini adalah cikal bakal **LMS (Learning Management System)** offline untuk pelatihan airline. **Project ini dibangun dari 0 (fresh codebase)** — BUKAN menggabungkan atau memakai ulang kode dari 2 aplikasi lama milik user (Exam Generator & Bank Soal). Dua aplikasi lama itu hanya jadi **referensi kebutuhan fitur**, bukan sumber kode. Jangan import, port, atau salin kode dari project lain.

Jangka panjang: project ini akan berkembang jadi LMS penuh (ujian online untuk siswa, analisis hasil, dsb). **Fase 1 (Question Bank) dan Fase 2 (Ujian: blueprint, sesi ujian, role Student) sudah selesai.** Fase terbaru: **Fase 3a — Course, materi belajar & progress** (lihat bagian "Fase 3a" di bawah).

## Konteks Lingkungan (penting untuk arsitektur)

- Aplikasi **harus berjalan full offline** — tidak ada koneksi internet sama sekali, baik di server maupun client.
- Topologi akhir: **26 PC client + 1 PC server** (PC Exam Manager), terhubung via kabel LAN.
- Arsitektur: **client-server berbasis browser**
  - Backend + web server berjalan di 1 PC server, bind ke `0.0.0.0:80` (port bawaan browser, alamat cukup `http://<ip-server>`) supaya bisa diakses dari LAN. PC server sebaiknya ber-IP tetap.
  - PC client cukup buka browser ke **IP LAN server** (bukan `localhost`).
  - **Tidak perlu install software apa pun di PC client.**
- **DILARANG memakai CDN / resource eksternal** di frontend (Tailwind CDN, Google Fonts, Material Icons CDN, unpkg, jsdelivr, dll). Semua aset (CSS, JS, font, icon) harus disajikan dari server sendiri. Hasil export Google Stitch biasanya memuat CDN — wajib dibersihkan dan diganti aset lokal. Detail di bagian "Frontend & Tailwind" di `PLAN.md`.

## Stack Teknis (final — jangan ganti tanpa konfirmasi user)

| Komponen | Pilihan | Alasan |
|---|---|---|
| Bahasa & backend | **Python + FastAPI** | validasi data otomatis, dokumentasi API otomatis di `/docs`, performa cukup untuk 26 client |
| ORM | **SQLModel** | satu model untuk validasi API (Pydantic) + skema DB (SQLAlchemy) |
| Database | **SQLite** (mode **WAL**) | file-based, tanpa server DB terpisah. Kalau di fase LMS terlalu lambat, migrasi ke PostgreSQL relatif mudah |
| Frontend | **HTML + Tailwind CSS + vanilla JavaScript (`fetch`)** | kompatibel dengan export Google Stitch, tanpa framework |
| Build CSS | **Tailwind Standalone CLI** (single `.exe`, tanpa Node.js) | dijalankan sekali saat build di PC developer → hasil 1 file CSS statis |
| Validasi gambar | **Pillow** | verifikasi isi file benar-benar gambar (bukan cuma cek ekstensi) |
| Hash password | `hashlib.pbkdf2_hmac` (stdlib) atau `bcrypt` | password Exam Manager tidak pernah disimpan plain text |
| Sesi | **Signed session cookie** (Starlette `SessionMiddleware`, butuh `itsdangerous`) | tanpa JWT/OAuth; cukup untuk LAN tertutup |
| Upload file | `python-multipart` | wajib ada agar FastAPI bisa menerima upload |
| Packaging server | **PyInstaller** | backend jadi `.exe` di PC server |
| Testing | **pytest** + FastAPI `TestClient` | |
| PDF | **reportlab** (+ font Carlito di `frontend/static/fonts`, lisensi OFL) | naskah soal Set A/B dan lembar jawaban siswa; offline, ikut ter-bundle di `.exe` (disetujui user 16 Des 2026) |

## Role & Login

| Role | Cara login | Siapa yang membuat akunnya |
|---|---|---|
| `exam_manager` | `id_number` + **password** | **Script setup** (CLI) saat instalasi di PC server |
| `examiner` | `id_number` + **password** | **Exam Manager** lewat menu Account Management (sekaligus mengisi password) |
| `student` (fase LMS) | `id_number` saja | **Exam Manager** (belum diimplementasikan) |

- **Tidak ada registrasi mandiri.** `id_number` yang tidak terdaftar atau akunnya `is_active = false` → login ditolak (401).
- Exam Manager **wajib** password karena punya hak approve & kelola akun. **Examiner juga wajib password** (sejak review keamanan): examiner bisa melihat soal miliknya beserta kunci jawaban, jadi siswa yang tahu nomor ID examiner tidak boleh bisa login sebagai examiner dari PC lab. Password examiner (min. 6 karakter, `MIN_PASSWORD_LENGTH`) diisi Exam Manager saat membuat akun, dan bisa di-set/reset di Accounts (`PUT /accounts/{id}/password`, sekaligus mengakhiri sesi login examiner itu). Examiner lama tanpa password tidak bisa login sampai password di-set (badge "No password"). Student tetap tanpa password (password yang dikirim diabaikan).
- **Satu sesi login per akun** (semua role). Server menyimpan sesi di tabel `login_session` (account_id unik, token, created_at, last_seen_at); cookie browser berisi token-nya. Login dengan akun yang sedang aktif di **browser lain** ditolak: 409 `ALREADY_LOGGED_IN` *"This account is already signed in on another computer. Log out there first, or ask the Exam Manager to reset the login."*
  - Sesi tetap hidup **selama halaman terbuka**: setiap halaman (via `initPage`) memanggil `GET /api/auth/me` tiap 60 detik, termasuk halaman ujian — siswa yang lama berpikir tidak terputus.
  - Sesi berakhir saat: Logout; tidak ada ping **5 menit** (`LOGIN_IDLE_SECONDS`, halaman ditutup / PC mati); **1 hari** setelah login (`LOGIN_MAX_SECONDS`); Exam Manager menekan **Reset login** (Accounts, `POST /accounts/{id}/reset-login`) atau **Allow re-login** (sesi ujian — sekaligus membuka kunci perangkat ujian).
  - **Akses siswa (Lab Access):** Exam Manager membuka/menutup login siswa di halaman `manager/access.html` (`PUT /api/server/student-access {open}`). Status disimpan di memori (`presence.py`), jadi **selalu Closed setiap server start**. Closed → login siswa ditolak 403 `STUDENT_ACCESS_CLOSED` *"Student access is closed. Please wait for the Exam Manager."*; Examiner & Exam Manager selalu boleh. Menutup akses **tidak** mengeluarkan siswa yang sudah login (ujian tetap jalan). Halaman yang sama menampilkan alamat untuk PC klien dan **Who is online** (akun, role, IP komputer, aktivitas terakhir, sedang ujian) + Reset login. Header Exam Manager menampilkan pill "Students: Open/Closed".
  - Browser yang sama boleh login ulang; login akun lain di browser yang sama mengakhiri sesi akun sebelumnya (PC bersama). Sesi yang sudah berakhir mendapat 401 *"Your session has ended. Please log in again."* dan halaman login menampilkan alasannya.
- **Batas login salah** (`login_limits.py`, di memori — restart server menghapus semua kunci): per komputer (IP), **5** kali salah untuk satu `id_number` (`LOGIN_MAX_FAILURES_PER_ACCOUNT`) atau **20** kali salah untuk `id_number` apa pun (`LOGIN_MAX_FAILURES_PER_IP`) dalam **5 menit** (`LOGIN_LOCK_SECONDS`) → komputer itu ditolak 429 `TOO_MANY_ATTEMPTS` *"Too many wrong sign-in attempts. Try again in N minutes."* sebelum cek password (hemat CPU). Dihitung **per komputer**, supaya siswa yang sengaja salah password dengan ID Exam Manager tidak bisa mengunci Exam Manager di PC server. Login benar menghapus hitungan ID itu di komputer itu. Login yang ditolak dengan kredensial benar (akses siswa tertutup, sudah login di komputer lain) **tidak** dihitung.
- **Log audit** (tabel `audit_log`, lihat skema): login, login salah (+ alasan), kunci karena terlalu banyak salah (dicatat sekali), login ditolak, logout, Reset login, Allow re-login, password di-set, akses siswa dibuka/ditutup — dengan waktu, akun pelaku, `id_number` yang dituju dan IP. Ditampilkan di Lab Access → **Activity log** (`GET /server/audit-log?search=&action=&limit=`). Aplikasi tidak pernah mengubah/menghapus baris log.
- Akun Exam Manager pertama (dan tambahan) dibuat lewat CLI, contoh: `lms-server.exe create-manager` → minta `id_number`, `name`, password (input tersembunyi + konfirmasi). Exam Manager **tidak** bisa membuat akun Exam Manager lain lewat UI di fase 1.

**Examiner**: input soal baru (**tanpa kode soal**), import soal dari Excel, upload gambar opsional, edit soal miliknya yang berstatus `draft`/`needs_revision`, membuat versi baru dari soal `approved`, export soal miliknya.
**Exam Manager**: input & edit soal (semua soal `draft`/`needs_revision`, termasuk milik Examiner, mis. untuk membetulkan typo), membuat versi baru, review soal (approve dengan **checklist grammar + mengisi kode soal**, request revision), retire soal approved, import soal (langsung `approved`, untuk migrasi bank soal lama), export semua soal, kelola akun Examiner, kelola master data. Exam Manager **tidak** menghapus soal.

## Skema Database (Fase 1)

Semua datetime disimpan dalam **UTC** (timezone-aware), dikonversi ke waktu lokal hanya di frontend.

### Tabel `account`
| Field | Tipe | Keterangan |
|---|---|---|
| id | int PK autoincrement | |
| id_number | varchar, unique | kredensial login |
| name | varchar | |
| role | enum | `examiner`, `exam_manager`, `student` |
| password_hash | varchar, nullable | **wajib** untuk `exam_manager` dan `examiner`, **NULL** untuk `student` |
| is_active | bool, default true | akun nonaktif tidak bisa login. Akun **tidak pernah dihapus** (karena direferensikan FK) |
| created_at | datetime | |

### Tabel `audit_log` (keamanan: login & akses)
| Field | Tipe | Keterangan |
|---|---|---|
| id | int PK | |
| at | datetime (index) | |
| action | enum | `login`, `login_failed`, `login_locked`, `login_refused`, `logout`, `reset_login`, `allow_relogin`, `password_set`, `student_access_open`, `student_access_close` |
| account_id | FK → account, nullable | **pelaku** (NULL = belum login, mis. login salah) |
| id_number | varchar, nullable | akun yang dituju: ID yang diketik saat login, atau akun yang di-reset / di-set password-nya |
| ip | varchar, nullable | komputer pengirim |
| detail | varchar, nullable | mis. `wrong password`, `unknown ID number`, `STUDENT_ACCESS_CLOSED`, judul ujian (Allow re-login) |

Tabel baru dibuat otomatis oleh `init_db()` saat server start (database lama tidak perlu dihapus).

### Tabel master data: `aircraft_type`, `ata_chapter`, `ata_sub_chapter`
> Fase 2.5: master data `level` **dihapus** — level sekarang pilihan tetap 1/2/3 (lihat tabel `question`).
> Fase 2.6: ATA chapter **milik satu aircraft type**, dan ada tingkat baru **ATA sub-chapter** (milik satu ATA chapter).

Hierarki: **Aircraft Type → ATA Chapter → ATA Sub-chapter**. Dikelola Exam Manager, ditampilkan sebagai **dropdown bertingkat** di form soal (pilih aircraft dulu, lalu ATA milik aircraft itu, lalu sub-chapter milik ATA itu).

| Field | Tipe | Keterangan |
|---|---|---|
| id | int PK | |
| aircraft_type | varchar | hanya `ata_chapter` & `ata_sub_chapter`: aircraft pemiliknya |
| ata_chapter | varchar | hanya `ata_sub_chapter`: ATA chapter pemiliknya |
| code | varchar | nilai yang disimpan di tabel lain, contoh: `A330` / `21` / `21-50`. **Tidak bisa diubah** setelah dibuat. Unik: aircraft → global; ATA → per aircraft (`21` boleh ada di A330 dan B777); sub-chapter → per (aircraft, ATA) |
| name | varchar | label tampilan, contoh: `Airbus A330` / `Air Conditioning` / `Cooling` |
| is_active | bool, default true | master nonaktif tidak muncul di dropdown soal baru, tapi soal lama tetap valid. Master data **tidak dihapus**, cukup dinonaktifkan |

Format `code`: huruf besar, angka, `_` dan `-` saja (otomatis diubah ke huruf besar). Validasi soal/blueprint memakai `require_ata()` / `require_sub_chapter()` di `routers/master.py` (cek ada, aktif, dan milik parent yang benar).

### Tabel `question`
| Field | Tipe | Keterangan |
|---|---|---|
| id | **int PK autoincrement** | ID teknis, stabil, dipakai semua FK |
| code | varchar, nullable, index (BUKAN unique di database) | kode soal, **diisi Exam Manager saat approve** (kosong selama `draft`/`needs_revision`), maks. 50 karakter. Lihat aturan kode soal di bawah |
| question_text | text | |
| options | JSON | `{"A": "...", "B": "...", "C": "..."}` — 3 atau 4 key, BUKAN kolom terpisah |
| correct_answer | char(1) | harus salah satu key di `options` |
| option_count | int | 3 atau 4 — **dihitung server** dari jumlah key `options`, tidak dikirim client |
| aircraft_type | varchar | harus ada & aktif di master `aircraft_type.code` |
| ata_chapter | varchar | harus ada & aktif di master `ata_chapter` **milik aircraft_type ini** |
| ata_sub_chapter | varchar | **wajib**, harus ada & aktif di master `ata_sub_chapter` milik (aircraft_type, ata_chapter) ini. Generator, blueprint & pengacakan tetap per **chapter** |
| level | int | **pilihan tetap**: `1` = Easy, `2` = Medium, `3` = Hard (tingkat kesulitan, mengikuti aplikasi referensi). Bukan master data |
| reference | text, nullable | referensi sumber soal, contoh `AMM 21-51-00` / `TM Chapter 3` (opsional). Untuk Examiner & Exam Manager, **tidak pernah dikirim ke student** |
| image | varchar (path relatif), nullable | path file gambar aktif, **bukan** blob. Lihat aturan gambar |
| source | enum | `manual` (form) / `imported` (dari Excel) |
| status | enum | `draft` / `needs_revision` / `approved` / `retired` |
| revision_note | text, nullable | catatan terakhir dari Exam Manager. Riwayat lengkap semua catatan ada di `question_log` |
| previous_version_id | FK → question, nullable | diisi jika soal ini adalah versi baru dari soal `approved` |
| created_by | FK → account | Examiner, atau Exam Manager kalau soal berasal dari import |
| approved_by | FK → account (role exam_manager), nullable | |
| retired_by | FK → account (role exam_manager), nullable | |
| created_at | datetime | |
| updated_at | datetime | |
| approved_at | datetime, nullable | |
| retired_at | datetime, nullable | |

### Tabel `question_log` (audit trail — SEMUA perubahan soal)
| Field | Tipe | Keterangan |
|---|---|---|
| id | int PK | |
| question_id | FK → question | |
| action | enum | `create`, `import`, `update`, `image_upload`, `image_remove`, `approve`, `request_revision`, `retire` |
| performed_by | FK → account | siapa yang melakukan aksi |
| performed_at | datetime | |
| data_before | JSON, nullable | snapshot seluruh field `question` SEBELUM aksi (NULL untuk `create` dan `import`) |
| data_after | JSON | snapshot seluruh field `question` SESUDAH aksi. Untuk `approve` ditambah `grammar_checklist` (key checklist yang dicentang) |

**Aturan:** setiap endpoint yang mengubah `question` WAJIB insert 1 baris `question_log` **dalam transaksi database yang sama** dengan perubahan question (kalau salah satu gagal, keduanya rollback).

## Aturan Bisnis

### Alur status soal
```
create ──► draft ──approve──► approved ──retire──► retired
            │  ▲
 request-   │  │ edit oleh Examiner
 revision   ▼  │ (otomatis kembali ke draft)
         needs_revision

draft ──delete──► dihapus permanen
```

Tabel ini adalah aturan resmi (diagram di atas hanya ringkasan):

| Dari | Aksi | Ke | Oleh |
|---|---|---|---|
| — | create | `draft` (Exam Manager langsung lanjut ke approve, lihat di bawah) | Examiner / Exam Manager |
| — | import | `draft` (oleh Examiner) / **`approved`** (oleh Exam Manager) | Examiner / Exam Manager |
| `draft` | edit | `draft` | Examiner pemilik / Exam Manager |
| `needs_revision` | edit | **`draft`** (otomatis, supaya masuk lagi ke antrian review) | Examiner pemilik / Exam Manager |
| `draft` | approve (checklist grammar lengkap + kode soal) | `approved` | Exam Manager |
| `draft` | request-revision | `needs_revision` | Exam Manager |
| `approved` | retire | `retired` | Exam Manager |
| `draft` | delete | (hapus permanen) | Examiner pemilik |

Transisi lain apa pun → error `INVALID_STATUS_TRANSITION` (409). Contoh: approve soal `needs_revision` (harus diedit dulu oleh Examiner), edit soal `approved`, hapus soal `needs_revision`.

### Soal `approved` bersifat immutable
- Soal `approved` **tidak bisa diedit dan tidak bisa dihapus**. Alasannya: di fase LMS, `session_question` dan `answer` merujuk ke `question.id` — kalau isinya berubah, hasil ujian lama jadi tidak valid.
- Untuk memperbaiki soal approved, Examiner (atau Exam Manager) membuat **versi baru**: `POST /questions` dengan `previous_version_id` = id soal lama. Versi baru mulai dari `draft` dan melewati alur review normal. Kalau soal lama punya gambar, versi baru cukup **memakai path gambar yang sama** (tidak perlu menyalin file). Examiner tetap bisa mengganti gambarnya.
- Saat versi baru di-**approve**, soal lama **otomatis** berubah ke `retired` (dalam transaksi yang sama, tercatat di `question_log` dengan action `retire`).
- Exam Manager juga bisa me-retire soal approved secara manual.
- Soal `retired` tetap tersimpan selamanya, tidak dipakai untuk generate ujian, tapi tetap bisa dilihat & dicari.

### Kode soal (`question.code`) & checklist grammar
- **Hanya Exam Manager yang tahu dan mengisi kode soal.** Examiner tidak pernah melihat field kode di form; kode yang dikirim Examiner diabaikan server. Soal Examiner berstatus `draft` dengan `code = NULL` (UI menampilkan "No code yet · #id").
- **Approve wajib**: (1) semua item **checklist grammar** dicentang (`GRAMMAR_CHECKLIST` di `models.py`, juga `GET /api/questions/grammar-checklist`), dan (2) **kode soal** diisi. Body: `PUT /questions/{id}/approve {code, grammar_checklist}`. Checklist dicatat di `question_log` (`data_after.grammar_checklist`).
- Exam Manager boleh mengisi kode lebih awal (saat input/edit soal); saat approve kode itu muncul sudah terisi.
- Soal yang **dibuat Exam Manager** langsung approved: UI menyimpan sebagai `draft` (+ upload gambar), lalu langsung membuka dialog approve (checklist + kode). Kalau dialog dibatalkan, soal tetap `draft`.
- Tidak ada format wajib; maks. 50 karakter, spasi di awal/akhir dibuang.
- **Unik di antara soal yang belum `retired`** (lintas semua Examiner). Kode soal yang sudah `retired` boleh dipakai lagi.
- **Versi baru memakai kode yang SAMA** dengan soal yang digantikannya (kode disalin server saat versi dibuat, tidak bisa diubah, juga tidak saat approve). Ini sengaja, supaya analisis hasil ujian per kode soal tetap nyambung antar versi. Karena itu hanya boleh ada 1 versi baru yang pending per soal.
- Karena aturan di atas, keunikan dicek di aplikasi (`check_code_available()`, kode kosong selalu boleh), bukan unique constraint database.

### Import & export Excel
- Template `.xlsx` didownload dari aplikasi (tombol "Download Import Template"), jadi user tidak perlu mencari file template. Isinya 3 sheet: `Questions` (header kolom), `Instructions` (cara isi), `Master Data` (satu baris per kombinasi aktif aircraft / ATA / sub-chapter, plus daftar level).
- Kolom: `code, aircraft_type, ata_chapter, ata_sub_chapter, level, question_text, option_a, option_b, option_c, option_d, correct_answer, reference`. `option_d` kosong = soal 3 opsi. `level` = 1, 2 atau 3. `reference` opsional. Kolom `code`, `ata_chapter` & `ata_sub_chapter` di template berformat teks (supaya `21-50` tidak jadi tanggal).
- `code`: **hanya untuk import Exam Manager** (wajib & unik). Import Examiner mengabaikan kolom ini (boleh tidak ada).
- Import **all-or-nothing**: kalau ada 1 baris salah, tidak ada yang disimpan, dan semua error dikembalikan per nomor baris.
- Validasi sama persis dengan form (master data aktif, kode unik — termasuk duplikat di dalam file yang sama).
- Status hasil import: oleh **Exam Manager → `approved`** (migrasi bank soal lama yang sudah terverifikasi; dengan meng-import, Exam Manager menyatakan grammar tiap baris sudah dicek); oleh **Examiner → `draft`** tanpa kode (perlu review + kode saat approve). Tercatat di `question_log` dengan action `import`.
- Gambar tidak ikut di-import; di-upload per soal setelahnya.
- Export memakai filter yang sama dengan list soal (Examiner hanya soal miliknya). Kolom sama dengan template + kolom info (`status, image, created_by, approved_at`) yang diabaikan saat import. Teks yang diawali `=` disimpan sebagai teks, bukan rumus Excel.

### Validasi soal
- `options` harus 3 atau 4 key, key harus berurutan persis `A,B,C` atau `A,B,C,D`. Value tidak boleh kosong (setelah trim) dan tidak boleh duplikat.
- `correct_answer` harus salah satu key di `options`.
- `option_count` dihitung server, tidak diterima dari client.
- `aircraft_type`, `ata_chapter`, `ata_sub_chapter` harus ada di master data, `is_active = true`, dan saling cocok (ATA milik aircraft itu, sub-chapter milik ATA itu) — untuk create & edit. `level` harus 1, 2 atau 3.
- `question_text` tidak boleh kosong.

### Gambar soal
- Opsional. Format yang diizinkan: **JPEG, PNG, WEBP** — divalidasi dari **isi file** memakai Pillow (`Image.open` + `verify`), bukan dari ekstensi/content-type.
- Ukuran maksimal **3 MB = 3 × 1024 × 1024 = 3.145.728 byte**, divalidasi di frontend DAN backend (backend cukup `data = await file.read()` lalu cek `len(data)`).
- Lokasi: `storage/question_images/{question.id}/{uuid4}.{ext}` — nama file selalu UUID (jangan pakai nama file asli dari user). Kolom `question.image` menyimpan path relatif terhadap `storage/`, contoh `question_images/15/9f1c....png`.
- Disajikan lewat `StaticFiles` di `/media/question_images` (hanya folder `storage/question_images/`, **jangan** seluruh `storage/` karena berisi database & secret key). Nama file UUID sehingga tidak bisa ditebak; cukup untuk jaringan LAN tertutup.
- **Ganti gambar / hapus gambar dari soal:** file lama **TIDAK dihapus** dari disk, karena path-nya masih direferensikan di `question_log.data_before` sebagai riwayat. Hanya `question.image` yang diganti/di-NULL-kan.
- **Hapus soal (draft):** seluruh folder `storage/question_images/{question.id}/` dihapus, beserta baris `question_log` milik soal tersebut (soal draft belum pernah dipakai, jadi aman dihapus total).
- Upload/hapus gambar hanya boleh saat status `draft`/`needs_revision` (aturan transisi sama dengan edit — `needs_revision` otomatis kembali ke `draft`).
- Ditampilkan di frontend dengan `object-fit: contain` (fit container, tidak gepeng).

### Aturan lain
- **Hak akses baca:** Examiner hanya bisa melihat soal **miliknya sendiri** (list, detail, log, gambar). Exam Manager bisa melihat semua.

## Fase 2 — Ujian (Blueprint, Sesi, Student)

Semua keputusan di bawah berasal dari user (Des 2026). Kalau ada yang belum tercakup, **tanya user**.

### Alur besar
```
Exam Manager: Blueprint ──► Exam Session (draft) ──generate──► soal terpilih ──► daftarkan peserta ──► Open ──► Close
Student:      login ──► pilih ujian ──► halaman persiapan (catatan + tombol Start) ──► kerjakan ──► Review ──► Submit
```

### Tabel
| Tabel | Field | Catatan |
|---|---|---|
| `exam_blueprint` | id, name, aircraft_type, is_active, created_by, created_at | kriteria ujian; bisa dipakai berkali-kali |
| `blueprint_detail` | id, blueprint_id, label, ata_chapter, level, question_count | 1 aturan = 1 baris. `label` opsional (default otomatis `ATA 21 · Level 2`). Kombinasi ATA + level unik per blueprint. ATA harus milik aircraft blueprint |
| `exam_session` | id, blueprint_id (nullable — sesi dengan soal pilihan manual boleh tanpa blueprint), aircraft_type, title, exam_number, course_code, status, question_count, duration_seconds, generated_at, opened_at, closed_at, created_by, created_at | 1 pelaksanaan ujian |
| `session_question` | id, session_id, question_id, ata_chapter | soal hasil generate, SAMA untuk semua peserta |
| `participant_session` | id, session_id, account_id (student), status, started_at, deadline_at, submitted_at, submit_type, device_token | 1 peserta di 1 sesi |
| `delivered_question` | id, participant_session_id, question_id, ata_order, order_in_ata, display_number | hasil shuffle per peserta |
| `answer` | id, participant_session_id, question_id, selected_answer (nullable), is_correct, answered_at | unik per (peserta, soal); disimpan setiap kali peserta memilih |
| `result` | id, participant_session_id, total_questions, correct_count, wrong_count, score, passed, duration_seconds | dihitung saat submit |
| `question_evaluation` | id, question_code, question_id, evaluated_at, evaluated_by, decision (`keep`/`revise`), note, rate_at_evaluation, appearances_at_evaluation | evaluasi soal di Exam Analysis; tabel baru (dibuat otomatis, tabel lama tidak berubah) |

Enum:
- `exam_session.status`: `draft` → `open` → `closed`
- `participant_session.status`: `registered` → `in_progress` → `submitted`
- `participant_session.submit_type`: `manual` (tombol Submit), `timeout` (waktu habis), `session_closed` (sesi ditutup Exam Manager)

### Blueprint (Exam Manager)
- Contoh: aircraft `A330` → ATA 20 level 1 = 5 soal, ATA 20 level 2 = 3 soal, ATA 21 level 3 = 5 soal (3 aturan).
- **Satu ujian = satu aircraft** (dipilih sekali per blueprint/sesi). Setiap aturan **wajib** ATA + level + jumlah (semua harus diisi). Master data harus aktif.
- **Cek stok live (dari referensi):** saat menyusun aturan, setiap aturan langsung menampilkan `tersedia / dibutuhkan` (soal `approved`) sebelum disimpan atau di-generate.

### Exam session (Exam Manager)
- Data yang **diisi manual**: `title` (contoh `AIRBUS 330 CATEGORY A + C`), `exam_number` (contoh `7`), `course_code` (contoh `JCT-0235207R`).
- `course_code` **tidak unik** (kode yang sama bisa dipakai berulang) dan **bukan** kode soal maupun primary key.
- Status `draft`: boleh edit data, generate / generate ulang, daftarkan / hapus peserta.
- **Generate**: untuk tiap aturan, ambil **acak** soal `approved` (bukan `retired`) yang cocok aircraft_type + ata_chapter + level sebanyak `question_count` → `session_question`. Kalau stok kurang → GAGAL, pesan per aturan gaya referensi: `Not enough questions for "ATA 20 · Level 2": need 3, available 1. Ask the examiners to add questions.`
- **Ganti satu soal (dari referensi)**, hanya saat sesi `draft`: per soal ada tombol **Reshuffle** (ganti acak dengan soal lain yang cocok aircraft + ATA + level dan belum ada di sesi) dan **Pick** (pilih sendiri dari daftar soal yang cocok). Komposisi ATA/level tetap sama.
- **Pilih soal manual (dari referensi)**: selain generate dari blueprint, Exam Manager boleh memilih **seluruh** soal sesi secara manual dari bank (hanya `approved`, hanya aircraft sesi). Bisa juga untuk sesi tanpa blueprint. `question_count` & durasi dihitung ulang.
- `question_count` = total soal hasil generate; `duration_seconds` = `question_count × 90` (1,5 menit per soal).
- **Open** (dari `draft`): harus sudah di-generate dan punya minimal 1 peserta. Setelah open, soal & peserta terkunci.
- **Close** (dari `open`): peserta `in_progress` otomatis di-submit (`submit_type = session_closed`). Peserta yang belum mulai tidak punya hasil.

### Peserta & login student
- Akun student dibuat Exam Manager: manual atau **import Excel** (kolom `id_number`, `name`). Login student: `id_number` saja.
- Peserta **didaftarkan per sesi** oleh Exam Manager. Student hanya melihat sesi yang dia terdaftar.
- **Kunci 1 perangkat:** saat Start, server membuat `device_token` acak, disimpan di `participant_session` dan di cookie sesi browser tersebut. Request ujian dari browser lain (token beda) ditolak dengan pesan *"Exam already in progress on another computer. Ask the Exam Manager to allow re-login."*
- **Allow re-login** (Exam Manager): mengosongkan `device_token`; browser berikutnya yang membuka ujian akan mendapat token baru. **Timer tetap berjalan.**

### Halaman persiapan (sebelum Start)
Muncul saat student memilih ujian. Isinya dari template tetap di `config.py` (`EXAM_INSTRUCTIONS_TEMPLATE`), nilai diisi otomatis:

| Placeholder | Sumber |
|---|---|
| `{title}`, `{exam_number}`, `{course_code}` | diisi manual di sesi |
| `{duration}` | otomatis dari `duration_seconds` (contoh `48 minutes`) |
| `{question_count}` | otomatis, jumlah soal hasil generate |
| `{letters}` | otomatis: `A, B, C, D` kalau ada soal 4 opsi, `A, B, C` kalau semua soal 3 opsi |
| `{marks_per_question}` | otomatis: `100 / question_count`, maks. 3 desimal, pemisah koma (contoh `3,125`) |

Tombol **Start** hanya aktif kalau sesi berstatus `open` **dan** student sudah mencentang **Examination Agreement** ("I have read and agree…"). Teksnya di `config.EXAM_AGREEMENT_TEXT` dan ditampilkan di popup ("View agreement", tombol "I agree" ikut mencentang) di halaman yang sama. Server menegakkannya: Start pertama tanpa `{"agreed": true}` ditolak (422 "Please agree to the Examination Agreement first"); waktu persetujuan dicatat di tabel `exam_agreement` (participant_session_id unik, agreed_at). Melanjutkan ujian (Continue / re-login) tidak perlu setuju lagi.

### Mengerjakan ujian
- **Shuffle 2 layer per peserta** (saat Start): acak urutan **kelompok ATA**, lalu acak urutan soal **di dalam** tiap ATA. Soal tetap dikelompokkan per ATA (level berbeda dalam ATA yang sama = 1 kelompok). `display_number` 1..N. **Opsi A/B/C/D TIDAK diacak.**
- Timer **per peserta**: `deadline_at = started_at + duration_seconds`. Waktu dihitung server, bukan browser.
- Setiap pilihan jawaban langsung disimpan (aman kalau PC mati). Peserta boleh mengganti jawaban sebelum submit.
- Tombol **Next/Finish** → halaman **Review**: daftar nomor yang belum dijawab → tombol **Submit** (dengan konfirmasi).
- **Auto-submit** saat waktu habis: browser mengirim submit saat timer 0, DAN server mengecek di setiap request ujian/hasil — kalau `now > deadline_at` dan masih `in_progress`, langsung di-submit (`submit_type = timeout`). Jawaban yang masuk setelah deadline ditolak.
- Setelah submit, student **tidak melihat nilai** — hanya pesan "Your answers have been submitted."

### Penilaian
- `score = FLOOR(correct_count / total_questions × 100)` → bilangan bulat tanpa koma (74,90 → 74). Berlaku di **semua** tampilan dan laporan (halaman, Excel, PDF lembar jawaban) — dikonfirmasi user 16 Des 2026.
- **Lulus = benar minimal 75% dari total soal** (cek dengan integer: `correct_count × 100 >= 75 × total_questions`). Label: `PASS` / `REMEDIAL`. Contoh 32 soal → minimal 24 benar.
- `wrong_count` = total − benar (soal kosong dihitung salah).
- `duration_seconds` = `submitted_at − started_at`.

### Hasil (Exam Manager)
- Per sesi: tabel peserta (status, skor, PASS/REMEDIAL, benar/salah, durasi, submit_type) + export Excel.
- Analisis per soal: kode soal, ATA, level, % peserta yang menjawab benar.
- **Jawaban tiap siswa** (bukti bila siswa meminta): tombol **Answers** di tabel peserta (yang sudah submit) → semua soal **dengan nomor seperti yang dilihat siswa** (`delivered_question.display_number`), jawaban siswa, kunci, status `Correct` / `Incorrect` / `Blank`. Export PDF per siswa (`GET /exam-sessions/{id}/participants/{pid}/answers/pdf`) atau semua siswa dalam 1 PDF (`GET /exam-sessions/{id}/answers/pdf`, urut ID Number, tiap siswa mulai di halaman baru, nomor halaman dihitung per siswa). Isi PDF: Section 1 data peserta, Section 2 tabel jawaban, Section 3 hasil akhir (benar, salah, kosong, skor, PASSED/REMEDIAL). Peserta yang belum submit → 409.

### Naskah soal PDF Set A / Set B (cadangan ujian kertas)
- Untuk kondisi client tidak bisa dipakai: Exam Manager klik **Export PDF Set A / Set B** di detail sesi (`GET /exam-sessions/{id}/paper/A|B`). Bisa di semua status asal sesi sudah punya soal (kalau belum → 409).
- Kedua set berisi **soal yang sama**. Set A: urut ATA → level → code (sama dengan daftar soal sesi). Set B: urutan ATA sama, soal **diacak di dalam tiap ATA** dengan seed tetap (`"{session_id}-B"`) → export ulang selalu menghasilkan Set B yang sama. Opsi jawaban tidak diacak.
- Tampilan mengikuti `exam-generator/core/exam_pdf.py` (sampul + petunjuk + tabel identitas, header logo, judul ATA, footer resmi `Page X of Y`, `MODEL: A/B`, `Prepare by` = Exam Manager yang meng-export). Gambar soal ikut dicetak. Isi footer (organisasi, label & nomor form, issue) di `config.py` (`PAPER_*`).
- Tidak ada file kunci jawaban terpisah: kuncinya ada di sesi ujian.

### Exam Analysis (lintas sesi, `manager/exam-analysis.html`)
- Dihitung per **kode soal** (`question_stats.py`); versi baru soal memakai kode yang sama, jadi riwayatnya menyambung.
- 1 kemunculan = 1 sesi **closed** yang memuat soal itu dan punya minimal 1 peserta submit. Rate kemunculan = benar ÷ peserta submit × 100 (kosong = salah).
- **Cumulative rate = rata-rata rate per sesi** (tiap sesi bobotnya sama) — pilihan user.
- **Need Evaluation**: muncul minimal `ANALYSIS_MIN_APPEARANCES` (3) kali sejak evaluasi terakhir **dan** rate < 50% atau > 90% (tepat 50/90 tidak ditandai). Baris diberi warna merah (< 50%) / hijau (> 90%) walaupun belum 3 kali.
- Evaluasi (`POST /question-analysis/evaluations {code, decision, note}`, hanya untuk status Need Evaluation, catatan wajib): `keep` = soal dibiarkan, `revise` = soal diubah lewat alur **Create New Version** yang sudah ada. Setelah evaluasi hitungan mulai dari 0 (hanya sesi yang ditutup setelah evaluasi yang dihitung); riwayat semua kemunculan dan evaluasi tetap tampil di detail (`GET /question-analysis/detail?code=`).

### Susunan tampilan (Fase 2.5 — mengikuti komponen aplikasi referensi)
Gaya visual tetap sederhana (UI final dari Google Stitch); yang penting **komponennya** ada:
- **Question Bank** (Examiner: soal sendiri, Exam Manager: semua soal = halaman review):
  - kartu statistik: Total, Level 1 (Easy), Level 2 (Medium), Level 3 (Hard), + jumlah per status;
  - filter: cari teks/kode, aircraft, ATA, level (tombol segmen All/1/2/3), status;
  - daftar soal berupa **kartu**: `kode · Level · aircraft · ATA · jumlah opsi`, teks soal, opsi dengan kunci ditandai, tombol lihat/sembunyikan **Reference**, tombol aksi sesuai role & status (Edit, Duplicate, Delete, Approve, Request Revision, Retire, History);
  - tambah/edit/duplikat soal lewat **modal** (bukan halaman terpisah).
- **Excel Import/Export**: halaman tersendiri (download template, import, export dengan filter).
- **Exam Generator** (Exam Manager): satu halaman berisi pilihan mode **Rule-based (generate acak)** / **Manual pick**, rule builder (aircraft + daftar aturan ATA/level/jumlah dengan cek stok live), data sesi (title, exam number, course code), tombol Generate, lalu **preview soal terpilih** (dikelompokkan per ATA) dengan tombol Reshuffle / Pick per soal.
- **Exam Sessions**: daftar sesi (riwayat) → detail sesi (peserta, open/close, hasil) seperti sekarang.

## Fase 3a — Course, materi belajar & progress

Desain: `docs/superpowers/specs/2026-12-16-lms-courses-materials-design.md`. Course = satu batch pelatihan untuk **satu aircraft**, dikelola Exam Manager: siswa terdaftar, materi per ATA chapter, sesi ujian yang terhubung, dan tabel progress.

### Tabel
| Tabel | Field utama | Keterangan |
|---|---|---|
| `course` | id, aircraft_type, title, course_code, description, status (`active`/`archived`), created_by, created_at | `course_code` sama artinya dengan `exam_session.course_code` (tidak unik) |
| `course_student` | course_id, student_id, added_at | unik per pasangan |
| `course_material` | course_id, ata_chapter (NULL = "General"), title, file_path, original_name, content_type, size_bytes, sort_order, is_active, uploaded_by, uploaded_at | **tidak pernah dihapus**, cukup dinonaktifkan (riwayat progress tetap) |
| `material_view` | material_id, student_id, first_opened_at, last_opened_at, open_count | progress = materi **pernah dibuka** (tanpa durasi baca) |
| `course_exam_session` | course_id, session_id (unik) | tabel penghubung (bukan kolom baru di `exam_session`, supaya database lama tidak perlu di-reset) |

### Aturan
- File materi: **PDF, PNG, JPEG, WEBP, MP4**, dicek dari **isi file** (`detect_material_type()` di `routers/materials.py`), maks **200 MB**. Disimpan di `storage/course_materials/{course_id}/{uuid}.{ext}` — **bukan** folder statis.
- File hanya bisa dibuka lewat `GET /api/materials/{id}/file`: Exam Manager selalu boleh; student hanya kalau **terdaftar** di course yang **active** dan materinya aktif (`can_open_material()`). Saat student membuka, `material_view` dicatat. Endpoint mendukung HTTP Range (video bisa di-seek).
- ATA materi harus milik aircraft course. Aircraft course **tidak bisa diubah** setelah course punya materi.
- Sesi ujian yang dihubungkan harus aircraft yang sama; 1 sesi hanya boleh di 1 course.
- Course `archived`: hilang dari student, data tetap untuk Exam Manager.
- Progress per student: jumlah materi aktif yang pernah dibuka (`n / total`), aktivitas terakhir, dan skor/PASS-REMEDIAL tiap sesi ujian yang terhubung.

### Halaman
- Exam Manager: menu **Courses** (`manager/courses.html`) → detail `manager/course.html?id=` (data course, Materials per ATA + upload/urutkan/nonaktifkan, Students, Exam sessions, Progress).
- Student: menu **My Courses** (`student/courses.html`) → `student/course.html?id=` (materi per ATA dengan tanda "Opened", daftar ujian course).

## Proyek Terkait (HANYA referensi kebutuhan fitur — jangan ambil kode)

Pengecualian (disetujui user 16 Des 2026): tata letak PDF naskah soal (`exam_paper_pdf.py`) dan lembar jawaban (`answer_sheet_pdf.py`) disalin/diadaptasi dari `exam-generator/core/`. Folder `exam-generator/` sendiri **tidak diubah**.


- `exam-generator-app` — aplikasi Python/.exe lama untuk generate soal Excel→PDF + scan lembar jawaban.
- `exam-system` — rencana sistem ujian berbasis komputer, cikal bakal topologi 26 PC + 1 server.

## Yang BELUM diputuskan (tanyakan ke user sebelum asumsi)

- Desain UI final — **sudah diputuskan pakai Google Stitch**, dibuat oleh user. Sampai file Stitch tersedia, prioritaskan API; UI cukup sederhana dan fungsional. Cara integrasi ada di `PLAN.md`.
- ~~Fitur "generate soal otomatis"~~ — **sudah dijelaskan user**: yang dimaksud adalah **generate ujian** dari blueprint (Fase 2), bukan membuat soal otomatis. Field `source` sekarang `manual`/`imported`.
