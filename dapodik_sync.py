# dapodik_sync.py
# Catatan CS50 AI Policy: Modul sinkronisasi REST API Dapodik (konfigurasi dinamis dari DB,
# uji koneksi, paginasi otomatis, NPSN guard, soft delete, serta pelacakan semester & riwayat rombel)
# dibuat bersama AI.
# dapodik_sync.py
# CS50 AI Policy Note: Dapodik REST API synchronization module (dynamic database configuration,
# connection testing, automatic pagination, NPSN guard, soft delete, and tracking of semesters and class history)
# created in collaboration with AI.

import json
import os
import requests
from flask import current_app
from models import (
    db, Sekolah, Rombel, Gtk, PesertaDidik,
    DapodikConfig, Semester, RiwayatRombelSiswa, utc_now
)


def _clean_str(value, max_len=None):
    if value is None:
        return ""
    text = str(value).strip()
    if max_len and len(text) > max_len:
        return text[:max_len]
    return text


def parse_semester_kode(kode):
    """Mengubah kode Dapodik '20261' menjadi ('20261', '2026/2027', 'Ganjil', label)."""
    k = _clean_str(kode, 10)
    if len(k) == 5 and k.isdigit():
        tahun = int(k[:4])
        sem_num = k[4]
        ta = f"{tahun}/{tahun + 1}"
        nama_sem = "Ganjil" if sem_num == "1" else "Genap"
        label = f"Semester {nama_sem} ({sem_num}) - TA {ta}"
        return k, ta, nama_sem, label
    return k or "20261", "2026/2027", "Ganjil", f"Semester ({k or '20261'})"


def normalize_server_url(raw_url):
    """Memastikan alamat server memiliki protokol http:// atau https://."""
    url = (raw_url or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = f"http://{url}"
    return url


def get_active_dapodik_config():
    """Mengambil konfigurasi aktif dari tabel DapodikConfig, atau fallback ke config .env."""
    cfg = DapodikConfig.query.first()
    if cfg:
        return {
            "mode": (cfg.mode or "mock").lower(),
            "server_url": normalize_server_url(cfg.server_url),
            "npsn": (cfg.npsn or "").strip(),
            "token": (cfg.token or "").strip(),
        }
    return {
        "mode": current_app.config.get("DAPODIK_MODE", "mock").lower(),
        "server_url": normalize_server_url(current_app.config.get("DAPODIK_URL", "")),
        "npsn": current_app.config.get("DAPODIK_NPSN", "").strip(),
        "token": current_app.config.get("DAPODIK_TOKEN", "").strip(),
    }


def test_dapodik_connection(mode, server_url, npsn, token):
    """Menguji koneksi ke server Dapodik (atau file Mock JSON) sebelum sinkronisasi penuh."""
    mode = (mode or "mock").lower()
    if mode == "mock":
        mock_path = os.path.join(current_app.root_path, "data", "mock_dapodik.json")
        if os.path.exists(mock_path):
            return True, "Mode Simulasi aktif. File mock_dapodik.json siap digunakan."
        return False, "File data/mock_dapodik.json tidak ditemukan."

    base_url = normalize_server_url(server_url)
    npsn = (npsn or "").strip()
    token = (token or "").strip()

    if not base_url or not npsn or not token:
        return False, "Alamat Server, NPSN, dan Token wajib diisi untuk mode Live."

    try:
        headers = {"Authorization": f"Bearer {token}"}
        url = f"{base_url}/WebService/getSekolah"
        resp = requests.get(url, params={"npsn": npsn}, headers=headers, timeout=6)
        resp.raise_for_status()
        payload = resp.json()
        rows = payload.get("rows")
        if isinstance(rows, list):
            rows = rows[0] if rows else None

        if isinstance(rows, dict) and rows.get("nama"):
            return True, f"Terhubung! Sekolah ditemukan: {rows.get('nama')} (NPSN: {rows.get('npsn')})"
        return False, "Server merespons, namun data sekolah tidak ditemukan. Periksa NPSN atau Token."
    except requests.exceptions.ConnectTimeout:
        return False, f"Koneksi timeout ke {base_url}. Pastikan server Dapodik menyala dan satu jaringan."
    except requests.exceptions.ConnectionError:
        return False, f"Tidak dapat menjangkau {base_url}. Periksa IP Address, port (biasanya 5774), atau firewall."
    except requests.exceptions.HTTPError as err:
        return False, f"HTTP Error dari Dapodik ({err.response.status_code}). Periksa kevalidan Token WebService."
    except Exception as err:
        return False, f"Terjadi kesalahan: {str(err)}"


def _fetch_live_single(base_url, endpoint, npsn, headers):
    url = f"{base_url}/WebService/{endpoint}"
    resp = requests.get(url, params={"npsn": npsn}, headers=headers, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    rows = payload.get("rows")
    if isinstance(rows, list):
        return rows[0] if rows else None
    return rows


def _fetch_live_paginated(base_url, endpoint, npsn, headers, batch_limit=100):
    url = f"{base_url}/WebService/{endpoint}"
    all_rows = []
    start = 0
    max_pages = 300

    for _ in range(max_pages):
        params = {"npsn": npsn, "start": start, "limit": batch_limit}
        resp = requests.get(url, params=params, headers=headers, timeout=20)
        resp.raise_for_status()
        payload = resp.json()

        rows = payload.get("rows", [])
        total = int(payload.get("results", 0))
        if not rows or not isinstance(rows, list):
            break

        all_rows.extend(rows)
        start += len(rows)
        if start >= total:
            break

    return all_rows


def _load_dapodik_payload(mode_override=None):
    active = get_active_dapodik_config()
    mode = (mode_override or active["mode"]).lower()

    if mode == "live":
        base_url = active["server_url"]
        npsn = active["npsn"]
        token = active["token"]

        if not base_url or not npsn or not token:
            raise ValueError("Alamat Server, NPSN, dan Token Dapodik belum lengkap.")

        headers = {"Authorization": f"Bearer {token}"}
        return {
            "mode": "live",
            "sekolah_row": _fetch_live_single(base_url, "getSekolah", npsn, headers),
            "rombel_rows": _fetch_live_paginated(base_url, "getRombonganBelajar", npsn, headers),
            "gtk_rows": _fetch_live_paginated(base_url, "getGtk", npsn, headers),
            "pd_rows": _fetch_live_paginated(base_url, "getPesertaDidik", npsn, headers),
        }

    mock_path = os.path.join(current_app.root_path, "data", "mock_dapodik.json")
    with open(mock_path, "r", encoding="utf-8") as f:
        mock_data = json.load(f)

    return {
        "mode": "mock",
        "sekolah_row": mock_data.get("sekolah", {}).get("rows"),
        "rombel_rows": mock_data.get("rombel", {}).get("rows", []),
        "gtk_rows": mock_data.get("gtk", {}).get("rows", []),
        "pd_rows": mock_data.get("pd", {}).get("rows", []),
    }


def sync_semester_from_dapodik():
    """
    Mengambil referensi semester_id aktif langsung dari WebService Dapodik (atau Mock JSON)
    tanpa menarik ribuan siswa, lalu mengaktifkannya di tabel Semester.
    """
    active = get_active_dapodik_config()
    mode = active["mode"]
    kodes = set()

    if mode == "live":
        base_url = active["server_url"]
        npsn = active["npsn"]
        token = active["token"]
        if not base_url or not npsn or not token:
            raise ValueError("Alamat Server, NPSN, dan Token Dapodik belum lengkap.")

        headers = {"Authorization": f"Bearer {token}"}
        url = f"{base_url}/WebService/getRombonganBelajar"
        resp = requests.get(url, params={"npsn": npsn, "start": 0, "limit": 20}, headers=headers, timeout=10)
        resp.raise_for_status()
        for r in resp.json().get("rows", []):
            sid = _clean_str(r.get("semester_id"), 10)
            if sid:
                kodes.add(sid)

        if not kodes:
            url_pd = f"{base_url}/WebService/getPesertaDidik"
            resp_pd = requests.get(url_pd, params={"npsn": npsn, "start": 0, "limit": 10}, headers=headers, timeout=10)
            resp_pd.raise_for_status()
            for p in resp_pd.json().get("rows", []):
                sid = _clean_str(p.get("semester_id"), 10)
                if sid:
                    kodes.add(sid)
    else:
        mock_path = os.path.join(current_app.root_path, "data", "mock_dapodik.json")
        with open(mock_path, "r", encoding="utf-8") as f:
            mock_data = json.load(f)
        for r in mock_data.get("rombel", {}).get("rows", []):
            sid = _clean_str(r.get("semester_id"), 10)
            if sid:
                kodes.add(sid)

    if not kodes:
        raise ValueError("Tidak ditemukan field 'semester_id' pada data Dapodik.")

    sem_map = {s.kode: s for s in Semester.query.all()}
    for kode_raw in kodes:
        k, ta, nama_sem, label = parse_semester_kode(kode_raw)
        sem = sem_map.get(k)
        if not sem:
            sem = Semester(kode=k)
            db.session.add(sem)
            sem_map[k] = sem
        sem.tahun_ajaran = ta
        sem.nama_semester = nama_sem
        sem.label = label
        sem.sumber = "Dapodik"

    latest_kode = sorted(kodes)[-1]
    for s in sem_map.values():
        s.is_active = (s.kode == latest_kode)

    db.session.commit()
    return mode, sem_map[latest_kode]


def sync_all_dapodik(mode_override=None):
    """
    Sinkronisasi penuh dengan aturan:
    1. NPSN Guard: selama NPSN tidak berubah, lakukan update/insert + soft delete rekonsiliasi.
    2. Jika data tidak lagi muncul di Dapodik, tandai is_active=False (Soft Delete).
    3. Mencatat referensi Semester dari Dapodik & RiwayatRombelSiswa.
    """
    cfg = DapodikConfig.query.first()
    try:
        data = _load_dapodik_payload(mode_override=mode_override)
        stats = {
            "mode": data["mode"],
            "sekolah": 0,
            "rombel": {"inserted": 0, "updated": 0, "soft_deleted": 0},
            "gtk": {"inserted": 0, "updated": 0, "soft_deleted": 0},
            "pd": {"inserted": 0, "updated": 0, "soft_deleted": 0, "reactivated": 0},
        }

        # 1. NPSN Guard & Sinkronisasi Sekolah
        s_row = data["sekolah_row"]
        if isinstance(s_row, dict) and s_row.get("sekolah_id"):
            incoming_npsn = _clean_str(s_row.get("npsn"), 20)
            existing_sekolah = Sekolah.query.first()

            if existing_sekolah and existing_sekolah.npsn and incoming_npsn:
                if existing_sekolah.npsn != incoming_npsn:
                    raise ValueError(
                        f"NPSN berubah dari '{existing_sekolah.npsn}' menjadi '{incoming_npsn}'. "
                        "Sinkronisasi dibatalkan demi keamanan data. Gunakan fitur Reset Data jika ingin ganti sekolah/mode."
                    )

            sid = _clean_str(s_row["sekolah_id"], 36)
            sekolah = Sekolah.query.filter_by(dapodik_sekolah_id=sid).first()
            if not sekolah:
                sekolah = Sekolah(dapodik_sekolah_id=sid)
                db.session.add(sekolah)

            sekolah.nama = _clean_str(s_row.get("nama"), 150)
            sekolah.npsn = incoming_npsn
            sekolah.alamat_jalan = _clean_str(s_row.get("alamat_jalan"), 200)
            sekolah.kecamatan = _clean_str(s_row.get("kecamatan"), 100)
            sekolah.kabupaten_kota = _clean_str(s_row.get("kabupaten_kota"), 100)
            sekolah.provinsi = _clean_str(s_row.get("provinsi"), 100)
            sekolah.nomor_telepon = _clean_str(s_row.get("nomor_telepon"), 30)
            sekolah.email = _clean_str(s_row.get("email"), 100)
            sekolah.website = _clean_str(s_row.get("website"), 150)
            stats["sekolah"] = 1

        # 2. Sinkronisasi Rombongan Belajar (Upsert + Soft Delete)
        rombel_map = {r.dapodik_rombel_id: r for r in Rombel.query.all()}
        seen_rombel_ids = set()
        for r_row in data["rombel_rows"]:
            rid = _clean_str(r_row.get("rombongan_belajar_id"), 36)
            if not rid:
                continue
            seen_rombel_ids.add(rid)
            rombel = rombel_map.get(rid)
            if not rombel:
                rombel = Rombel(dapodik_rombel_id=rid)
                db.session.add(rombel)
                rombel_map[rid] = rombel
                stats["rombel"]["inserted"] += 1
            else:
                stats["rombel"]["updated"] += 1

            rombel.nama = _clean_str(r_row.get("nama"), 50)
            rombel.tingkat = _clean_str(r_row.get("tingkat_pendidikan_id_str"), 30)
            rombel.jurusan = _clean_str(r_row.get("jurusan_id_str"), 150)
            rombel.wali_kelas = _clean_str(r_row.get("ptk_id_str"), 150)
            rombel.ruang = _clean_str(r_row.get("id_ruang_str"), 100)
            rombel.semester_id = _clean_str(r_row.get("semester_id"), 10)
            rombel.jenis_rombel = _clean_str(r_row.get("jenis_rombel"), 10)
            rombel.jenis_rombel_str = _clean_str(r_row.get("jenis_rombel_str"), 50)
            rombel.is_active = True
            rombel.status_keaktifan = "Aktif"
            rombel.deleted_at = None

        if seen_rombel_ids:
            for rid, rombel in rombel_map.items():
                if rid not in seen_rombel_ids and rombel.is_active:
                    rombel.is_active = False
                    rombel.status_keaktifan = "Nonaktif / Arsip"
                    rombel.deleted_at = utc_now()
                    stats["rombel"]["soft_deleted"] += 1

        db.session.flush()

        # 3. Sinkronisasi GTK (Upsert + Soft Delete)
        gtk_map = {g.ptk_id: g for g in Gtk.query.all()}
        seen_gtk_ids = set()
        for g_row in data["gtk_rows"]:
            pid = _clean_str(g_row.get("ptk_id"), 36)
            if not pid:
                continue
            seen_gtk_ids.add(pid)
            gtk = gtk_map.get(pid)
            if not gtk:
                gtk = Gtk(ptk_id=pid)
                db.session.add(gtk)
                gtk_map[pid] = gtk
                stats["gtk"]["inserted"] += 1
            else:
                stats["gtk"]["updated"] += 1

            gtk.nama = _clean_str(g_row.get("nama"), 150)
            gtk.jenis_kelamin = _clean_str(g_row.get("jenis_kelamin"), 5)
            gtk.nip = _clean_str(g_row.get("nip"), 30)
            gtk.nuptk = _clean_str(g_row.get("nuptk"), 30)
            if hasattr(gtk, "nik"):
                gtk.nik = _clean_str(g_row.get("nik"), 30)
            gtk.jenis_ptk = _clean_str(g_row.get("jenis_ptk_id_str"), 50)
            gtk.jabatan = _clean_str(g_row.get("jabatan_ptk_id_str"), 100)
            gtk.status_kepegawaian = _clean_str(g_row.get("status_kepegawaian_id_str"), 50)
            gtk.is_active = True
            gtk.status_keaktifan = "Aktif"
            gtk.deleted_at = None

        if seen_gtk_ids:
            for pid, gtk in gtk_map.items():
                if pid not in seen_gtk_ids and gtk.is_active:
                    gtk.is_active = False
                    gtk.status_keaktifan = "Keluar / Mutasi"
                    gtk.deleted_at = utc_now()
                    stats["gtk"]["soft_deleted"] += 1

        # 4. Sinkronisasi Peserta Didik, Referensi Semester, & Riwayat Kelas
        sem_map = {s.kode: s for s in Semester.query.all()}
        riwayat_map = {
            (rw.siswa_id, rw.semester_kode): rw
            for rw in RiwayatRombelSiswa.query.all()
        }
        detected_sem_kodes = set()

        pd_map = {s.peserta_didik_id: s for s in PesertaDidik.query.all()}
        seen_pd_ids = set()
        for p_row in data["pd_rows"]:
            pd_id = _clean_str(p_row.get("peserta_didik_id"), 36)
            if not pd_id:
                continue
            seen_pd_ids.add(pd_id)
            siswa = pd_map.get(pd_id)
            if not siswa:
                siswa = PesertaDidik(peserta_didik_id=pd_id)
                db.session.add(siswa)
                pd_map[pd_id] = siswa
                stats["pd"]["inserted"] += 1
            else:
                if not siswa.is_active:
                    stats["pd"]["reactivated"] += 1
                stats["pd"]["updated"] += 1

            d_rombel_id = _clean_str(p_row.get("rombongan_belajar_id"), 36)
            matched_rombel = rombel_map.get(d_rombel_id)

            sem_kode = _clean_str(p_row.get("semester_id"), 10) or (
                matched_rombel.semester_id if matched_rombel and matched_rombel.semester_id else "20261"
            )
            detected_sem_kodes.add(sem_kode)

            if sem_kode not in sem_map:
                k, ta, nama_sem, label = parse_semester_kode(sem_kode)
                new_sem = Semester(
                    kode=k, tahun_ajaran=ta, nama_semester=nama_sem,
                    label=label, sumber="Dapodik", is_active=False
                )
                db.session.add(new_sem)
                sem_map[k] = new_sem
            else:
                sem_map[sem_kode].sumber = "Dapodik"

            siswa.nipd = _clean_str(p_row.get("nipd"), 30)
            siswa.nisn = _clean_str(p_row.get("nisn"), 30)
            siswa.nama = _clean_str(p_row.get("nama"), 150)
            siswa.jenis_kelamin = _clean_str(p_row.get("jenis_kelamin"), 5)
            siswa.dapodik_rombel_id = d_rombel_id
            siswa.nama_rombel = _clean_str(p_row.get("nama_rombel"), 50)
            siswa.rombel_id = matched_rombel.id if matched_rombel else None
            siswa.semester_id = sem_kode
            siswa.is_active = True
            siswa.status_keaktifan = "Aktif"
            siswa.deleted_at = None

        db.session.flush()

        # Catat riwayat kelas siswa per semester setelah siswa baru memperoleh ID
        for p_row in data["pd_rows"]:
            pd_id = _clean_str(p_row.get("peserta_didik_id"), 36)
            siswa = pd_map.get(pd_id)
            if not siswa or not siswa.nama_rombel:
                continue
            sem_kode = siswa.semester_id or "20261"
            rw = riwayat_map.get((siswa.id, sem_kode))
            matched_rombel = rombel_map.get(siswa.dapodik_rombel_id)
            if not rw:
                rw = RiwayatRombelSiswa(siswa_id=siswa.id, semester_kode=sem_kode)
                db.session.add(rw)
                riwayat_map[(siswa.id, sem_kode)] = rw
            rw.nama_rombel = siswa.nama_rombel
            rw.tingkat = matched_rombel.tingkat if matched_rombel else ""
            rw.jurusan = matched_rombel.jurusan if matched_rombel else ""

        # Selaraskan semester aktif ke semester terbaru dari Dapodik
        if detected_sem_kodes:
            latest_kode = sorted(detected_sem_kodes)[-1]
            if latest_kode in sem_map:
                for s in sem_map.values():
                    s.is_active = (s.kode == latest_kode)

        # Pengaman: hanya jalankan soft-delete jika Dapodik benar-benar mengembalikan data PD
        if seen_pd_ids:
            for pd_id, siswa in pd_map.items():
                if pd_id not in seen_pd_ids and siswa.is_active:
                    siswa.is_active = False
                    siswa.status_keaktifan = "Keluar / Tidak di Dapodik"
                    siswa.deleted_at = utc_now()
                    stats["pd"]["soft_deleted"] += 1

        if cfg:
            cfg.last_sync_at = utc_now()
            cfg.last_sync_status = (
                f"Sukses ({stats['mode'].upper()}): "
                f"PD +{stats['pd']['inserted']}/~{stats['pd']['updated']}/-{stats['pd']['soft_deleted']}, "
                f"GTK +{stats['gtk']['inserted']}/~{stats['gtk']['updated']}/-{stats['gtk']['soft_deleted']}"
            )

        db.session.commit()
        return stats
    except Exception as err:
        db.session.rollback()
        if cfg:
            cfg.last_sync_at = utc_now()
            cfg.last_sync_status = f"Gagal: {str(err)[:200]}"
            db.session.commit()
        raise