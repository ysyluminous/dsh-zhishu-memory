# 看门狗常驻循环（替代计划任务：本机注册计划任务需要管理员，用户暂不在场）
# 2026-11-25 技术副总
# 行为：每 60 秒调一次 watch-services.ps1 -Once；探测/判死/拉起/复核都在那个脚本里。
# 由启动项在登录时拉起，脱离 DSH 进程树。
$ErrorActionPreference = 'Continue'
$script = Join-Path $PSScriptRoot 'watch-services.ps1'
$logDir = Join-Path (Split-Path $PSScriptRoot -Parent) 'logs'
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
$loopLog = Join-Path $logDir ("watchdog-loop-" + (Get-Date -Format 'yyyyMMdd') + '.log')

Add-Content -Path $loopLog -Value ("[{0}] LOOP_START pid={1}" -f (Get-Date -Format 's'), $PID) -Encoding UTF8
while ($true) {
    try {
        & powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File $script -Once 2>&1 | Out-Null
    } catch {
        Add-Content -Path $loopLog -Value ("[{0}] LOOP_ERR {1}" -f (Get-Date -Format 's'), $_.Exception.Message) -Encoding UTF8
    }
    Start-Sleep -Seconds 60
}
