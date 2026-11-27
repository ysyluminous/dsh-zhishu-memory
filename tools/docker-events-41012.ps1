# docker-events-41012.ps1
# 每 5 分钟把 Docker 层的容器事件追加到 logs/docker-events-41012.jsonl。
#
# 为什么有它（2026-11-27 定）：容器化后 41012 的启停由 Docker 托管，
# 不再走 tools/run_41012.py，宿主那份 lifecycle 因此断档。应用自己写 start 行，
# 这个脚本补 Docker 层的事件（重启、健康状态翻转、被 kill），两者时间能对上。
#
# 约束：只用用户级进程，不注册服务、不需要管理员；游标存 logs/.docker-events-cursor。
# 实测 docker events 只保留很短的历史（--since 昨天返回空），所以历史补不回来，
# 脚本只能从启用时刻往后记，不造假。
param(
    [int]$IntervalSeconds = 300
)

$ErrorActionPreference = 'Continue'

# 单实例：用命名互斥体，不靠命令行匹配。
# 为什么不用 Get-CimInstance 匹配命令行：2026-11-27 实测踩过——排障时我自己的 shell
# 命令行里也带着这个脚本路径，于是脚本把自己判成「已有实例」直接退出，一个事件都没记。
$mutex = New-Object System.Threading.Mutex($false, 'Local\zhishu-docker-events-41012')
if (-not $mutex.WaitOne(0)) {
    Write-Output "[docker-events] already running, exit"
    exit 0
}

$repo = 'D:\code\dsh-zhishu-memory'
$log = Join-Path $repo 'logs\docker-events-41012.jsonl'
$cursorFile = Join-Path $repo 'logs\.docker-events-cursor'
$containers = @('zhishu-mem-app', 'zhishu-mem-pg', 'zhishu-mem-panel', 'zhishu-qdrant')

function Ensure-Dir {
    $dir = Split-Path $log -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
}

function Get-Since {
    if (Test-Path $cursorFile) {
        $raw = (Get-Content $cursorFile -Raw).Trim()
        if ($raw) { return $raw }
    }
    # 首次运行：从现在开始，不回溯（docker events 也没有更早的历史）
    return (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
}

Ensure-Dir
$since = Get-Since
[IO.File]::AppendAllText($log, (ConvertTo-Json -Compress -InputObject @{
    ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK'); event = 'collector-start';
    since = $since; interval = $IntervalSeconds
}) + "`n", [Text.UTF8Encoding]::new($false))

while ($true) {
    $started = Get-Date
    $collected = 0
    foreach ($c in $containers) {
        $raw = & docker events --since $since --until ((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')) --filter "container=$c" --format '{{json .}}' 2>$null
        foreach ($line in @($raw)) {
            if (-not $line) { continue }
            try {
                $e = $line | ConvertFrom-Json
                $rec = [ordered]@{
                    ts          = $e.time.ToString('yyyy-MM-ddTHH:mm:ssK')
                    event       = $e.Action
                    container   = $c
                    image       = $e.Actor.Attributes.image
                    attributes  = $e.Actor.Attributes
                }
                [IO.File]::AppendAllText($log, (ConvertTo-Json -Compress -Depth 6 -InputObject $rec) + "`n", [Text.UTF8Encoding]::new($false))
                $collected++
            } catch {
                [IO.File]::AppendAllText($log, (ConvertTo-Json -Compress -InputObject @{
                    ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK'); event = 'parse-error'; container = $c; raw = $line
                }) + "`n", [Text.UTF8Encoding]::new($false))
            }
        }
    }
    $next = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
    [IO.File]::WriteAllText($cursorFile, $next, [Text.UTF8Encoding]::new($false))
    # 心跳：每轮都留一行，才能区分「没事件」和「采集器死了」。
    [IO.File]::AppendAllText($log, (ConvertTo-Json -Compress -InputObject @{
        ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK'); event = 'collector-poll';
        since = $since; until = $next; events = $collected
    }) + "`n", [Text.UTF8Encoding]::new($false))
    $since = $next
    $elapsed = ((Get-Date) - $started).TotalSeconds
    $sleep = [Math]::Max(5, $IntervalSeconds - [int]$elapsed)
    Start-Sleep -Seconds $sleep
}
