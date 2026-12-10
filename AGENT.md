# AGENT.md — Konteks Project: LMS Question Bank (Fase 1)

Dokumen ini adalah konteks untuk AI coding agent (Antigravity/Claude Code) yang mengerjakan project ini. Baca seluruh file ini **dan** `PLAN.md` sebelum mulai coding.

> **Konvensi penamaan:** seluruh entitas project (nama tabel, nama field, nama endpoint, label status, enum, label UI) ditulis dalam **Bahasa Inggris**, karena project berpotensi dipakai/dikembangkan oleh orang luar negeri. Penjelasan naratif di dokumen ini boleh Bahasa Indonesia, tapi apa pun yang masuk ke kode WAJIB Bahasa Inggris.

> **Pembagian dokumen:** `AGENT.md` = konteks, arsitektur, skema database, aturan bisnis. `PLAN.md` = struktur folder, spesifikasi API, checklist pekerjaan. Kalau ada yang terlihat bertentangan, **tanyakan ke user** — jangan menebak.

## Ringkasan Project

Project ini adalah cikal bakal **LMS (Learning Management System)** offline untuk pelatihan airline. **Project ini dibangun dari 0 (fresh codebase)** — BUKAN menggabungkan atau memakai ulang kode dari 2 aplikasi lama milik user (Exam Generator & Bank Soal). Dua aplikasi lama itu hanya jadi **referensi kebutuhan fitur**, bukan sumber kode. Jangan import, port, atau salin kode dari project lain.

Jangka panjang: project ini akan berkembang jadi LMS penuh (ujian online untuk siswa, analisis hasil, dsb). **Fase saat ini HANYA fokus ke fitur Question Bank**, dengan 2 role aktif: **Examiner** dan **Exam Manager**. Role **Student** dan alur pengerjaan ujian BELUM digarap — jangan implementasikan kecuali diminta eksplisit.

## Konteks Lingkungan (penting untuk arsitektur)

- Aplikasi **harus berjalan full offline** — tidak ada koneksi internet sama sekali, baik di server maupun client.
- Topologi akhir: **26 PC client + 1 PC server** (PC Exam Manager), terhubung via kabel LAN.
- Arsitektur: **client-server berbasis browser**
  - Backend + web server berjalan di 1 PC server, bind ke `0.0.0.0:8000` supaya bisa diakses dari LAN.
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

## Role & Login

| Role | Cara login | Siapa yang membuat akunnya |
|---|---|---|
| `exam_manager` | `id_number` + **password** | **Script setup** (CLI) saat instalasi di PC server |
| `examiner` | `id_number` saja | **Exam Manager** lewat menu Account Management |
| `student` (fase LMS) | `id_number` saja | **Exam Manager** (belum diimplementasikan) |

- **Tidak ada registrasi mandiri.** `id_number` yang tidak terdaftar atau akunnya `is_active = false` → login ditolak (401).
- Exam Manager **wajib** password karena punya hak approve & kelola akun. Examiner/Student tanpa password karena lingkungan offline dan akses fisik ruangan sudah terbatas.
- Akun Exam Manager pertama (dan tambahan) dibuat lewat CLI, contoh: `lms-server.exe create-manager` → minta `id_number`, `name`, password (input tersembunyi + konfirmasi). Exam Manager **tidak** bisa membuat akun Exam Manager lain lewat UI di fase 1.

**Examiner**: input soal baru, import soal dari Excel, upload gambar opsional, edit soal miliknya yang berstatus `draft`/`needs_revision`, membuat versi baru dari soal `approved`, export soal miliknya.
**Exam Manager**: review soal (approve / request revision), retire soal approved, import soal (langsung `approved`, untuk migrasi bank soal lama), export semua soal, kelola akun Examiner, kelola master data.

## Skema Database (Fase 1)

Semua datetime disimpan dalam **UTC** (timezone-aware), dikonversi ke waktu lokal hanya di frontend.

### Tabel `account`
| Field | Tipe | Keterangan |
|---|---|---|
| id | int PK autoincrement | |
| id_number | varchar, unique | kredensial login |
| name | varchar | |
| role | enum | `examiner`, `exam_manager`, `student` |
| password_hash | varchar, nullable | **wajib** untuk `exam_manager`, **NULL** untuk role lain |
| is_active | bool, default true | akun nonaktif tidak bisa login. Akun **tidak pernah dihapus** (karena direferensikan FK) |
| created_at | datetime | |

### Tabel master data: `aircraft_type`, `ata_chapter`, `level`
Ketiganya struktur sama, dikelola Exam Manager, ditampilkan sebagai **dropdown** di form soal.

| Field | Tipe | Keterangan |
|---|---|---|
| id | int PK | |
| code | varchar, unique | nilai yang disimpan di tabel `question`, contoh: `A320` / `21` / `B1`. **Tidak bisa diubah** setelah dibuat |
| name | varchar | label tampilan, contoh: `Airbus A320` / `Air Conditioning` / `Category B1` |
| is_active | bool, default true | master nonaktif tidak muncul di dropdown soal baru, tapi soal lama tetap valid. Master data **tidak dihapus**, cukup dinonaktifkan |

Format `code`: huruf besar, angka, `_` dan `-` saja (otomatis diubah ke huruf besar).

### Tabel `question`
| Field | Tipe | Keterangan |
|---|---|---|
| id | **int PK autoincrement** | ID teknis, stabil, dipakai semua FK |
| code | varchar, index (BUKAN unique di database) | kode soal, **diisi manual oleh user, wajib**, maks. 50 karakter. Lihat aturan kode soal di bawah |
| question_text | text | |
| options | JSON | `{"A": "...", "B": "...", "C": "..."}` — 3 atau 4 key, BUKAN kolom terpisah |
| correct_answer | char(1) | harus salah satu key di `options` |
| option_count | int | 3 atau 4 — **dihitung server** dari jumlah key `options`, tidak dikirim client |
| aircraft_type | varchar | harus ada & aktif di master `aircraft_type.code` |
| ata_chapter | varchar | harus ada & aktif di master `ata_chapter.code` |
| level | varchar | harus ada & aktif di master `level.code` |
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
| data_after | JSON | snapshot seluruh field `question` SESUDAH aksi |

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
| — | create | `draft` | Examiner |
| — | import | `draft` (oleh Examiner) / **`approved`** (oleh Exam Manager) | Examiner / Exam Manager |
| `draft` | edit | `draft` | Examiner pemilik |
| `needs_revision` | edit | **`draft`** (otomatis, supaya masuk lagi ke antrian review) | Examiner pemilik |
| `draft` | approve | `approved` | Exam Manager |
| `draft` | request-revision | `needs_revision` | Exam Manager |
| `approved` | retire | `retired` | Exam Manager |
| `draft` | delete | (hapus permanen) | Examiner pemilik |

Transisi lain apa pun → error `INVALID_STATUS_TRANSITION` (409). Contoh: approve soal `needs_revision` (harus diedit dulu oleh Examiner), edit soal `approved`, hapus soal `needs_revision`.

### Soal `approved` bersifat immutable
- Soal `approved` **tidak bisa diedit dan tidak bisa dihapus**. Alasannya: di fase LMS, `session_question` dan `answer` merujuk ke `question.id` — kalau isinya berubah, hasil ujian lama jadi tidak valid.
- Untuk memperbaiki soal approved, Examiner membuat **versi baru**: `POST /questions` dengan `previous_version_id` = id soal lama. Versi baru mulai dari `draft` dan melewati alur review normal. Kalau soal lama punya gambar, versi baru cukup **memakai path gambar yang sama** (tidak perlu menyalin file). Examiner tetap bisa mengganti gambarnya.
- Saat versi baru di-**approve**, soal lama **otomatis** berubah ke `retired` (dalam transaksi yang sama, tercatat di `question_log` dengan action `retire`).
- Exam Manager juga bisa me-retire soal approved secara manual.
- Soal `retired` tetap tersimpan selamanya, tidak dipakai untuk generate ujian, tapi tetap bisa dilihat & dicari.

### Kode soal (`question.code`)
- **Diisi manual oleh user dan wajib** (user sudah punya kode soal sendiri dari bank soal lama). Tidak ada format wajib; maks. 50 karakter, spasi di awal/akhir dibuang.
- **Unik di antara soal yang belum `retired`** (lintas semua Examiner). Kode soal yang sudah `retired` boleh dipakai lagi.
- **Versi baru memakai kode yang SAMA** dengan soal yang digantikannya (kode disalin server, tidak bisa diubah). Ini sengaja, supaya analisis hasil ujian per kode soal tetap nyambung antar versi. Karena itu hanya boleh ada 1 versi baru yang pending per soal.
- Soal `draft`/`needs_revision` biasa (bukan versi baru) boleh diganti kodenya saat edit, selama tetap unik.
- Karena aturan di atas, keunikan dicek di aplikasi (`check_code_available()`), bukan unique constraint database.

### Import & export Excel
- Template `.xlsx` didownload dari aplikasi (tombol "Download Import Template"), jadi user tidak perlu mencari file template. Isinya 3 sheet: `Questions` (header kolom), `Instructions` (cara isi), `Master Data` (daftar kode master data aktif).
- Kolom: `code, aircraft_type, ata_chapter, level, question_text, option_a, option_b, option_c, option_d, correct_answer`. `option_d` kosong = soal 3 opsi.
- Import **all-or-nothing**: kalau ada 1 baris salah, tidak ada yang disimpan, dan semua error dikembalikan per nomor baris.
- Validasi sama persis dengan form (master data aktif, kode unik — termasuk duplikat di dalam file yang sama).
- Status hasil import: oleh **Exam Manager → `approved`** (migrasi bank soal lama yang sudah terverifikasi); oleh **Examiner → `draft`** (perlu review). Tercatat di `question_log` dengan action `import`.
- Gambar tidak ikut di-import; di-upload per soal setelahnya.
- Export memakai filter yang sama dengan list soal (Examiner hanya soal miliknya). Kolom sama dengan template + kolom info (`status, image, created_by, approved_at`) yang diabaikan saat import. Teks yang diawali `=` disimpan sebagai teks, bukan rumus Excel.

### Validasi soal
- `options` harus 3 atau 4 key, key harus berurutan persis `A,B,C` atau `A,B,C,D`. Value tidak boleh kosong (setelah trim) dan tidak boleh duplikat.
- `correct_answer` harus salah satu key di `options`.
- `option_count` dihitung server, tidak diterima dari client.
- `aircraft_type`, `ata_chapter`, `level` harus ada di master data dan `is_active = true` (untuk create & edit).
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

## Skema Database (fase LMS berikutnya — JANGAN diimplementasikan di fase 1)

Desain (diperbarui sesuai kebutuhan user, Des 2026):
- `exam_blueprint` (id, name, aircraft_type, created_by (role exam_manager), created_at)
- `blueprint_detail` (id, blueprint_id FK, ata_chapter, **level**, question_count) — satu baris per kombinasi ATA + level
- `exam_session` (id, blueprint_id FK, duration_minutes, date, status)
- `session_question` (session_id FK, question_id FK) — seleksi random soal **`approved`** per ATA, SAMA untuk semua peserta dalam 1 sesi
- `participant_session` (id, session_id FK, account_id FK (role=student), status, login_time, submit_time)
- `delivered_question` (participant_session_id FK, question_id FK, ata_order, order_in_ata, display_number) — hasil SHUFFLE per peserta, hanya ubah urutan tampil
- `answer` (participant_session_id FK, question_id FK, selected_answer, is_correct)
- `result` (participant_session_id FK, score, correct_count, wrong_count, duration_seconds)

Aturan fase LMS (referensi):
- **Blueprint** — contoh dari user: ujian aircraft `A330` butuh ATA 20 level 1 = 5 soal, ATA 20 level 2 = 3 soal, ATA 21 level 4 = 5 soal → 3 baris `blueprint_detail`. Satu blueprint = satu aircraft type; level ditentukan per baris. **Blueprint dibuat dan di-generate oleh Exam Manager** (keputusan user).
- **Generate**: untuk setiap baris blueprint, sistem mengambil soal `approved` (bukan `retired`) yang cocok (aircraft_type + ata_chapter + level) secara **acak** sebanyak `question_count` → disimpan di `session_question`. Soal yang terpilih **SAMA untuk semua peserta** dalam 1 sesi.
- **Validasi generate**: kalau soal `approved` untuk suatu kombinasi kurang dari `question_count` → generate GAGAL, tampilkan kombinasi mana yang kurang dan berapa kurangnya.
- **Shuffle 2 layer per peserta** (dilakukan saat peserta mulai ujian):
  - layer 1: urutan **kelompok ATA** diacak (misal peserta 1: ATA 21 lalu ATA 20; peserta 2: ATA 20 lalu ATA 21);
  - layer 2: urutan soal **di dalam** tiap ATA diacak (soal dari level berbeda tapi ATA sama berada dalam 1 kelompok);
  - soal tetap **dikelompokkan per ATA** (tidak dicampur antar ATA), nomor tampil (`display_number`) berurutan 1..N sesuai hasil acak;
  - hasilnya: soalnya sama, tapi urutan kemungkinan berbeda untuk tiap peserta.
  - **urutan opsi jawaban (A/B/C/D) TIDAK diacak** — tampil persis seperti di bank soal (keputusan user).
- **Durasi ujian** = `total question_count × 1.5 menit`.
- **Skor** = `FLOOR((correct_count / total_question_count) × 100)`.

## Proyek Terkait (HANYA referensi kebutuhan fitur — jangan ambil kode)

- `exam-generator-app` — aplikasi Python/.exe lama untuk generate soal Excel→PDF + scan lembar jawaban.
- `exam-system` — rencana sistem ujian berbasis komputer, cikal bakal topologi 26 PC + 1 server.

## Yang BELUM diputuskan (tanyakan ke user sebelum asumsi)

- Desain UI final — **sudah diputuskan pakai Google Stitch**, dibuat oleh user. Sampai file Stitch tersedia, prioritaskan API; UI cukup sederhana dan fungsional. Cara integrasi ada di `PLAN.md`.
- ~~Fitur "generate soal otomatis"~~ — **sudah dijelaskan user**: yang dimaksud adalah **generate ujian** dari blueprint (Fase 2), bukan membuat soal otomatis. Field `source` sekarang `manual`/`imported`.
