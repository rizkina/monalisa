# run_prod.py
import os
from waitress import serve
from app import app, init_database

if __name__ == "__main__":
    init_database()
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", 5000))
    threads = int(os.environ.get("WAITRESS_THREADS", 8))
    print(f"Menjalankan NetLab TKJ (Production Waitress) di http://{host}:{port}")
    serve(app, host=host, port=port, threads=threads)