# update_manager.py
# Modul pengecekan versi GitHub (support repo public/private),
# deteksi Docker vs Konvensional, dan auto-update konvensional dengan auto-backup.

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import requests
from flask import current_app

from backup_manager import create_backup
from datetime import datetime, timezone
from config import BASE_DIR, INSTANCE_DIR

UPDATE_TRIGGER_FILE = os.path.join(INSTANCE_DIR, ".update_request")
UPDATE_LOG_FILE = os.path.join(INSTANCE_DIR, ".update_last_log")

def is_running_in_docker():
    return os.path.exists("/.dockerenv") or os.environ.get("RUNNING_IN_DOCKER") == "1"


def parse_semver(version_str):
    """Mengubah 'v2.1.0' menjadi tuple (2, 1, 0) untuk perbandingan versi akurat."""
    clean = (version_str or "0.0.0").strip().lstrip("vV")
    parts = []
    for p in clean.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _extract_latest_release(raw_data):
    """Mendukung format version.json baik berupa list riwayat rilis maupun dict tunggal."""
    if isinstance(raw_data, list):
        items = [item for item in raw_data if isinstance(item, dict) and item.get("version")]
        if not items:
            return {}
        return max(items, key=lambda x: parse_semver(str(x.get("version"))))
    if isinstance(raw_data, dict):
        return raw_data
    return {}


def get_local_version_info():
    version_path = os.path.join(BASE_DIR, "version.json")
    if os.path.exists(version_path):
        try:
            with open(version_path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
            latest = _extract_latest_release(raw_data)
            if latest:
                return {
                    "version": str(latest.get("version", current_app.config.get("APP_VERSION", "2.0.0"))).strip(),
                    "released_at": latest.get("released_at", "-"),
                    "changelog": latest.get("changelog", []),
                }
        except Exception:
            pass
    return {
        "version": current_app.config.get("APP_VERSION", "2.0.0"),
        "released_at": "-",
        "changelog": [],
    }


def get_environment_info():
    in_docker = is_running_in_docker()
    has_git_dir = os.path.isdir(os.path.join(BASE_DIR, ".git"))
    has_git_cmd = shutil.which("git") is not None
    can_auto_update = (not in_docker) and has_git_dir and has_git_cmd

    return {
        "in_docker": in_docker,
        "has_git_dir": has_git_dir,
        "has_git_cmd": has_git_cmd,
        "can_auto_update": can_auto_update,
        "github_repo": current_app.config.get("GITHUB_REPO", "rizkina/monalisa"),
        "github_branch": current_app.config.get("GITHUB_BRANCH", "main"),
    }


def check_for_updates():
    """Mengambil version.json terbaru dari GitHub dan membandingkan dengan versi terpasang."""
    local_info = get_local_version_info()
    repo = current_app.config.get("GITHUB_REPO", "rizkina/monalisa").strip()
    branch = current_app.config.get("GITHUB_BRANCH", "main").strip()
    token = current_app.config.get("GITHUB_TOKEN", "").strip()

    try:
        if token:
            url = f"https://api.github.com/repos/{repo}/contents/version.json"
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github.raw+json",
            }
            resp = requests.get(url, params={"ref": branch}, headers=headers, timeout=6)
        else:
            url = f"https://raw.githubusercontent.com/{repo}/{branch}/version.json"
            resp = requests.get(url, timeout=6)

        if resp.status_code == 404:
            return {
                "ok": False,
                "error": f"File version.json belum ditemukan di GitHub ({repo} branch {branch}).",
                "local": local_info,
            }
        resp.raise_for_status()
        remote_raw = resp.json()
        remote_latest = _extract_latest_release(remote_raw)
        if not remote_latest:
            return {
                "ok": False,
                "error": "Format version.json di GitHub tidak valid atau kosong.",
                "local": local_info,
            }

        remote_ver = str(remote_latest.get("version", "0.0.0")).strip()
        has_update = parse_semver(remote_ver) > parse_semver(local_info["version"])

        return {
            "ok": True,
            "has_update": has_update,
            "local": local_info,
            "remote": {
                "version": remote_ver,
                "released_at": remote_latest.get("released_at", "-"),
                "changelog": remote_latest.get("changelog", []),
            },
        }
    except requests.exceptions.RequestException as err:
        return {
            "ok": False,
            "error": f"Gagal menghubungi GitHub: {str(err)[:150]}",
            "local": local_info,
        }
    except Exception as err:
        return {
            "ok": False,
            "error": f"Kesalahan membaca data update: {str(err)[:150]}",
            "local": local_info,
        }
def _schedule_process_reload():
    """Memuat ulang worker setelah HTTP response selesai dikirim ke browser."""
    def _reload():
        if os.environ.get("MONALISA_SUPERVISED") == "1":
            # Kode keluar 42 dibaca oleh supervisor di run_prod.py untuk restart otomatis
            os._exit(42)
        elif os.name != "nt" and hasattr(signal, "SIGHUP"):
            try:
                # Reload workers Gunicorn secara halus di Linux/systemd
                os.kill(os.getppid(), signal.SIGHUP)
            except OSError:
                pass

    timer = threading.Timer(1.2, _reload)
    timer.daemon = True
    timer.start()


def perform_conventional_update(init_db_fn):
    """
    Menjalankan update aman untuk instalasi konvensional:
    1. Validasi bukan Docker & working tree bersih
    2. Backup database otomatis (.json.gz)
    3. git pull --ff-only
    4. pip install -r requirements.txt
    5. init_database() (migrasi kolom/index baru)
    6. Reload worker otomatis jika dijalankan via run_prod.py atau Gunicorn
    """
    env_info = get_environment_info()
    if env_info["in_docker"]:
        raise RuntimeError("Update langsung dinonaktifkan di dalam container Docker. Gunakan script deploy/update.sh atau update.ps1 di host.")
    if not env_info["has_git_dir"] or not env_info["has_git_cmd"]:
        raise RuntimeError("Folder .git atau perintah git tidak tersedia di server ini.")

    branch = env_info["github_branch"]

    # 1. Pastikan tidak ada modifikasi kode lokal yang berpotensi bentrok saat pull
    st = subprocess.run(["git", "status", "--porcelain"], cwd=BASE_DIR, capture_output=True, text=True, timeout=15)
    if st.returncode != 0:
        raise RuntimeError(f"Gagal memeriksa status git: {st.stderr.strip()}")
    if st.stdout.strip():
        raise RuntimeError(
            "Ada perubahan file lokal yang belum di-commit. Harap rapikan terlebih dahulu agar update aman."
        )

    # 2. Backup database otomatis sebelum update
    backup_fname, _ = create_backup()

    # 3. Tarik kode terbaru dari GitHub
    pull = subprocess.run(
        ["git", "pull", "--ff-only", "origin", branch],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if pull.returncode != 0:
        raise RuntimeError(f"git pull gagal: {pull.stderr.strip() or pull.stdout.strip()}")

    # 4. Sinkronkan dependensi Python jika ada paket baru
    pip_res = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", "requirements.txt"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if pip_res.returncode != 0:
        raise RuntimeError(f"pip install gagal: {pip_res.stderr.strip()[:200]}")

    # 5. Migrasi skema/index database baru jika ada
    init_db_fn()

    # 6. Reload worker otomatis jika didukung
    auto_reloaded = False
    if os.environ.get("MONALISA_SUPERVISED") == "1" or (os.name != "nt" and "gunicorn" in os.environ.get("SERVER_SOFTWARE", "").lower()):
        _schedule_process_reload()
        auto_reloaded = True

    return {
        "backup_file": backup_fname,
        "git_output": pull.stdout.strip() or "Already up to date.",
        "auto_reloaded": auto_reloaded,
    }

def request_docker_update(requested_by="admin", target_version=""):
    """Membuat backup otomatis lalu menulis file trigger update untuk Host Watcher."""
    backup_fname, _ = create_backup()
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    payload = {
        "requested_by": requested_by,
        "target_version": target_version,
        "backup_file": backup_fname,
        "requested_at": datetime.now(timezone.utc).isoformat(),
    }
    with open(UPDATE_TRIGGER_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    return backup_fname


def get_docker_update_status():
    """Membaca apakah ada update yang sedang antre dan log hasil update host terakhir."""
    pending = os.path.exists(UPDATE_TRIGGER_FILE)
    last_log = ""
    if os.path.exists(UPDATE_LOG_FILE):
        try:
            with open(UPDATE_LOG_FILE, "r", encoding="utf-8") as f:
                last_log = f.read().strip()
        except OSError:
            pass
    return {"pending": pending, "last_log": last_log}