# MONALISA — Monitoring Alat & Bahan Laboratorium Siswa (v2.0.0)

**MONALISA** (dikembangkan dari basis *NetLab TKJ*) adalah aplikasi web berbasis **Python (Flask)** untuk manajemen inventaris aset tetap, bahan habis pakai/sparepart, peminjaman cepat berbasis QR Code kamera HP/laptop, *stock opname* akhir semester, log *troubleshooting*/perbaikan perangkat, notifikasi otomatis, serta pelaporan periodik yang terintegrasi dengan **Web Service Dapodik** untuk lingkungan SMK (khususnya jurusan Teknik Komputer dan Jaringan / TKJ).

---

## Fitur Utama

1. **Integrasi Web Service Dapodik (Dual-Mode & Periodik):**
   - Menarik data **Sekolah, Rombongan Belajar, GTK (Guru/Tendik), dan Peserta Didik** secara otomatis dengan paginasi penuh (`live` mode) maupun data simulasi (`mock` mode).
   - Dilengkapi **NPSN Guard** (mencegah tertimpanya data antar sekolah), **Soft Delete** untuk siswa keluar/lulus dan guru mutasi, deteksi otomatis **`semester_id`** aktif, **Riwayat Rombel Siswa**, serta *snapshot* kelas/jabatan/instansi saat transaksi terjadi.
2. **Manajemen Aset Tetap, Stock Opname, & Status `Afkir`:**
   - Input aset satuan, **Batch Generator 1-Klik**, **Import CSV Excel** (otomatis mendeteksi pemisah `,` dan `;`), serta manajemen **Kategori Anti-Duplikat** dengan *cascade rename*.
   - **Stock Opname Akhir Semester (`/stock-opname`):** Audit fisik kondisi perangkat per semester, sinkronisasi otomatis kondisi ke master barang, cetak Berita Acara PDF, dan ekspor CSV.
   - **Status `Afkir`:** Mengarsipkan perangkat rusak total/dihapusbukukan tanpa merusak riwayat peminjaman dan perbaikan masa lalu.
3. **Manajemen Bahan Habis Pakai & Sparepart (`/bahan`):**
   - Mendata stok bahan praktik (misal Kabel UTP dalam *meter*, konektor RJ45 dalam *pcs*) dan komponen *sparepart* (RAM, SSD, PSU).
   - Mencatat **Stok Masuk**, **Stock Opname Bahan**, **Pemakaian Praktik** (terhubung ke data Siswa/Guru Dapodik), serta **Pemakaian Perbaikan Perangkat** (terhubung langsung ke tiket perbaikan perangkat target), lengkap dengan pengurangan stok atomik dan peringatan **Stok Menipis**.
4. **Cetak Label QR Dinamis & Scan Kamera HP/Laptop:**
   - Cetak stiker QR massal dengan preset ukuran (**Kecil** untuk tang crimping/tester, **Sedang** untuk router/switch, **Besar** untuk PC/rak server, atau *slider custom* + Mode Ringkas).
   - Peminjaman mandiri melalui kamera HP/laptop (`html5-qrcode`) atau USB Barcode Scanner, dilengkapi penguncian atomik database untuk mencegah *double-booking*.
5. **Multi-Role Login & Delegasi Hak Akses:**
   - Portal login terpisah untuk **Admin/GTK** (Username / NIP / NUPTK / NIK), **Siswa** (NISN), dan **Tamu Luar** (kode akses dengan masa berlaku).
   - Delegasi role massal (`Admin`, `Kepala Program`, `Kepala Sekolah`, `Teknisi/Toolman`, `Guru`).
6. **Log Perbaikan, Pelaporan, & Notifikasi Otomatis:**
   - Tiket perbaikan otomatis dibuat saat barang dikembalikan *Rusak Berat*, dan mendukung pencatatan pemakaian *sparepart* langsung dari tiket perbaikan.
   - Laporan per Semester/Tahun Ajaran & rentang tanggal, peringkat *Top 5 Alat Sering Dipinjam & Sering Rusak*, ekspor CSV Excel, serta cetak PDF ber-kop sekolah.
   - **Notifikasi Real-Time & Pengingat Harian (`/notifikasi`):** Integrasi **Telegram Bot** & **Webhook/WhatsApp Gateway** (Fonnte/WAHA/n8n) untuk laporan kerusakan, stok menipis, peminjaman, dan rekap pinjaman melewati batas jam (`flask send-reminders`).
7. **Backup, Restore Lintas DBMS, & HTTPS Otomatis:**
   - **Universal Snapshot (`.json.gz`)** lewat menu `/backup` dan CLI `flask backup-db` (kompatibel untuk migrasi antar SQLite, MariaDB, dan PostgreSQL, retensi 14 arsip terbaru, serta fitur Reset Data Aman dengan *auto-backup* & konfirmasi ganda).
   - **Auto-Generate Sertifikat TLS ber-SAN (`deploy/generate_cert.py`):** Membentuk Root CA lokal & sertifikat server HTTPS secara *offline* (lengkap dengan rute unduh `/ca.crt` untuk HP siswa).

---

## Kebutuhan Minimum Sistem

### 1. Perangkat Keras Server (*On-Premise* / VM / Mini PC)
| Komponen | Minimum | Direkomendasikan (1.000+ Siswa) |
| :--- | :--- | :--- |
| **CPU** | Dual-Core 2.0 GHz (x86_64 / ARM64) | Quad-Core 2.4 GHz+ |
| **RAM** | 1 GB | 2 GB – 4 GB *(terutama jika 1 server dengan MariaDB/PostgreSQL & Docker)* |
| **Penyimpanan** | 10 GB ruang kosong | 20 GB+ SSD *(untuk OS, image Docker, & arsip backup DB)* |
| **Jaringan** | LAN / Wi-Fi Sekolah | Terhubung LAN ke server Dapodik (port `5774`) & Wi-Fi lab siswa |

### 2. Perangkat Lunak
- **Sistem Operasi:** Ubuntu Server 22.04/24.04 LTS / Debian 12 *(direkomendasikan)*, atau Windows Server / Windows 10/11 Pro.
- **Python:** Python 3.10 – 3.14 (`pip` dan `venv`) — *atau* **Docker Engine 24+** & **Docker Compose v2**.
- **Basis Data (Pilih Salah Satu):** MariaDB 10.6+, MySQL 8.0+, PostgreSQL 14+, atau SQLite 3 (default).
- **Reverse Proxy & HTTPS:** Nginx dengan sertifikat dari `deploy/generate_cert.py` atau Let's Encrypt (wajib HTTPS agar kamera HP siswa aktif).

---

## Struktur Proyek

```text
monalisa/
├── app.py                   # Aplikasi utama Flask, RBAC, API, CLI (init-db, backup-db, send-reminders), /health, /ca.crt
├── config.py                # Konfigurasi .env, normalisasi driver PostgreSQL, SECRET_KEY persisten, & versi aplikasi
├── models.py                # 19 model SQLAlchemy ORM lintas SQLite, MySQL, MariaDB, dan PostgreSQL
├── dapodik_sync.py          # Modul sinkronisasi REST API Dapodik, deteksi semester, & riwayat kelas
├── backup_manager.py        # Backup/restore universal (.json.gz), retensi otomatis, & reset database aman
├── notif_service.py         # Layanan notifikasi Telegram Bot, Webhook/WA Gateway, & pengingat harian
├── run_prod.py              # Runner WSGI produksi (Waitress) untuk sistem konvensional Windows/Linux
├── Dockerfile               # Image Python 3.12-slim + Gunicorn + healthcheck (dengan opsi komentar PostgreSQL)
├── docker-compose.yml       # Orkestrasi web + Nginx HTTPS + profil opsional mariadb & postgres
├── docker-entrypoint.sh     # Wait-for-DB, auto-generate sertifikat HTTPS, init-db, & start Gunicorn
├── requirements.txt         # Daftar paket Python (Flask, SQLAlchemy, PyMySQL, psycopg, Waitress, Gunicorn)
├── .env.example             # Template konfigurasi environment
├── .gitignore               # Pengecualian .env, instance/, *.db, venv/, sertifikat privat
├── .dockerignore            # Pengecualian file lokal saat build image Docker
├── data/
│   └── mock_dapodik.json    # Data simulasi untuk mode mock/pengujian
├── deploy/
│   ├── generate_cert.py     # Generator otomatis Root CA & sertifikat TLS server ber-SAN (offline)
│   ├── nginx.docker.conf    # Konfigurasi Nginx HTTPS + auto-redirect HTTP/497 untuk Docker
│   ├── nginx.local.conf     # Konfigurasi Nginx HTTPS untuk instalasi konvensional
│   └── certs/               # Lokasi penyimpanan sertifikat TLS (diabaikan Git)
└── templates/               # 20 template HTML Jinja2 + Bootstrap 5 (collapsible sidebar & footer versi)
```

---

## Konfigurasi Environment (`.env`)

Salin `.env.example` menjadi `.env` sebelum menjalankan aplikasi:

```ini
# Jika dikosongkan, aplikasi otomatis men-generate key persisten di .env atau instance/.secret_key
SECRET_KEY=ganti-dengan-string-acak-yang-sangat-panjang-dan-rahasia

# Identitas & Versi Footer
APP_VERSION=2.0.0
APP_COPYRIGHT=MONALISA — Lab TKJ

# Pilih salah satu database (kosongkan DATABASE_URL untuk memakai SQLite di instance/lab_tkj.db):
# 1. MariaDB / MySQL:
DATABASE_URL=mysql+pymysql://tkj_user:tkj_pass@127.0.0.1:3306/netlab_tkj
# 2. PostgreSQL (otomatis dinormalisasi ke driver psycopg v3):
# DATABASE_URL=postgresql+psycopg://tkj_user:tkj_pass@127.0.0.1:5432/netlab_tkj

# Keamanan cookie HTTPS (set 1 jika diakses via Nginx HTTPS, set 0 jika pengujian HTTP lokal)
USE_SECURE_COOKIE=0

# IP LAN / Domain Server untuk Subject Alternative Name (SAN) sertifikat HTTPS otomatis
CERT_SAN_IPS=192.168.1.20
CERT_SAN_DOMAINS=monalisa.tkj.local

# Pengaturan awal Dapodik (dapat diubah langsung lewat menu Web UI setelah login)
DAPODIK_MODE=mock
DAPODIK_URL=http://192.168.1.10:5774
DAPODIK_NPSN=20339165
DAPODIK_TOKEN=token-webservice-dapodik-sekolah
```

---

## Cara Menjalankan Cepat (Mode Uji Coba / Development Lokal)

Untuk mencoba aplikasi di laptop/PC lokal tanpa Docker atau Nginx:

```bash
git clone https://github.com/rizkina/monalisa.git
cd monalisa

python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# Linux / Mac:        source venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python app.py
```

Buka browser ke **`http://127.0.0.1:5000`**, lalu login dengan akun default **`admin`** / **`admin123`**.

---

## Cara Deploy & Menjalankan Mode Production

> **Catatan Penting:** Jangan gunakan `python app.py` (*development server*) untuk pemakaian aktif di sekolah. Gunakan salah satu opsi produksi di bawah ini.

### Opsi 1: Deploy dengan Docker & Docker Compose *(Direkomendasikan)*

Repositori ini sudah dilengkapi `Dockerfile`, `docker-entrypoint.sh`, `docker-compose.yml`, dan konfigurasi **Nginx HTTPS otomatis**.

1. **Siapkan `.env`:**
   ```bash
   cp .env.example .env
   ```
   Sesuaikan minimal `USE_SECURE_COOKIE=1` dan `CERT_SAN_IPS=<IP_LAN_SERVER>` (misal `192.168.1.20`) agar sertifikat HTTPS otomatis mengenali IP server dan kamera HP siswa langsung menyala.

2. **Jalankan container sesuai database pilihan:**
   - **Mode SQLite (Default, database persisten di `./instance`):**
     ```bash
     docker compose up -d --build
     ```
   - **Mode MariaDB Container** *(isi `DATABASE_URL=mysql+pymysql://tkj_user:tkj_pass@mariadb:3306/netlab_tkj` di `.env`)*:
     ```bash
     docker compose --profile mariadb up -d --build
     ```
   - **Mode PostgreSQL Container** *(isi `DATABASE_URL=postgresql+psycopg://tkj_user:tkj_pass@postgres:5432/netlab_tkj` di `.env`)*:
     ```bash
     docker compose --profile postgres up -d --build
     ```

3. **Cek status, log, update, & stop container:**
   ```bash
   docker compose ps
   docker compose logs -f web

   # Jika ada pembaruan kode dari GitHub:
   git pull && docker compose up -d --build

   # Untuk menghentikan container:
   docker compose down
   ```

4. **Akses Aplikasi:** Buka **`https://<IP_SERVER>`** dari laptop maupun HP siswa.
   - *Koneksi Dapodik dari Docker:* Jika Dapodik berada di server lain di LAN, pakai IP LAN-nya (`http://192.168.1.10:5774`). Jika Dapodik berjalan di komputer yang sama dengan Docker, gunakan `http://host.docker.internal:5774`.

---

### Opsi 2: Deploy Konvensional (Tanpa Docker)

#### A. Ubuntu / Debian Server (Gunicorn + Nginx HTTPS + Systemd)
1. **Instal paket sistem & klon proyek:**
   ```bash
   sudo apt update && sudo apt install -y python3 python3-venv python3-pip git mariadb-server nginx
   cd /opt && sudo git clone https://github.com/rizkina/monalisa.git
   sudo chown -R $USER:$USER /opt/monalisa && cd /opt/monalisa
   ```
2. **Siapkan virtual environment, `.env`, sertifikat HTTPS, & inisialisasi DB:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install --upgrade pip && pip install -r requirements.txt
   cp .env.example .env && nano .env
   python deploy/generate_cert.py
   flask init-db
   ```
3. **Buat service systemd (`/etc/systemd/system/monalisa.service`):**
   ```ini
   [Unit]
   Description=MONALISA Gunicorn Service
   After=network.target

   [Service]
   User=www-data
   Group=www-data
   WorkingDirectory=/opt/monalisa
   EnvironmentFile=/opt/monalisa/.env
   ExecStartPre=/opt/monalisa/venv/bin/flask init-db
   ExecStart=/opt/monalisa/venv/bin/gunicorn --workers 2 --threads 4 --bind 127.0.0.1:5000 app:app
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```
   Aktifkan service:
   ```bash
   sudo chown -R www-data:www-data /opt/monalisa
   sudo systemctl daemon-reload && sudo systemctl enable --now monalisa
   ```
4. **Aktifkan Nginx HTTPS:** Salin `deploy/nginx.local.conf` ke `/etc/nginx/sites-available/monalisa`, sesuaikan path `ssl_certificate` ke `/opt/monalisa/deploy/certs/server.crt` & `server.key`, lalu aktifkan:
   ```bash
   sudo ln -s /etc/nginx/sites-available/monalisa /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl restart nginx
   ```

#### B. Windows Server / Windows 10–11 (Waitress)
```powershell
git clone https://github.com/rizkina/monalisa.git
cd monalisa
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python deploy/generate_cert.py
python run_prod.py
```
Pasang **Nginx for Windows** atau **Caddy** di port `443` (HTTPS) menuju `http://127.0.0.1:5000` dengan sertifikat `deploy/certs/server.crt` & `server.key` agar kamera HP siswa di jaringan Wi-Fi berjalan mulus.

---

## Mengaktifkan Kamera Scan QR di HP Siswa (Android & iPhone)

1. **Android (Chrome):** Buka `https://<IP_SERVER>` $\rightarrow$ pada peringatan sertifikat lokal pertama kali klik *Lanjutan $\rightarrow$ Lanjutkan* (kamera langsung aktif), atau pasang Root CA sekali saja.
2. **iPhone (Safari) & Gembok Hijau Permanen:**
   - Buka **`https://<IP_SERVER>/ca.crt`** dari browser HP untuk mengunduh sertifikat publik `NetLab-TKJ-RootCA.crt`.
   - Pasang sertifikat CA tersebut di pengaturan perangkat (di iPhone: *Pengaturan $\rightarrow$ Profil Diunduh $\rightarrow$ Instal*, lalu aktifkan di *Pengaturan $\rightarrow$ Umum $\rightarrow$ Mengenai $\rightarrow$ Pengaturan Kepercayaan Sertifikat*).

---

## Checklist Keamanan & Otomasi Harian

1. **Ganti Password Admin Default:** Setelah login pertama (`admin` / `admin123`), segera ubah password lewat menu **Profil Saya**.
2. **Endpoint Healthcheck:** Gunakan `GET /health` untuk memantau kesiapan aplikasi dan koneksi database.
3. **Jadwalkan Backup & Pengingat Harian (Cron / Task Scheduler):**
   - **Docker (Linux Host Cron):**
     ```cron
     # Pengingat pengembalian alat setiap Senin-Jumat pukul 15:30 WIB
     30 15 * * 1-5 docker exec netlab-tkj-web flask send-reminders
     # Backup terkompresi (.json.gz) otomatis tiap malam pukul 23:00 WIB
     0 23 * * * docker exec netlab-tkj-web flask backup-db
     ```
   - **Konvensional:** Jalankan `flask send-reminders` dan `flask backup-db` melalui `crontab` Linux atau *Windows Task Scheduler* di dalam folder proyek.