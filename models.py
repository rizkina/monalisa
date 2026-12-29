# models.py
# Desain skema ORM SQLAlchemy 
# agar kompatibel lintas database (SQLite, MySQL, MariaDB, PostgreSQL) serta dipetakan dari JSON Dapodik.

from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utc_now():
    return datetime.now(timezone.utc)


class User(db.Model):
    """Akun pengelola aplikasi (Admin, Guru TKJ, Teknisi Lab)."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    nama_lengkap = db.Column(db.String(150), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="guru")  # admin, guru, teknisi
    must_change_password = db.Column(db.Boolean, nullable=True, default=True)
    created_at = db.Column(db.DateTime, default=utc_now)


class Sekolah(db.Model):
    """Data profil sekolah hasil sinkronisasi Dapodik."""
    __tablename__ = "sekolah"

    id = db.Column(db.Integer, primary_key=True)
    dapodik_sekolah_id = db.Column(db.String(36), unique=True, nullable=False)
    nama = db.Column(db.String(150), nullable=False)
    npsn = db.Column(db.String(20), nullable=False)
    alamat_jalan = db.Column(db.String(200))
    kecamatan = db.Column(db.String(100))
    kabupaten_kota = db.Column(db.String(100))
    provinsi = db.Column(db.String(100))
    nomor_telepon = db.Column(db.String(30))
    email = db.Column(db.String(100))
    website = db.Column(db.String(150))
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)


class Rombel(db.Model):
    """Data Rombongan Belajar (Kelas & Jurusan) dari Dapodik."""
    __tablename__ = "rombel"

    id = db.Column(db.Integer, primary_key=True)
    dapodik_rombel_id = db.Column(db.String(36), unique=True, nullable=False)
    nama = db.Column(db.String(50), nullable=False)
    tingkat = db.Column(db.String(30))
    jurusan = db.Column(db.String(150))
    wali_kelas = db.Column(db.String(150))
    ruang = db.Column(db.String(100))
    semester_id = db.Column(db.String(10))
    jenis_rombel = db.Column(db.String(10), index=True)
    jenis_rombel_str = db.Column(db.String(50))

    # Kolom Soft Delete
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    status_keaktifan = db.Column(db.String(50), nullable=False, default="Aktif")
    deleted_at = db.Column(db.DateTime, nullable=True)

    siswa_list = db.relationship("PesertaDidik", backref="rombel", lazy=True)


class Gtk(db.Model):
    """Data Guru & Tenaga Kependidikan dari Dapodik (tanpa menyimpan NIK sensitif)."""
    __tablename__ = "gtk"

    id = db.Column(db.Integer, primary_key=True)
    ptk_id = db.Column(db.String(36), unique=True, nullable=False)
    nama = db.Column(db.String(150), nullable=False)
    jenis_kelamin = db.Column(db.String(5))
    nip = db.Column(db.String(30))
    nuptk = db.Column(db.String(30))
    jenis_ptk = db.Column(db.String(50))
    jabatan = db.Column(db.String(100))
    status_kepegawaian = db.Column(db.String(50))
    nik = db.Column(db.String(30), nullable=True)
    password_hash = db.Column(db.String(255), nullable=True)

    # Kolom Soft Delete
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    status_keaktifan = db.Column(db.String(50), nullable=False, default="Aktif")
    deleted_at = db.Column(db.DateTime, nullable=True)


class PesertaDidik(db.Model):
    """Data Siswa dari Dapodik (Data Minimization + Soft Delete untuk Siswa Keluar)."""
    __tablename__ = "peserta_didik"

    id = db.Column(db.Integer, primary_key=True)
    peserta_didik_id = db.Column(db.String(36), unique=True, nullable=False)
    nipd = db.Column(db.String(30))
    nisn = db.Column(db.String(30))
    nama = db.Column(db.String(150), nullable=False)
    jenis_kelamin = db.Column(db.String(5))
    dapodik_rombel_id = db.Column(db.String(36))
    nama_rombel = db.Column(db.String(50))
    rombel_id = db.Column(db.Integer, db.ForeignKey("rombel.id"), nullable=True)
    password_hash = db.Column(db.String(255), nullable=True)
    semester_id = db.Column(db.String(10), index=True)

    # Kolom Soft Delete
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    status_keaktifan = db.Column(db.String(50), nullable=False, default="Aktif")
    deleted_at = db.Column(db.DateTime, nullable=True)


class KategoriBarang(db.Model):
    """Master kategori barang lab TKJ dengan validasi anti-duplikat (case-insensitive)."""
    __tablename__ = "kategori_barang"

    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(50), unique=True, nullable=False)
    nama_normal = db.Column(db.String(50), unique=True, nullable=False, index=True)
    keterangan = db.Column(db.String(150), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now)


class Barang(db.Model):
    """Inventaris Perangkat & Alat Lab TKJ."""
    __tablename__ = "barang"

    id = db.Column(db.Integer, primary_key=True)
    kode_aset = db.Column(db.String(50), unique=True, nullable=False, index=True)
    nama_barang = db.Column(db.String(150), nullable=False)
    kategori = db.Column(db.String(50), nullable=False)  # Router, Switch, PC/Laptop, Kabel & Tools, Server, Lainnya
    merk_tipe = db.Column(db.String(100))
    spesifikasi = db.Column(db.Text)
    lokasi_ruang = db.Column(db.String(100), default="Lab TKJ 1")
    kondisi = db.Column(db.String(30), nullable=False, default="Baik")         # Baik, Rusak Ringan, Rusak Berat
    status = db.Column(db.String(30), nullable=False, default="Tersedia")      # Tersedia, Dipinjam, Perbaikan
    alasan_afkir = db.Column(db.String(255), nullable=True)
    tanggal_afkir = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now)

    peminjaman_list = db.relationship("Peminjaman", backref="barang", lazy=True)
    perbaikan_list = db.relationship("Perbaikan", backref="barang", lazy=True)


class Peminjaman(db.Model):
    """Transaksi peminjaman dan pengembalian alat lab oleh Siswa atau Guru."""
    __tablename__ = "peminjaman"

    id = db.Column(db.Integer, primary_key=True)
    barang_id = db.Column(db.Integer, db.ForeignKey("barang.id"), nullable=False)
    peminjam_tipe = db.Column(db.String(20), nullable=False)  # 'siswa' atau 'guru'
    siswa_id = db.Column(db.Integer, db.ForeignKey("peserta_didik.id"), nullable=True)
    guru_id = db.Column(db.Integer, db.ForeignKey("gtk.id"), nullable=True)
    tamu_id = db.Column(db.Integer, db.ForeignKey("tamu.id"), nullable=True)
    keperluan = db.Column(db.String(200), nullable=False)
    tanggal_pinjam = db.Column(db.DateTime, default=utc_now, nullable=False)
    tanggal_kembali = db.Column(db.DateTime, nullable=True)
    kondisi_kembali = db.Column(db.String(30), nullable=True)
    status_pinjam = db.Column(db.String(20), nullable=False, default="Aktif")  # Aktif, Dikembalikan
    semester_kode = db.Column(db.String(10), index=True)
    semester_label = db.Column(db.String(60))
    kelas_saat_pinjam = db.Column(db.String(50))
    
    siswa = db.relationship("PesertaDidik", lazy=True)
    guru = db.relationship("Gtk", lazy=True)
    tamu = db.relationship("Tamu", lazy=True)


class Perbaikan(db.Model):
    """Log Troubleshooting & Maintenance Perangkat Lab TKJ."""
    __tablename__ = "perbaikan"

    id = db.Column(db.Integer, primary_key=True)
    barang_id = db.Column(db.Integer, db.ForeignKey("barang.id"), nullable=False)
    pelapor = db.Column(db.String(150), nullable=False)
    keluhan = db.Column(db.Text, nullable=False)
    tindakan = db.Column(db.Text, nullable=True)
    teknisi = db.Column(db.String(150), nullable=True)
    status_perbaikan = db.Column(db.String(30), nullable=False, default="Antri")  # Antri, Proses, Selesai
    tanggal_lapor = db.Column(db.DateTime, default=utc_now, nullable=False)
    tanggal_selesai = db.Column(db.DateTime, nullable=True)
    semester_kode = db.Column(db.String(10), index=True)
    semester_label = db.Column(db.String(60))

class DapodikConfig(db.Model):
    """Menyimpan konfigurasi alamat server (IP/URL), NPSN, dan Token WebService Dapodik."""
    __tablename__ = "dapodik_config"

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(20), nullable=False, default="mock")  # 'mock' atau 'live'
    server_url = db.Column(db.String(255), nullable=False, default="http://localhost:5774")
    npsn = db.Column(db.String(20), nullable=False, default="")
    token = db.Column(db.String(255), nullable=False, default="")
    last_sync_at = db.Column(db.DateTime, nullable=True)
    last_sync_status = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)

class Tamu(db.Model):
    """Akun Tamu Luar (Asesor LSP, Guru Tamu, Siswa PKL luar) yang diizinkan meminjam alat."""
    __tablename__ = "tamu"

    id = db.Column(db.Integer, primary_key=True)
    kode_tamu = db.Column(db.String(50), unique=True, nullable=False)  # Username login tamu
    nama = db.Column(db.String(150), nullable=False)
    instansi = db.Column(db.String(150), nullable=False)
    no_hp = db.Column(db.String(30))
    keperluan = db.Column(db.String(200))
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    berlaku_hingga = db.Column(db.Date, nullable=True)
    must_change_password = db.Column(db.Boolean, nullable=True, default=True)
    created_at = db.Column(db.DateTime, default=utc_now)


class RoleDelegasi(db.Model):
    """Pendelegasian hak akses khusus kepada GTK (Admin, Kepala Sekolah, Kaprog, Teknisi)."""
    __tablename__ = "role_delegasi"

    id = db.Column(db.Integer, primary_key=True)
    gtk_id = db.Column(db.Integer, db.ForeignKey("gtk.id"), unique=True, nullable=False)
    role = db.Column(db.String(20), nullable=False, default="guru")  # admin, kepsek, kaprog, teknisi, guru
    assigned_by = db.Column(db.String(100))
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)

    gtk = db.relationship("Gtk", lazy=True)


class AkunPortal(db.Model):
    """Menyimpan hash password kustom Siswa (NISN) & Guru (NIP/NUPTK) tanpa membebani sinkron Dapodik."""
    __tablename__ = "akun_portal"

    id = db.Column(db.Integer, primary_key=True)
    tipe_akun = db.Column(db.String(20), nullable=False)  # 'siswa' atau 'guru'
    siswa_id = db.Column(db.Integer, db.ForeignKey("peserta_didik.id"), unique=True, nullable=True)
    gtk_id = db.Column(db.Integer, db.ForeignKey("gtk.id"), unique=True, nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    must_change_password = db.Column(db.Boolean, nullable=True, default=True)
    last_login = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now)

class Semester(db.Model):
    """Master Semester & Tahun Ajaran (mengikuti format kode Dapodik seperti '20261')."""
    __tablename__ = "semester"

    id = db.Column(db.Integer, primary_key=True)
    kode = db.Column(db.String(10), unique=True, nullable=False, index=True)  # Contoh: '20261', '20262'
    tahun_ajaran = db.Column(db.String(20), nullable=False)                   # Contoh: '2026/2027'
    nama_semester = db.Column(db.String(20), nullable=False)                  # 'Ganjil' atau 'Genap'
    label = db.Column(db.String(60), nullable=False)                          # 'Semester Ganjil (1) - TA 2026/2027'
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, default=utc_now)
    sumber = db.Column(db.String(20), nullable=False, default="Manual")  # 'Dapodik' atau 'Manual'


class RiwayatRombelSiswa(db.Model):
    """Mencatat histori kelas siswa di tiap semester agar kenaikan kelas terlacak."""
    __tablename__ = "riwayat_rombel_siswa"

    id = db.Column(db.Integer, primary_key=True)
    siswa_id = db.Column(db.Integer, db.ForeignKey("peserta_didik.id"), nullable=False, index=True)
    semester_kode = db.Column(db.String(10), nullable=False, index=True)
    nama_rombel = db.Column(db.String(50), nullable=False)
    tingkat = db.Column(db.String(30))
    jurusan = db.Column(db.String(150))
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)

class StockOpname(db.Model):
    """Catatan audit fisik aset tetap lab TKJ per semester."""
    __tablename__ = "stock_opname"

    id = db.Column(db.Integer, primary_key=True)
    semester_kode = db.Column(db.String(10), nullable=False, index=True)
    semester_label = db.Column(db.String(60))
    barang_id = db.Column(db.Integer, db.ForeignKey("barang.id"), nullable=False, index=True)
    status_sistem = db.Column(db.String(30), nullable=False)
    kondisi_sistem = db.Column(db.String(30), nullable=False)
    kondisi_fisik = db.Column(db.String(30), nullable=False)  # Baik, Rusak Ringan, Rusak Berat, Hilang, Afkir
    lokasi_aktual = db.Column(db.String(100))
    catatan = db.Column(db.String(255))
    petugas = db.Column(db.String(150), nullable=False)
    tanggal_opname = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    barang = db.relationship("Barang", lazy=True)


class Bahan(db.Model):
    """Master Bahan Habis Pakai & Sparepart Lab (Kabel UTP, RJ45, RAM, SSD, Thermal Paste)."""
    __tablename__ = "bahan"

    id = db.Column(db.Integer, primary_key=True)
    kode_bahan = db.Column(db.String(50), unique=True, nullable=False, index=True)
    nama_bahan = db.Column(db.String(150), nullable=False)
    kategori = db.Column(db.String(50), nullable=False, default="Bahan Praktik")
    satuan = db.Column(db.String(20), nullable=False, default="pcs")  # meter, pcs, unit, box, roll
    stok_tersedia = db.Column(db.Float, nullable=False, default=0.0)
    stok_minimum = db.Column(db.Float, nullable=False, default=5.0)
    lokasi_simpan = db.Column(db.String(100), default="Lemari Alat Lab 1")
    keterangan = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=utc_now)


class MutasiBahan(db.Model):
    """Log stok masuk, opname, pemakaian praktik siswa/guru, dan pemakaian perbaikan perangkat."""
    __tablename__ = "mutasi_bahan"

    id = db.Column(db.Integer, primary_key=True)
    bahan_id = db.Column(db.Integer, db.ForeignKey("bahan.id"), nullable=False, index=True)
    jenis_mutasi = db.Column(db.String(30), nullable=False, index=True)  # MASUK, KELUAR_PRAKTIK, KELUAR_PERBAIKAN, OPNAME
    jumlah = db.Column(db.Float, nullable=False)
    stok_sebelum = db.Column(db.Float, nullable=False)
    stok_sesudah = db.Column(db.Float, nullable=False)

    siswa_id = db.Column(db.Integer, db.ForeignKey("peserta_didik.id"), nullable=True)
    guru_id = db.Column(db.Integer, db.ForeignKey("gtk.id"), nullable=True)
    barang_id = db.Column(db.Integer, db.ForeignKey("barang.id"), nullable=True, index=True)
    perbaikan_id = db.Column(db.Integer, db.ForeignKey("perbaikan.id"), nullable=True, index=True)

    penerima_snapshot = db.Column(db.String(150))  # Contoh: "Joko (X TJKT 1)" atau "Komputer 001 (TKJ-PC-01)"
    keperluan = db.Column(db.String(255), nullable=False)
    semester_kode = db.Column(db.String(10), index=True)
    semester_label = db.Column(db.String(60))
    petugas = db.Column(db.String(150), nullable=False)
    tanggal = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    bahan = db.relationship("Bahan", lazy=True)
    siswa = db.relationship("PesertaDidik", lazy=True)
    guru = db.relationship("Gtk", lazy=True)
    barang = db.relationship("Barang", lazy=True)
    perbaikan = db.relationship("Perbaikan", lazy=True)

class NotifConfig(db.Model):
    """Konfigurasi Notifikasi Telegram Bot & Webhook / WhatsApp Gateway."""
    __tablename__ = "notif_config"

    id = db.Column(db.Integer, primary_key=True)
    telegram_enabled = db.Column(db.Boolean, nullable=False, default=False)
    telegram_bot_token = db.Column(db.String(255), nullable=False, default="")
    telegram_chat_id = db.Column(db.String(100), nullable=False, default="")

    webhook_enabled = db.Column(db.Boolean, nullable=False, default=False)
    webhook_url = db.Column(db.String(255), nullable=False, default="")
    webhook_token = db.Column(db.String(255), nullable=False, default="")
    webhook_target = db.Column(db.String(100), nullable=False, default="")

    notify_on_borrow = db.Column(db.Boolean, nullable=False, default=False)
    notify_on_damage = db.Column(db.Boolean, nullable=False, default=True)
    notify_on_low_stock = db.Column(db.Boolean, nullable=False, default=True)
    overdue_hours = db.Column(db.Integer, nullable=False, default=8)

    last_sent_at = db.Column(db.DateTime, nullable=True)
    last_sent_status = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)