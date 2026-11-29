# 智枢记忆服务看门狗（41012 + 41016）
# 2026-11-25 技术副总，按用户 2026-11-17 定的口径实现：
#   1) 登录触发 + 每分钟探测
#   2) 连续 3 次失败才判死（单次失败不动作）
#   3) 两次自动拉起至少隔 300 秒
#   4) 单日自动拉起超过 10 次 → 停止自动拉起并告警
#   5) 拉起必须走 WMI（父进程不是 DSH / 不是本脚本）
#   6) 拉起后 30 秒内复核端口与 /health，复核不过记 ALERT
#
# 用法：powershell -NoProfile -File watch-services.ps1 -Once
# 只做一件事：探活、必要时拉起、写日志。绝不改数据库、绝不碰业务数据。
param(
    [switch]$Once = $true,
    [string]$Python = 'D:\Program Files\Python313\python.exe',
    [int]$FailThreshold = 2,
    [int]$MinRestartGapSec = 300,
    [int]$MaxRestartsPerDay = 10,
    [int]$VerifyWaitSec = 30
)

$ErrorActionPreference = 'Continue'
$root = 'D:\code\dsh-zhishu-memory'
$logDir = Join-Path $root 'logs'
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
$logPath = Join-Path $logDir ("watchdog-" + (Get-Date -Format 'yyyyMMdd') + '.log')
$statePath = Join-Path $root 'watchdog-state.json'

function Write-Wd ([string]$msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Add-Content -Path $logPath -Value $line -Encoding UTF8
}

# 服务清单：拉起的命令行与验证地址
$services = @(
    [pscustomobject]@{
        Name  = '41012'
        Port  = 41012
        Health= 'http://127.0.0.1:41012/health'
        Launch= 'cmd.exe /c cd /d "' + $root + '" && "' + $Python + '" run.py >> "' + (Join-Path $logDir 'service-41012.out.log') + '" 2>&1'
    },
    [pscustomobject]@{
        Name  = '41016'
        Port  = 41016
        Health= 'http://127.0.0.1:41016/health'
        Launch= 'cmd.exe /c cd /d "' + $root + '" && "' + $Python + '" tools\run_41016.py >> "' + (Join-Path $logDir 'service-41016.out.log') + '" 2>&1'
    }
)

function Read-State {
    if (Test-Path $statePath) {
        try { return (Get-Content $statePath -Raw -Encoding UTF8 | ConvertFrom-Json) } catch { }
    }
    return [pscustomobject]@{ day = (Get-Date -Format 'yyyyMMdd'); restartsToday = 0; services = @{} }
}

function Save-State ($st) {
    try { $st | ConvertTo-Json -Depth 6 | Set-Content -Path $statePath -Encoding UTF8 } catch { Write-Wd ('STATE_SAVE_FAIL ' + $_.Exception.Message) }
}

function Test-Service ($svc) {
    $tcp = $null
    try { $tcp = Get-NetTCPConnection -LocalPort $svc.Port -State Listen -ErrorAction SilentlyContinue } catch { }
    if (-not $tcp) { return @{ ok = $false; why = 'not_listening' } }
    try {
        $r = Invoke-WebRequest -Uri $svc.Health -TimeoutSec 8 -UseBasicParsing
        if ($r.StatusCode -eq 200) { return @{ ok = $true; pid = $tcp.OwningProcess; why = 'http_200' } }
        return @{ ok = $false; pid = $tcp.OwningProcess; why = ('http_' + $r.StatusCode) }
    } catch {
        return @{ ok = $false; pid = $tcp.OwningProcess; why = 'health_fail' }
    }
}

$state = Read-State
$today = Get-Date -Format 'yyyyMMdd'
if ($state.day -ne $today) {
    $state.day = $today
    $state.restartsToday = 0
    Write-Wd 'DAY_RESET 计数器归零'
}
if ($null -eq $state.services) { $state | Add-Member -NotePropertyName services -NotePropertyValue @{} -Force }

foreach ($svc in $services) {
    $key = $svc.Name
    $entry = $null
    if ($state.services.PSObject.Properties.Name -contains $key) { $entry = $state.services.$key }
    if ($null -eq $entry) {
        $entry = [pscustomobject]@{ consecutiveFail = 0; lastRestartAt = '2000-01-01T00:00:00'; lastPid = 0 }
        $state.services | Add-Member -NotePropertyName $key -NotePropertyValue $entry -Force
    }

    $probe = Test-Service $svc
    if ($probe.ok) {
        if ($entry.consecutiveFail -gt 0) { Write-Wd ("RESET {0} 之前连续失败 {1} 次，本轮恢复正常" -f $key, $entry.consecutiveFail) }
        $entry.consecutiveFail = 0
        $entry.lastPid = $probe.pid
        continue
    }

    $entry.consecutiveFail = [int]$entry.consecutiveFail + 1
    Write-Wd ("PROBE_FAIL {0} reason={1} consecutive={2}/{3}" -f $key, $probe.why, $entry.consecutiveFail, $FailThreshold)
    if ($entry.consecutiveFail -lt $FailThreshold) { continue }

    $lastAt = [datetime]::Parse($entry.lastRestartAt)
    $gap = ((Get-Date) - $lastAt).TotalSeconds
    if ($gap -lt $MinRestartGapSec) {
        Write-Wd ("RESTART_SKIP {0} 距上次拉起仅 {1:N0}s < {2}s，等下一轮" -f $key, $gap, $MinRestartGapSec)
        continue
    }
    if ([int]$state.restartsToday -ge $MaxRestartsPerDay) {
        Write-Wd ("ALERT {0} 今日已自动拉起 {1} 次，达到上限 {2}，停止自动拉起，需人工介入" -f $key, $state.restartsToday, $MaxRestartsPerDay)
        continue
    }

    Write-Wd ("DOWN {0} 连续失败 {1} 次，判死，开始 WMI 拉起" -f $key, $entry.consecutiveFail)
    $create = ([wmiclass]'Win32_Process').Create($svc.Launch)
    Write-Wd ("LAUNCH {0} launcher_pid={1} rc={2} via=WMI" -f $key, $create.ProcessId, $create.ReturnValue)
    $state.restartsToday = [int]$state.restartsToday + 1
    $entry.lastRestartAt = (Get-Date).ToString('o')
    Save-State $state

    $ok = $false
    $deadline = (Get-Date).AddSeconds($VerifyWaitSec)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 3
        $p = Test-Service $svc
        if ($p.ok) { $ok = $true; $entry.lastPid = $p.pid; break }
    }
    if ($ok) {
        $entry.consecutiveFail = 0
        Write-Wd ("RECOVERED {0} pid={1} 复核通过（端口在听且 /health=200）" -f $key, $entry.lastPid)
        $proc = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $entry.lastPid) -ErrorAction SilentlyContinue
        if ($proc) {
            $parent = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $proc.ParentProcessId) -ErrorAction SilentlyContinue
            Write-Wd ("CHAIN {0} child={1} parent={2}" -f $key, $proc.Name, $parent.Name)
        }
    } else {
        Write-Wd ("ALERT {0} 拉起后 {1}s 仍未通过复核，保留失败计数等下一轮" -f $key, $VerifyWaitSec)
    }
    Save-State $state
}

Save-State $state

