# 多 AI 协作 · 宿主健康探针 + 授权后自动救援（2026-12-01 用户定）
#
# 为什么必须在宿主跑：app 容器不是 host 网络，容器里的 127.0.0.1 摸不到宿主的
# Strata(:18500) / Paseo daemon(:6767)。所以探针在宿主执行，结果经 x-review-token 上报面板。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\collab_probe.ps1          # 探测并上报；不健康时按名单自动恢复
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\collab_probe.ps1 -NoRescue # 只探测上报，绝不重启
#   powershell ... -JsonOnly   # 只打印将上报的 JSON（自检用）
#
# 鉴权：docker/.env 里的 MEM_REVIEW_TOKEN（与面板同一套脚本令牌，中间件放行）。
# 恢复动作：仅当 target=launch-swift-fast.ps1 被 /collab/rules/check 判 allow 才执行（默认 allow）。
param(
    [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$ApiBase  = 'http://127.0.0.1:41012',
    [switch]$NoRescue,
    [switch]$JsonOnly
)

$ErrorActionPreference = 'Stop'

function Read-DotEnvValue($name) {
    $f = Join-Path $RepoRoot 'docker\.env'
    if (-not (Test-Path $f)) { return '' }
    foreach ($line in Get-Content $f) {
        if ($line -match "^\s*$name\s*=\s*(.*)$") { return $matches[1].Trim().Trim('"').Trim("'") }
    }
    return ''
}

function Test-TcpPort($host_, $port, $timeoutMs = 2500) {
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $c.BeginConnect($host_, $port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($timeoutMs, $false)) { return @{ ok = $false; note = "tcp $port 超时" } }
        $c.EndConnect($iar)
        return @{ ok = $true; note = "tcp $port 通" }
    } catch {
        return @{ ok = $false; note = "tcp $port 失败: $($_.Exception.Message)" }
    } finally { $c.Close() }
}

function Get-HttpJson($url, $timeoutSec = 6) {
    try {
        $r = Invoke-RestMethod -Uri $url -TimeoutSec $timeoutSec -UseBasicParsing
        return @{ ok = $true; data = $r }
    } catch {
        return @{ ok = $false; data = $null; note = $_.Exception.Message }
    }
}

function Test-ProcessAlive($name) {
    try { return [bool](Get-Process -Name $name -ErrorAction SilentlyContinue) } catch { return $false }
}

# ── 1) 采集 ─────────────────────────────────────────────────────────────────
$strata = Get-HttpJson 'http://127.0.0.1:18500/health'
$strataOk = $false; $strataNote = 'Strata 不可达'
if ($strata.ok) {
    $s = $strata.data
    if ($s.status -eq 'ok' -and $s.loaded -eq $true) { $strataOk = $true; $strataNote = "Strata ok loaded=$($s.loaded) ctx=$($s.max_context)" }
    else { $strataNote = "Strata 异常 status=$($s.status) loaded=$($s.loaded)" }
} else { $strataNote = "Strata 不可达: $($strata.note)" }

$paseo = Test-TcpPort '127.0.0.1' 6767
$traeOk = Test-ProcessAlive 'Trae CN'
$wbOk = Test-ProcessAlive 'WorkBuddy'
$ocOk = Test-ProcessAlive 'opencode-cli'
$cpOk = Test-ProcessAlive 'catpaw-cli'

$rows = @(
    [ordered]@{ ai_id = 'paseo-pi'; ok = ($strataOk -and $paseo.ok); note = "$strataNote; Paseo $($paseo.note)" },
    [ordered]@{ ai_id = 'trae-cn';  ok = $traeOk; note = if ($traeOk) { '进程存活' } else { '进程不在' } },
    [ordered]@{ ai_id = 'workbuddy'; ok = $wbOk;  note = if ($wbOk)  { '进程存活' } else { '进程不在' } },
    [ordered]@{ ai_id = 'opencode'; ok = $ocOk;  note = if ($ocOk)  { '进程存活' } else { '进程不在' } },
    [ordered]@{ ai_id = 'catpaw';  ok = $cpOk;   note = if ($cpOk)   { 'catpaw-cli 进程存活' } else { '进程不在' } }
)

$payload = @{ rows = $rows } | ConvertTo-Json -Depth 6
Write-Output "== 探针结果 =="
$rows | ForEach-Object { Write-Output ("{0,-10} ok={1,-5} {2}" -f $_.ai_id, $_.ok, $_.note) }
if ($JsonOnly) { Write-Output $payload; exit 0 }

$token = Read-DotEnvValue 'MEM_REVIEW_TOKEN'
if (-not $token) { Write-Output '未读到 MEM_REVIEW_TOKEN（docker/.env），拒绝上报'; exit 2 }
$headers = @{ 'x-review-token' = $token; 'Content-Type' = 'application/json' }

function Post-Collab($path, $bodyObj) {
    if ($bodyObj -is [string]) { $raw = $bodyObj } else { $raw = ($bodyObj | ConvertTo-Json -Depth 6) }
    return Invoke-RestMethod -Method Post -Uri ($ApiBase + $path) -Headers $headers `
        -Body $raw -TimeoutSec 30 -UseBasicParsing
}

# ── 2) 上报（状态翻转时服务端会写 SOS/恢复事件并弹通知）──────────────────────
try { Write-Output ("上报: " + (Post-Collab '/console/api/collab/probe/report' $payload | ConvertTo-Json -Compress)) }
catch { Write-Output "上报失败: $($_.Exception.Message)"; exit 3 }

# ── 3) 不健康且允许自动恢复 → 跑 launch-swift-fast.ps1 ─────────────────────
if ($NoRescue) { Write-Output '已指定 -NoRescue，跳过恢复'; exit 0 }
$needRescue = -not ($strataOk -and $paseo.ok)
if (-not $needRescue) { Write-Output '本地依赖健康，无需恢复'; exit 0 }

$checkUrl = $ApiBase + '/console/api/collab/rules/check?scope=command&target=launch-swift-fast.ps1'
$check = Get-HttpJson $checkUrl
if (-not $check.ok) { Write-Output '授权查询失败，保守起见不恢复'; exit 4 }
$decision = $check.data.decision
Write-Output "授权判定 launch-swift-fast.ps1 => $decision"
if ($decision -ne 'allow') { Write-Output '名单未放行，转人工（不自动恢复）'; exit 5 }

$launcher = Join-Path $RepoRoot '..\Strata\Workspace\launch-swift-fast.ps1'
$launcher = [System.IO.Path]::GetFullPath($launcher)
if (-not (Test-Path $launcher)) { $launcher = 'C:\Users\<user>\Documents\Strata\Workspace\launch-swift-fast.ps1' }
Write-Output "开始恢复: $launcher （约 16 分钟）"
$sw = [System.Diagnostics.Stopwatch]::StartNew()
powershell -NoProfile -ExecutionPolicy Bypass -File $launcher
Write-Output ("恢复脚本结束，用时 {0:N1} 分钟" -f $sw.Elapsed.TotalMinutes)

# ── 4) 复探上报 ─────────────────────────────────────────────────────────────
$strata2 = Get-HttpJson 'http://127.0.0.1:18500/health' 12
$ok2 = $false
if ($strata2.ok -and $strata2.data.status -eq 'ok' -and $strata2.data.loaded -eq $true) { $ok2 = $true }
$rows2 = @([ordered]@{ ai_id = 'paseo-pi'; ok = $ok2; note = "rescue recheck strata ok=$ok2" })
try { Write-Output ("复探上报: " + (Post-Collab '/console/api/collab/probe/report' (@{ rows = $rows2 })) | ConvertTo-Json -Compress) }
catch { Write-Output "复探上报失败: $($_.Exception.Message)" }
exit 0
