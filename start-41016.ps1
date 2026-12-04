# 启动本地开发实例 41016（dsh-zhishu-memory）
# 2026-11-25 技术副总：凭据不再落 .env.local-dev，改由本脚本从 .secrets\pg-accounts.txt
# 读取 zhishu_ro 口令并注入 ZHISHU_DSN 环境变量。进程环境优先级高于 .env（load_dotenv 不覆盖已有 env）。
# 用法：powershell -NoProfile -File start-41016.ps1
# 约束：口令只在内存里，绝不打印、绝不写入日志或交付物。
param(
    [string]$SecretsFile = '',
    [string]$DbHost = '',
    [int]$DbPort = <prod-port>,
    [string]$DbName = 'zhishu',
    [string]$Python = 'python'
)

# 公开仓库不内置生产地址与本机凭据路径：必须显式传入。
if (-not $SecretsFile) { throw '请通过 -SecretsFile 指定凭据文件（仓库不内置本机路径）' }
if (-not $DbHost) { throw '请通过 -DbHost 指定数据库主机（仓库不内置生产地址）' }

$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot

if (-not (Test-Path $SecretsFile)) { throw "缺凭据文件：$SecretsFile" }
$txt = [IO.File]::ReadAllText($SecretsFile, [Text.Encoding]::UTF8)

$userMatch = [regex]::Match($txt, '(?m)^\s*用户名[：:]\s*(\S+)\s*$')
$passMatch = [regex]::Match($txt, '(?m)^\s*密码[：:]\s*(\S+)\s*$')
if (-not $userMatch.Success -or -not $passMatch.Success) {
    throw '凭据文件里找不到「用户名：」「密码：」两行，格式变了就改本脚本，别猜。'
}
$dbUser = $userMatch.Groups[1].Value
$dbPass = $passMatch.Groups[1].Value

$env:ZHISHU_DSN = "postgresql://${dbUser}:${dbPass}@${DbHost}:${DbPort}/${DbName}?sslmode=disable"
$env:PORT = '41016'
$env:MEM_ENV_FILE = Join-Path $repo '.env.local-dev'

Write-Host ("[start-41016] user=" + $dbUser + " dsn-host=" + $DbHost + ":" + $DbPort + "/" + $DbName + " port=41016")
Set-Location $repo

# 由本脚本自己重定向子进程输出：WMI 起的进程没有控制台，uvicorn 写 stdout 会直接崩。
# 2026-11-25 实测：不重定向时 WMI 拉起后端口始终不监听。
$logDir = Join-Path $repo 'logs'
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outLog = Join-Path $logDir "41016-$stamp.out.log"
$errLog = Join-Path $logDir "41016-$stamp.err.log"

$proc = Start-Process -FilePath $Python -ArgumentList 'run.py' -WorkingDirectory $repo `
    -WindowStyle Hidden -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
Write-Host ("[start-41016] python_pid=" + $proc.Id + " out=" + $outLog)
$proc.WaitForExit()
Write-Host ("[start-41016] exit=" + $proc.ExitCode)
