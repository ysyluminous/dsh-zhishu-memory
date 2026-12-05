# 插件路径守卫：列出 desktop profile 里所有 @ysysluminous 插件的 junction 目标，标出不在规范根的
$canonical = Join-Path (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path 'dsh-plugin'
$legacy    = "$env:USERPROFILE\.dsh\bot\workspace\plugins"
$dir = "$env:USERPROFILE\.dsh\profiles\desktop\node_modules\@ysysluminous"
if(-not (Test-Path $dir)){ Write-Host "未安装任何 @ysysluminous 插件"; exit 0 }
$bad = 0
Get-ChildItem $dir | ForEach-Object {
  $t = $_.Target; if($t -is [array]){ $t = $t[0] }
  $ok = $t -and ($t.StartsWith($canonical, 'OrdinalIgnoreCase'))
  $tag = if($ok){ 'OK  ' } elseif($t -and $t.StartsWith($legacy,'OrdinalIgnoreCase')){ 'LEGACY' } else { 'BAD ' }
  if(-not $ok){ $bad++ }
  "{0} {1,-24} -> {2}" -f $tag, $_.Name, $t
}
"---"; if($bad -gt 0){ Write-Host ("不在规范根的插件：$bad 个（迁移方式：把目录移到 $canonical\<name>，重建 junction）") -ForegroundColor Yellow } else { Write-Host '全部在规范根' -ForegroundColor Green }
exit $bad