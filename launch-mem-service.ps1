# 记忆服务启动器（2026-11-20）
#
# 为什么需要它：DSH 的 mem-float 插件按 serviceDirCandidates() 找服务目录，
# 找到目录后优先用 `<dir>/launch-mem-service.ps1` 启动；没有这个脚本就退化成
# 裸 spawn。而旧目录 D:\code\yunxiao\zhishu\memory-mcp 里**有这个脚本**，
# 于是 2026-11-20 14:58 DSH 重启时，旧版服务被拉起并抢占了 41012——
# 新服务（带事项树 / 导航层）被顶掉，gate 直接返回 503。
#
# 这个脚本放在本目录，让 mem-float 有正规入口，不必再落到旧目录。
# 启动前先探活：41012 已经是 dsh-zhishu-memory 在服务，就直接退出，不要抢端口。

param(
    [string]$ServiceDir = $PSScriptRoot,
    [int]$Port = 41012,
    [string]$Name = 'mem-41012'
)

$ErrorActionPreference = 'Continue'

# 谁在占着这个端口？是我的服务就别动它。
try {
    $probe = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" -UseBasicParsing -TimeoutSec 2
    $health = $probe.Content | ConvertFrom-Json
    if ($health.ok -and $health.service -eq 'dsh-zhishu-memory') {
        Write-Host "[launch] $Port 已被 dsh-zhishu-memory 占用，跳过启动"
        exit 0
    }
    if ($health.ok) {
        # 别的服务占着端口：不硬抢，报出来，免得两个实例互相顶。
        Write-Host "[launch] 警告：$Port 被另一个服务占用（service=$($health.service)），不启动"
        exit 1
    }
} catch {
    # 没响应 = 端口空闲，继续启动。
}

$python = $env:MEM_PYTHON
if (-not $python) {
    foreach ($candidate in @(
        'D:\Program Files\Python313\python.exe',
        'python.exe'
    )) {
        try {
            & $candidate -c "import sys" 2>$null
            if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
        } catch { }
    }
}
if (-not $python) {
    Write-Host '[launch] 找不到可用的 python'
    exit 1
}

$logDir = Split-Path -Parent $PSScriptRoot
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out = Join-Path $PSScriptRoot "launch-$stamp.out.log"
$err = Join-Path $PSScriptRoot "launch-$stamp.err.log"

Write-Host "[launch] $ServiceDir -> $Port (python=$python)"
Set-Location $ServiceDir
$env:PORT = "$Port"
& $python run.py 1> $out 2> $err
Write-Host "[launch] 退出码 $LASTEXITCODE；日志 $out"
exit $LASTEXITCODE
