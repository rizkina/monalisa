# run_prod.py
import os
import subprocess
import sys
import time

def start_worker():
    from waitress import serve
    from app import app, init_database

    init_database()
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", 5000))
    threads = int(os.environ.get("WAITRESS_THREADS", 8))
    print(f"[MONALISA] Menjalankan Production Waitress di http://{host}:{port}")
    serve(app, host=host, port=port, threads=threads)


def start_supervisor():
    env = os.environ.copy()
    env["MONALISA_SUPERVISED"] = "1"
    while True:
        proc = subprocess.run([sys.executable, __file__, "--worker"], env=env)
        if proc.returncode == 42:
            print("[MONALISA] Update terdeteksi. Memulai ulang aplikasi dengan versi terbaru...")
            time.sleep(1)
            continue
        break


if __name__ == "__main__":
    init_database()
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", 5000))
    threads = int(os.environ.get("WAITRESS_THREADS", 8))
    print(f"Menjalankan NetLab TKJ (Production Waitress) di http://{host}:{port}")
    serve(app, host=host, port=port, threads=threads)