<#
.SYNOPSIS
  Navrat: vypne mistni diktovani v Hermesu (cele nebo jen cast) a pripadne odinstaluje server.

.DESCRIPTION
  -Rezim uplne (vychozi): Hermes zase pouziva puvodni prepis reci (ulozeny pri zapnuti, napr. local), plugin se vypne
     a presune do zalohy, gateway se restartuje (po dokonceni bezici odpovedi), uloha Hermes_Diktovani se zastavi
     a odregistruje. S -SmazatSoubory se smaze i slozka diktovani (model, Python, logy).
  -Rezim bez-streamingu: Desktop prepise diktat mistne az po zastaveni nahravani (bez textu behem mluveni).
  -Rezim soubory-puvodne: hlasovky z Telegramu jdou rovnou puvodnimu prepisu; zive diktovani zustava mistni.
  -DryRun jen vypise, co by udelal. Config.yaml se neprepisuje celym souborem, meni se jen klice stt.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\rollback.ps1 -DryRun
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\rollback.ps1 -Rezim uplne -SmazatSoubory
#>
param(
  [ValidateSet('uplne', 'bez-streamingu', 'soubory-puvodne')][string]$Rezim = 'uplne',
  [string]$InstallDir = '',
  [switch]$SmazatSoubory,
  [switch]$NoRestart,
  [switch]$DryRun
)
. (Join-Path $PSScriptRoot '_common.ps1')
if (-not $InstallDir) { $InstallDir = $script:DefaultInstallDir }
$script:Hermes = $null
try { $script:Hermes = Find-Hermes } catch { Say ('POZOR: ' + $_.Exception.Message + ' - Hermes nastaveni nezmenim') }

function Set-Cfg([string]$Key, [string]$Value) {
  if (-not $script:Hermes) { return }
  if ($DryRun) { Say ('DryRun: hermes config set ' + $Key + ' ' + $Value); return }
  Invoke-Hermes @('config', 'set', $Key, $Value, '--force') | Out-Null
  Say ('nastaveno ' + $Key + ' = ' + $Value)
}

if ($Rezim -eq 'soubory-puvodne') { Set-Cfg ('stt.' + $script:ProviderName + '.file_route') 'provider'; Say 'HOTOVO (hlasovky jdou puvodnimu prepisu)'; exit 0 }
if ($Rezim -eq 'bez-streamingu') { Set-Cfg 'stt.streaming' 'false'; Say 'HOTOVO (Desktop prepise az po zastaveni; zavri a znovu spust Hermes Desktop)'; exit 0 }

# --- uplne ---
$prevProvider = 'local'
$prevStreaming = 'false'
$prevFile = Join-Path $InstallDir 'backup\previous-stt.json'
if (Test-Path -LiteralPath $prevFile) {
  $prev = Read-Json $prevFile
  if ($prev.provider) { $prevProvider = [string]$prev.provider }
  if ([string]$prev.streaming -match '^(?i)true$') { $prevStreaming = 'true' }
} else {
  Say 'POZOR: chybi backup\previous-stt.json, vracim na vychozi prepis local'
}
if ($script:Hermes) {
  Set-Cfg 'stt.provider' $prevProvider
  Set-Cfg 'stt.streaming' $prevStreaming
  if ($DryRun) { Say ('DryRun: hermes plugins disable ' + $script:PluginName) }
  else { Invoke-Hermes @('plugins', 'disable', $script:PluginName) -AllowFail | Out-Null; Say ('plugin ' + $script:PluginName + ' vypnut') }
  $cfgPath = Get-LastLine (Invoke-Hermes @('config', 'path') -AllowFail).Output
  if ($cfgPath -and (Test-Path -LiteralPath $cfgPath)) {
    $pluginDir = Join-Path (Split-Path -Parent $cfgPath) ('plugins\' + $script:PluginName)
    if (Test-Path -LiteralPath $pluginDir) {
      $dest = Join-Path $env:TEMP ('parakeet-diktovani-plugin-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
      if (Test-Path -LiteralPath (Join-Path $InstallDir 'backup')) { $dest = Join-Path $InstallDir ('backup\plugin-odebrany-' + (Get-Date -Format 'yyyyMMdd-HHmmss')) }
      if ($DryRun) { Say ('DryRun: presunul bych ' + $pluginDir + ' do ' + $dest) } else { Move-Item -LiteralPath $pluginDir -Destination $dest; Say ('plugin presunut do ' + $dest) }
    }
  }
  if (-not $NoRestart) {
    if ($DryRun) { Say 'DryRun: hermes gateway restart --detach' }
    else {
      $r = Invoke-Hermes @('gateway', 'restart', '--detach') -AllowFail
      if ($r.Code -ne 0) { Say 'POZOR: restart gateway se nepodaril; zavri a znovu spust Hermes Desktop' } else { Say 'gateway se restartuje po dokonceni bezici odpovedi' }
    }
  }
}

$task = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
if ($DryRun) {
  Say ('DryRun: zastavil bych server a ' + $(if ($task) { 'odregistroval ulohu ' + $script:TaskName } else { 'odstranil zastupce Po spusteni (pokud existuje)' }))
  if ($SmazatSoubory) { Say ('DryRun: smazal bych slozku ' + $InstallDir) }
  exit 0
}
Stop-Dictation $InstallDir
if ($task) { Unregister-ScheduledTask -TaskName $script:TaskName -Confirm:$false; Say ('uloha ' + $script:TaskName + ' odregistrovana') }
if (Test-Path -LiteralPath $script:StartupLink) { Remove-Item -LiteralPath $script:StartupLink -Force; Say 'zastupce Po spusteni odstranen' }
if ($SmazatSoubory) {
  $left = Get-SupervisorProcesses $InstallDir
  if ($left.Count -gt 0) { Fail 'server porad bezi, slozku nemazu' }
  Remove-Item -LiteralPath $InstallDir -Recurse -Force
  Say ('slozka ' + $InstallDir + ' smazana')
} else {
  Say ('slozka ' + $InstallDir + ' zustava (model, zalohy configu); smazat ji jde parametrem -SmazatSoubory')
}
Say 'HOTOVO. Zavri a znovu spust Hermes Desktop.'
