$RepoDir = Split-Path -Parent $PSScriptRoot
$TriggerFile = Join-Path $RepoDir "instance\.update_request"
$LogFile = Join-Path $RepoDir "instance\.update_last_log"

Write-Host "[MONALISA Updater] Memantau $TriggerFile ..." -ForegroundColor Cyan

while ($true) {
    if (Test-Path $TriggerFile) {
        Remove-Item $TriggerFile -Force
        $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        "=== Update MONALISA: $ts ===" | Out-File -FilePath $LogFile -Encoding utf8
        try {
            Push-Location $RepoDir
            git pull --ff-only *>> $LogFile
            docker compose up -d --build *>> $LogFile
            docker image prune -f *>> $LogFile
            "=== Status: SELESAI SUKSES ===" | Out-File -FilePath $LogFile -Append -Encoding utf8
        } catch {
            "=== Status: GAGAL: $_ ===" | Out-File -FilePath $LogFile -Append -Encoding utf8
        } finally {
            Pop-Location
        }
    }
    Start-Sleep -Seconds 5
}