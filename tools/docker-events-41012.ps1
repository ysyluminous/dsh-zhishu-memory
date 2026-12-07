# ⚠ DEPRECATED（2026-12-07 老大定）：采集器只允许一个实现，已切回 tools/collector_41012.py。
# 本文件保留仅供对照，不再运行；多实现并行视为事故（runbook §19）。
#
# docker-events-41012.ps1  (v4)
# 每 5 分钟把容器「状态变化」追加到 logs/docker-events-41012.jsonl。
#
# 为什么从 docker events 改成状态轮询（2026-11-27 两次翻车之后）：
#   1) `docker events --since/--until` 对不带时区的时间按**本地时**解释，我传 UTC 时窗口整体差 8 小时，
#      一直是 0 事件、看起来像"没重启过"；
#   2) 改用带 +08:00 的时间后，Docker Desktop 上 `docker events` 常常不按 --until 退出，
#      脚本会把轮询卡死（实测一次查询卡住 120 秒以上）。
#   状态轮询不依赖事件流：读 StartedAt / RestartCount / Health，变了就记一行，永不卡。
#
# v4（2026-11-27 批的新机制）：每轮加一次「代码漂移」检查——
#   比「容器里跑着的代码指纹 app.boot.code_fingerprint()」与「git HEAD 同一算法指纹」，
#   不等就写一条 code-drift（带差异文件列表），恢复一致再写一条 code-drift-cleared。
#   这样「跑着的代码 ≠ 已提交代码」从今天起自动可见，不靠人发现。
#   实现体在 tools/check_code_drift.py（判据是 HEAD，不是工作树）；本脚本只负责调度与落盘。
#
# 记录什么：StartedAt（容器起服时刻）、RestartCount（Docker 重启次数）、Health（健康状态）、
#           code（same|drift|unknown）。与应用自写的 lifecycle（form=container / code_sha）同一时间轴。
# 约束：用户级进程，不注册服务、不需要管理员；上次状态存 logs/.container-state.json。

param([int]$IntervalSeconds = 300)

$ErrorActionPreference = 'Continue'

$mutex = New-Object System.Threading.Mutex($false, 'Local\zhishu-docker-events-41012')
if (-not $mutex.WaitOne(0)) {
    Write-Output "[docker-events] already running, exit"
    exit 0
}

$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$log = Join-Path $repo 'logs\docker-events-41012.jsonl'
$stateFile = Join-Path $repo 'logs\.container-state.json'
$driftStateFile = Join-Path $repo 'logs\.code-drift-state.json'
$driftTool = Join-Path $repo 'tools\check_code_drift.py'
$lifecycle = Join-Path $repo 'logs\lifecycle-41012.jsonl'
# 2026-12-07：台账落 data/audit/ops/（不在容器挂载点、不在公开仓库，本地私有 git 跟踪）
$restartsLog = Join-Path $repo 'data\audit\ops\restarts.log'
$p1Log = Join-Path $repo 'logs\p1-events.jsonl'
$script:ledgerMissingLogged = $false

# 2026-12-07 定：台账文件缺失本身 = P1，不许变成「今日 0 次未登记」。
function Add-P1Event([string]$kind, [string]$detail) {
    try {
        $line = [ordered]@{
            ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss'); level = 'P1';
            kind = $kind; client = 'collector'; detail = $detail
        } | ConvertTo-Json -Compress
        [IO.File]::AppendAllText($p1Log, $line + "`n", [Text.UTF8Encoding]::new($false))
    } catch { }
}
$python = $null
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pyCmd) { $python = $pyCmd.Source }
$containers = @('zhishu-mem-app', 'zhishu-mem-pg', 'zhishu-mem-panel', 'zhishu-qdrant')

function Append-Line($obj) {
    [IO.File]::AppendAllText($log, ((ConvertTo-Json -Compress -Depth 6 -InputObject $obj) + "`n"),
        [Text.UTF8Encoding]::new($false))
}

# ── 未登记重启检测（2026-11-30 定：用机制代替自觉）───────────────
# 读 lifecycle-41012.jsonl 里每一行 start，去 logs/restarts.log 找同一时刻的登记；
# 找不到就写一条 unregistered-restart，并在之后每个心跳里重复，直到有人补登记。
# 为什么：11-26 19:27、11-27 三次、11-28 两次、11-29 十二次，两天零登记，人盯不住。
function Get-RegisteredStamps {
    $set = @{}
    if (-not (Test-Path $restartsLog)) {
        if (-not $script:ledgerMissingLogged) {
            $script:ledgerMissingLogged = $true
            Add-P1Event 'restarts_ledger_missing' 'data/audit/ops/restarts.log 不存在：重启台账失明，未登记数不可信（≠0）'
        }
        return $set
    }
    $script:ledgerMissingLogged = $false
    foreach ($line in [IO.File]::ReadAllLines($restartsLog, [Text.Encoding]::UTF8)) {
        if ($line -match '^\s*(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})') {
            $set[($matches[1] + ' ' + $matches[2])] = $true
        }
    }
    return $set
}

function Get-UnregisteredStarts([int]$Tail = 80, [int]$ToleranceSeconds = 180) {
    $out = @()
    if (-not (Test-Path $lifecycle)) { return $out }
    $registered = Get-RegisteredStamps
    $lines = [IO.File]::ReadAllLines($lifecycle, [Text.Encoding]::UTF8)
    $start = [Math]::Max(0, $lines.Count - $Tail)
    for ($i = $start; $i -lt $lines.Count; $i++) {
        $ln = $lines[$i]
        if (-not $ln -or $ln -notmatch '"event":\s*"start"') { continue }
        try { $rec = $ln | ConvertFrom-Json } catch { continue }
        $at = [string]$rec.at
        if (-not $at -or -not ($at -match '^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})')) { continue }
        $stamp = $matches[1] + ' ' + $matches[2] + ':' + $matches[3] + ':' + $matches[4]
        $dt = [datetime]::ParseExact($stamp, 'yyyy-MM-dd HH:mm:ss', $null)
        $hit = $false
        foreach ($k in $registered.Keys) {
            $kd = [datetime]::ParseExact($k, 'yyyy-MM-dd HH:mm:ss', $null)
            if ([Math]::Abs(($kd - $dt).TotalSeconds) -le $ToleranceSeconds) { $hit = $true; break }
        }
        if (-not $hit) {
            $out += [ordered]@{
                at = $at; code_sha = [string]$rec.code_sha; container = [string]$rec.container
                image = [string]$rec.image; form = [string]$rec.form
                minutes_since = [int][Math]::Round(((Get-Date) - $dt).TotalMinutes)
            }
        }
    }
    return $out
}

function Get-State($name) {
    $raw = & docker inspect $name --format '{{.State.StartedAt}}|{{.RestartCount}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}|{{.Config.Image}}' 2>$null
    if (-not $raw) { return $null }
    $parts = $raw -split '\|'
    return [ordered]@{
        container = $name
        started   = $parts[0]
        restarts  = $parts[1]
        health    = $parts[2]
        image     = $parts[3]
    }
}

function Get-Drift {
    # 返回 @{ status; container_sha; git_sha; head; diff_files } ；查不动就 status=unknown。
    $res = [ordered]@{ status = 'unknown'; container_sha = ''; git_sha = ''; head = ''; diff_files = @(); error = 'python 或脚本缺失' }
    if (-not $python -or -not (Test-Path $driftTool)) { return $res }
    try {
        $raw = & $python $driftTool 2>$null
        $last = $raw | Select-Object -Last 1
        if (-not $last) { $res.error = '无输出'; return $res }
        $j = $last | ConvertFrom-Json
        $res.status = [string]$j.status
        $res.container_sha = [string]$j.container_sha
        $res.git_sha = [string]$j.git_sha
        $res.head = [string]$j.head
        $res.error = [string]$j.error
        if ($j.diff_files) { $res.diff_files = @($j.diff_files) }
        return $res
    } catch {
        $res.error = [string]$_.Exception.Message
        return $res
    }
}

$last = @{}
if (Test-Path $stateFile) {
    try {
        $saved = Get-Content $stateFile -Raw | ConvertFrom-Json
        foreach ($p in $saved.PSObject.Properties) { $last[$p.Name] = $p.Value }
    } catch { $last = @{} }
}

$prevDrift = @{ status = ''; diff = '' }
if (Test-Path $driftStateFile) {
    try {
        $d = Get-Content $driftStateFile -Raw | ConvertFrom-Json
        $prevDrift.status = [string]$d.status
        $prevDrift.diff = [string]$d.diff
    } catch { $prevDrift = @{ status = ''; diff = '' } }
}

Append-Line ([ordered]@{
    ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'collector-start';
    interval = $IntervalSeconds; version = 4; known = $last.Count; python = $python
})

while ($true) {
    $changed = 0
    $now = [ordered]@{}
    foreach ($c in $containers) {
        $st = Get-State $c
        if ($null -eq $st) { continue }
        $now[$c] = (@{ started = $st.started; restarts = $st.restarts; health = $st.health } | ConvertTo-Json -Compress)
        $prev = $last[$c]
        if ($prev -ne $now[$c]) {
            Append-Line ([ordered]@{
                ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'state-change';
                container = $st.container; started = $st.started; restarts = $st.restarts;
                health = $st.health; image = $st.image; previous = $prev
            })
            $changed++
        }
    }
    [IO.File]::WriteAllText($stateFile, (ConvertTo-Json -Compress -Depth 4 -InputObject $now), [Text.UTF8Encoding]::new($false))

    # 代码漂移检查（每轮都查；查不动记 unknown，绝不写成 same）
    $drift = Get-Drift
    $diffKey = (@($drift.diff_files) -join ',')
    if ($drift.status -eq 'drift' -and ($prevDrift.status -ne 'drift' -or $prevDrift.diff -ne $diffKey)) {
        Append-Line ([ordered]@{
            ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'code-drift';
            container = 'zhishu-mem-app'; container_sha = $drift.container_sha; git_sha = $drift.git_sha;
            git_head = $drift.head; diff_files = @($drift.diff_files); note = '跑着的代码与 git HEAD 不一致，按规矩生产镜像只许从 git 构建'
        })
    } elseif ($prevDrift.status -eq 'drift' -and $drift.status -eq 'same') {
        Append-Line ([ordered]@{
            ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'code-drift-cleared';
            container_sha = $drift.container_sha; git_sha = $drift.git_sha; git_head = $drift.head
        })
    }
    $prevDrift.status = $drift.status
    $prevDrift.diff = $diffKey
    [IO.File]::WriteAllText($driftStateFile, (ConvertTo-Json -Compress -InputObject ([ordered]@{ status = $drift.status; diff = $diffKey })),
        [Text.UTF8Encoding]::new($false))

    # 未登记重启：每轮都重扫最近的 start，直到 restarts.log 出现对应登记为止
    $unreg = @(Get-UnregisteredStarts)
    foreach ($u in $unreg) {
        Append-Line ([ordered]@{
            ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'unregistered-restart';
            started_at = $u.at; code_sha = $u.code_sha; container = $u.container;
            image = $u.image; form = $u.form; minutes_since = $u.minutes_since;
            need = 'logs/restarts.log 补一行（时间对上即可，±3 分钟内算已登记）'
        })
    }

    # 降级比例告警（2026-11-30 定）：当天 partial 占比超 5% 就写一条，别等审计回头发现
    $partialInfo = $null
    try {
        $h = Invoke-RestMethod -Uri 'http://127.0.0.1:41012/health' -TimeoutSec 5
        $partialInfo = $h.gate_partial_today
        if ($partialInfo -and $partialInfo.alert) {
            Append-Line ([ordered]@{
                ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'partial-alert';
                day = $partialInfo.day; total = $partialInfo.total; partial = $partialInfo.partial;
                pct = $partialInfo.pct; threshold_pct = $partialInfo.threshold_pct;
                need = '查 gate.degraded[] 里哪个 section 在失败（docs/rules/issue/project）'
            })
        }
    } catch { }

    Append-Line ([ordered]@{
        ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'collector-poll'; changes = $changed;
        code = $drift.status; container_sha = $drift.container_sha; git_sha = $drift.git_sha;
        git_head = $drift.head; diff_files = @($drift.diff_files); code_error = $drift.error;
        unregistered_restarts = @($unreg).Count;
        ledger_status = $(if (Test-Path $restartsLog) { 'ok' } else { 'missing' });
        gate_partial_pct = $(if ($partialInfo) { $partialInfo.pct } else { $null });
        gate_partial_alert = $(if ($partialInfo) { [bool]$partialInfo.alert } else { $false })
    })
    $last = @{}
    foreach ($k in $now.Keys) { $last[$k] = $now[$k] }
    Start-Sleep -Seconds $IntervalSeconds
}
