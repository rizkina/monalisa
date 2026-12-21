# backup_manager.py
# Catatan CS50 AI Policy: Modul backup & restore lintas DBMS (SQLite, MariaDB, PostgreSQL)
# dengan urutan dependensi foreign key, kompresi gzip, retensi otomatis, dan reset sequence PostgreSQL
# dirancang bersama AI.

import gzip
import json
import os
from datetime import date, datetime, timezone
from sqlalchemy import text
from werkzeug.utils import secure_filename

from config import INSTANCE_DIR
from models import db

BACKUP_DIR = os.path.join(INSTANCE_DIR, "backups")
BACKUP_FORMAT = "netlab-tkj-backup-v1"


def ensure_backup_dir():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    return BACKUP_DIR


def _serialize_value(val):
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, date):
        return val.isoformat()
    return val


def _deserialize_value(col, val):
    if val is None:
        return None
    if isinstance(col.type, db.DateTime):
        if isinstance(val, str):
            return datetime.fromisoformat(val)
    elif isinstance(col.type, db.Date):
        if isinstance(val, str):
            return date.fromisoformat(val[:10])
    elif isinstance(col.type, db.Boolean):
        return bool(val)
    return val


def create_backup(retention=14):
    """Membuat file backup terkompresi (.json.gz) seluruh tabel di database aktif."""
    ensure_backup_dir()
    now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    dialect = db.engine.dialect.name
    filename = f"netlab_backup_{dialect}_{now_str}.json.gz"
    filepath = os.path.join(BACKUP_DIR, filename)

    tables_data = {}
    total_rows = 0

    for table in db.metadata.sorted_tables:
        rows = db.session.execute(table.select()).mappings().all()
        serialized_rows = [
            {col: _serialize_value(val) for col, val in row.items()}
            for row in rows
        ]
        tables_data[table.name] = serialized_rows
        total_rows += len(serialized_rows)

    payload = {
        "format": BACKUP_FORMAT,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dialect": dialect,
        "total_rows": total_rows,
        "tables": tables_data,
    }

    with gzip.open(filepath, "wt", encoding="utf-8") as gz:
        json.dump(payload, gz, ensure_ascii=False)

    # Hapus backup lama jika melebihi batas retensi
    prune_old_backups(keep=retention)
    return filename, total_rows


def prune_old_backups(keep=14):
    """Menyimpan N file backup terbaru dan menghapus yang paling lama."""
    if keep <= 0:
        return
    files = list_backups()
    for item in files[keep:]:
        try:
            os.remove(item["path"])
        except OSError:
            pass


def list_backups():
    """Mengembalikan daftar file backup (.json.gz) terurut dari yang paling baru."""
    ensure_backup_dir()
    items = []
    for fname in os.listdir(BACKUP_DIR):
        if not fname.endswith(".json.gz"):
            continue
        fpath = os.path.join(BACKUP_DIR, fname)
        if not os.path.isfile(fpath):
            continue
        stat = os.stat(fpath)
        items.append({
            "filename": fname,
            "path": fpath,
            "size_kb": round(stat.st_size / 1024, 1),
            "modified_at": datetime.fromtimestamp(stat.st_mtime),
        })
    items.sort(key=lambda x: x["modified_at"], reverse=True)
    return items


def resolve_backup_path(raw_filename):
    """Validasi path aman untuk mencegah Path Traversal saat download/hapus/restore."""
    safe_name = secure_filename(raw_filename or "")
    if not safe_name.endswith(".json.gz"):
        raise ValueError("Nama file backup tidak valid (harus .json.gz).")
    full_path = os.path.abspath(os.path.join(BACKUP_DIR, safe_name))
    if not full_path.startswith(os.path.abspath(BACKUP_DIR) + os.sep):
        raise ValueError("Akses file ditolak.")
    if not os.path.exists(full_path):
        raise FileNotFoundError(f"File backup '{safe_name}' tidak ditemukan.")
    return full_path


def restore_backup_payload(payload):
    """Memulihkan seluruh data dari payload JSON ke database aktif secara atomik."""
    if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT:
        raise ValueError("Format file tidak dikenali sebagai backup NetLab TKJ yang valid.")

    tables_data = payload.get("tables")
    if not isinstance(tables_data, dict):
        raise ValueError("Struktur tabel di dalam file backup rusak.")

    total_restored = 0
    try:
        # 1. Hapus data lama dengan urutan terbalik (tabel anak dulu baru induk)
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(table.delete())

        # 2. Masukkan data baru sesuai urutan dependensi (induk dulu baru anak)
        for table in db.metadata.sorted_tables:
            raw_rows = tables_data.get(table.name, [])
            if not raw_rows:
                continue
            col_map = {col.name: col for col in table.columns}
            clean_rows = []
            for r in raw_rows:
                item = {}
                for k, v in r.items():
                    if k in col_map:
                        item[k] = _deserialize_value(col_map[k], v)
                if item:
                    clean_rows.append(item)

            if clean_rows:
                db.session.execute(table.insert(), clean_rows)
                total_restored += len(clean_rows)

        db.session.commit()

        # 3. Khusus PostgreSQL: sinkronkan ulang sequence AUTO INCREMENT / SERIAL
        if db.engine.dialect.name == "postgresql":
            for table in db.metadata.sorted_tables:
                if "id" in table.columns:
                    db.session.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {table.name}), 1), true)"
                        )
                    )
            db.session.commit()

        return total_restored
    except Exception:
        db.session.rollback()
        raise


def restore_from_file(filepath):
    with gzip.open(filepath, "rt", encoding="utf-8") as gz:
        payload = json.load(gz)
    return restore_backup_payload(payload)


def restore_from_stream(file_storage):
    with gzip.GzipFile(fileobj=file_storage.stream, mode="rb") as gz:
        payload = json.loads(gz.read().decode("utf-8"))
    return restore_backup_payload(payload)

def reset_database_data(scope="transaksi"):
    """
    Mengosongkan data database dengan aman:
    1. Selalu membuat backup darurat (.json.gz) sebelum menghapus.
    2. Menghapus berurutan dari tabel anak ke induk agar aman di SQLite, MariaDB, dan PostgreSQL.
    scope:
      - 'transaksi': hapus peminjaman, perbaikan, barang, tamu (data Dapodik tetap utuh)
      - 'semua': hapus semua data operasional kecuali tabel 'users' dan 'dapodik_config'
    """
    backup_fname, _ = create_backup()

    if scope == "transaksi":
        target_tables = {"peminjaman", "perbaikan", "barang", "tamu"}
    elif scope == "semua":
        # Pertahankan tabel 'users' dan 'dapodik_config' agar admin tidak terkunci & setting IP tetap ada
        keep_tables = {"users", "dapodik_config"}
        target_tables = {t.name for t in db.metadata.sorted_tables if t.name not in keep_tables}
    else:
        raise ValueError("Pilihan mode reset tidak valid.")

    try:
        for table in reversed(db.metadata.sorted_tables):
            if table.name in target_tables:
                db.session.execute(table.delete())

        db.session.commit()

        # Reset sequence ID PostgreSQL kembali ke 1 untuk tabel yang dikosongkan
        if db.engine.dialect.name == "postgresql":
            for table in db.metadata.sorted_tables:
                if table.name in target_tables and "id" in table.columns:
                    db.session.execute(
                        text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), 1, false)")
                    )
            db.session.commit()

        return backup_fname
    except Exception:
        db.session.rollback()
        raise