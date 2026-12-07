<#
.SYNOPSIS
  Kontrola diktovani: bezi server, je ready, prepise zkusebni nahravku (soubor i zive), a jak je nastaveny Hermes.

.DESCRIPTION
  Nic nemeni. Vypise stav ulohy Hermes_Diktovani, /health serveru, vysledek zkusebniho prepisu (verejna veta z FLEURS)
  a nastaveni stt.provider v Hermesu. Kdyz server nebezi, vypise posledni radky jeho logu (log neobsahuje zadny text
  diktatu). Navratovy kod 0 = vse v poradku.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check.ps1
#>
param(
  [string]$InstallDir = '',
  [switch]$NoStream
)
. (Join-Path $PSScriptRoot '_common.ps1')
if (-not $InstallDir) { $InstallDir = $script:DefaultInstallDir }
$info = Get-InstallInfo $InstallDir
$port = [int]$info.port
$task = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
if ($task) { Say ('uloha ' + $script:TaskName + ': ' + $task.State) } elseif (Test-Path -LiteralPath $script:StartupLink) { Say 'spousteni: zastupce ve slozce Po spusteni' } else { Say 'spousteni po prihlaseni: NENI nastavene' }
$sup = Get-SupervisorProcesses $InstallDir
Say ('supervisor bezi: ' + ($sup.Count -gt 0))
$h = Get-Health $port
if (-not $h) {
  Say ('server na portu ' + $port + ' neodpovida. Posledni radky logu:')
  foreach ($log in @('logs\supervisor.log', 'logs\server.log', 'logs\stdio.log')) {
    $p = Join-Path $InstallDir $log
    if (Test-Path -LiteralPath $p) { Write-Output ('--- ' + $log); Get-Content -LiteralPath $p -Tail 8 | ForEach-Object { Write-Output ('  ' + $_) } }
  }
  exit 1
}
$args2 = @('-I', '-B', (Join-Path $InstallDir 'check_server.py'), '--port', [string]$port)
if ($NoStream) { $args2 += '--no-stream' }
$r = Invoke-Native ([string]$info.venv_python) $args2 -AllowFail
$r.Output | ForEach-Object { Write-Output ('  ' + $_) }
try {
  $script:Hermes = Find-Hermes
  $p = Get-LastLine (Invoke-Hermes @('config', 'get', 'stt.provider') -AllowFail).Output
  $s = Get-LastLine (Invoke-Hermes @('config', 'get', 'stt.streaming') -AllowFail).Output
  Say ('Hermes: stt.provider = ' + $p + ', stt.streaming = ' + $s)
  if ($p -ne $script:ProviderName) { Say 'Hermes zatim mistni diktovani nepouziva (spust scripts\enable-in-hermes.ps1)' }
} catch {
  Say ('Hermes jsem nezkontroloval: ' + $_.Exception.Message)
}
exit $r.Code
