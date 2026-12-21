# config.py
# Catatan CS50 AI Policy: Mekanisme auto-generate SECRET_KEY persisten dibuat bersama AI
# menggunakan modul secrets (CSPRNG) dan python-dotenv.
# config.py
# CS50 AI Policy Note: A mechanism for automatically generating a persistent SECRET_KEY is implemented alongside the AI
# using the secrets module (CSPRNG) and python-dotenv.

import os
import secrets
from dotenv import load_dotenv, set_key

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")

load_dotenv(ENV_PATH)


def get_or_create_secret_key():
    """Mengambil SECRET_KEY dari environment/.env; jika kosong, generate otomatis lalu simpan."""
    key = os.environ.get("SECRET_KEY", "").strip()
    if key:
        return key

    # Generate 256-bit random hex string (64 karakter aman)
    new_key = secrets.token_hex(32)

    try:
        # Buat file .env jika belum ada (misal saat baru clone dari GitHub)
        if not os.path.exists(ENV_PATH):
            with open(ENV_PATH, "w", encoding="utf-8") as f:
                f.write("")
        # Simpan key baru ke dalam file .env agar permanen
        set_key(ENV_PATH, "SECRET_KEY", new_key)
    except OSError:
        # Fallback jika folder bersifat read-only
        pass

    os.environ["SECRET_KEY"] = new_key
    return new_key


class Config:
    SECRET_KEY = get_or_create_secret_key()

    # Jika DATABASE_URL tidak diatur atau kosong di .env, otomatis pakai SQLite lokal
    _db_url = os.environ.get("DATABASE_URL", "").strip()
    SQLALCHEMY_DATABASE_URI = _db_url if _db_url else f"sqlite:///{os.path.join(BASE_DIR, 'lab_tkj.db')}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Konfigurasi Web Service Dapodik
    DAPODIK_MODE = os.environ.get("DAPODIK_MODE", "mock")  # 'mock' atau 'live'
    DAPODIK_URL = os.environ.get("DAPODIK_URL", "http://localhost:5774")
    DAPODIK_NPSN = os.environ.get("DAPODIK_NPSN", "")
    DAPODIK_TOKEN = os.environ.get("DAPODIK_TOKEN", "")