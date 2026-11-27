# docker-events-41012.ps1  (v3)
# 每 5 分钟把容器「状态变化」追加到 logs/docker-events-41012.jsonl。
#
# 为什么从 docker events 改成状态轮询（2026-11-27 两次翻车之后）：
#   1) `docker events --since/--until` 对不带时区的时间按**本地时**解释，我传 UTC 时窗口整体差 8 小时，
#      一直是 0 事件、看起来像"没重启过"；
#   2) 改用带 +08:00 的时间后，Docker Desktop 上 `docker events` 常常不按 --until 退出，
#      脚本会把轮询线程卡死（实测一次查询卡住 120 秒以上）。
#   状态轮询不依赖事件流：读 StartedAt / RestartCount / Health，变了就记一行，永不卡。
#
# 记录什么：StartedAt（容器起服时刻）、RestartCount（Docker 重启次数）、Health（健康状态）。
# 与应用自写的 lifecycle（form=container / code_sha）用同一时间轴，能相互对上。
# 约束：用户级进程，不注册服务、不需要管理员；上次状态存 logs/.container-state.json。

param([int]$IntervalSeconds = 300)

$ErrorActionPreference = 'Continue'

$mutex = New-Object System.Threading.Mutex($false, 'Local\zhishu-docker-events-41012')
if (-not $mutex.WaitOne(0)) {
    Write-Output "[docker-events] already running, exit"
    exit 0
}

$repo = 'D:\code\dsh-zhishu-memory'
$log = Join-Path $repo 'logs\docker-events-41012.jsonl'
$stateFile = Join-Path $repo 'logs\.container-state.json'
$containers = @('zhishu-mem-app', 'zhishu-mem-pg', 'zhishu-mem-panel', 'zhishu-qdrant')

function Append-Line($obj) {
    [IO.File]::AppendAllText($log, ((ConvertTo-Json -Compress -Depth 6 -InputObject $obj) + "`n"),
        [Text.UTF8Encoding]::new($false))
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

$last = @{}
if (Test-Path $stateFile) {
    try {
        $saved = Get-Content $stateFile -Raw | ConvertFrom-Json
        foreach ($p in $saved.PSObject.Properties) { $last[$p.Name] = $p.Value }
    } catch { $last = @{} }
}

Append-Line ([ordered]@{
    ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'collector-start';
    interval = $IntervalSeconds; version = 3; known = $last.Count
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
    Append-Line ([ordered]@{
        ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); event = 'collector-poll'; changes = $changed
    })
    $last = @{}
    foreach ($k in $now.Keys) { $last[$k] = $now[$k] }
    Start-Sleep -Seconds $IntervalSeconds
}
