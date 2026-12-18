# 注册开机（登录）自启。两种方式，按权限自动选择：
#   1) 计划任务（需要管理员，能在无人登录时也跑）
#   2) 启动文件夹里的 .vbs 静默启动（普通账户即可，登录后运行）
# 本机实测：方式 1 因权限被拒，脚本会自动回落到方式 2。

$taskName = 'P1S-Plate-Hub'
$root     = 'E:\p1s-plate-hub'
$start    = Join-Path $root 'scripts\start.ps1'

if (-not (Test-Path -LiteralPath $start)) {
    Write-Host "找不到启动脚本：$start"
    exit 1
}

# ---------- 方式 1：计划任务 ----------
$tr = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$start`""
& schtasks.exe /delete /tn $taskName /f 2>$null | Out-Null
& schtasks.exe /create /tn $taskName /tr $tr /sc onlogon /rl LIMITED /f 2>$null | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "已创建计划任务：$taskName（登录后自动启动）"
    Write-Host "手动启动一次：schtasks /run /tn $taskName"
    exit 0
}

Write-Host "计划任务创建失败（当前进程不是管理员），改用启动文件夹方案。"

# ---------- 方式 2：启动文件夹 ----------
$startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
if (-not (Test-Path -LiteralPath $startup)) {
    Write-Host "找不到启动文件夹：$startup"
    exit 1
}

$vbsPath = Join-Path $startup 'p1s-plate-hub.vbs'
$vbs = @"
' one-plate · 一盘搞定 服务——登录后静默启动
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""$start""", 0, False
"@

[IO.File]::WriteAllText($vbsPath, $vbs, (New-Object Text.UTF8Encoding $false))
Write-Host "已写入启动项：$vbsPath"
Write-Host "下次登录会自动在后台启动服务；本次可先手动跑 scripts\start.ps1。"
