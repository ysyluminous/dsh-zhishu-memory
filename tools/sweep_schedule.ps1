<#
.SYNOPSIS
    timeout_sweep 外部调度（巡检 C1 / 任务卡 t-20261209-b42e32）。

.DESCRIPTION
    POST http://127.0.0.1:41012/console/api/collab/sweep
    （ConsoleAuthMiddleware 统一鉴权 /console/api/*；脚本无 cookie，走
    x-review-token 写端点令牌。token 运行时从 docker/.env 或 .env 读取，
    也可用环境变量 ZHISHU_SWEEP_TOKEN 覆盖；密钥不落脚本、不进 git。）

    成功：追加 logs/sweep.log（带时间 + timed_out/reclaimed 数 + 原始 JSON）。
    失败（令牌缺失 / 服务不可达 / 非 200 / JSON 异常）：追加
    logs/sweep-errors.log 并以非 0 退出。

    退出码：0 = sweep 调用成功；1 = 失败。
    由 Windows 计划任务每 30 分钟调用一次（schtasks /sc minute /mo 30）。

.NOTES
    只调既有 HTTP 端点，不改任何回收逻辑（reclaim 代码已验收）。
    不重启容器、不部署——纯外部调度器。
#>
param(
    [string]$BaseUrl = "http://127.0.0.1:41012"
)

$ErrorActionPreference = "Stop"
# 稳健取脚本目录：$PSScriptRoot 在部分宿主（计划任务/嵌套调用）下为空，回退 $MyInvocation
$scriptDir = $PSScriptRoot
if (-not $scriptDir -and $MyInvocation.MyCommand.Path) { $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path }
$RepoRoot  = Split-Path -Parent $scriptDir             # tools/ 的上一级 = 仓库根
$LogDir    = Join-Path $RepoRoot "logs"
$SweepLog  = Join-Path $LogDir "sweep.log"
$ErrLog    = Join-Path $LogDir "sweep-errors.log"

function Write-Log([string]$Path, [string]$Line) {
    Add-Content -Path $Path -Value $Line -Encoding UTF8
}

function Get-ReviewToken {
    # 覆盖顺序：环境变量 ZHISHU_SWEEP_TOKEN > docker/.env > .env
    if ($env:ZHISHU_SWEEP_TOKEN) { return $env:ZHISHU_SWEEP_TOKEN }
    foreach ($f in @((Join-Path $RepoRoot "docker\.env"), (Join-Path $RepoRoot ".env"))) {
        if (Test-Path $f) {
            $line = Select-String -Path $f -Pattern '^MEM_REVIEW_TOKEN=' | Select-Object -First 1
            if ($line) {
                $v = $line.Line.Substring($line.Line.IndexOf('=') + 1).Trim().Trim('"').Trim("'")
                if ($v) { return $v }
            }
        }
    }
    return ""
}

$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
$token = Get-ReviewToken
if (-not $token) {
    Write-Log $ErrLog "[$stamp] ERROR sweep skipped: MEM_REVIEW_TOKEN not found in docker/.env or .env (set ZHISHU_SWEEP_TOKEN to override)"
    Write-Error "MEM_REVIEW_TOKEN missing"
    exit 1
}

try {
    $resp = Invoke-RestMethod -Uri "$BaseUrl/console/api/collab/sweep" -Method Post `
        -ContentType "application/json" -Headers @{ "x-review-token" = $token } `
        -Body '{}' -TimeoutSec 30

    $timedOut = [int]$resp.timed_out
    # 当前端点只回 timed_out；reclaimed 缺省时按 timed_out 计（每条超时都 reclaim 回 pending）
    $reclaimed = if ($null -ne $resp.reclaimed) { [int]$resp.reclaimed } else { $timedOut }
    $raw = ($resp | ConvertTo-Json -Compress)
    Write-Log $SweepLog "[$stamp] ok timed_out=$timedOut reclaimed=$reclaimed raw=$raw"
    exit 0
}
catch {
    $status = ""
    if ($_.Exception.Response) {
        try { $status = [int]$_.Exception.Response.StatusCode } catch { }
    }
    Write-Log $ErrLog "[$stamp] ERROR sweep failed ($status): $($_.Exception.Message)"
    exit 1
}
