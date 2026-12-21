# MONALISA — Monitoring Alat & Bahan Laboratorium Siswa

**MONALISA** adalah aplikasi web berbasis Python (Flask) untuk manajemen inventaris laboratorium, peminjaman cepat berbasis QR Code, pelacakan *troubleshooting*/perbaikan perangkat, serta pelaporan periodik yang terintegrasi dengan **Web Service Dapodik** untuk lingkungan SMK (khususnya jurusan Teknik Komputer dan Jaringan / TKJ).

---

## Fitur Utama

1. **Integrasi Web Service Dapodik (Dual-Mode):**
   - Menarik data **Sekolah, Rombongan Belajar, GTK (Guru/Tendik), dan Peserta Didik** secara otomatis dengan paginasi penuh (`live` mode) maupun data simulasi (`mock` mode).
   - Dilengkapi **NPSN Guard** (mencegah tertimpanya data antar sekolah), **Soft Delete** untuk siswa keluar/lulus dan guru mutasi, serta deteksi otomatis **`semester_id`** aktif dan **Riwayat Rombel Siswa**.
2. **Manajemen Alat & Bahan Cepat:**
   - Mendukung input satuan, **Batch Generator 1-Klik** (membuat puluhan aset bernomor seri otomatis), **Import CSV** (mendukung pemisah `,` dan `;` dari Microsoft Excel Indonesia), serta manajemen **Kategori Anti-Duplikat** dengan *cascade rename*.
3. **Cetak Label QR Dinamis & Scan Kamera HP/Laptop:**
   - Cetak stiker QR massal dengan pilihan ukuran (**Kecil** untuk tang crimping/tester, **Sedang** untuk router/switch, **Besar** untuk PC/rak server, atau slider *custom* + Mode Ringkas).
   - Peminjaman mandiri melalui kamera HP/laptop (`html5-qrcode`) atau USB Barcode Scanner, dilengkapi penguncian atomik database untuk mencegah *double-booking*.
4. **Multi-Role Login & Delegasi Hak Akses:**
   - Portal login terpisah untuk **Admin/GTK** (Username / NIP / NUPTK / NIK), **Siswa** (NISN), dan **Tamu Luar** (kode akses dengan masa berlaku).
   - Delegasi role massal (`Admin`, `Kepala Program`, `Kepala Sekolah`, `Teknisi/Toolman`, `Guru`).
5. **Log Perbaikan & Pelaporan Periodik:**
   - Tiket perbaikan otomatis dibuat jika barang dikembalikan dalam kondisi *Rusak Berat*.
   - Laporan per Semester/Tahun Ajaran & rentang tanggal, peringkat *Top 5 Alat Sering Dipinjam & Sering Rusak*, ekspor CSV Excel, serta cetak PDF ber-kop sekolah.

---

## Kebutuhan Minimum Sistem (Production)

### 1. Perangkat Keras Server (*On-Premise* / VM / Mini PC)
| Komponen | Minimum | Direkomendasikan (1.000+ Siswa) |
| :--- | :--- | :--- |
| **CPU** | Dual-Core 2.0 GHz (x86_64 / ARM64) | Quad-Core 2.4 GHz+ |
| **RAM** | 1 GB | 2 GB – 4 GB *(terutama jika 1 server dengan MariaDB/Docker)* |
| **Penyimpanan** | 10 GB ruang kosong | 20 GB+ SSD *(untuk OS, image Docker, & backup DB harian)* |
| **Jaringan** | LAN / Wi-Fi Sekolah | Terhubung LAN ke server Dapodik (port `5774`) & Wi-Fi lab siswa |

### 2. Perangkat Lunak
- **Sistem Operasi:** Ubuntu Server 22.04/24.04 LTS atau Debian 12 *(direkomendasikan)*, atau Windows Server / Windows 10/11 Pro.
- **Python:** Python 3.10 – 3.13 (`pip` dan `venv`) — *atau* **Docker Engine 24+** & **Docker Compose v2**.
- **Basis Data (Pilih Salah Satu):**
  - **Produksi Direkomendasikan:** MariaDB 10.6+, MySQL 8.0+, atau PostgreSQL 14+.
  - **Skala Kecil / Uji Coba:** SQLite 3 (bawaan Python).
- **Reverse Proxy & SSL (Wajib untuk Kamera HP):** Nginx / Caddy dengan sertifikat HTTPS (`mkcert` untuk jaringan lokal atau Let's Encrypt jika memakai domain publik), karena browser HP modern memblokir akses kamera pada alamat `http://` selain `localhost`.

---

## Struktur Proyek

```text
monalisa/
├── app.py                  # Aplikasi utama Flask, route RBAC, API, & migrasi kolom/index otomatis
├── config.py               # Konfigurasi environment (.env) & auto-generate SECRET_KEY
├── models.py               # Skema ORM SQLAlchemy (lintas SQLite, MySQL, MariaDB, PostgreSQL)
├── dapodik_sync.py         # Modul sinkronisasi REST API Dapodik & deteksi semester
├── requirements.txt        # Daftar library Python
├── .env.example            # Template konfigurasi environment
├── .gitignore              # Daftar file sensitif yang dikecualikan dari Git
├── data/
│   └── mock_dapodik.json   # Data simulasi untuk mode mock/pengujian
└── templates/              # 16 template HTML Jinja2 + Bootstrap 5 (collapsible sidebar)
```

---

## Konfigurasi Environment (`.env`)

Salin `.env.example` menjadi `.env` sebelum menjalankan aplikasi di server produksi:

```ini
# Wajib diisi string acak panjang (64+ karakter) pada server multi-worker
SECRET_KEY=ganti-dengan-string-acak-yang-sangat-panjang-dan-rahasia

# Pilih salah satu driver database:
# 1. MariaDB / MySQL (Direkomendasikan untuk produksi):
DATABASE_URL=mysql+pymysql://monalisa_user:password_kuat@127.0.0.1:3306/monalisa_db
# 2. PostgreSQL:
# DATABASE_URL=postgresql+psycopg://monalisa_user:password_kuat@127.0.0.1:5432/monalisa_db
# 3. SQLite (Default jika dikosongkan):
# DATABASE_URL=

# Pengaturan awal Dapodik (bisa diubah langsung dari menu Web UI setelah login)
DAPODIK_MODE=live
DAPODIK_URL=http://192.168.1.10:5774
DAPODIK_NPSN=20339165
DAPODIK_TOKEN=token-webservice-dapodik-sekolah
```

---

## Cara Deploy Production

> **Catatan Penting:** Jangan pernah menjalankan `python app.py` (*Flask development server* dengan `debug=True`) di lingkungan produksi. Gunakan **Gunicorn** (Linux) atau **Waitress** (Windows) di belakang *reverse proxy* HTTPS.

### Opsi 1: Deploy Konvensional (Ubuntu/Debian + MariaDB + Gunicorn + Nginx)

#### 1. Siapkan Sistem & Database MariaDB
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git mariadb-server nginx
```
Buat database dan user khusus di MariaDB:
```sql
sudo mysql -u root
CREATE DATABASE monalisa_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'monalisa_user'@'localhost' IDENTIFIED BY 'password_kuat';
GRANT ALL PRIVILEGES ON monalisa_db.* TO 'monalisa_user'@'localhost';
FLUSH PRIVILEGES;
EXIT;
```

#### 2. Clone Proyek & Instal Dependensi
```bash
cd /opt
sudo git clone https://github.com/rizkina/monalisa.git
sudo chown -R $USER:$USER /opt/monalisa
cd /opt/monalisa

python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install gunicorn
```

#### 3. Konfigurasi `.env` & Inisialisasi Database Pertama Kali
```bash
cp .env.example .env
nano .env   # Isi SECRET_KEY dan DATABASE_URL MariaDB di atas
```
Jalankan inisialisasi tabel dan akun `admin` awal (cukup 1 kali saat pemasangan):
```bash
python -c "from app import init_database; init_database()"
```

#### 4. Buat Service `systemd` agar Berjalan Otomatis
Buat file `/etc/systemd/system/monalisa.service`:
```ini
[Unit]
Description=MONALISA Gunicorn Service
After=network.target mariadb.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/opt/monalisa
Environment="PATH=/opt/monalisa/venv/bin"
ExecStart=/opt/monalisa/venv/bin/gunicorn --workers 3 --bind 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```
Aktifkan service:
```bash
sudo chown -R www-data:www-data /opt/monalisa
sudo systemctl daemon-reload
sudo systemctl enable --now monalisa
```

#### 5. Konfigurasi Nginx + HTTPS (Agar Kamera Scan QR Jalan di HP Siswa)
Buat sertifikat lokal menggunakan [`mkcert`](https://github.com/FiloSottile/mkcert) (atau SSL resmi sekolah), lalu buat konfigurasi `/etc/nginx/sites-available/monalisa`:
```nginx
server {
    listen 443 ssl;
    server_name labtkj.sekolah.local 192.168.1.20;

    ssl_certificate     /etc/ssl/certs/monalisa.pem;
    ssl_certificate_key /etc/ssl/private/monalisa-key.pem;

    client_max_body_size 10M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```
Aktifkan Nginx:
```bash
sudo ln -s /etc/nginx/sites-available/monalisa /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl restart nginx
```

#### *(Alternatif Singkat untuk Windows Server)*
Jika server sekolah memakai **Windows Server**, gunakan **Waitress** (pengganti Gunicorn untuk Windows):
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt waitress
python -c "from app import init_database; init_database()"
waitress-serve --host=0.0.0.0 --port=8000 app:app
```
Lalu pasang Caddy / Nginx for Windows / IIS di port `443` (HTTPS) menuju `127.0.0.1:8000`.

---

### Opsi 2: Deploy dengan Docker & Docker Compose

Metode ini membungkus aplikasi Python + Gunicorn dan MariaDB dalam container terisolasi agar mudah dipindahkan antar server.

#### 1. Buat File `Dockerfile` di Folder Utama Proyek
```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt gunicorn

COPY . .

EXPOSE 5000

CMD ["sh", "-c", "python -c 'from app import init_database; init_database()' && gunicorn --workers 3 --bind 0.0.0.0:5000 app:app"]
```

#### 2. Buat File `docker-compose.yml`
```yaml
services:
  db:
    image: mariadb:11
    container_name: monalisa_db
    restart: unless-stopped
    environment:
      MARIADB_ROOT_PASSWORD: root_password_kuat
      MARIADB_DATABASE: monalisa_db
      MARIADB_USER: monalisa_user
      MARIADB_PASSWORD: password_kuat
    volumes:
      - mariadb_data:/var/lib/mysql
    healthcheck:
      test: ["CMD", "healthcheck.sh", "--connect", "--innodb_initialized"]
      interval: 10s
      timeout: 5s
      retries: 5

  web:
    build: .
    container_name: monalisa_web
    restart: unless-stopped
    depends_on:
      db:
        condition: service_healthy
    env_file:
      - .env
    environment:
      DATABASE_URL: mysql+pymysql://monalisa_user:password_kuat@db:3306/monalisa_db
    ports:
      - "127.0.0.1:8000:5000"
    extra_hosts:
      # Memudahkan container mengakses Dapodik jika berjalan di mesin host yang sama
      - "host.docker.internal:host-gateway"

volumes:
  mariadb_data:
```
*(Jika Dapodik berjalan di server fisik lain di LAN sekolah, masukkan IP LAN server Dapodik tersebut di menu Web UI seperti biasa, misal `http://192.168.1.10:5774`. Jika Dapodik berjalan di komputer yang sama dengan Docker, gunakan `http://host.docker.internal:5774`).*

#### 3. Jalankan Container
Pastikan `.env` sudah terisi `SECRET_KEY` yang kuat, lalu jalankan:
```bash
docker compose up -d --build
```
Cek log aplikasi untuk memastikan inisialisasi database dan Gunicorn sukses:
```bash
docker compose logs -f web
```
Terakhir, arahkan **Nginx / Caddy (HTTPS port 443)** di host ke `http://127.0.0.1:8000` agar seluruh HP siswa di jaringan lab dapat membuka MONALISA dan memindai QR Code dengan kamera secara aman.

---

## Checklist Keamanan & Pemeliharaan Produksi

1. **Segera Ganti Password Admin Default:** Setelah login pertama (`admin` / `admin123`), ubah password lewat menu **Profil Saya**.
2. **Jangan Unggah Data Sensitif ke Git:** Pastikan `.env`, `*.db`, dan `instance/` selalu tercantum di `.gitignore`.
3. **Jadwalkan Backup Database Harian:**
   - **Konvensional:** Tambahkan `cron` harian untuk `mysqldump monalisa_db > backup_$(date +%F).sql`.
   - **Docker:** `docker exec monalisa_db mariadb-dump -u monalisa_user -ppassword_kuat monalisa_db > backup.sql`.
4. **Sinkronisasi Berkala Dapodik:** Jalankan sinkronisasi ulang di awal semester atau saat ada mutasi siswa/guru masuk-keluar agar status keaktifan dan kelas siswa selalu mutakhir.