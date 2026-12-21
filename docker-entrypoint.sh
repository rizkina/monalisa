#!/bin/sh
set -e

echo "[Monalisa] Memastikan sertifikat HTTPS tersedia..."
python deploy/generate_cert.py

echo "[Monalisa] Memeriksa kesiapan koneksi database..."
python - << 'EOF'
import sys
import time
from sqlalchemy import text
from app import app, db

with app.app_context():
    for attempt in range(1, 21):
        try:
            db.session.execute(text("SELECT 1"))
            print(f"[NetLab TKJ] Database siap pada percobaan ke-{attempt}.")
            sys.exit(0)
        except Exception as err:
            print(f"[NetLab TKJ] Menunggu database ({attempt}/20): {err}")
            time.sleep(2)

print("[Monalisa] Gagal terhubung ke database setelah 40 detik.")
sys.exit(1)
EOF

echo "[Monalisa] Menjalankan init-db & migrasi otomatis..."
python -c "from app import init_database; init_database()"

echo "[Monalisa] Menyalakan Gunicorn..."
exec gunicorn \
    --bind 0.0.0.0:5000 \
    --workers "${GUNICORN_WORKERS:-2}" \
    --threads "${GUNICORN_THREADS:-4}" \
    --timeout 120 \
    --access-logfile - \
    --error-logfile - \
    app:app