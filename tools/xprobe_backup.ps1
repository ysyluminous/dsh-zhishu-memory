# xprobe daily backup: pg_dump (custom format) -> local -> NAS (unc) + verify + rotation.
# Manual:
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\code\dsh-zhishu-memory\tools\xprobe_backup.ps1
# Scheduled: daily 04:40, schtasks task "xprobe backup".
# Keep: local newest 3, NAS newest 14. Local deletion REQUIRES a verified remote copy first.
# Every run appends one line to logs\backup-errors.log (ok or fail); failure exits non-zero.
# NOTE: this file MUST stay UTF-8 WITH BOM. PowerShell 5.1 reads no-BOM UTF-8 as ANSI (GBK on
# zh-CN Windows) and dies on non-ASCII before executing a single line. Do not strip the BOM.
$ErrorActionPreference = 'Stop'

$container   = 'xprobe-pg16'
$dumpName    = 'xprobe'
$localDir    = 'D:\code\dsh-zhishu-memory\backups'
$nasRoot     = '/volume5/16t2/vault/backup/xprobe'
$keepLocal   = 3
$keepNas     = 14
$stampFormat = 'yyyyMMdd-HHmm'

$repoRoot = Split-Path $PSScriptRoot -Parent
$errLog   = Join-Path $repoRoot 'logs\backup-errors.log'
$okLog    = Join-Path $repoRoot 'logs\xprobe-backup.log'

function Write-BackupLog([string]$stage, [string]$status, [string]$detail = '') {
    $ts = Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz'
    $line = "$ts`t$stage`t$status`t$detail"
    Add-Content -LiteralPath $errLog -Value $line -Encoding UTF8
    Write-Output $line
}

# unc writes JSON on stdout and diagnostics on stderr. Keep them apart: stderr merged into
# the parse text makes ConvertFrom-Json throw. Run unc with EA=Continue so a stderr line
# cannot abort the script, and capture stdout only.
function Invoke-Unc([string[]]$uncArgs) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & unc @uncArgs 2>$null | Out-String
    } finally {
        $ErrorActionPreference = $prev
    }
    return $out
}

function Convert-UncJson([string]$text) {
    if (-not $text) { return $null }
    try { return $text | ConvertFrom-Json } catch { return $null }
}

function Get-RemoteSize([string]$remotePath) {
    $json = Convert-UncJson (Invoke-Unc @('file', 'stat', $remotePath))
    if ($null -eq $json -or -not $json.success) { return $null }
    $item = $json.items[0]
    if ($null -eq $item -or -not $item.success) { return $null }
    return [int64]$item.data.stat.size
}

New-Item -ItemType Directory -Force -Path $localDir | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path $errLog -Parent) | Out-Null

try {
    $ts = Get-Date -Format $stampFormat
    $file = "$dumpName-$ts.dump"
    $localFile = Join-Path $localDir $file
    $remoteFile = "$nasRoot/$file"

    # 1) dump inside container (custom format, pg_restore compatible)
    docker exec $container pg_dump -U xprobe -d $dumpName -Fc -f "/tmp/$file"
    if ($LASTEXITCODE -ne 0) { Write-BackupLog 'dump' 'fail' "pg_dump exit=$LASTEXITCODE"; exit 1 }

    # 2) copy out of the container
    docker cp "${container}:/tmp/$file" "$localFile"
    if ($LASTEXITCODE -ne 0) { Write-BackupLog 'copy' 'fail' "docker cp exit=$LASTEXITCODE"; exit 1 }

    # 3) TOC check: pg_restore -l must list entries, otherwise the dump is not usable
    $list = docker exec $container pg_restore -l "/tmp/$file" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $list) { Write-BackupLog 'verify' 'fail' "pg_restore -l exit=$LASTEXITCODE"; exit 1 }
    $entries = ($list | Select-String -Pattern '^\d+;\s').Count
    if ($entries -le 0) { Write-BackupLog 'verify' 'fail' "entries=0"; exit 1 }
    docker exec $container sh -c "rm -f /tmp/$file"

    $size = (Get-Item $localFile).Length

    # 4) ensure NAS target dir exists, then upload with server-side SHA-256 verify
    $nasStat = Convert-UncJson (Invoke-Unc @('file', 'stat', $nasRoot))
    if ($null -eq $nasStat -or -not $nasStat.success) {
        Invoke-Unc @('file', 'mkdir', $nasRoot, '-y') | Out-Null
    }

    $upText = Invoke-Unc @('file', 'upload', $localFile, $remoteFile, '--verify', '--stream-timeout', '3600', '-y')
    $up = Convert-UncJson $upText
    if ($null -eq $up -or -not $up.success) {
        Write-BackupLog 'upload' 'fail' "unc upload failed: $upText"
        exit 1
    }

    # 5) confirm remote copy exists with the same size (double check after --verify)
    $remoteSize = Get-RemoteSize $remoteFile
    if ($null -eq $remoteSize -or $remoteSize -ne $size) {
        Write-BackupLog 'verify' 'fail' "remote size mismatch local=$size remote=$remoteSize"
        exit 1
    }

    # 6) rotation: local newest $keepLocal; deletion requires verified remote copy first
    $all = Get-ChildItem (Join-Path $localDir "$dumpName-*.dump") | Sort-Object LastWriteTime -Descending
    $i = 0
    foreach ($f in $all) {
        $i++
        if ($i -gt $keepLocal) {
            $rsize = Get-RemoteSize "$nasRoot/$($f.Name)"
            if ($null -eq $rsize -or $rsize -ne $f.Length) {
                Write-Output "KEEP_LOCAL_NO_REMOTE $($f.Name) local=$($f.Length) remote=$rsize"
                continue
            }
            Remove-Item -LiteralPath $f.FullName
            Write-Output "ROTATE_DEL $($f.Name)"
        }
    }

    # 7) rotation: NAS newest $keepNas (unc file rm moves to recycle bin)
    $lsText = Invoke-Unc @('file', 'ls', $nasRoot)
    $ls = Convert-UncJson $lsText
    if ($null -eq $ls) {
        Write-BackupLog 'rotation' 'fail' "unc ls failed: $lsText"
        exit 1
    }
    $nasFiles = @()
    foreach ($it in $ls.items) {
        if ($it.success -and $it.type -eq 'FILE_TYPE_FILE' -and $it.name -like "$dumpName-*.dump") {
            $nasFiles += [pscustomobject]@{ name = $it.name; mtime = [int64]$it.mtime }
        }
    }
    $nasFiles = $nasFiles | Sort-Object mtime -Descending
    $j = 0
    foreach ($nf in $nasFiles) {
        $j++
        if ($j -gt $keepNas) {
            Invoke-Unc @('file', 'rm', "$nasRoot/$($nf.name)", '-y') | Out-Null
            Write-Output "ROTATE_DEL_NAS $($nf.name)"
        }
    }

    $total = (Get-ChildItem (Join-Path $localDir "$dumpName-*.dump")).Count
    $nasTotal = $nasFiles.Count
    Write-Output "BACKUP_OK $file size=$size entries=$entries remote=$remoteFile keep_local=$keepLocal total_local=$total keep_nas=$keepNas total_nas=$nasTotal"
    $line = '{"ts":"' + (Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz') + '","job":"xprobe-backup","outcome":"ok","file":"' + $file + '","size":' + $size + ',"entries":' + $entries + ',"remote":"' + $remoteFile + '"}'
    Add-Content -LiteralPath $okLog -Value $line -Encoding UTF8
    Write-BackupLog 'backup' 'ok' "backup-ok file=$file size=$size entries=$entries remote=$remoteFile"
    exit 0
} catch {
    Write-BackupLog 'run' 'fail' "$($_.Exception.Message)"
    exit 1
}
