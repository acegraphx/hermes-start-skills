<#
.SYNOPSIS
  Krok 2 ze 2: prepne Hermes na mistni diktovani (plugin parakeet-diktovani).

.DESCRIPTION
  Pred zmenou overi, ze server z kroku 1 bezi (/health ready). Zazalohuje config.yaml, zapamatuje si dosavadni
  prepis reci (stt.provider, vychozi local) jako zalohu pro pripad, ze mistni server selze, nainstaluje a zapne plugin
  a nastavi stt.provider = parakeet_diktovani, stt.streaming = true, jazyk cs. Nakonec pozada o restart gateway
  (pocka na dokonceni prave bezici odpovedi agenta). Hermes Desktop je pak treba uplne zavrit (i ikonu v liste)
  a znovu spustit, aby zive diktovani zacal pouzivat.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\enable-in-hermes.ps1
#>
param(
  [string]$InstallDir = '',
  [string]$FileProvider = '',
  [switch]$NoRestart,
  [switch]$DryRun
)
. (Join-Path $PSScriptRoot '_common.ps1')
if (-not $InstallDir) { $InstallDir = $script:DefaultInstallDir }
$info = Get-InstallInfo $InstallDir
$port = [int]$info.port
$h = Get-Health $port
if (-not ($h -and $h.ready)) { Fail ('server diktovani na portu ' + $port + ' nebezi nebo neni ready - spust scripts\install.ps1 nebo scripts\check.ps1') }
Say ('server bezi (model ' + $h.variant + ')')

$script:Hermes = Find-Hermes
$cfgPath = Get-LastLine (Invoke-Hermes @('config', 'path')).Output
if (-not (Test-Path -LiteralPath $cfgPath)) { Fail ('hermes config path vratil ' + $cfgPath + ', soubor neexistuje') }
$hermesHome = Split-Path -Parent $cfgPath
Say ('Hermes: ' + $script:Hermes + ', config: ' + $cfgPath)

function Get-Cfg([string]$Key) {
  $r = Invoke-Hermes @('config', 'get', $Key) -AllowFail
  if ($r.Code -ne 0) { return '' }
  return (Get-LastLine $r.Output)
}

$prevFile = Join-Path $InstallDir 'backup\previous-stt.json'
if (Test-Path -LiteralPath $prevFile) {
  $prev = Read-Json $prevFile
  Say ('puvodni nastaveni prepisu uz je ulozene z minula: provider ' + $prev.provider)
} else {
  $p = Get-Cfg 'stt.provider'
  if ((-not $p) -or ($p -eq $script:ProviderName)) { $p = 'local' }
  $prev = [ordered]@{ provider = $p; streaming = (Get-Cfg 'stt.streaming'); enabled = (Get-Cfg 'stt.enabled'); saved_at = (Get-Date).ToString('s') }
  if (-not $DryRun) { Write-Utf8 $prevFile (($prev | ConvertTo-Json) + "`r`n") }
  Say ('dosavadni prepis reci: ' + $prev.provider + ' (bude zalohou)')
}
if (-not $FileProvider) { $FileProvider = [string]$prev.provider }
if ($FileProvider -eq $script:ProviderName) { $FileProvider = 'local' }

if ($DryRun) {
  Say ('DryRun: zazalohoval bych ' + $cfgPath + ', nakopiroval plugin do ' + (Join-Path $hermesHome ('plugins\' + $script:PluginName)))
  Say ('DryRun: nastavil bych stt.provider=' + $script:ProviderName + ', stt.streaming=true, zaloha ' + $FileProvider + ', port ' + $port)
  exit 0
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
Copy-Item -LiteralPath $cfgPath -Destination (Join-Path $InstallDir ('backup\config.yaml.' + $stamp)) -Force
Say ('zaloha configu: backup\config.yaml.' + $stamp)

$pluginDst = Join-Path $hermesHome ('plugins\' + $script:PluginName)
New-Item -ItemType Directory -Force -Path (Join-Path $hermesHome 'plugins') | Out-Null
if (Test-Path -LiteralPath $pluginDst) { Move-Item -LiteralPath $pluginDst -Destination (Join-Path $InstallDir ('backup\plugin-' + $stamp)) }
Copy-Item -LiteralPath (Join-Path $script:PackageRoot ('assets\plugin\' + $script:PluginName)) -Destination $pluginDst -Recurse
Remove-Item -LiteralPath (Join-Path $pluginDst '__pycache__') -Recurse -Force -ErrorAction SilentlyContinue
Say ('plugin nakopirovan: ' + $pluginDst)

Invoke-Hermes @('plugins', 'enable', $script:PluginName) | ForEach-Object { $_.Output } | Select-Object -Last 3 | ForEach-Object { Say $_ }
$sets = @(
  @('stt.' + $script:ProviderName + '.base_url', ('http://127.0.0.1:' + $port)),
  @('stt.' + $script:ProviderName + '.file_provider', $FileProvider),
  @('stt.' + $script:ProviderName + '.language', 'cs'),
  @('stt.provider', $script:ProviderName),
  @('stt.streaming', 'true')
)
if ($prev.enabled -eq 'False' -or $prev.enabled -eq 'false') { $sets += , @('stt.enabled', 'true') }
foreach ($kv in $sets) {
  Invoke-Hermes @('config', 'set', $kv[0], $kv[1], '--force') | Out-Null
  Say ('nastaveno ' + $kv[0] + ' = ' + $kv[1])
}
$now = Get-Cfg 'stt.provider'
if ($now -ne $script:ProviderName) { Fail ('stt.provider je ' + $now + ', ocekaval jsem ' + $script:ProviderName) }
$list = (Invoke-Hermes @('plugins', 'list') -AllowFail).Output -join "`n"
if ($list -notmatch [regex]::Escape($script:PluginName)) { Fail 'plugin parakeet-diktovani neni v seznamu hermes plugins list' }
Say 'Hermes je prepnuty na mistni diktovani'

if (-not $NoRestart) {
  Say 'zadam o restart gateway (probehne po dokonceni prave bezici odpovedi agenta)'
  $r = Invoke-Hermes @('gateway', 'restart', '--detach') -AllowFail
  $r.Output | Select-Object -Last 3 | ForEach-Object { Say ('  ' + $_) }
  if ($r.Code -ne 0) { Say 'POZOR: restart gateway se nepodaril; staci zavrit a znovu spustit Hermes Desktop' }
}
Say 'HOTOVO. Ted uplne zavri Hermes Desktop (i ikonu v liste u hodin) a spust ho znovu. Diktuje se mikrofonem v poli pro zpravu.'
