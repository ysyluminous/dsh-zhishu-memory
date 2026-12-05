# mem full backup + rotation. Run by the weekly automation; manual:
#   powershell -NoProfile -ExecutionPolicy Bypass -File <repo>\tools\mem_backup.ps1
# Dump goes to $env:MEM_BACKUP_DIR in custom format (pg_restore can restore single tables).
# Keep the newest 8 files; older ones are deleted oldest-first. Result line is appended to mem-maint.log.
$ErrorActionPreference = 'Stop'
$dir = $env:MEM_BACKUP_DIR
if (-not $dir) { throw '请设置 MEM_BACKUP_DIR（仓库不内置本机备份路径）' }
$container = 'zhishu-mem-pg'
$keep = 8
$log = Join-Path (Split-Path $PSScriptRoot -Parent) 'logs\mem-maint.log'

New-Item -ItemType Directory -Force -Path $dir | Out-Null
$ts = Get-Date -Format 'yyyyMMdd-HHmm'
$file = "mem-$ts.dump"

docker exec $container pg_dump -U postgres -d mem -Fc -f "/tmp/$file"
if ($LASTEXITCODE -ne 0) { Write-Output "DUMP_FAIL=$LASTEXITCODE"; exit 1 }
docker cp "${container}:/tmp/$file" "$dir\$file"
if ($LASTEXITCODE -ne 0) { Write-Output "COPY_FAIL=$LASTEXITCODE"; exit 1 }

# pg_restore -l must list the TOC, otherwise the dump is not usable
$list = docker exec $container pg_restore -l "/tmp/$file" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $list) { Write-Output "VERIFY_FAIL=$LASTEXITCODE"; exit 1 }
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
exit 0
