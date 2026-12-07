# Spolecne funkce skriptu balicku diktovani (Windows PowerShell 5.1 i PowerShell 7).
# Nacita se z ostatnich skriptu:  . (Join-Path $PSScriptRoot '_common.ps1')
# Zpravy jsou cesky bez diakritiky, aby se v kazde konzoli zobrazily spravne.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # PowerShell 5.1 stahuje s ukazatelem prubehu mnohem pomaleji
try {
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { }
# Python a Hermes pisou UTF-8; bez tohoto by PowerShell 5.1 cetl jejich vystup v kodove strance konzole (rozbita cestina).
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
$env:PYTHONIOENCODING = 'utf-8'

$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:PackageRoot = Split-Path -Parent $PSScriptRoot
$script:TaskName = 'Hermes_Diktovani'
$script:PluginName = 'parakeet-diktovani'
$script:ProviderName = 'parakeet_diktovani'
$script:DefaultInstallDir = Join-Path $env:LOCALAPPDATA 'hermes-diktovani'
$script:StartupLink = Join-Path ([Environment]::GetFolderPath('Startup')) 'Hermes Diktovani.lnk'

function Say([string]$Message) {
  Write-Output ('[diktovani ' + (Get-Date -Format 'HH:mm:ss') + '] ' + $Message)
}

function Fail([string]$Message) {
  throw ('CHYBA: ' + $Message)
}

function Read-Json([string]$Path) {
  return ([IO.File]::ReadAllText($Path, $script:Utf8NoBom) | ConvertFrom-Json)
}

function Write-Utf8([string]$Path, [string]$Text) {
  [IO.File]::WriteAllText($Path, $Text, $script:Utf8NoBom)
}

function Get-Sha256([string]$Path) {
  return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Invoke-Native {
  # Spusti program, vrati vystup a kod. PowerShell 5.1 jinak bere text na stderr jako chybu skriptu.
  param([string]$Exe, [string[]]$Arguments = @(), [switch]$AllowFail)
  $old = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $out = @(& $Exe @Arguments 2>&1 | ForEach-Object { "$_" })
    $code = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $old
  }
  if (($code -ne 0) -and (-not $AllowFail)) {
    $tail = ($out | Select-Object -Last 15) -join [Environment]::NewLine
    Fail ((Split-Path -Leaf $Exe) + ' skoncil kodem ' + $code + [Environment]::NewLine + $tail)
  }
  return [pscustomobject]@{ Code = $code; Output = $out }
}

function Get-LastLine($Lines) {
  $text = @($Lines | Where-Object { "$_".Trim() -ne '' })
  if ($text.Count -eq 0) { return '' }
  return "$($text[$text.Count - 1])".Trim()
}

function Save-Download {
  # Stahne soubor a overi SHA256 (a velikost). Spatny soubor smaze a skonci chybou.
  param([string]$Url, [string]$Destination, [string]$Sha256, [long]$Bytes = 0)
  $want = $Sha256.ToLowerInvariant()
  if ((Test-Path -LiteralPath $Destination) -and ((Get-Sha256 $Destination) -eq $want)) {
    Say ('uz stazeno a overeno: ' + (Split-Path -Leaf $Destination))
    return
  }
  $part = $Destination + '.part'
  Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
  Say ('stahuji ' + $Url)
  $ok = $false
  $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
  if (Test-Path -LiteralPath $curl) {
    $r = Invoke-Native $curl @('-L', '--fail', '--silent', '--show-error', '--retry', '3', '--retry-delay', '5', '-o', $part, $Url) -AllowFail
    $ok = ($r.Code -eq 0)
    if (-not $ok) { Say ('curl selhal (kod ' + $r.Code + '), zkousim Invoke-WebRequest') }
  }
  if (-not $ok) { Invoke-WebRequest -Uri $Url -OutFile $part -UseBasicParsing }
  if (($Bytes -gt 0) -and ((Get-Item -LiteralPath $part).Length -ne $Bytes)) {
    $len = (Get-Item -LiteralPath $part).Length
    Remove-Item -LiteralPath $part -Force
    Fail ('stazeny soubor ma ' + $len + ' bajtu, ma mit ' + $Bytes + ': ' + $Url)
  }
  $got = Get-Sha256 $part
  if ($got -ne $want) {
    Remove-Item -LiteralPath $part -Force
    Fail ('kontrolni soucet nesedi: ' + $Url + ' (ma byt ' + $want + ', je ' + $got + ')')
  }
  Move-Item -LiteralPath $part -Destination $Destination -Force
  Say ('overeno SHA256: ' + (Split-Path -Leaf $Destination))
}

function Get-InstallInfo([string]$InstallDir) {
  $path = Join-Path $InstallDir 'install.json'
  if (-not (Test-Path -LiteralPath $path)) { Fail ('diktovani neni nainstalovane v ' + $InstallDir + ' (chybi install.json) - spust nejdriv scripts\install.ps1') }
  return (Read-Json $path)
}

function Get-Health([int]$Port) {
  try {
    return (Invoke-RestMethod -Uri ('http://127.0.0.1:' + $Port + '/health') -TimeoutSec 3 -UseBasicParsing -DisableKeepAlive)
  } catch {
    return $null
  }
}

function Wait-Health([int]$Port, [int]$Seconds = 180) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  do {
    $h = Get-Health $Port
    if ($h -and $h.ready) { return $h }
    if ($h -and $h.error) { Fail ('server hlasi chybu: ' + $h.error) }
    Start-Sleep -Seconds 2
  } while ((Get-Date) -lt $deadline)
  return $null
}

function Test-PortFree([int]$Port) {
  try {
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
    $listener.Start()
    $listener.Stop()
    return $true
  } catch {
    return $false
  }
}

function Get-SupervisorProcesses([string]$InstallDir) {
  $sup = (Join-Path $InstallDir 'supervisor.py').ToLowerInvariant()
  return @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
      Where-Object { $_.CommandLine -and $_.CommandLine.ToLowerInvariant().Contains($sup) })
}

function Stop-Dictation([string]$InstallDir) {
  # Zastavi ulohu i supervisor; supervisor ma kill-on-close job, takze s nim skonci i server.
  $task = Get-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue
  if ($task) { Stop-ScheduledTask -TaskName $script:TaskName -ErrorAction SilentlyContinue }
  foreach ($p in (Get-SupervisorProcesses $InstallDir)) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
  }
  Start-Sleep -Seconds 2
}

function Start-Dictation([string]$InstallDir, [string]$Mode, [string]$Pythonw) {
  if ($Mode -eq 'task') {
    Start-ScheduledTask -TaskName $script:TaskName
  } else {
    Start-Process -FilePath $Pythonw -ArgumentList @('-I', '-B', ('"' + (Join-Path $InstallDir 'supervisor.py') + '"')) -WorkingDirectory $InstallDir -WindowStyle Hidden
  }
}

function Find-Hermes {
  $cmd = Get-Command hermes -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  foreach ($candidate in @((Join-Path $env:LOCALAPPDATA 'hermes\bin\hermes.exe'), (Join-Path $env:LOCALAPPDATA 'hermes\bin\hermes.cmd'))) {
    if (Test-Path -LiteralPath $candidate) { return $candidate }
  }
  Fail 'nenasel jsem prikaz hermes (Hermes Agent musi byt nainstalovany)'
}

function Invoke-Hermes([string[]]$Arguments, [switch]$AllowFail) {
  return (Invoke-Native $script:Hermes $Arguments -AllowFail:$AllowFail)
}
