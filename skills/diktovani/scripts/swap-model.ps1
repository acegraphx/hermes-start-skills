<#
.SYNOPSIS
  Vymeni model diktovani za novou verzi (nebo vrati predchozi). Hermes ani plugin se nemeni.

.DESCRIPTION
  Bez parametru pouzije model.json z tohoto balicku (adresa, SHA256, verze): po aktualizaci balicku tedy staci
  spustit tento skript. Novy soubor se nejdriv stahne a overi, teprve potom se zastavi server (jen kdyz zrovna nikdo
  nediktuje), stary model se prejmenuje na .prev, novy prijde na jeho misto, server se spusti a projde kontrolou.
  Kdyz kontrola neprojde, skript sam vrati predchozi model. -Revert vrati predchozi model rucne.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\swap-model.ps1
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\swap-model.ps1 -ModelFile D:\novy-model.bin -Sha256 <hash> -Version cs-a3-q4_k
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\swap-model.ps1 -Revert
#>
param(
  [string]$InstallDir = '',
  [string]$ModelFile = '',
  [string]$ModelUrl = '',
  [string]$Sha256 = '',
  [string]$Version = '',
  [long]$Bytes = 0,
  [switch]$Revert
)
. (Join-Path $PSScriptRoot '_common.ps1')
if (-not $InstallDir) { $InstallDir = $script:DefaultInstallDir }
$info = Get-InstallInfo $InstallDir
$port = [int]$info.port
$cur = Join-Path $InstallDir 'model\parakeet-cs-q4_k.bin'
$prev = $cur + '.prev'
$new = $cur + '.new'
$envPath = Join-Path $InstallDir 'server.env'
$metaPath = Join-Path $InstallDir 'model\model.json'

function Set-Variant([string]$Value) {
  $lines = [IO.File]::ReadAllLines($envPath, $script:Utf8NoBom) | ForEach-Object { if ($_ -like 'PARAKEET_VARIANT=*') { 'PARAKEET_VARIANT=' + $Value } else { $_ } }
  Write-Utf8 $envPath (($lines -join "`r`n") + "`r`n")
}

function Wait-Idle {
  for ($i = 0; $i -lt 60; $i++) {
    $h = Get-Health $port
    if ((-not $h) -or (($h.active_streams -eq 0) -and ($h.active_files -eq 0))) { return }
    if ($i -eq 0) { Say 'nekdo prave diktuje nebo se prepisuje hlasovka, cekam' }
    Start-Sleep -Seconds 5
  }
  Fail 'server je 5 minut porad zaneprazdneny; zkus to pozdeji'
}

function Restart-And-Check {
  Start-Dictation $InstallDir ([string]$info.start_mode) ([string]$info.pythonw)
  $h = Wait-Health $port 180
  if (-not $h) { return $false }
  $r = Invoke-Native ([string]$info.venv_python) @('-I', '-B', (Join-Path $InstallDir 'check_server.py'), '--port', [string]$port) -AllowFail
  $r.Output | ForEach-Object { Write-Output ('  ' + $_) }
  return ($r.Code -eq 0)
}

if ($Revert) {
  if (-not (Test-Path -LiteralPath $prev)) { Fail 'predchozi model (.prev) neexistuje' }
  Wait-Idle
  Stop-Dictation $InstallDir
  $tmp = $cur + '.swap'
  Move-Item -LiteralPath $cur -Destination $tmp -Force
  Move-Item -LiteralPath $prev -Destination $cur -Force
  Move-Item -LiteralPath $tmp -Destination $prev -Force
  if (Test-Path -LiteralPath ($metaPath + '.prev')) {
    $m = Read-Json ($metaPath + '.prev')
    Copy-Item -LiteralPath $metaPath -Destination ($metaPath + '.swap') -Force
    Copy-Item -LiteralPath ($metaPath + '.prev') -Destination $metaPath -Force
    Move-Item -LiteralPath ($metaPath + '.swap') -Destination ($metaPath + '.prev') -Force
    Set-Variant ([string]$m.version)
  }
  if (Restart-And-Check) { Say 'HOTOVO: vracen predchozi model' } else { Fail 'po vraceni modelu kontrola neprosla, viz scripts\check.ps1' }
  exit 0
}

$meta = Read-Json (Join-Path $script:PackageRoot 'model.json')
if (-not $Sha256) { $Sha256 = [string]$meta.sha256 }
if (-not $Version) { $Version = [string]$meta.version }
if ((-not $ModelFile) -and (-not $ModelUrl)) { $ModelUrl = [string]$meta.url; if ($Bytes -le 0) { $Bytes = [long]$meta.bytes } }
$want = $Sha256.ToLowerInvariant()
if ((Test-Path -LiteralPath $cur) -and ((Get-Sha256 $cur) -eq $want)) { Say ('model ' + $Version + ' uz je nasazeny, nic nemenim'); exit 0 }

if ($ModelFile) {
  Copy-Item -LiteralPath $ModelFile -Destination ($new + '.part') -Force
  if ((Get-Sha256 ($new + '.part')) -ne $want) { Remove-Item -LiteralPath ($new + '.part') -Force; Fail ('soubor ' + $ModelFile + ' nema SHA256 ' + $want) }
  Move-Item -LiteralPath ($new + '.part') -Destination $new -Force
} else {
  Save-Download $ModelUrl $new $want $Bytes
}
Say ('novy model ' + $Version + ' je stazeny a overeny')
Wait-Idle
Stop-Dictation $InstallDir
if (Test-Path -LiteralPath $cur) { Move-Item -LiteralPath $cur -Destination $prev -Force }
Move-Item -LiteralPath $new -Destination $cur -Force
if (Test-Path -LiteralPath $metaPath) { Copy-Item -LiteralPath $metaPath -Destination ($metaPath + '.prev') -Force }
$newMeta = [ordered]@{ schema = 1; version = $Version; sha256 = $want; installed_at = (Get-Date).ToString('s') }
if ($ModelUrl -and ($ModelUrl -eq [string]$meta.url)) { $newMeta = $meta }
Write-Utf8 $metaPath (($newMeta | ConvertTo-Json) + "`r`n")
Set-Variant $Version
Say 'server spoustim s novym modelem'
if (Restart-And-Check) {
  Say ('HOTOVO: nasazen model ' + $Version + '; predchozi zustava jako .prev (vraceni: swap-model.ps1 -Revert)')
  exit 0
}
Say 'kontrola s novym modelem neprosla, vracim predchozi model'
Stop-Dictation $InstallDir
Move-Item -LiteralPath $cur -Destination ($cur + '.failed') -Force
Move-Item -LiteralPath $prev -Destination $cur -Force
if (Test-Path -LiteralPath ($metaPath + '.prev')) { Copy-Item -LiteralPath ($metaPath + '.prev') -Destination $metaPath -Force; Set-Variant ([string](Read-Json $metaPath).version) }
if (Restart-And-Check) { Fail 'novy model neprosel kontrolou; predchozi model je zpet a funguje' }
Fail 'novy model neprosel kontrolou a ani predchozi nebezi - spust scripts\check.ps1'
