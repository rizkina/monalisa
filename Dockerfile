FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# === OPSIONAL POSTGRESQL (ENV) ===
# Tidak wajib diisi di Dockerfile jika sudah diatur lewat .env atau docker-compose.yml.
# Untuk keamanan produksi, lebih disarankan menaruh DATABASE_URL di file .env.
# ENV DATABASE_URL="postgresql+psycopg://tkj_user:tkj_pass@postgres:5432/netlab_tkj"

WORKDIR /app

# Paket sistem dasar & curl untuk healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# === OPSIONAL POSTGRESQL (PAKET SISTEM) ===
# Catatan: Saat ini requirements.txt memakai 'psycopg[binary]', jadi sebenarnya sudah
# langsung jalan tanpa instalasi paket tambahan di bawah.
# Namun, aktifkan (hapus tanda #) baris di bawah ini JIKA Anda:
# 1. Mengganti driver menjadi 'psycopg2' (non-binary) atau build dari source (butuh libpq-dev & gcc)
# 2. Membutuhkan perintah 'pg_isready' / 'pg_dump' di dalam container web untuk backup otomatis
#
# RUN apt-get update && apt-get install -y --no-install-recommends \
#     postgresql-client \
#     libpq-dev \
#     gcc \
#     && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

# Bersihkan line-ending CRLF Windows pada entrypoint & siapkan folder instance
RUN sed -i 's/\r$//' /app/docker-entrypoint.sh \
    && chmod +x /app/docker-entrypoint.sh \
    && mkdir -p /app/instance

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:5000/health || exit 1

ENTRYPOINT ["/app/docker-entrypoint.sh"]