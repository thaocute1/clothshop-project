$ErrorActionPreference = "Stop"

$SiteName = "clothshop.localhost"
$DbRootPassword = "admin"
$BackupFile = Join-Path $PSScriptRoot "db-backup\clothshop-demo.sql.gz"

# Đọc SITE_NAME và DB_ROOT_PASSWORD từ .env nếu có
$EnvFile = Join-Path $PSScriptRoot ".env"
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        if ($_ -match '^\s*SITE_NAME\s*=\s*(.+?)\s*$') { $SiteName = $matches[1].Trim('"').Trim("'") }
        if ($_ -match '^\s*DB_ROOT_PASSWORD\s*=\s*(.+?)\s*$') { $DbRootPassword = $matches[1].Trim('"').Trim("'") }
    }
}

if (-not (Test-Path $BackupFile)) {
    Write-Error "Không tìm thấy file backup: $BackupFile"
    exit 1
}

Write-Host ">>> [1/5] Đảm bảo Docker stack đang chạy..." -ForegroundColor Cyan
docker compose up -d
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ">>> [2/5] Copy file backup vào container backend..." -ForegroundColor Cyan
docker compose cp $BackupFile backend:/tmp/clothshop-demo.sql.gz
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ">>> [3/5] Restore database cho site $SiteName..." -ForegroundColor Cyan
docker compose exec -T backend bench --site $SiteName restore /tmp/clothshop-demo.sql.gz --db-root-password $DbRootPassword --force
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ">>> [4/5] Chạy migrate & xóa cache..." -ForegroundColor Cyan
docker compose exec -T backend bench --site $SiteName migrate
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
docker compose exec -T backend bench --site $SiteName clear-cache
docker compose exec -T backend bench --site $SiteName clear-website-cache
docker compose exec -T backend rm -f /tmp/clothshop-demo.sql.gz

Write-Host ">>> [5/5] Khởi động lại backend & workers..." -ForegroundColor Cyan
docker compose restart backend queue-short queue-long scheduler

Write-Host ""
Write-Host ">>> Hoàn tất! Đã nạp dữ liệu demo thành công." -ForegroundColor Green
Write-Host ">>> Mở trình duyệt tại: http://localhost:8080" -ForegroundColor Green
