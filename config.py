# config.py
import os
import secrets
import json
from dotenv import load_dotenv, set_key

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

ENV_PATH = os.path.join(BASE_DIR, ".env")
if os.path.exists(ENV_PATH):
    load_dotenv(ENV_PATH)

APP_VERSION = os.environ.get("APP_VERSION", "2.0.0")
APP_COPYRIGHT = os.environ.get("APP_COPYRIGHT", "MONALISA — Rizki Nugroho Apriyanto")

# Konfigurasi Cek Update GitHub
GITHUB_REPO = os.environ.get("GITHUB_REPO", "rizkina/monalisa")
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")  # Isi jika repo di-set Private


def get_or_create_secret_key():
    """Mengambil SECRET_KEY dari ENV/.env, atau simpan permanen di instance/.secret_key."""
    key = os.environ.get("SECRET_KEY", "").strip()
    if key:
        return key

    secret_file = os.path.join(INSTANCE_DIR, ".secret_key")
    if os.path.exists(secret_file):
        with open(secret_file, "r", encoding="utf-8") as f:
            saved = f.read().strip()
            if saved:
                return saved

    new_key = secrets.token_hex(32)
    try:
        if os.path.exists(ENV_PATH):
            set_key(ENV_PATH, "SECRET_KEY", new_key)
        else:
            with open(secret_file, "w", encoding="utf-8") as f:
                f.write(new_key)
    except OSError:
        pass

    os.environ["SECRET_KEY"] = new_key
    return new_key

def _parse_ver_tuple(v_str):
    clean = str(v_str or "0.0.0").strip().lstrip("vV")
    nums = []
    for p in clean.split("."):
        d = "".join(ch for ch in p if ch.isdigit())
        nums.append(int(d) if d else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:3])


def get_local_app_version():
    version_file = os.path.join(BASE_DIR, "version.json")
    if os.path.exists(version_file):
        try:
            with open(version_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                items = [x for x in data if isinstance(x, dict) and x.get("version")]
                if items:
                    latest = max(items, key=lambda x: _parse_ver_tuple(x.get("version")))
                    return str(latest.get("version", "2.0.0")).strip()
            elif isinstance(data, dict) and data.get("version"):
                return str(data.get("version")).strip()
        except Exception:
            pass
    return os.environ.get("APP_VERSION", "2.0.0")

class Config:
    SECRET_KEY = get_or_create_secret_key()

    APP_VERSION = get_local_app_version()
    APP_COPYRIGHT = os.environ.get("APP_COPYRIGHT", "MONALISA — Rizki Nugroho Apriyanto")

    # Konfigurasi Cek Update GitHub
    GITHUB_REPO = os.environ.get("GITHUB_REPO", "rizkina/monalisa")
    GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")
    GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")  # Isi jika repo di-set Private

    _db_url = os.environ.get("DATABASE_URL", "").strip()
    if _db_url.startswith("postgres://"):
        _db_url = _db_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif _db_url.startswith("postgresql://"):
        _db_url = _db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    _default_sqlite = f"sqlite:///{os.path.join(INSTANCE_DIR, 'lab_tkj.db')}"
    SQLALCHEMY_DATABASE_URI = _db_url if _db_url else _default_sqlite

    # Keamanan Cookie Session (aktifkan USE_SECURE_COOKIE=1 jika sudah pakai HTTPS)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("USE_SECURE_COOKIE", "0") == "1"

    # Konfigurasi Web Service Dapodik
    DAPODIK_MODE = os.environ.get("DAPODIK_MODE", "mock")
    DAPODIK_URL = os.environ.get("DAPODIK_URL", "http://localhost:5774")
    DAPODIK_NPSN = os.environ.get("DAPODIK_NPSN", "")
    DAPODIK_TOKEN = os.environ.get("DAPODIK_TOKEN", "")