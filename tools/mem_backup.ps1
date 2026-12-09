# mem full backup + rotation. Run by the weekly automation; manual:
#   powershell -NoProfile -ExecutionPolicy Bypass -File <repo>\tools\mem_backup.ps1
# Dump goes to $env:MEM_BACKUP_DIR in custom format (pg_restore can restore single tables).
# Keep the newest 8 files; older ones are deleted oldest-first. Result line is appended to mem-maint.log.
# NOTE: this file MUST stay UTF-8 WITH BOM. PowerShell 5.1 reads no-BOM UTF-8 as ANSI (GBK on
# zh-CN Windows) and dies on the Chinese comments before executing a single line - that was the
# root cause of the 2026-12-07 automation failure (ParserError, nothing ran). Do not strip the BOM.
$ErrorActionPreference = 'Stop'
$dir = if ($env:MEM_BACKUP_DIR) { $env:MEM_BACKUP_DIR } else { 'D:\code\backups\mem' }
$container = 'zhishu-mem-pg'
$keep = 8
$log = Join-Path (Split-Path $PSScriptRoot -Parent) 'logs\mem-maint.log'
$errLog = Join-Path (Split-Path $PSScriptRoot -Parent) 'logs\backup-errors.log'

# Failure alert log: every run writes one line here (ok or fail), so a silent automation
# failure becomes visible instead of only living in the automation layer.
function Write-BackupLog([string]$stage, [string]$status, [string]$detail = '') {
    $ts = Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz'
    $line = "$ts`t$stage`t$status`t$detail"
    Add-Content -LiteralPath $errLog -Value $line -Encoding UTF8
    Write-Output $line
}

New-Item -ItemType Directory -Force -Path (Split-Path $errLog -Parent) | Out-Null

if (-not $dir) {
    Write-BackupLog 'init' 'fail' 'MEM_BACKUP_DIR not set'
    exit 1
}

try {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $ts = Get-Date -Format 'yyyyMMdd-HHmm'
    $file = "mem-$ts.dump"

    docker exec $container pg_dump -U postgres -d mem -Fc -f "/tmp/$file"
    if ($LASTEXITCODE -ne 0) { Write-BackupLog 'dump' 'fail' "pg_dump exit=$LASTEXITCODE"; exit 1 }
    docker cp "${container}:/tmp/$file" "$dir\$file"
    if ($LASTEXITCODE -ne 0) { Write-BackupLog 'copy' 'fail' "docker cp exit=$LASTEXITCODE"; exit 1 }

    # pg_restore -l must list the TOC, otherwise the dump is not usable
    $list = docker exec $container pg_restore -l "/tmp/$file" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $list) { Write-BackupLog 'verify' 'fail' "pg_restore -l exit=$LASTEXITCODE"; exit 1 }
    $entries = ($list | Select-String -Pattern '^\d+;\s').Count
    docker exec $container sh -c "rm -f /tmp/$file"
    $size = (Get-Item "$dir\$file").Length
    $md5 = (Get-FileHash -Algorithm MD5 "$dir\$file").Hash

    $all = Get-ChildItem "$dir\mem-*.dump" | Sort-Object LastWriteTime -Descending
    $i = 0
    foreach ($f in $all) {
        $i++
        if ($i -gt $keep) {
            Remove-Item $f.FullName
            Write-Output "ROTATE_DEL $($f.Name)"
        }
    }
    $total = (Get-ChildItem "$dir\mem-*.dump").Count
    Write-Output "BACKUP_OK $file size=$size md5=$md5 entries=$entries keep=$keep total=$total"
    $line = '{"ts":"' + (Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz') + '","job":"backup","outcome":"ok","file":"' + $file + '","size":' + $size + ',"md5":"' + $md5 + '","entries":' + $entries + '}'
    Add-Content -LiteralPath $log -Value $line -Encoding UTF8
    Write-BackupLog 'backup' 'ok' "backup-ok file=$file size=$size md5=$md5 entries=$entries"
    exit 0
} catch {
    Write-BackupLog 'run' 'fail' "$($_.Exception.Message)"
    exit 1
}