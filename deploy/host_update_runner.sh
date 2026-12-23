#!/bin/sh
set -e

REPO_DIR="/opt/monalisa"
TRIGGER_FILE="$REPO_DIR/instance/.update_request"
LOG_FILE="$REPO_DIR/instance/.update_last_log"

# Hapus trigger lebih dulu agar tidak terjadi loop update
rm -f "$TRIGGER_FILE"

{
    echo "=== Update MONALISA: $(date '+%Y-%m-%d %H:%M:%S') ==="
    cd "$REPO_DIR"
    git -c safe.directory="$REPO_DIR" pull --ff-only
    docker compose up -d --build
    docker image prune -f
    echo "=== Status: SELESAI SUKSES ==="
} > "$LOG_FILE" 2>&1 || {
    echo "=== Status: GAGAL (Cek log di atas) ===" >> "$LOG_FILE"
    exit 1
}