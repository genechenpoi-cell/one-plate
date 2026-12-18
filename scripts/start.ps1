# 启动 one-plate 服务（前台运行，关掉窗口即停止）
# 用法：右键"使用 PowerShell 运行"，或在 PowerShell 里执行本文件

$root = 'E:\p1s-plate-hub'
$py   = Join-Path $root 'runtime\python312\python.exe'

if (-not (Test-Path -LiteralPath $py)) {
    Write-Host "找不到独立 Python：$py"
    exit 1
}

Set-Location -LiteralPath $root

# 打印一张启动信息卡
$code = '（未配置）'
$envFile = Join-Path $root '.env'
if (Test-Path -LiteralPath $envFile) {
    $line = Select-String -LiteralPath $envFile -Pattern '^PRINTER_ACCESS_CODE=(.+)$' -Encoding UTF8
    if ($line -and $line.Matches[0].Groups[1].Value.Trim()) { $code = '已配置' }
}
$ip = (Get-NetIPAddress -AddressFamily IPv4 |
       Where-Object { $_.IPAddress -like '192.168.*' } |
       Select-Object -First 1 -ExpandProperty IPAddress)

Write-Host ""
Write-Host "  one-plate · 一盘搞定  http://${ip}:8848"
Write-Host "  访问码：$code"
Write-Host "  打印机：config.yaml 里的 printer.host"
Write-Host "  停止服务：Ctrl + C"
Write-Host ""

& $py -m uvicorn app.main:app --host 0.0.0.0 --port 8848
