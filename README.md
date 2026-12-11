# Login Test Backend (FastAPI + PostgreSQL)

Backend service berbasis **FastAPI** untuk login dan registrasi yang terhubung ke database **PostgreSQL** di AWS EC2 dengan tabel `login_test` (`id`, `username`, `password`). Semua password disimpan dalam bentuk hash **bcrypt** (cost 12).

## Start SageMaker Notebook Instance

Halaman `/engine` membaca status notebook melalui `DescribeNotebookInstance`.
Tombol **Start notebook** memanggil `StartNotebookInstance` hanya ketika status
`Stopped`. Start adalah operasi **write**, dapat menimbulkan biaya, dan
permintaan yang diulang dapat ditolak jika status sudah berubah. Status diperbarui
setiap 15 detik; permintaan diterima tidak berarti notebook sudah `InService`.

Konfigurasi environment pada EC2:

- `IRA_NOTEBOOK`: nama notebook lab yang tepat, tanpa ARN.
- `AWS_DEFAULT_REGION`: region notebook, misalnya `ap-southeast-3`.
- `SESSION_SECRET`: secret acak yang stabil untuk menandatangani session.
- `SESSION_HTTPS_ONLY=true` saat web diakses melalui HTTPS.

Install dependency dari `requirements.txt` pada environment aplikasi. Gunakan
instance profile EC2 dengan izin `sagemaker:DescribeNotebookInstance` dan
`sagemaker:StartNotebookInstance` pada ARN notebook yang dituju. Boto3 memakai
credential chain AWS: pastikan environment atau shared credentials di EC2 tidak
menimpa instance role dengan identitas lain. Jangan menaruh AWS access key di
kode atau file konfigurasi.

**Batas tahap ini:** tidak ada stop, request S3, runner, atau retraining dalam
aplikasi. Lifecycle notebook yang sudah ada tetap berjalan setiap start dan
dapat menjalankan runner jika sudah dipasang. Jika runner belum ada, notebook
tidak berhenti sendiri; siapkan stop manual melalui identitas yang berwenang.
Pemeriksaan status sebelum start bukan lock atomik; konflik ditangani oleh AWS.
Jika respons start gagal atau timeout, periksa status sebelum mencoba lagi.

**Keamanan:** saat ini semua user yang login dapat menekan Start dan endpoint
registrasi masih terbuka; role engineer belum tersedia. Batasi akses untuk lab,
dan jangan gunakan untuk production sebelum autentikasi, otorisasi, HTTPS, dan
akses registrasi diperkuat. Status dan aktivitas belum menjadi audit log.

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

Setelah server berjalan, buka `http://127.0.0.1:8000` untuk login dan halaman notebook.
- **Swagger UI:** `http://127.0.0.1:8000/docs`

Endpoint yang tersedia:
1. `POST /login`
   - Body: `{"username": "...", "password": "..."}`
   - Verifikasi password hash di tabel `login_test`, mengembalikan status login berhasil beserta `id` dan `username`.
2. `POST /register`
   - Body: `{"username": "...", "password": "..."}`
   - Meng-hash password dengan `bcrypt` sebelum disimpan ke tabel `login_test`.
3. `POST /register/auto-password`
   - Body: `{"username": "..."}`
   - Meng-generate password acak 12 karakter secara otomatis, menyimpan versi hash ke database, dan mengembalikan `username` beserta `generated_password` di response.

## Migrasi Tabel ke Database Baru

Jika database belum memiliki tabel `login_test`, jalankan setelah mengisi `.env`:

```bash
python migrate.py
```

Script ini membuat tabel `login_test` jika belum ada dan tidak mengganti nama tabel yang sudah ada.

## Menjalankan Test

```powershell
.venv\Scripts\pytest -v
```
