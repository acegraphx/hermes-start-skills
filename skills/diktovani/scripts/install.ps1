<#
.SYNOPSIS
  Krok 1 ze 2: nainstaluje mistni server diktovani (Parakeet na CPU) a spusti ho. Hermes zatim nemeni.

.DESCRIPTION
  Stahne a overi (SHA256) runtime whisper.cpp b5907, model, uv a Python 3.12, vytvori vlastni venv,
  nakopiruje server, zaregistruje ulohu Hermes_Diktovani (po prihlaseni, skryta) a overi /health a zkusebni prepis.
  Vse je ve slozce -InstallDir (vychozi %LOCALAPPDATA%\hermes-diktovani). Spousti se bez prav spravce.
  Opakovane spusteni je bezpecne: overene soubory se nestahuji znovu, vlastni slovnik dictionary.json zustava.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install.ps1
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install.ps1 -ModelFile D:\ggml-parakeet-tdt-0.6b-v3-cs-a3-q4_k.bin
#>
param(
  [string]$InstallDir = '',
  [int]$Port = 0,
  [string]$ModelFile = '',
  [string]$ModelUrl = '',
  [int]$Threads = 0,
  [switch]$NoTask,
  [switch]$NoStart,
  [switch]$NoCheck
)
. (Join-Path $PSScriptRoot '_common.ps1')
if (-not $InstallDir) { $InstallDir = $script:DefaultInstallDir }
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$assets = Join-Path $script:PackageRoot 'assets'
$dl = Read-Json (Join-Path $script:PackageRoot 'downloads.json')
$model = Read-Json (Join-Path $script:PackageRoot 'model.json')
Say ('instalace do ' + $InstallDir)

# --- 0. kontrola pocitace ---------------------------------------------------------------------------------------
if ($PSVersionTable.PSVersion.Major -lt 5) { Fail 'potrebuji Windows PowerShell 5.1 nebo novejsi' }
if (-not [Environment]::Is64BitOperatingSystem) { Fail 'potrebuji 64bitova Windows' }
$arch = $env:PROCESSOR_ARCHITECTURE
if ($env:PROCESSOR_ARCHITEW6432) { $arch = $env:PROCESSOR_ARCHITEW6432 }
if ($arch -ne 'AMD64') { Fail ('balik je zatim jen pro procesory x64 (Intel/AMD), tento pocitac hlasi ' + $arch) }
if (-not ('DiktovaniCpu' -as [type])) {
  Add-Type -Name DiktovaniCpu -Namespace '' -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool IsProcessorFeaturePresent(uint feature);'
}
$avx2 = [DiktovaniCpu]::IsProcessorFeaturePresent(40)   # PF_AVX2_INSTRUCTIONS_AVAILABLE
$cpus = @(Get-CimInstance Win32_Processor)
$cores = [int](($cpus | Measure-Object -Property NumberOfCores -Sum).Sum)
$logical = [int](($cpus | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum)
$ramGB = [Math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
Say ('CPU: ' + $cpus[0].Name.Trim() + ', jader ' + $cores + ', vlaken ' + $logical + ', AVX2 ' + $avx2 + ', RAM ' + $ramGB + ' GB')
if ($cores -lt 4) { Say 'POZOR: mene nez 4 fyzicka jadra. Namereno je to na 4 jadrech; zive diktovani muze zaostavat.' }
if ($ramGB -lt 8) { Say 'POZOR: mene nez 8 GB RAM. Server sam bere asi 0,8 GB, ale vedle Hermesu a prohlizece muze byt malo pameti.' }
if (-not $avx2) { Say 'POZOR: procesor nehlasi AVX2; prepis bude vyrazne pomalejsi, nez bylo namereno.' }
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
$drive = [IO.Path]::GetPathRoot($InstallDir)
$freeGB = [Math]::Round((New-Object IO.DriveInfo($drive)).AvailableFreeSpace / 1GB, 1)
if ($freeGB -lt 2) { Fail ('na disku ' + $drive + ' je jen ' + $freeGB + ' GB volneho mista, potrebuji aspon 2 GB') }
if ($Threads -le 0) { $Threads = [Math]::Max(1, [Math]::Min(4, $cores)) }

$old = $null
$infoPath = Join-Path $InstallDir 'install.json'
if (Test-Path -LiteralPath $infoPath) { $old = Read-Json $infoPath }
if ($Port -le 0) {
  if ($old -and $old.port) {
    $Port = [int]$old.port
  } else {
    foreach ($p in 8017..8030) { if (Test-PortFree $p) { $Port = $p; break } }
    if ($Port -le 0) { Fail 'porty 8017 az 8030 jsou obsazene; zadej volny port parametrem -Port' }
  }
}
Say ('port ' + $Port + ', vlaken ' + $Threads)

foreach ($d in @('runtime', 'model', 'python', 'tools', 'server', 'hunspell', 'logs', 'backup', 'test-audio', 'downloads')) {
  New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir $d) | Out-Null
}
if ($old) { Stop-Dictation $InstallDir }   # opakovana instalace: nejdriv zastavit bezici server

# --- 1. runtime whisper.cpp ------------------------------------------------------------------------------------
$zip = Join-Path $InstallDir 'downloads\whisper-bin-x64.zip'
Save-Download $dl.runtime.url $zip $dl.runtime.sha256 ([long]$dl.runtime.bytes)
$runtime = Join-Path $InstallDir 'runtime'
$dll = Get-ChildItem -LiteralPath $runtime -Recurse -Filter 'parakeet.dll' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $dll) {
  Expand-Archive -LiteralPath $zip -DestinationPath $runtime -Force
  $dll = Get-ChildItem -LiteralPath $runtime -Recurse -Filter 'parakeet.dll' | Select-Object -First 1
}
if (-not $dll) { Fail 'v runtime chybi parakeet.dll' }
$runtimeDir = $dll.DirectoryName
foreach ($need in @('ggml.dll', 'ggml-base.dll')) {
  if (-not (Test-Path -LiteralPath (Join-Path $runtimeDir $need))) { Fail ('v runtime chybi ' + $need) }
}
Say ('runtime: ' + $runtimeDir)

# --- 2. model ---------------------------------------------------------------------------------------------------
$modelPath = Join-Path $InstallDir 'model\parakeet-cs-q4_k.bin'
$want = ([string]$model.sha256).ToLowerInvariant()
if ((Test-Path -LiteralPath $modelPath) -and ((Get-Sha256 $modelPath) -eq $want)) {
  Say ('model uz je na miste a overeny (' + $model.version + ')')
} elseif ($ModelFile) {
  Say ('kopiruji model z ' + $ModelFile)
  Copy-Item -LiteralPath $ModelFile -Destination ($modelPath + '.part') -Force
  if ((Get-Sha256 ($modelPath + '.part')) -ne $want) { Remove-Item -LiteralPath ($modelPath + '.part') -Force; Fail ('model ' + $ModelFile + ' nema ocekavany SHA256 ' + $want) }
  Move-Item -LiteralPath ($modelPath + '.part') -Destination $modelPath -Force
} else {
  $url = $model.url
  if ($ModelUrl) { $url = $ModelUrl }
  Save-Download $url $modelPath $want ([long]$model.bytes)
}
Copy-Item -LiteralPath (Join-Path $script:PackageRoot 'model.json') -Destination (Join-Path $InstallDir 'model\model.json') -Force

# --- 3. uv, Python 3.12, venv a knihovny ------------------------------------------------------------------------
$uvZip = Join-Path $InstallDir 'downloads\uv.zip'
Save-Download $dl.uv.url $uvZip $dl.uv.sha256 ([long]$dl.uv.bytes)
$uvDir = Join-Path $InstallDir 'tools\uv'
$uv = Join-Path $uvDir 'uv.exe'
if (-not (Test-Path -LiteralPath $uv)) { Expand-Archive -LiteralPath $uvZip -DestinationPath $uvDir -Force }
$found = Get-ChildItem -LiteralPath $uvDir -Recurse -Filter 'uv.exe' | Select-Object -First 1
if (-not $found) { Fail 'v archivu uv chybi uv.exe' }
$uv = $found.FullName
$env:UV_PYTHON_INSTALL_DIR = Join-Path $InstallDir 'python'
$env:UV_CACHE_DIR = Join-Path $InstallDir 'downloads\uv-cache'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_NO_CONFIG = '1'
Say ('instaluji Python ' + $dl.python.request + ' (uv ' + $dl.uv.version + ')')
Invoke-Native $uv @('python', 'install', $dl.python.request, '--install-dir', $env:UV_PYTHON_INSTALL_DIR, '--no-bin', '--no-registry') | Out-Null
$pyDir = Get-ChildItem -LiteralPath $env:UV_PYTHON_INSTALL_DIR -Directory | Where-Object { $_.Name -like ('cpython-' + $dl.python.request + '*windows-x86_64*') } | Sort-Object Name | Select-Object -Last 1
if (-not $pyDir) { Fail 'Python se nenainstaloval' }
$python = Join-Path $pyDir.FullName 'python.exe'
$pythonw = Join-Path $pyDir.FullName 'pythonw.exe'
$venv = Join-Path $InstallDir 'venv'
$venvPy = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPy)) {
  Invoke-Native $uv @('venv', '--python', $python, $venv) | Out-Null
}
Say 'instaluji knihovny serveru (pevne verze s kontrolnimi soucty)'
Invoke-Native $uv @('pip', 'install', '--python', $venvPy, '--require-hashes', '-r', (Join-Path $assets 'server\requirements-windows.txt')) | Out-Null
Remove-Item -LiteralPath $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue   # mezipamet uz neni potreba

# --- 4. cesky slovnik hunspell (oprava velkych pismen po pauze; bez nej server bezi, jen bez teto opravy) --------
foreach ($f in $dl.hunspell_cs) {
  try {
    Save-Download $f.url (Join-Path $InstallDir ('hunspell\' + $f.file)) $f.sha256 ([long]$f.bytes)
  } catch {
    Say ('POZOR: slovnik ' + $f.file + ' se nestahl (' + $_.Exception.Message + '); diktovani pobezi bez opravy velkych pismen')
  }
}

# --- 5. server ---------------------------------------------------------------------------------------------------
foreach ($f in @('server.py', 'parakeet_ggml.py', 'textfix.py')) {
  Copy-Item -LiteralPath (Join-Path $assets ('server\' + $f)) -Destination (Join-Path $InstallDir ('server\' + $f)) -Force
}
foreach ($f in @('run_server.py', 'supervisor.py', 'check_server.py')) {
  Copy-Item -LiteralPath (Join-Path $assets ('server\' + $f)) -Destination (Join-Path $InstallDir $f) -Force
}
$dict = Join-Path $InstallDir 'dictionary.json'
if (-not (Test-Path -LiteralPath $dict)) { Copy-Item -LiteralPath (Join-Path $assets 'server\dictionary.json') -Destination $dict }
Copy-Item -Path (Join-Path $assets 'test-audio\*') -Destination (Join-Path $InstallDir 'test-audio') -Force
$envText = [IO.File]::ReadAllText((Join-Path $assets 'server\server.env.template'), $script:Utf8NoBom)
$envText = $envText.Replace('{{BASE}}\runtime\Release', $runtimeDir).Replace('{{BASE}}', $InstallDir)
$envText = $envText.Replace('{{PORT}}', [string]$Port).Replace('{{THREADS}}', [string]$Threads).Replace('{{VARIANT}}', [string]$model.version)
Write-Utf8 (Join-Path $InstallDir 'server.env') $envText.Replace("`r`n", "`n").Replace("`n", "`r`n")
Say 'server a server.env pripraveny'

# --- 6. spousteni po prihlaseni ----------------------------------------------------------------------------------
$mode = 'manual'
if (-not $NoTask) {
  $esc = { param($s) [Security.SecurityElement]::Escape([string]$s) }
  $me = [Security.Principal.WindowsIdentity]::GetCurrent()
  $xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Hermes Desktop - mistni diktovani (Parakeet na CPU) na 127.0.0.1:$Port. Supervisor restartuje server s odstupem 5 s az 5 min. Navrat: scripts\rollback.ps1 balicku diktovani.</Description>
    <URI>\$($script:TaskName)</URI>
  </RegistrationInfo>
  <Principals>
    <Principal id="Author">
      <UserId>$(& $esc $me.User.Value)</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <RestartOnFailure>
      <Count>3</Count>
      <Interval>PT5M</Interval>
    </RestartOnFailure>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Hidden>true</Hidden>
    <Priority>7</Priority>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <UseUnifiedSchedulingEngine>true</UseUnifiedSchedulingEngine>
  </Settings>
  <Triggers>
    <LogonTrigger>
      <UserId>$(& $esc $me.Name)</UserId>
      <Delay>PT20S</Delay>
    </LogonTrigger>
  </Triggers>
  <Actions Context="Author">
    <Exec>
      <Command>$(& $esc $pythonw)</Command>
      <Arguments>-I -B "$(& $esc (Join-Path $InstallDir 'supervisor.py'))"</Arguments>
      <WorkingDirectory>$(& $esc $InstallDir)</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
  try {
    Register-ScheduledTask -TaskName $script:TaskName -Xml $xml -Force | Out-Null
    $mode = 'task'
    Remove-Item -LiteralPath $script:StartupLink -Force -ErrorAction SilentlyContinue
    Say ('uloha ' + $script:TaskName + ' zaregistrovana (spusti server po kazdem prihlaseni)')
  } catch {
    Say ('uloha se nezaregistrovala (' + $_.Exception.Message + '); pouziji zastupce ve slozce Po spusteni')
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($script:StartupLink)
    $link.TargetPath = $pythonw
    $link.Arguments = '-I -B "' + (Join-Path $InstallDir 'supervisor.py') + '"'
    $link.WorkingDirectory = $InstallDir
    $link.WindowStyle = 7
    $link.Description = 'Hermes - mistni diktovani (Parakeet)'
    $link.Save()
    $mode = 'startup'
  }
}

$info = [ordered]@{
  schema = 1; package_version = '1.0.0'; installed_at = (Get-Date).ToString('s'); install_dir = $InstallDir; port = $Port
  threads = $Threads; start_mode = $mode; python = $python; pythonw = $pythonw; venv_python = $venvPy; runtime = $runtimeDir
  model_version = [string]$model.version; model_sha256 = $want; uv_version = [string]$dl.uv.version
}
Write-Utf8 $infoPath (($info | ConvertTo-Json) + "`r`n")

# --- 7. start a kontrola -----------------------------------------------------------------------------------------
if ($NoStart) { Say 'server nespoustim (-NoStart). HOTOVO.'; exit 0 }
Start-Dictation $InstallDir $mode $pythonw
Say 'cekam, az server nacte model (obvykle do 20 s)'
$h = Wait-Health $Port 180
if (-not $h) { Fail ('server na portu ' + $Port + ' neodpovida; podivej se do ' + (Join-Path $InstallDir 'logs')) }
Say ('server bezi: ready, model ' + $h.variant + ', vlaken ' + $h.cpu_threads + ', nacteni ' + $h.load_seconds + ' s')
if (-not $NoCheck) {
  $r = Invoke-Native $venvPy @('-I', '-B', (Join-Path $InstallDir 'check_server.py'), '--port', [string]$Port) -AllowFail
  $r.Output | ForEach-Object { Write-Output ('  ' + $_) }
  if ($r.Code -ne 0) { Fail 'kontrola prepisu neprosla (viz radky vyse)' }
}
Say ('HOTOVO: server diktovani bezi na 127.0.0.1:' + $Port + '. Dalsi krok: scripts\enable-in-hermes.ps1')
