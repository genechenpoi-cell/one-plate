# 快速开始：按顺序跑验证

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$py = Join-Path $root 'runtime\python312\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

Write-Host "使用解释器: $py" -ForegroundColor Cyan
& $py -c "import sys; print('Python', sys.version.split()[0])"

Push-Location (Join-Path $root 'scripts\verify')
try {
    Write-Host "`n[V1-a] 生成双对象 3MF" -ForegroundColor Yellow
    & $py v1_make_3mf_and_slice.py

    Write-Host "`n[V1-b] 切片（需 OrcaSlicer + profiles）" -ForegroundColor Yellow
    & $py v1_make_3mf_and_slice.py --slice

    Write-Host "`n[V2] FTPS 连接与列目录（需 .env 里的 PRINTER_ACCESS_CODE）" -ForegroundColor Yellow
    & $py v2_ftps_upload.py --dry-run

    Write-Host "`n[V4] MakerWorld 页面探测（需链接）" -ForegroundColor Yellow
    Write-Host "  python v4_makerworld_download.py --url <模型链接>"
}
finally {
    Pop-Location
}

Write-Host "`nV3 是手动步骤，见 v3_handy_check.md" -ForegroundColor Cyan
