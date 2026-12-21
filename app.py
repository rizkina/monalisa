# app.py
# Catatan CS50 AI Policy: Struktur aplikasi Flask NetLab TKJ (RBAC multi-role,
# sinkronisasi Dapodik, inventaris massal/CSV, QR scan, semester tracking, dan pelaporan) dibangun bersama AI.
# app.py
# CS50 AI Policy Note: The structure of the TKJ NetLab Flask application (multi-role RBAC,
# Dapodik synchronization, bulk inventory/CSV, QR code scanning, semester tracking, and reporting) was developed in collaboration with AI.

import csv
import io, os
from datetime import date, datetime, timedelta
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, Response
from sqlalchemy import inspect, text
from sqlalchemy.orm import joinedload
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from dapodik_sync import sync_all_dapodik, test_dapodik_connection, normalize_server_url, sync_semester_from_dapodik
from models import (
    db, User, Sekolah, Rombel, Gtk, PesertaDidik,
    Barang, Peminjaman, Perbaikan, DapodikConfig, KategoriBarang,
    Tamu, RoleDelegasi, AkunPortal, Semester, RiwayatRombelSiswa, utc_now
)

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

DEFAULT_KATEGORI_BARANG = [
    "PC / Laptop",
    "Router",
    "Switch / Hub",
    "Access Point / Wireless",
    "Server / Rack",
    "Kabel & Tools (Crimping/Tester)",
    "Proyektor / Monitor",
    "Lainnya",
]

ROLE_LABELS = {
    "admin": "Admin Lab (Akses Penuh)",
    "kaprog": "Kepala Program TJKT",
    "kepsek": "Kepala Sekolah (Monitoring & Laporan)",
    "teknisi": "Teknisi / Toolman Lab",
    "guru": "Guru (Peminjam)",
}


def get_active_semester():
    """Mengambil semester yang sedang aktif, atau membuat default TA 2026/2027 Ganjil."""
    sem = Semester.query.filter_by(is_active=True).first()
    if not sem:
        sem = Semester.query.order_by(Semester.kode.desc()).first()
        if not sem:
            sem = Semester(
                kode="20261",
                tahun_ajaran="2026/2027",
                nama_semester="Ganjil",
                label="Semester Ganjil (1) - TA 2026/2027",
                is_active=True,
            )
            db.session.add(sem)
            db.session.commit()
        else:
            sem.is_active = True
            db.session.commit()
    return sem


def normalize_kategori(raw_text):
    """Mengembalikan (nama_tampilan_rapi, kunci_normal_lowercase)."""
    clean_name = " ".join((raw_text or "").split())[:50]
    return clean_name, clean_name.lower()


def auto_migrate_missing_columns():
    """Menambahkan kolom & index baru dari models.py ke tabel DB lama tanpa menghapus data."""
    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())

    for table in db.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name not in existing_cols:
                col_type = col.type.compile(dialect=db.engine.dialect)
                db.session.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col_type}"))

        existing_indexes = {idx["name"] for idx in inspector.get_indexes(table.name)}
        for idx in table.indexes:
            if idx.name not in existing_indexes:
                idx.create(bind=db.engine)
    db.session.commit()


def init_database():
    """Membuat tabel baru, memigrasikan kolom/index baru, serta seeding data awal."""
    with app.app_context():
        db.create_all()
        auto_migrate_missing_columns()

        if not User.query.filter_by(username="admin").first():
            admin_user = User(
                username="admin",
                password_hash=generate_password_hash("admin123"),
                nama_lengkap="Administrator Lab TKJ",
                role="admin",
            )
            db.session.add(admin_user)

        if not DapodikConfig.query.first():
            default_cfg = DapodikConfig(
                mode=app.config.get("DAPODIK_MODE", "mock"),
                server_url=app.config.get("DAPODIK_URL", "http://localhost:5774"),
                npsn=app.config.get("DAPODIK_NPSN", ""),
                token=app.config.get("DAPODIK_TOKEN", ""),
            )
            db.session.add(default_cfg)

        if KategoriBarang.query.count() == 0:
            for nama_kat in DEFAULT_KATEGORI_BARANG:
                clean, norm = normalize_kategori(nama_kat)
                if clean and not KategoriBarang.query.filter_by(nama_normal=norm).first():
                    db.session.add(KategoriBarang(nama=clean, nama_normal=norm))

        existing_norms = {k.nama_normal for k in KategoriBarang.query.all()}
        for (kat_barang,) in db.session.query(Barang.kategori).distinct().all():
            clean, norm = normalize_kategori(kat_barang)
            if clean and norm not in existing_norms:
                db.session.add(KategoriBarang(nama=clean, nama_normal=norm))
                existing_norms.add(norm)

        if Semester.query.count() == 0:
            db.session.add(Semester(
                kode="20261",
                tahun_ajaran="2026/2027",
                nama_semester="Ganjil",
                label="Semester Ganjil (1) - TA 2026/2027",
                is_active=True,
            ))
            db.session.add(Semester(
                kode="20262",
                tahun_ajaran="2026/2027",
                nama_semester="Genap",
                label="Semester Genap (2) - TA 2026/2027",
                is_active=False,
            ))
            db.session.flush()

        active_sem = Semester.query.filter_by(is_active=True).first()
        if active_sem:
            Peminjaman.query.filter(Peminjaman.semester_kode.is_(None)).update({
                "semester_kode": active_sem.kode,
                "semester_label": active_sem.label,
            })
            Perbaikan.query.filter(Perbaikan.semester_kode.is_(None)).update({
                "semester_kode": active_sem.kode,
                "semester_label": active_sem.label,
            })

        db.session.commit()


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Silakan login terlebih dahulu.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function


def roles_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if "user_id" not in session:
                flash("Silakan login terlebih dahulu.", "warning")
                return redirect(url_for("login"))
            if session.get("role") not in allowed_roles:
                flash("Anda tidak memiliki hak akses ke halaman tersebut.", "danger")
                return redirect(url_for("dashboard"))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def get_nama_peminjam(p):
    """Mengembalikan nama dan keterangan peminjam (mengutamakan snapshot historis saat pinjam)."""
    if p.peminjam_tipe == "guru" and p.guru:
        info = p.kelas_saat_pinjam or p.guru.jabatan or p.guru.jenis_ptk or "GTK"
        return f"{p.guru.nama} ({info})"
    if p.peminjam_tipe == "siswa" and p.siswa:
        info = p.kelas_saat_pinjam or p.siswa.nama_rombel or "Siswa"
        return f"{p.siswa.nama} ({info})"
    if p.peminjam_tipe == "tamu" and p.tamu:
        info = p.kelas_saat_pinjam or p.tamu.instansi or "Tamu"
        return f"{p.tamu.nama} ({info})"
    return "Administrator Lab"


@app.context_processor
def inject_helpers():
    return {
        "get_nama_peminjam": get_nama_peminjam,
        "active_semester": get_active_semester(),
    }


# ==================== AUTENTIKASI MULTI-ROLE ====================

@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        login_type = request.form.get("login_type", "staf").strip()
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Identitas login dan password wajib diisi.", "danger")
            return render_template("login.html")

        # 1. Login Admin / Guru / Staf
        if login_type == "staf":
            user = User.query.filter_by(username=identifier).first()
            if user and check_password_hash(user.password_hash, password):
                session["user_id"] = f"user:{user.id}"
                session["actor_type"] = "user"
                session["username"] = user.username
                session["nama_lengkap"] = user.nama_lengkap
                session["role"] = user.role
                flash(f"Selamat datang, {user.nama_lengkap}!", "success")
                return redirect(url_for("dashboard"))

            gtk_filters = [Gtk.nip == identifier, Gtk.nuptk == identifier]
            if hasattr(Gtk, "nik"):
                gtk_filters.append(Gtk.nik == identifier)

            gtk = Gtk.query.filter(Gtk.is_active == True, db.or_(*gtk_filters)).first()
            if gtk:
                akun = AkunPortal.query.filter_by(tipe_akun="guru", gtk_id=gtk.id).first()
                valid = False
                if akun:
                    valid = check_password_hash(akun.password_hash, password)
                elif password == identifier:
                    akun = AkunPortal(
                        tipe_akun="guru",
                        gtk_id=gtk.id,
                        password_hash=generate_password_hash(password),
                    )
                    db.session.add(akun)
                    valid = True

                if valid:
                    akun.last_login = utc_now()
                    db.session.commit()
                    delegasi = RoleDelegasi.query.filter_by(gtk_id=gtk.id).first()
                    role = delegasi.role if delegasi else "guru"

                    session["user_id"] = f"gtk:{gtk.id}"
                    session["actor_type"] = "gtk"
                    session["gtk_id"] = gtk.id
                    session["username"] = identifier
                    session["nama_lengkap"] = gtk.nama
                    session["role"] = role
                    flash(f"Selamat datang, {gtk.nama} (Role: {role.upper()})!", "success")
                    return redirect(url_for("dashboard"))

        # 2. Login Siswa via NISN
        elif login_type == "siswa":
            siswa = PesertaDidik.query.filter_by(is_active=True, nisn=identifier).first()
            if siswa:
                akun = AkunPortal.query.filter_by(tipe_akun="siswa", siswa_id=siswa.id).first()
                valid = False
                if akun:
                    valid = check_password_hash(akun.password_hash, password)
                elif password == siswa.nisn:
                    akun = AkunPortal(
                        tipe_akun="siswa",
                        siswa_id=siswa.id,
                        password_hash=generate_password_hash(password),
                    )
                    db.session.add(akun)
                    valid = True

                if valid:
                    akun.last_login = utc_now()
                    db.session.commit()
                    session["user_id"] = f"siswa:{siswa.id}"
                    session["actor_type"] = "siswa"
                    session["siswa_id"] = siswa.id
                    session["username"] = siswa.nisn
                    session["nama_lengkap"] = siswa.nama
                    session["info_kelas"] = siswa.nama_rombel or "-"
                    session["role"] = "siswa"
                    flash(f"Selamat datang, {siswa.nama} ({siswa.nama_rombel or '-'})!", "success")
                    return redirect(url_for("dashboard"))

        # 3. Login Tamu Luar
        elif login_type == "tamu":
            tamu = Tamu.query.filter_by(kode_tamu=identifier, is_active=True).first()
            if tamu and check_password_hash(tamu.password_hash, password):
                if tamu.berlaku_hingga and date.today() > tamu.berlaku_hingga:
                    flash("Masa berlaku akun tamu Anda sudah berakhir. Hubungi Admin Lab.", "danger")
                    return render_template("login.html")

                session["user_id"] = f"tamu:{tamu.id}"
                session["actor_type"] = "tamu"
                session["tamu_id"] = tamu.id
                session["username"] = tamu.kode_tamu
                session["nama_lengkap"] = f"{tamu.nama} ({tamu.instansi})"
                session["role"] = "tamu"
                flash(f"Selamat datang, {tamu.nama}!", "success")
                return redirect(url_for("dashboard"))

        flash("Identitas atau password salah / akun tidak aktif.", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah logout.", "info")
    return redirect(url_for("login"))


@app.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    if request.method == "POST":
        pass_lama = request.form.get("password_lama", "")
        pass_baru = request.form.get("password_baru", "")
        if len(pass_baru) < 4:
            flash("Password baru minimal 4 karakter.", "warning")
            return redirect(url_for("profil"))

        actor = session.get("actor_type")
        if actor == "user":
            uid = int(str(session["user_id"]).split(":")[1])
            u = User.query.get_or_404(uid)
            if not check_password_hash(u.password_hash, pass_lama):
                flash("Password lama tidak cocok.", "danger")
                return redirect(url_for("profil"))
            u.password_hash = generate_password_hash(pass_baru)
        elif actor in ("gtk", "siswa"):
            if actor == "gtk":
                akun = AkunPortal.query.filter_by(tipe_akun="guru", gtk_id=session["gtk_id"]).first()
            else:
                akun = AkunPortal.query.filter_by(tipe_akun="siswa", siswa_id=session["siswa_id"]).first()
            if not akun or not check_password_hash(akun.password_hash, pass_lama):
                flash("Password lama tidak cocok.", "danger")
                return redirect(url_for("profil"))
            akun.password_hash = generate_password_hash(pass_baru)
        elif actor == "tamu":
            t = Tamu.query.get_or_404(session["tamu_id"])
            if not check_password_hash(t.password_hash, pass_lama):
                flash("Password lama tidak cocok.", "danger")
                return redirect(url_for("profil"))
            t.password_hash = generate_password_hash(pass_baru)

        db.session.commit()
        flash("Password berhasil diperbarui.", "success")
        return redirect(url_for("profil"))

    return render_template("profil.html")


# ==================== DASHBOARD & DIREKTORI DAPODIK ====================

@app.route("/")
@login_required
def dashboard():
    sekolah = Sekolah.query.first()
    dapodik_cfg = DapodikConfig.query.first()
    summary = {
        "total_rombel": Rombel.query.filter_by(is_active=True).count(),
        "total_gtk": Gtk.query.filter_by(is_active=True).count(),
        "total_siswa": PesertaDidik.query.filter_by(is_active=True).count(),
        "total_siswa_keluar": PesertaDidik.query.filter_by(is_active=False).count(),
        "total_barang": Barang.query.count(),
        "pinjam_aktif": Peminjaman.query.filter_by(status_pinjam="Aktif").count(),
        "perbaikan_aktif": Perbaikan.query.filter(Perbaikan.status_perbaikan != "Selesai").count(),
    }
    return render_template("dashboard.html", sekolah=sekolah, dapodik_cfg=dapodik_cfg, summary=summary)


@app.route("/direktori")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def direktori():
    tab = request.args.get("tab", "siswa_aktif")
    q = request.args.get("q", "").strip()

    counts = {
        "siswa_aktif": PesertaDidik.query.filter_by(is_active=True).count(),
        "siswa_keluar": PesertaDidik.query.filter_by(is_active=False).count(),
        "gtk": Gtk.query.filter_by(is_active=True).count(),
        "rombel": Rombel.query.filter_by(is_active=True).count(),
    }

    rows = []
    if tab == "siswa_aktif":
        query = PesertaDidik.query.filter_by(is_active=True)
        if q:
            like = f"%{q}%"
            query = query.filter(
                db.or_(PesertaDidik.nama.ilike(like), PesertaDidik.nipd.ilike(like), PesertaDidik.nama_rombel.ilike(like))
            )
        rows = query.order_by(PesertaDidik.nama_rombel, PesertaDidik.nama).limit(200).all()
    elif tab == "siswa_keluar":
        query = PesertaDidik.query.filter_by(is_active=False)
        if q:
            like = f"%{q}%"
            query = query.filter(
                db.or_(PesertaDidik.nama.ilike(like), PesertaDidik.nipd.ilike(like), PesertaDidik.nama_rombel.ilike(like))
            )
        rows = query.order_by(PesertaDidik.deleted_at.desc()).limit(200).all()
    elif tab == "gtk":
        query = Gtk.query.filter_by(is_active=True)
        if q:
            like = f"%{q}%"
            query = query.filter(db.or_(Gtk.nama.ilike(like), Gtk.jabatan.ilike(like)))
        rows = query.order_by(Gtk.nama).limit(200).all()
    elif tab == "rombel":
        query = Rombel.query.filter_by(is_active=True)
        if q:
            like = f"%{q}%"
            query = query.filter(db.or_(Rombel.nama.ilike(like), Rombel.jurusan.ilike(like)))
        rows = query.order_by(Rombel.nama).limit(200).all()

    return render_template("direktori.html", tab=tab, q=q, counts=counts, rows=rows)


# ==================== SERVER DAPODIK ====================

@app.route("/dapodik", methods=["GET"])
@roles_required("admin")
def dapodik_settings():
    cfg = DapodikConfig.query.first()
    sekolah = Sekolah.query.first()
    return render_template("dapodik.html", cfg=cfg, sekolah=sekolah)


@app.route("/dapodik/save", methods=["POST"])
@roles_required("admin")
def dapodik_save():
    cfg = DapodikConfig.query.first()
    if not cfg:
        cfg = DapodikConfig()
        db.session.add(cfg)

    mode = request.form.get("mode", "mock").strip().lower()
    if mode not in ("mock", "live"):
        mode = "mock"

    server_url = normalize_server_url(request.form.get("server_url", ""))
    npsn = request.form.get("npsn", "").strip()
    token = request.form.get("token", "").strip()

    cfg.mode = mode
    cfg.server_url = server_url or "http://localhost:5774"
    cfg.npsn = npsn
    if token:
        cfg.token = token
    elif mode == "mock":
        cfg.token = token

    db.session.commit()
    flash("Konfigurasi server Dapodik berhasil disimpan.", "success")
    return redirect(url_for("dapodik_settings"))


@app.route("/dapodik/test", methods=["POST"])
@roles_required("admin")
def dapodik_test():
    data = request.get_json(silent=True) or {}
    cfg = DapodikConfig.query.first()

    mode = data.get("mode", "mock")
    server_url = data.get("server_url", "")
    npsn = data.get("npsn", "")
    token = (data.get("token") or "").strip()
    if not token and cfg:
        token = cfg.token

    ok, message = test_dapodik_connection(mode, server_url, npsn, token)
    return jsonify({"ok": ok, "message": message})


@app.route("/dapodik/sync", methods=["POST"])
@roles_required("admin")
def dapodik_sync():
    try:
        stats = sync_all_dapodik()
        pd_s = stats["pd"]
        gtk_s = stats["gtk"]
        flash(
            f"Sinkronisasi ({stats['mode'].upper()}) selesai! "
            f"Siswa: +{pd_s['inserted']} baru, {pd_s['updated']} diperbarui, {pd_s['soft_deleted']} masuk daftar keluar. "
            f"GTK: +{gtk_s['inserted']} baru, {gtk_s['updated']} diperbarui, {gtk_s['soft_deleted']} nonaktif.",
            "success",
        )
    except Exception as err:
        flash(f"Sinkronisasi gagal: {err}", "danger")

    return redirect(url_for("dapodik_settings"))


@app.route("/dapodik/reset", methods=["POST"])
@roles_required("admin")
def dapodik_reset():
    if Peminjaman.query.count() > 0:
        flash("Reset dibatalkan karena sudah ada riwayat transaksi peminjaman.", "danger")
        return redirect(url_for("dapodik_settings"))

    RiwayatRombelSiswa.query.delete()
    RoleDelegasi.query.delete()
    AkunPortal.query.delete()
    PesertaDidik.query.delete()
    Gtk.query.delete()
    Rombel.query.delete()
    Sekolah.query.delete()
    db.session.commit()
    flash("Data Dapodik lokal berhasil dikosongkan. Anda sekarang dapat menyinkronkan NPSN baru.", "info")
    return redirect(url_for("dapodik_settings"))


# ==================== BARANG & KATEGORI LAB ====================

@app.route("/barang")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def barang_list():
    q = request.args.get("q", "").strip()
    kategori = request.args.get("kategori", "").strip()
    status = request.args.get("status", "").strip()

    query = Barang.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Barang.kode_aset.ilike(like),
                Barang.nama_barang.ilike(like),
                Barang.merk_tipe.ilike(like),
                Barang.lokasi_ruang.ilike(like),
            )
        )
    if kategori:
        query = query.filter_by(kategori=kategori)
    if status:
        query = query.filter_by(status=status)

    items = query.order_by(Barang.kode_aset.asc()).all()
    kategori_list = [k.nama for k in KategoriBarang.query.order_by(KategoriBarang.nama.asc()).all()]
    return render_template(
        "barang.html",
        items=items,
        q=q,
        kategori_filter=kategori,
        status_filter=status,
        kategori_list=kategori_list,
    )


@app.route("/barang/tambah", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def barang_tambah():
    kode_aset = request.form.get("kode_aset", "").strip().upper()
    nama_barang = request.form.get("nama_barang", "").strip()
    kategori = request.form.get("kategori", "Lainnya").strip()
    merk_tipe = request.form.get("merk_tipe", "").strip()
    spesifikasi = request.form.get("spesifikasi", "").strip()
    lokasi_ruang = request.form.get("lokasi_ruang", "Lab TKJ 1").strip()
    kondisi = request.form.get("kondisi", "Baik").strip()

    if not kode_aset or not nama_barang:
        flash("Kode Aset dan Nama Barang wajib diisi.", "danger")
        return redirect(url_for("barang_list"))

    if Barang.query.filter_by(kode_aset=kode_aset).first():
        flash(f"Kode Aset '{kode_aset}' sudah terdaftar. Gunakan kode lain.", "danger")
        return redirect(url_for("barang_list"))

    barang = Barang(
        kode_aset=kode_aset[:50],
        nama_barang=nama_barang[:150],
        kategori=kategori[:50],
        merk_tipe=merk_tipe[:100],
        spesifikasi=spesifikasi,
        lokasi_ruang=lokasi_ruang[:100],
        kondisi=kondisi[:30],
        status="Perbaikan" if kondisi == "Rusak Berat" else "Tersedia",
    )
    db.session.add(barang)
    db.session.commit()
    flash(f"Barang '{nama_barang}' ({kode_aset}) berhasil ditambahkan.", "success")
    return redirect(url_for("barang_list"))


@app.route("/barang/batch", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def barang_batch():
    prefix = request.form.get("prefix", "").strip().upper()
    nama_barang = request.form.get("nama_barang", "").strip()
    kategori = request.form.get("kategori", "PC / Laptop").strip()
    merk_tipe = request.form.get("merk_tipe", "").strip()
    spesifikasi = request.form.get("spesifikasi", "").strip()
    lokasi_ruang = request.form.get("lokasi_ruang", "Lab TKJ 1").strip()
    kondisi = request.form.get("kondisi", "Baik").strip()

    try:
        nomor_awal = int(request.form.get("nomor_awal", 1))
        jumlah = int(request.form.get("jumlah", 1))
        panjang_digit = int(request.form.get("panjang_digit", 2))
    except ValueError:
        flash("Nomor awal, jumlah, dan digit harus berupa angka.", "danger")
        return redirect(url_for("barang_list"))

    if not prefix or not nama_barang:
        flash("Prefix Kode dan Nama Barang wajib diisi.", "danger")
        return redirect(url_for("barang_list"))

    if jumlah < 1 or jumlah > 500:
        flash("Jumlah batch harus antara 1 sampai 500 unit per proses.", "warning")
        return redirect(url_for("barang_list"))

    existing_codes = {b.kode_aset for b in Barang.query.with_entities(Barang.kode_aset).all()}
    created = 0
    skipped = 0

    for i in range(jumlah):
        num = nomor_awal + i
        kode = f"{prefix}{num:0{panjang_digit}d}"[:50]
        if kode in existing_codes:
            skipped += 1
            continue

        existing_codes.add(kode)
        barang = Barang(
            kode_aset=kode,
            nama_barang=f"{nama_barang} #{num:0{panjang_digit}d}"[:150],
            kategori=kategori[:50],
            merk_tipe=merk_tipe[:100],
            spesifikasi=spesifikasi,
            lokasi_ruang=lokasi_ruang[:100],
            kondisi=kondisi[:30],
            status="Perbaikan" if kondisi == "Rusak Berat" else "Tersedia",
        )
        db.session.add(barang)
        created += 1

    db.session.commit()
    msg = f"Batch selesai: {created} barang berhasil dibuat."
    if skipped:
        msg += f" ({skipped} dilewati karena kode aset sudah ada)."
    flash(msg, "success" if created > 0 else "warning")
    return redirect(url_for("barang_list"))


@app.route("/barang/template-csv")
@roles_required("admin", "kaprog", "teknisi")
def barang_template_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["kode_aset", "nama_barang", "kategori", "merk_tipe", "spesifikasi", "lokasi_ruang", "kondisi"])
    writer.writerow(["TKJ-RTR-01", "Router Praktik Mikrotik", "Router", "MikroTik RB941-2nD", "4 Port FastEthernet, WiFi 2.4GHz", "Lab TKJ 1", "Baik"])
    writer.writerow(["TKJ-SW-01", "Switch Manageable", "Switch / Hub", "TP-Link TL-SG108E", "8 Port Gigabit", "Lab TKJ 1", "Baik"])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=template_barang_tkj.csv"},
    )


@app.route("/barang/import-csv", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def barang_import_csv():
    file = request.files.get("csv_file")
    if not file or not file.filename.lower().endswith(".csv"):
        flash("Silakan pilih file berformat .csv", "danger")
        return redirect(url_for("barang_list"))

    try:
        raw_bytes = file.read()
        text_data = raw_bytes.decode("utf-8-sig", errors="replace")
        lines = text_data.splitlines()
        if not lines:
            flash("File CSV kosong.", "warning")
            return redirect(url_for("barang_list"))

        delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
        reader = csv.DictReader(lines, delimiter=delimiter)

        existing_codes = {b.kode_aset for b in Barang.query.with_entities(Barang.kode_aset).all()}
        kat_map = {k.nama_normal: k.nama for k in KategoriBarang.query.all()}
        imported = 0
        skipped = 0

        for row in reader:
            clean_row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            kode = clean_row.get("kode_aset", "").upper()
            nama = clean_row.get("nama_barang", "")

            if not kode or not nama or kode in existing_codes:
                skipped += 1
                continue

            raw_kat = clean_row.get("kategori") or "Lainnya"
            clean_kat, norm_kat = normalize_kategori(raw_kat)
            if norm_kat in kat_map:
                final_kat = kat_map[norm_kat]
            else:
                new_kat = KategoriBarang(nama=clean_kat, nama_normal=norm_kat)
                db.session.add(new_kat)
                kat_map[norm_kat] = clean_kat
                final_kat = clean_kat

            existing_codes.add(kode)
            kondisi = clean_row.get("kondisi") or "Baik"
            barang = Barang(
                kode_aset=kode[:50],
                nama_barang=nama[:150],
                kategori=final_kat[:50],
                merk_tipe=clean_row.get("merk_tipe", "")[:100],
                spesifikasi=clean_row.get("spesifikasi", ""),
                lokasi_ruang=(clean_row.get("lokasi_ruang") or "Lab TKJ 1")[:100],
                kondisi=kondisi[:30],
                status="Perbaikan" if kondisi == "Rusak Berat" else "Tersedia",
            )
            db.session.add(barang)
            imported += 1

        db.session.commit()
        flash(f"Import CSV selesai: {imported} barang masuk, {skipped} baris dilewati (kosong/duplikat).", "success")
    except Exception as err:
        db.session.rollback()
        flash(f"Gagal memproses CSV: {err}", "danger")

    return redirect(url_for("barang_list"))


@app.route("/barang/edit/<int:barang_id>", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def barang_edit(barang_id):
    barang = Barang.query.get_or_404(barang_id)
    barang.nama_barang = request.form.get("nama_barang", barang.nama_barang).strip()[:150]
    barang.kategori = request.form.get("kategori", barang.kategori).strip()[:50]
    barang.merk_tipe = request.form.get("merk_tipe", "").strip()[:100]
    barang.spesifikasi = request.form.get("spesifikasi", "").strip()
    barang.lokasi_ruang = request.form.get("lokasi_ruang", "").strip()[:100]
    barang.kondisi = request.form.get("kondisi", barang.kondisi).strip()[:30]

    if barang.status != "Dipinjam":
        new_status = request.form.get("status", barang.status).strip()
        if new_status in ("Tersedia", "Perbaikan"):
            barang.status = new_status

    db.session.commit()
    flash(f"Data barang '{barang.kode_aset}' diperbarui.", "success")
    return redirect(url_for("barang_list"))


@app.route("/barang/hapus/<int:barang_id>", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def barang_hapus(barang_id):
    barang = Barang.query.get_or_404(barang_id)
    if barang.status == "Dipinjam" or Peminjaman.query.filter_by(barang_id=barang.id).first():
        flash(f"Barang '{barang.kode_aset}' tidak dapat dihapus karena sudah memiliki riwayat peminjaman.", "danger")
        return redirect(url_for("barang_list"))

    db.session.delete(barang)
    db.session.commit()
    flash(f"Barang '{barang.kode_aset}' berhasil dihapus.", "info")
    return redirect(url_for("barang_list"))


@app.route("/barang/cetak-qr")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def barang_cetak_qr():
    kategori = request.args.get("kategori", "").strip()
    lokasi = request.args.get("lokasi", "").strip()

    query = Barang.query
    if kategori:
        query = query.filter_by(kategori=kategori)
    if lokasi:
        query = query.filter(Barang.lokasi_ruang.ilike(f"%{lokasi}%"))

    items = query.order_by(Barang.kode_aset.asc()).all()
    kategori_list = [k.nama for k in KategoriBarang.query.order_by(KategoriBarang.nama.asc()).all()]
    sekolah = Sekolah.query.first()
    return render_template(
        "cetak_qr.html",
        items=items,
        kategori_list=kategori_list,
        kategori_filter=kategori,
        lokasi_filter=lokasi,
        sekolah=sekolah,
    )


@app.route("/kategori")
@roles_required("admin", "kaprog", "teknisi")
def kategori_list():
    categories = KategoriBarang.query.order_by(KategoriBarang.nama.asc()).all()
    usage_counts = dict(
        db.session.query(Barang.kategori, db.func.count(Barang.id))
        .group_by(Barang.kategori)
        .all()
    )
    return render_template("kategori.html", categories=categories, usage_counts=usage_counts)


@app.route("/kategori/tambah", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def kategori_tambah():
    clean_name, norm = normalize_kategori(request.form.get("nama", ""))
    keterangan = request.form.get("keterangan", "").strip()[:150]

    if not clean_name:
        flash("Nama kategori tidak boleh kosong.", "danger")
        return redirect(url_for("kategori_list"))

    existing = KategoriBarang.query.filter_by(nama_normal=norm).first()
    if existing:
        flash(f"Duplikat ditolak! Kategori '{existing.nama}' sudah terdaftar.", "warning")
        return redirect(url_for("kategori_list"))

    db.session.add(KategoriBarang(nama=clean_name, nama_normal=norm, keterangan=keterangan))
    db.session.commit()
    flash(f"Kategori '{clean_name}' berhasil ditambahkan.", "success")
    return redirect(url_for("kategori_list"))


@app.route("/kategori/edit/<int:kat_id>", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def kategori_edit(kat_id):
    kat = KategoriBarang.query.get_or_404(kat_id)
    old_name = kat.nama
    clean_name, norm = normalize_kategori(request.form.get("nama", ""))
    keterangan = request.form.get("keterangan", "").strip()[:150]

    if not clean_name:
        flash("Nama kategori tidak boleh kosong.", "danger")
        return redirect(url_for("kategori_list"))

    duplicate = KategoriBarang.query.filter(
        KategoriBarang.nama_normal == norm,
        KategoriBarang.id != kat.id,
    ).first()
    if duplicate:
        flash(f"Gagal mengubah! Kategori '{duplicate.nama}' sudah ada.", "danger")
        return redirect(url_for("kategori_list"))

    kat.nama = clean_name
    kat.nama_normal = norm
    kat.keterangan = keterangan

    updated_items = 0
    if old_name != clean_name:
        updated_items = Barang.query.filter_by(kategori=old_name).update({"kategori": clean_name})

    db.session.commit()
    msg = f"Kategori diperbarui menjadi '{clean_name}'."
    if updated_items:
        msg += f" ({updated_items} data barang ikut diperbarui)."
    flash(msg, "success")
    return redirect(url_for("kategori_list"))


@app.route("/kategori/hapus/<int:kat_id>", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def kategori_hapus(kat_id):
    kat = KategoriBarang.query.get_or_404(kat_id)
    used_count = Barang.query.filter_by(kategori=kat.nama).count()
    if used_count > 0:
        flash(f"Kategori '{kat.nama}' tidak dapat dihapus karena masih digunakan oleh {used_count} barang.", "danger")
        return redirect(url_for("kategori_list"))

    db.session.delete(kat)
    db.session.commit()
    flash(f"Kategori '{kat.nama}' berhasil dihapus.", "info")
    return redirect(url_for("kategori_list"))


# ==================== PEMINJAMAN & PERBAIKAN (OPERATOR) ====================

@app.route("/api/peminjam")
@roles_required("admin", "kaprog", "teknisi")
def api_peminjam():
    tipe = request.args.get("tipe", "siswa").strip().lower()
    q = request.args.get("q", "").strip()

    results = []
    if tipe == "guru":
        query = Gtk.query.filter_by(is_active=True)
        if q:
            like = f"%{q}%"
            query = query.filter(db.or_(Gtk.nama.ilike(like), Gtk.jabatan.ilike(like), Gtk.nip.ilike(like)))
        for g in query.order_by(Gtk.nama.asc()).limit(30).all():
            label = f"{g.nama} ({g.jabatan or g.jenis_ptk or 'GTK'})"
            results.append({"id": g.id, "label": label})
    else:
        query = PesertaDidik.query.filter_by(is_active=True)
        if q:
            like = f"%{q}%"
            query = query.filter(
                db.or_(
                    PesertaDidik.nama.ilike(like),
                    PesertaDidik.nipd.ilike(like),
                    PesertaDidik.nama_rombel.ilike(like),
                )
            )
        for s in query.order_by(PesertaDidik.nama_rombel.asc(), PesertaDidik.nama.asc()).limit(30).all():
            label = f"{s.nama} — {s.nama_rombel or '-'} (NIPD: {s.nipd or '-'})"
            results.append({"id": s.id, "label": label})

    return jsonify(results)


@app.route("/peminjaman")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def peminjaman_list():
    tab = request.args.get("tab", "aktif")
    barang_tersedia = Barang.query.filter_by(status="Tersedia").order_by(Barang.kode_aset.asc()).all()

    base_query = Peminjaman.query.options(
        joinedload(Peminjaman.barang),
        joinedload(Peminjaman.siswa),
        joinedload(Peminjaman.guru),
        joinedload(Peminjaman.tamu),
    )

    if tab == "riwayat":
        transaksi = (
            base_query.filter_by(status_pinjam="Dikembalikan")
            .order_by(Peminjaman.tanggal_kembali.desc())
            .limit(100)
            .all()
        )
    else:
        transaksi = (
            base_query.filter_by(status_pinjam="Aktif")
            .order_by(Peminjaman.tanggal_pinjam.desc())
            .all()
        )

    aktif_count = Peminjaman.query.filter_by(status_pinjam="Aktif").count()
    riwayat_count = Peminjaman.query.filter_by(status_pinjam="Dikembalikan").count()

    return render_template(
        "peminjaman.html",
        tab=tab,
        barang_tersedia=barang_tersedia,
        transaksi=transaksi,
        aktif_count=aktif_count,
        riwayat_count=riwayat_count,
    )


@app.route("/peminjaman/pinjam", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def peminjaman_pinjam():
    barang_id = request.form.get("barang_id", type=int)
    peminjam_tipe = request.form.get("peminjam_tipe", "siswa").strip().lower()
    peminjam_id = request.form.get("peminjam_id", type=int)
    keperluan = request.form.get("keperluan", "").strip()[:200]

    if not barang_id or not peminjam_id or not keperluan:
        flash("Barang, peminjam, dan keperluan wajib diisi.", "danger")
        return redirect(url_for("peminjaman_list"))

    barang = Barang.query.get_or_404(barang_id)
    if barang.status != "Tersedia":
        flash(f"Barang '{barang.kode_aset}' sedang tidak tersedia (status: {barang.status}).", "warning")
        return redirect(url_for("peminjaman_list"))

    active_sem = get_active_semester()
    pinjam = Peminjaman(
        barang_id=barang.id,
        peminjam_tipe="guru" if peminjam_tipe == "guru" else "siswa",
        keperluan=keperluan,
        status_pinjam="Aktif",
        semester_kode=active_sem.kode,
        semester_label=active_sem.label,
    )

    if pinjam.peminjam_tipe == "guru":
        guru = Gtk.query.filter_by(id=peminjam_id, is_active=True).first()
        if not guru:
            flash("Data guru tidak ditemukan atau tidak aktif.", "danger")
            return redirect(url_for("peminjaman_list"))
        pinjam.guru_id = guru.id
        pinjam.kelas_saat_pinjam = (guru.jabatan or guru.jenis_ptk or "GTK")[:50]
        nama_peminjam = guru.nama
    else:
        siswa = PesertaDidik.query.filter_by(id=peminjam_id, is_active=True).first()
        if not siswa:
            flash("Data siswa tidak ditemukan atau sudah tidak aktif.", "danger")
            return redirect(url_for("peminjaman_list"))
        pinjam.siswa_id = siswa.id
        pinjam.kelas_saat_pinjam = (siswa.nama_rombel or "Siswa")[:50]
        nama_peminjam = siswa.nama

    locked = Barang.query.filter_by(id=barang.id, status="Tersedia").update({"status": "Dipinjam"})
    if locked == 0:
        db.session.rollback()
        flash(f"Barang '{barang.kode_aset}' baru saja dipinjam pengguna lain.", "warning")
        return redirect(url_for("peminjaman_list"))

    db.session.add(pinjam)
    db.session.commit()

    flash(f"Peminjaman '{barang.kode_aset}' oleh {nama_peminjam} berhasil dicatat.", "success")
    return redirect(url_for("peminjaman_list"))


@app.route("/peminjaman/kembali/<int:pinjam_id>", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def peminjaman_kembali(pinjam_id):
    pinjam = Peminjaman.query.get_or_404(pinjam_id)
    if pinjam.status_pinjam != "Aktif":
        flash("Transaksi ini sudah dikembalikan sebelumnya.", "info")
        return redirect(url_for("peminjaman_list"))

    kondisi = request.form.get("kondisi_kembali", "Baik").strip()[:30]
    catatan_rusak = request.form.get("catatan_rusak", "").strip()

    pinjam.status_pinjam = "Dikembalikan"
    pinjam.tanggal_kembali = utc_now()
    pinjam.kondisi_kembali = kondisi

    barang = pinjam.barang
    barang.kondisi = kondisi
    nama_peminjam = get_nama_peminjam(pinjam)

    if kondisi == "Rusak Berat":
        active_sem = get_active_semester()
        barang.status = "Perbaikan"
        tiket = Perbaikan(
            barang_id=barang.id,
            pelapor=nama_peminjam[:150],
            keluhan=catatan_rusak or f"Dikembalikan dalam kondisi Rusak Berat dari peminjaman ({pinjam.keperluan}).",
            status_perbaikan="Antri",
            semester_kode=active_sem.kode,
            semester_label=active_sem.label,
        )
        db.session.add(tiket)
        msg = f"Barang '{barang.kode_aset}' dikembalikan Rusak Berat dan otomatis masuk antrean Perbaikan."
    else:
        barang.status = "Tersedia"
        msg = f"Barang '{barang.kode_aset}' telah dikembalikan (kondisi: {kondisi})."

    db.session.commit()
    flash(msg, "success" if kondisi == "Baik" else "warning")
    return redirect(url_for("peminjaman_list"))


@app.route("/perbaikan")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def perbaikan_list():
    tab = request.args.get("tab", "aktif")
    barang_dilaporkan = Barang.query.filter(Barang.status == "Tersedia").order_by(Barang.kode_aset.asc()).all()

    base_query = Perbaikan.query.options(joinedload(Perbaikan.barang))
    if tab == "selesai":
        logs = (
            base_query.filter_by(status_perbaikan="Selesai")
            .order_by(Perbaikan.tanggal_selesai.desc())
            .limit(100)
            .all()
        )
    else:
        logs = (
            base_query.filter(Perbaikan.status_perbaikan != "Selesai")
            .order_by(Perbaikan.tanggal_lapor.desc())
            .all()
        )

    aktif_count = Perbaikan.query.filter(Perbaikan.status_perbaikan != "Selesai").count()
    selesai_count = Perbaikan.query.filter_by(status_perbaikan="Selesai").count()

    return render_template(
        "perbaikan.html",
        tab=tab,
        barang_dilaporkan=barang_dilaporkan,
        logs=logs,
        aktif_count=aktif_count,
        selesai_count=selesai_count,
    )


@app.route("/perbaikan/lapor", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def perbaikan_lapor():
    barang_id = request.form.get("barang_id", type=int)
    pelapor = request.form.get("pelapor", "").strip()[:150] or session.get("nama_lengkap", "Guru Lab")
    keluhan = request.form.get("keluhan", "").strip()

    if not barang_id or not keluhan:
        flash("Pilih barang dan isi keluhan kerusakan.", "danger")
        return redirect(url_for("perbaikan_list"))

    barang = Barang.query.get_or_404(barang_id)
    if barang.status == "Dipinjam":
        flash("Barang sedang dipinjam. Kembalikan terlebih dahulu sebelum melapor perbaikan.", "warning")
        return redirect(url_for("perbaikan_list"))

    barang.status = "Perbaikan"
    if barang.kondisi == "Baik":
        barang.kondisi = "Rusak Ringan"

    active_sem = get_active_semester()
    tiket = Perbaikan(
        barang_id=barang.id,
        pelapor=pelapor,
        keluhan=keluhan,
        status_perbaikan="Antri",
        semester_kode=active_sem.kode,
        semester_label=active_sem.label,
    )
    db.session.add(tiket)
    db.session.commit()
    flash(f"Laporan perbaikan untuk '{barang.kode_aset}' berhasil dicatat.", "success")
    return redirect(url_for("perbaikan_list"))


@app.route("/perbaikan/update/<int:perbaikan_id>", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def perbaikan_update(perbaikan_id):
    tiket = Perbaikan.query.get_or_404(perbaikan_id)
    status_baru = request.form.get("status_perbaikan", "Proses").strip()
    teknisi = request.form.get("teknisi", "").strip()[:150]
    tindakan = request.form.get("tindakan", "").strip()
    kondisi_akhir = request.form.get("kondisi_akhir", "Baik").strip()

    tiket.status_perbaikan = status_baru
    tiket.teknisi = teknisi
    tiket.tindakan = tindakan

    if status_baru == "Selesai":
        tiket.tanggal_selesai = utc_now()
        tiket.barang.kondisi = kondisi_akhir
        tiket.barang.status = "Tersedia" if kondisi_akhir != "Rusak Berat" else "Perbaikan"
    else:
        tiket.barang.status = "Perbaikan"

    db.session.commit()
    flash(f"Tiket perbaikan '{tiket.barang.kode_aset}' diperbarui (Status: {status_baru}).", "success")
    return redirect(url_for("perbaikan_list"))


# ==================== DELEGASI ROLE & TAMU LUAR ====================

@app.route("/akses")
@roles_required("admin", "kaprog")
def akses_list():
    gtk_list = Gtk.query.filter_by(is_active=True).order_by(Gtk.nama.asc()).all()
    delegasi_map = {d.gtk_id: d.role for d in RoleDelegasi.query.all()}
    tamu_list = Tamu.query.order_by(Tamu.created_at.desc()).all()
    return render_template(
        "akses.html",
        gtk_list=gtk_list,
        delegasi_map=delegasi_map,
        role_labels=ROLE_LABELS,
        tamu_list=tamu_list,
    )


@app.route("/akses/delegasi", methods=["POST"])
@roles_required("admin", "kaprog")
def akses_delegasi():
    gtk_id = request.form.get("gtk_id", type=int)
    role = request.form.get("role", "guru").strip().lower()
    if role not in ROLE_LABELS:
        flash("Role tidak valid.", "danger")
        return redirect(url_for("akses_list"))

    if role == "admin" and session.get("role") != "admin":
        flash("Hanya Admin yang dapat mendelegasikan role Admin.", "danger")
        return redirect(url_for("akses_list"))

    gtk = Gtk.query.filter_by(id=gtk_id, is_active=True).first_or_404()
    if not gtk.nip and not gtk.nuptk and not getattr(gtk, "nik", None):
        flash(f"GTK '{gtk.nama}' tidak memiliki NIP/NUPTK/NIK untuk login.", "warning")
        return redirect(url_for("akses_list"))

    delegasi = RoleDelegasi.query.filter_by(gtk_id=gtk.id).first()
    if role == "guru":
        if delegasi:
            db.session.delete(delegasi)
    else:
        if not delegasi:
            delegasi = RoleDelegasi(gtk_id=gtk.id)
            db.session.add(delegasi)
        delegasi.role = role
        delegasi.assigned_by = session.get("nama_lengkap", "Admin")

    db.session.commit()
    flash(f"Role '{gtk.nama}' berhasil diatur menjadi: {ROLE_LABELS[role]}.", "success")
    return redirect(url_for("akses_list"))


@app.route("/akses/delegasi-massal", methods=["POST"])
@roles_required("admin", "kaprog")
def akses_delegasi_massal():
    raw_ids = request.form.getlist("gtk_ids")
    role = request.form.get("role", "guru").strip().lower()

    if role not in ROLE_LABELS:
        flash("Role tidak valid.", "danger")
        return redirect(url_for("akses_list"))

    if role == "admin" and session.get("role") != "admin":
        flash("Hanya Admin yang dapat mendelegasikan role Admin.", "danger")
        return redirect(url_for("akses_list"))

    gtk_ids = []
    for rid in raw_ids:
        try:
            gtk_ids.append(int(rid))
        except ValueError:
            continue

    if not gtk_ids:
        flash("Pilih minimal 1 GTK pada daftar checkbox terlebih dahulu.", "warning")
        return redirect(url_for("akses_list"))

    gtks = Gtk.query.filter(Gtk.id.in_(gtk_ids), Gtk.is_active == True).all()
    delegasi_map = {
        d.gtk_id: d
        for d in RoleDelegasi.query.filter(RoleDelegasi.gtk_id.in_(gtk_ids)).all()
    }

    updated = 0
    skipped = 0
    assigned_by = session.get("nama_lengkap", "Admin")

    for g in gtks:
        has_login_id = bool(
            (g.nip or "").strip()
            or (g.nuptk or "").strip()
            or (getattr(g, "nik", None) or "").strip()
        )
        if not has_login_id:
            skipped += 1
            continue

        delegasi = delegasi_map.get(g.id)
        if not delegasi:
            delegasi = RoleDelegasi(gtk_id=g.id)
            db.session.add(delegasi)
        delegasi.role = role
        delegasi.assigned_by = assigned_by
        updated += 1

    db.session.commit()
    msg = f"{updated} GTK berhasil di-assign sebagai '{ROLE_LABELS[role]}'."
    if skipped:
        msg += f" ({skipped} dilewati karena belum memiliki NIP/NUPTK/NIK)."
    flash(msg, "success" if updated > 0 else "warning")
    return redirect(url_for("akses_list"))


@app.route("/akses/tamu/tambah", methods=["POST"])
@roles_required("admin", "kaprog", "teknisi")
def akses_tamu_tambah():
    kode_tamu = request.form.get("kode_tamu", "").strip().lower()
    nama = request.form.get("nama", "").strip()[:150]
    instansi = request.form.get("instansi", "").strip()[:150]
    no_hp = request.form.get("no_hp", "").strip()[:30]
    keperluan = request.form.get("keperluan", "").strip()[:200]
    password = request.form.get("password", "").strip()
    berlaku_str = request.form.get("berlaku_hingga", "").strip()

    if not kode_tamu or not nama or not instansi or not password:
        flash("Kode login, nama, instansi, dan password tamu wajib diisi.", "danger")
        return redirect(url_for("akses_list"))

    if Tamu.query.filter_by(kode_tamu=kode_tamu).first():
        flash(f"Kode login tamu '{kode_tamu}' sudah digunakan.", "danger")
        return redirect(url_for("akses_list"))

    berlaku = None
    if berlaku_str:
        try:
            berlaku = datetime.strptime(berlaku_str, "%Y-%m-%d").date()
        except ValueError:
            pass

    tamu = Tamu(
        kode_tamu=kode_tamu[:50],
        nama=nama,
        instansi=instansi,
        no_hp=no_hp,
        keperluan=keperluan,
        password_hash=generate_password_hash(password),
        berlaku_hingga=berlaku,
        is_active=True,
    )
    db.session.add(tamu)
    db.session.commit()
    flash(f"Akun Tamu Luar '{nama}' ({kode_tamu}) berhasil dibuat.", "success")
    return redirect(url_for("akses_list"))


@app.route("/akses/tamu/toggle/<int:tamu_id>", methods=["POST"])
@roles_required("admin", "kaprog")
def akses_tamu_toggle(tamu_id):
    tamu = Tamu.query.get_or_404(tamu_id)
    tamu.is_active = not tamu.is_active
    db.session.commit()
    status_txt = "diaktifkan" if tamu.is_active else "dinonaktifkan"
    flash(f"Akun tamu '{tamu.nama}' berhasil {status_txt}.", "info")
    return redirect(url_for("akses_list"))


# ==================== SCAN QR & PORTAL PINJAMAN SAYA ====================

@app.route("/scan")
@login_required
def scan_qr():
    return render_template("scan.html")


@app.route("/api/barang/cek")
@login_required
def api_barang_cek():
    kode = request.args.get("kode", "").strip().upper()
    if not kode:
        return jsonify({"ok": False, "message": "Kode aset kosong."})

    barang = Barang.query.filter_by(kode_aset=kode).first()
    if not barang:
        return jsonify({"ok": False, "message": f"Barang dengan kode '{kode}' tidak ditemukan di sistem."})

    peminjam_aktif = ""
    if barang.status == "Dipinjam":
        aktif = Peminjaman.query.filter_by(barang_id=barang.id, status_pinjam="Aktif").first()
        if aktif:
            peminjam_aktif = get_nama_peminjam(aktif)

    return jsonify({
        "ok": True,
        "id": barang.id,
        "kode_aset": barang.kode_aset,
        "nama_barang": barang.nama_barang,
        "kategori": barang.kategori,
        "merk_tipe": barang.merk_tipe or "-",
        "lokasi_ruang": barang.lokasi_ruang or "-",
        "kondisi": barang.kondisi,
        "status": barang.status,
        "peminjam_aktif": peminjam_aktif,
    })


@app.route("/scan/pinjam", methods=["POST"])
@login_required
def scan_pinjam():
    kode = request.form.get("kode_aset", "").strip().upper()
    keperluan = request.form.get("keperluan", "").strip()[:200]

    if not kode or not keperluan:
        flash("Kode aset dan keperluan praktik wajib diisi.", "danger")
        return redirect(url_for("scan_qr"))

    barang = Barang.query.filter_by(kode_aset=kode).first()
    if not barang:
        flash(f"Barang '{kode}' tidak ditemukan.", "danger")
        return redirect(url_for("scan_qr"))

    if barang.status != "Tersedia":
        flash(f"Barang '{kode}' tidak dapat dipinjam (status saat ini: {barang.status}).", "warning")
        return redirect(url_for("scan_qr"))

    actor = session.get("actor_type")
    active_sem = get_active_semester()
    pinjam = Peminjaman(
        barang_id=barang.id,
        keperluan=keperluan,
        status_pinjam="Aktif",
        peminjam_tipe="admin",
        semester_kode=active_sem.kode,
        semester_label=active_sem.label,
    )

    if actor == "siswa":
        siswa = PesertaDidik.query.get(session.get("siswa_id"))
        pinjam.peminjam_tipe = "siswa"
        pinjam.siswa_id = session.get("siswa_id")
        pinjam.kelas_saat_pinjam = ((siswa.nama_rombel if siswa else session.get("info_kelas")) or "Siswa")[:50]
    elif actor == "gtk":
        guru = Gtk.query.get(session.get("gtk_id"))
        pinjam.peminjam_tipe = "guru"
        pinjam.guru_id = session.get("gtk_id")
        pinjam.kelas_saat_pinjam = ((guru.jabatan or guru.jenis_ptk) if guru else "GTK")[:50]
    elif actor == "tamu":
        tamu = Tamu.query.get(session.get("tamu_id"))
        pinjam.peminjam_tipe = "tamu"
        pinjam.tamu_id = session.get("tamu_id")
        pinjam.kelas_saat_pinjam = ((tamu.instansi if tamu else "Tamu") or "Tamu")[:50]

    locked = Barang.query.filter_by(id=barang.id, status="Tersedia").update({"status": "Dipinjam"})
    if locked == 0:
        db.session.rollback()
        flash(f"Barang '{barang.kode_aset}' baru saja dipinjam pengguna lain.", "warning")
        return redirect(url_for("scan_qr"))

    db.session.add(pinjam)
    db.session.commit()

    flash(f"Berhasil! '{barang.kode_aset} - {barang.nama_barang}' telah dicatat dipinjam oleh Anda.", "success")
    return redirect(url_for("pinjaman_saya"))


@app.route("/pinjaman-saya")
@login_required
def pinjaman_saya():
    actor = session.get("actor_type")
    query = Peminjaman.query.options(joinedload(Peminjaman.barang))

    if actor == "siswa":
        query = query.filter_by(peminjam_tipe="siswa", siswa_id=session.get("siswa_id"))
    elif actor == "gtk":
        query = query.filter_by(peminjam_tipe="guru", guru_id=session.get("gtk_id"))
    elif actor == "tamu":
        query = query.filter_by(peminjam_tipe="tamu", tamu_id=session.get("tamu_id"))
    else:
        query = query.filter_by(peminjam_tipe="admin")

    aktif_list = query.filter_by(status_pinjam="Aktif").order_by(Peminjaman.tanggal_pinjam.desc()).all()
    riwayat_list = query.filter_by(status_pinjam="Dikembalikan").order_by(Peminjaman.tanggal_kembali.desc()).limit(30).all()

    return render_template("pinjaman_saya.html", aktif_list=aktif_list, riwayat_list=riwayat_list)


@app.route("/pinjaman-saya/lapor-rusak", methods=["POST"])
@login_required
def lapor_rusak_mandiri():
    barang_id = request.form.get("barang_id", type=int)
    keluhan = request.form.get("keluhan", "").strip()
    if not barang_id or not keluhan:
        flash("Keluhan kerusakan wajib diisi.", "danger")
        return redirect(url_for("pinjaman_saya"))

    barang = Barang.query.get_or_404(barang_id)
    active_sem = get_active_semester()
    tiket = Perbaikan(
        barang_id=barang.id,
        pelapor=session.get("nama_lengkap", "Pengguna")[:150],
        keluhan=keluhan,
        status_perbaikan="Antri",
        semester_kode=active_sem.kode,
        semester_label=active_sem.label,
    )
    db.session.add(tiket)
    db.session.commit()
    flash(f"Laporan kendala untuk '{barang.kode_aset}' telah dikirim ke Teknisi Lab.", "info")
    return redirect(url_for("pinjaman_saya"))


# ==================== PELAPORAN, SEMESTER, & EXPORT CSV ====================

def _build_laporan_filters():
    active_sem = get_active_semester()
    semester_kode = request.args.get("semester_kode", active_sem.kode).strip()
    start_str = request.args.get("start_date", "").strip()
    end_str = request.args.get("end_date", "").strip()
    kategori = request.args.get("kategori", "").strip()

    start_dt = None
    end_dt = None
    if start_str:
        try:
            start_dt = datetime.strptime(start_str, "%Y-%m-%d")
        except ValueError:
            start_str = ""
    if end_str:
        try:
            end_dt = datetime.strptime(end_str, "%Y-%m-%d") + timedelta(days=1)
        except ValueError:
            end_str = ""

    return semester_kode, start_str, end_str, kategori, start_dt, end_dt


@app.route("/laporan")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def laporan():
    semester_kode, start_str, end_str, kategori, start_dt, end_dt = _build_laporan_filters()

    q_pinjam = Peminjaman.query.options(
        joinedload(Peminjaman.barang),
        joinedload(Peminjaman.siswa),
        joinedload(Peminjaman.guru),
        joinedload(Peminjaman.tamu),
    ).join(Barang)

    q_perbaikan = Perbaikan.query.options(joinedload(Perbaikan.barang)).join(Barang)

    top_pinjam_q = db.session.query(
        Barang.kode_aset, Barang.nama_barang, db.func.count(Peminjaman.id).label("total")
    ).join(Peminjaman)

    top_rusak_q = db.session.query(
        Barang.kode_aset, Barang.nama_barang, db.func.count(Perbaikan.id).label("total")
    ).join(Perbaikan)

    if semester_kode and semester_kode != "all":
        q_pinjam = q_pinjam.filter(Peminjaman.semester_kode == semester_kode)
        q_perbaikan = q_perbaikan.filter(Perbaikan.semester_kode == semester_kode)
        top_pinjam_q = top_pinjam_q.filter(Peminjaman.semester_kode == semester_kode)
        top_rusak_q = top_rusak_q.filter(Perbaikan.semester_kode == semester_kode)

    if start_dt:
        q_pinjam = q_pinjam.filter(Peminjaman.tanggal_pinjam >= start_dt)
        q_perbaikan = q_perbaikan.filter(Perbaikan.tanggal_lapor >= start_dt)
        top_pinjam_q = top_pinjam_q.filter(Peminjaman.tanggal_pinjam >= start_dt)
        top_rusak_q = top_rusak_q.filter(Perbaikan.tanggal_lapor >= start_dt)

    if end_dt:
        q_pinjam = q_pinjam.filter(Peminjaman.tanggal_pinjam < end_dt)
        q_perbaikan = q_perbaikan.filter(Perbaikan.tanggal_lapor < end_dt)
        top_pinjam_q = top_pinjam_q.filter(Peminjaman.tanggal_pinjam < end_dt)
        top_rusak_q = top_rusak_q.filter(Perbaikan.tanggal_lapor < end_dt)

    if kategori:
        q_pinjam = q_pinjam.filter(Barang.kategori == kategori)
        q_perbaikan = q_perbaikan.filter(Barang.kategori == kategori)
        top_pinjam_q = top_pinjam_q.filter(Barang.kategori == kategori)
        top_rusak_q = top_rusak_q.filter(Barang.kategori == kategori)

    pinjam_rows = q_pinjam.order_by(Peminjaman.tanggal_pinjam.desc()).all()
    perbaikan_rows = q_perbaikan.order_by(Perbaikan.tanggal_lapor.desc()).all()

    top_pinjam = top_pinjam_q.group_by(Barang.id, Barang.kode_aset, Barang.nama_barang).order_by(db.desc("total")).limit(5).all()
    top_rusak = top_rusak_q.group_by(Barang.id, Barang.kode_aset, Barang.nama_barang).order_by(db.desc("total")).limit(5).all()

    kategori_list = [k.nama for k in KategoriBarang.query.order_by(KategoriBarang.nama.asc()).all()]
    semesters = Semester.query.order_by(Semester.kode.desc()).all()
    selected_semester = Semester.query.filter_by(kode=semester_kode).first() if semester_kode != "all" else None
    sekolah = Sekolah.query.first()

    ringkasan = {
        "total_pinjam": len(pinjam_rows),
        "masih_dipinjam": sum(1 for p in pinjam_rows if p.status_pinjam == "Aktif"),
        "total_perbaikan": len(perbaikan_rows),
        "perbaikan_selesai": sum(1 for r in perbaikan_rows if r.status_perbaikan == "Selesai"),
    }

    return render_template(
        "laporan.html",
        semester_kode=semester_kode,
        semesters=semesters,
        selected_semester=selected_semester,
        start_date=start_str,
        end_date=end_str,
        kategori_filter=kategori,
        kategori_list=kategori_list,
        sekolah=sekolah,
        ringkasan=ringkasan,
        pinjam_rows=pinjam_rows,
        perbaikan_rows=perbaikan_rows,
        top_pinjam=top_pinjam,
        top_rusak=top_rusak,
    )


@app.route("/laporan/export-peminjaman")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def laporan_export_peminjaman():
    semester_kode, start_str, end_str, kategori, start_dt, end_dt = _build_laporan_filters()
    q = Peminjaman.query.options(
        joinedload(Peminjaman.barang),
        joinedload(Peminjaman.siswa),
        joinedload(Peminjaman.guru),
        joinedload(Peminjaman.tamu),
    ).join(Barang)

    if semester_kode and semester_kode != "all":
        q = q.filter(Peminjaman.semester_kode == semester_kode)
    if start_dt:
        q = q.filter(Peminjaman.tanggal_pinjam >= start_dt)
    if end_dt:
        q = q.filter(Peminjaman.tanggal_pinjam < end_dt)
    if kategori:
        q = q.filter(Barang.kategori == kategori)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Semester", "Tanggal Pinjam", "Kode Aset", "Nama Barang", "Kategori", "Tipe", "Peminjam", "Keperluan", "Status", "Tanggal Kembali", "Kondisi Kembali"])
    for p in q.order_by(Peminjaman.tanggal_pinjam.desc()).all():
        writer.writerow([
            p.semester_label or p.semester_kode or "-",
            p.tanggal_pinjam.strftime("%Y-%m-%d %H:%M"),
            p.barang.kode_aset,
            p.barang.nama_barang,
            p.barang.kategori,
            p.peminjam_tipe.upper(),
            get_nama_peminjam(p),
            p.keperluan,
            p.status_pinjam,
            p.tanggal_kembali.strftime("%Y-%m-%d %H:%M") if p.tanggal_kembali else "-",
            p.kondisi_kembali or "-",
        ])

    fname = f"laporan_penggunaan_{semester_kode or 'semua'}.csv"
    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@app.route("/laporan/export-perbaikan")
@roles_required("admin", "kaprog", "kepsek", "teknisi")
def laporan_export_perbaikan():
    semester_kode, start_str, end_str, kategori, start_dt, end_dt = _build_laporan_filters()
    q = Perbaikan.query.options(joinedload(Perbaikan.barang)).join(Barang)

    if semester_kode and semester_kode != "all":
        q = q.filter(Perbaikan.semester_kode == semester_kode)
    if start_dt:
        q = q.filter(Perbaikan.tanggal_lapor >= start_dt)
    if end_dt:
        q = q.filter(Perbaikan.tanggal_lapor < end_dt)
    if kategori:
        q = q.filter(Barang.kategori == kategori)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Semester", "Tanggal Lapor", "Kode Aset", "Nama Barang", "Kategori", "Pelapor", "Keluhan", "Teknisi", "Tindakan", "Status", "Tanggal Selesai"])
    for r in q.order_by(Perbaikan.tanggal_lapor.desc()).all():
        writer.writerow([
            r.semester_label or r.semester_kode or "-",
            r.tanggal_lapor.strftime("%Y-%m-%d %H:%M"),
            r.barang.kode_aset,
            r.barang.nama_barang,
            r.barang.kategori,
            r.pelapor,
            r.keluhan,
            r.teknisi or "-",
            r.tindakan or "-",
            r.status_perbaikan,
            r.tanggal_selesai.strftime("%Y-%m-%d %H:%M") if r.tanggal_selesai else "-",
        ])

    fname = f"laporan_perbaikan_{semester_kode or 'semua'}.csv"
    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@app.route("/semester")
@roles_required("admin", "kaprog")
def semester_list():
    semesters = Semester.query.order_by(Semester.kode.desc()).all()
    return render_template("semester.html", semesters=semesters)


@app.route("/semester/tambah", methods=["POST"])
@roles_required("admin", "kaprog")
def semester_tambah():
    try:
        tahun_awal = int(request.form.get("tahun_awal", 2026))
        sem_num = request.form.get("sem_num", "1").strip()
    except ValueError:
        flash("Tahun ajaran harus berupa angka.", "danger")
        return redirect(url_for("semester_list"))

    if sem_num not in ("1", "2"):
        flash("Pilihan semester tidak valid.", "danger")
        return redirect(url_for("semester_list"))

    kode = f"{tahun_awal}{sem_num}"
    if Semester.query.filter_by(kode=kode).first():
        flash(f"Semester dengan kode '{kode}' sudah terdaftar.", "warning")
        return redirect(url_for("semester_list"))

    ta = f"{tahun_awal}/{tahun_awal + 1}"
    nama_sem = "Ganjil" if sem_num == "1" else "Genap"
    label = f"Semester {nama_sem} ({sem_num}) - TA {ta}"

    db.session.add(Semester(kode=kode, tahun_ajaran=ta, nama_semester=nama_sem, label=label, is_active=False))
    db.session.commit()
    flash(f"{label} berhasil ditambahkan.", "success")
    return redirect(url_for("semester_list"))


@app.route("/semester/aktifkan/<int:sem_id>", methods=["POST"])
@roles_required("admin", "kaprog")
def semester_aktifkan(sem_id):
    target = Semester.query.get_or_404(sem_id)
    Semester.query.update({"is_active": False})
    target.is_active = True
    db.session.commit()
    flash(f"Semester aktif diubah ke: {target.label}.", "success")
    return redirect(url_for("semester_list"))

@app.route("/semester/sync-dapodik", methods=["POST"])
@roles_required("admin", "kaprog")
def semester_sync_dapodik():
    try:
        mode, active_sem = sync_semester_from_dapodik()
        flash(
            f"Referensi semester berhasil disinkronkan dari Dapodik ({mode.upper()}): "
            f"{active_sem.label} [Kode: {active_sem.kode}] kini aktif.",
            "success",
        )
    except Exception as err:
        flash(f"Gagal mengambil referensi semester dari Dapodik: {err}", "danger")
    return redirect(url_for("semester_list"))


if __name__ == "__main__":
    init_database()
    # Untuk keperluan demo mengijinkan akses kamera di http
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT", 5000))
    use_https = os.environ.get("USE_HTTPS", "0") == "1"
    app.run(
        host=host,
        port=port,
        ssl_context="adhoc" if use_https else None,
        debug=True, #
        )