$ErrorActionPreference = "Stop"

Write-Host "[1/4] Membuat backup database sebelum update..."
docker exec netlab-tkj-web flask backup-db

Write-Host "[2/4] Menarik kode terbaru dari GitHub..."
git pull --ff-only

Write-Host "[3/4] Membangun ulang & menyalakan container..."
docker compose up -d --build

Write-Host "[4/4] Membersihkan image Docker lama..."
docker image prune -f

Write-Host "Update MONALISA selesai!" -ForegroundColor Green