#!/bin/sh
set -e

echo "[1/4] Membuat backup database sebelum update..."
docker exec netlab-tkj-web flask backup-db

echo "[2/4] Menarik kode terbaru dari GitHub..."
git pull --ff-only

echo "[3/4] Membangun ulang & menyalakan container..."
docker compose up -d --build

echo "[4/4] Membersihkan image Docker lama yang tidak terpakai..."
docker image prune -f

echo "Update MONALISA selesai!"