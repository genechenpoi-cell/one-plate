# 放行 8848 端口（需要管理员 PowerShell）
# 不给权限时，手机访问 http://<电脑IP>:8848 会连接超时。

$rule = 'P1S-Plate-Hub-8848'

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
        ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "需要管理员权限执行：右键 PowerShell → 以管理员身份运行，再执行本文件。"
    exit 1
}

if (Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue) {
    Write-Host "规则已存在：$rule"
} else {
    New-NetFirewallRule -DisplayName $rule -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort 8848 -Profile Private | Out-Null
    Write-Host "已添加规则：$rule（仅专用网络）"
}
