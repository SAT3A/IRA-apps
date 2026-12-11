# Login Test Backend (FastAPI + PostgreSQL)

Backend service berbasis **FastAPI** untuk login dan registrasi yang terhubung ke database **PostgreSQL** di AWS EC2 dengan tabel `user` (`id`, `username`, `password`). Semua password disimpan dalam bentuk hash **bcrypt** (cost 12).

## Struktur Project

```text
login-test/
├── .venv/                  # Python virtual environment
├── app/
│   ├── __init__.py
│   ├── config.py           # Loader konfigurasi .env & URL PostgreSQL
│   ├── database.py         # Engine SQLAlchemy, SessionLocal, get_db
│   ├── models.py           # Model ORM tabel user (id, username, password)
│   ├── schemas.py          # Skema request & response Pydantic
│   ├── security.py         # Hashing bcrypt & auto-generate password
│   └── main.py             # Aplikasi FastAPI & 3 endpoint utama
├── tests/
│   └── test_api.py         # Pengujian endpoint dengan pytest
├── .env                    # Konfigurasi database (isi kredensial EC2 di sini)
├── .env.example            # Template konfigurasi .env
├── .gitignore
├── requirements.txt
└── requirements-dev.txt
```

## Konfigurasi Database AWS EC2

Edit file `.env` dan isi detail koneksi PostgreSQL yang berjalan di EC2 Anda:

```env
DB_HOST=your-ec2-public-ip-or-dns
DB_PORT=5432
DB_NAME=your_database_name
DB_USER=your_db_username
DB_PASSWORD=your_db_password
DB_SSLMODE=prefer
```

> **Catatan AWS EC2:** Jika menjalankan backend ini dari komputer lokal, pastikan Security Group EC2 sudah mengizinkan inbound TCP pada port `5432` (atau port PostgreSQL Anda) dan PostgreSQL `pg_hba.conf` mengizinkan koneksi dari IP Anda.

## Menjalankan Server dengan Virtual Environment

Di **Windows PowerShell**:

1. Aktifkan virtual environment:
   ```powershell
   .venv\Scripts\Activate.ps1
   ```
   *(Jika muncul error ExecutionPolicy saat aktivasi script, jalankan langsung executable-nya tanpa aktivasi:)*
   ```powershell
   .venv\Scripts\uvicorn.exe app.main:app --reload
   ```

2. Jika `.venv` sudah aktif, jalankan server FastAPI:
   ```powershell
   uvicorn app.main:app --reload
   ```

## Swagger UI & Daftar Endpoint

Setelah server berjalan, cukup buka `http://127.0.0.1:8000` di browser dan akan otomatis diarahkan (redirect) ke Swagger UI:
- **Swagger UI:** `http://127.0.0.1:8000/docs` (otomatis dari `http://127.0.0.1:8000`)

Endpoint yang tersedia:
1. `POST /login`
   - Body: `{"username": "...", "password": "..."}`
   - Verifikasi password hash di tabel `user`, mengembalikan status login berhasil beserta `id` dan `username`.
2. `POST /register`
   - Body: `{"username": "...", "password": "..."}`
   - Meng-hash password dengan `bcrypt` sebelum disimpan ke tabel `user`.
3. `POST /register/auto-password`
   - Body: `{"username": "..."}`
   - Meng-generate password acak 12 karakter secara otomatis, menyimpan versi hash ke database, dan mengembalikan `username` beserta `generated_password` di response.

## Migrasi Tabel ke Database Baru

Jika database PostgreSQL baru belum memiliki tabel `user` (atau masih memakai tabel lama `login_test`), jalankan script migrasi berikut setelah mengisi [.env](.env):

```powershell
.venv\Scripts\python.exe migrate.py
```

Script ini idempotent (aman dijalankan berulang kali): jika tabel `login_test` ada, akan otomatis di-rename menjadi `user`; jika belum ada, akan membuat tabel `user` (`id`, `username`, `password`).

> **Catatan PostgreSQL:** `user` merupakan reserved keyword di PostgreSQL. Jika menjalankan query SQL manual (misalnya di `psql` atau DBeaver), gunakan tanda kutip ganda: `SELECT * FROM "user";`.

## Menjalankan Test

```powershell
.venv\Scripts\pytest -v
```
