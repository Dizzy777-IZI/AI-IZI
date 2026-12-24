#Requires -Version 7.0
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

if (-not $IsWindows) {
  throw "This preflight is Windows-only. No report was written."
}
if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
  throw "LOCALAPPDATA is unavailable. Run from a normal Windows user session."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$reportRoot = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "PROJECT-IZI\Operator\Reports"))
$repoPrefix = $repoRoot.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
if ($reportRoot.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase) -or
    $reportRoot.Equals($repoRoot, [StringComparison]::OrdinalIgnoreCase)) {
  throw "Operator report output must remain outside the Git repository."
}

function Get-LocalToolReport {
  param([Parameter(Mandatory)][string]$Name)

  $command = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if (-not $command) {
    return [ordered]@{ available = $false; path = $null; version = $null }
  }

  $version = $null
  try {
    $output = (& $command.Source --version 2>$null | Out-String).Trim()
    $exitCode = $LASTEXITCODE
    if ($exitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($output)) {
      $version = ($output -replace "\s+", " ").Trim()
      if ($version.Length -gt 200) { $version = $version.Substring(0, 200) }
    }
  }
  catch {
    $version = $null
  }

  return [ordered]@{
    available = $true
    path = $command.Source
    version = $version
  }
}

function Test-LoopbackPortAvailable {
  param([Parameter(Mandatory)][int]$Port)

  $listener = $null
  try {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    $listener.Start()
    return $true
  }
  catch {
    return $false
  }
  finally {
    if ($listener) {
      try { $listener.Stop() } catch {}
    }
  }
}

try {
  $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
}
catch {
  throw "Could not read Windows version metadata. Error type: $($_.Exception.GetType().Name)"
}

$toolNames = @(
  "pwsh", "powershell", "git", "node", "npm", "codex", "supabase", "docker",
  "psql", "pg_dump", "pg_restore", "postgres", "initdb", "deno", "gh"
)
$tools = [ordered]@{}
foreach ($name in $toolNames) {
  $tools[$name] = Get-LocalToolReport -Name $name
}
$tools["powershell_7_running"] = [ordered]@{
  available = ($PSVersionTable.PSVersion.Major -ge 7)
  version = $PSVersionTable.PSVersion.ToString()
}

# Explicit npipe forces the local Docker Desktop engine, never a remote context.
$dockerEngine = [ordered]@{
  reachable = $false
  server_version = $null
  status = "NOT_AVAILABLE"
}
$dockerCommand = Get-Command -Name docker -CommandType Application -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($dockerCommand) {
  try {
    $dockerOutput = (& $dockerCommand.Source -H "npipe:////./pipe/docker_engine" info --format "{{.ServerVersion}}" 2>$null | Out-String).Trim()
    $dockerExit = $LASTEXITCODE
    if ($dockerExit -eq 0 -and -not [string]::IsNullOrWhiteSpace($dockerOutput)) {
      $dockerEngine = [ordered]@{
        reachable = $true
        server_version = $dockerOutput
        status = "LOCAL_ENGINE_REACHABLE"
      }
    }
    else {
      $dockerEngine.status = "LOCAL_ENGINE_NOT_REACHABLE"
    }
  }
  catch {
    $dockerEngine.status = "LOCAL_ENGINE_PROBE_FAILED"
  }
}

$composeVersion = $null
if ($dockerCommand) {
  try {
    $composeOutput = (& $dockerCommand.Source compose version 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($composeOutput)) {
      $composeVersion = ($composeOutput -replace "\s+", " ").Trim()
      if ($composeVersion.Length -gt 200) { $composeVersion = $composeVersion.Substring(0, 200) }
    }
  }
  catch {
    $composeVersion = $null
  }
}

$driveRoot = [IO.Path]::GetPathRoot($env:LOCALAPPDATA)
$mountPoint = $driveRoot.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
$diskReport = [ordered]@{
  mount_point = $mountPoint
  total_bytes = $null
  free_bytes = $null
}
try {
  $deviceId = $mountPoint.Replace("\", "")
  $disk = Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DeviceID='$deviceId'" -ErrorAction Stop
  if ($disk) {
    $diskReport.total_bytes = [int64]$disk.Size
    $diskReport.free_bytes = [int64]$disk.FreeSpace
  }
}
catch {}

$bitLockerReport = [ordered]@{
  mount_point = $mountPoint
  cmdlet_available = $false
  volume_status = "UNKNOWN"
  protection_status = "UNKNOWN"
  encryption_percentage = $null
  verified_fully_encrypted = $false
}
$bitLockerCommand = Get-Command -Name Get-BitLockerVolume -ErrorAction SilentlyContinue
if ($bitLockerCommand) {
  $bitLockerReport.cmdlet_available = $true
  try {
    $volume = Get-BitLockerVolume -MountPoint $mountPoint -ErrorAction Stop
    if ($volume) {
      $volumeStatus = [string]$volume.VolumeStatus
      $protectionStatus = [string]$volume.ProtectionStatus
      $percentage = [int]$volume.EncryptionPercentage
      $bitLockerReport.volume_status = $volumeStatus
      $bitLockerReport.protection_status = $protectionStatus
      $bitLockerReport.encryption_percentage = $percentage
      $bitLockerReport.verified_fully_encrypted = (
        $volumeStatus -eq "FullyEncrypted" -and
        $protectionStatus -eq "On" -and
        $percentage -eq 100
      )
    }
  }
  catch {
    $bitLockerReport.volume_status = "QUERY_FAILED"
    $bitLockerReport.protection_status = $_.Exception.GetType().Name
  }
}

$gitReport = [ordered]@{
  repository_root = $repoRoot
  current_directory = (Get-Location).Path
  branch = $null
  head_sha = $null
  working_tree_clean = $null
  changed_path_count = $null
}
$gitCommand = Get-Command -Name git -CommandType Application -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($gitCommand) {
  try {
    $gitRoot = (& $gitCommand.Source -C $repoRoot rev-parse --show-toplevel 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($gitRoot)) {
      $gitReport.branch = (& $gitCommand.Source -C $repoRoot branch --show-current 2>$null | Out-String).Trim()
      $gitReport.head_sha = (& $gitCommand.Source -C $repoRoot rev-parse HEAD 2>$null | Out-String).Trim()
      $statusLines = @(& $gitCommand.Source -C $repoRoot status --porcelain=v1 --untracked-files=normal 2>$null)
      $gitReport.changed_path_count = $statusLines.Count
      $gitReport.working_tree_clean = ($statusLines.Count -eq 0)
    }
  }
  catch {}
}

$chatGptApps = @()
try {
  $chatGptApps = @(Get-StartApps -ErrorAction Stop |
    Where-Object { $_.Name -match "ChatGPT" } |
    Select-Object -ExpandProperty Name -Unique)
}
catch {}

$runningClientProcesses = @()
try {
  $runningClientProcesses = @(Get-Process -Name "ChatGPT", "Codex" -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty ProcessName -Unique)
}
catch {}

$ports = @()
foreach ($port in 54320..54329) {
  $ports += [pscustomobject]@{
    port = $port
    loopback_bind_available = Test-LoopbackPortAvailable -Port $port
  }
}

New-Item -ItemType Directory -Path $reportRoot -Force | Out-Null
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls.exe $reportRoot /inheritance:r /grant:r "$($identity):(OI)(CI)F" "SYSTEM:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "Could not restrict local operator report folder permissions."
}

$report = [ordered]@{
  generated_at_utc = [DateTime]::UtcNow.ToString("o")
  scope = "Local read-only preflight; no software installation, network requests, database connections, or production changes."
  host = [ordered]@{
    windows_caption = $os.Caption
    windows_version = $os.Version
    windows_build = $os.BuildNumber
    architecture = $os.OSArchitecture
    powershell_version = $PSVersionTable.PSVersion.ToString()
  }
  tools = $tools
  docker_engine = $dockerEngine
  docker_compose_version = $composeVersion
  git = $gitReport
  chatgpt_desktop_apps = $chatGptApps
  running_client_processes = $runningClientProcesses
  codex_authentication = "NOT_INSPECTED; sign in through the official local client. Credential stores are not read."
  local_supabase_ports = $ports
  local_appdata_volume = $diskReport
  bitlocker = $bitLockerReport
  gate0_export_precondition_met = [bool]$bitLockerReport.verified_fully_encrypted
  limitations = @(
    "Tool presence/version checks are not proof of a working Supabase local stack.",
    "Port checks bind only to IPv4 loopback and release immediately; no listener remains open.",
    "ChatGPT/Codex account authentication is intentionally not inspected.",
    "No database data is downloaded, exported, restored, or modified."
  )
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmssfff"
$outputPath = Join-Path $reportRoot "izi-local-operator-preflight-$stamp.json"
$report | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $outputPath -Encoding utf8

Write-Host "Local Operator preflight report: $outputPath"
Write-Host "Git branch: $($gitReport.branch); working tree clean: $($gitReport.working_tree_clean)"
Write-Host "PowerShell 7: $($PSVersionTable.PSVersion); Docker Engine: $($dockerEngine.status)"
Write-Host "BitLocker verified fully encrypted: $($bitLockerReport.verified_fully_encrypted)"
Write-Host "No tools were installed and no network/database operation was performed."
