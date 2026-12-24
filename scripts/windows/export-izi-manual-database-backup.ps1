#Requires -Version 7.0
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ExpectedProjectRef = "uwbcujjekbxtieockjyd"
$ExpectedRegion = "ap-southeast-1"
$ApiUri = "https://api.supabase.com/v1/projects/$ExpectedProjectRef"

if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
  throw "LOCALAPPDATA is unavailable. Run this script from a normal Windows user session."
}
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$backupRoot = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "PROJECT-IZI\Backups"))
$repoPrefix = $repoRoot.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
if ($backupRoot.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase) -or $backupRoot.Equals($repoRoot, [StringComparison]::OrdinalIgnoreCase)) {
  throw "Backup output must remain outside the Git repository."
}

$cli = Get-Command supabase -ErrorAction SilentlyContinue
if (-not $cli) {
  throw "Supabase CLI is not installed. Install/use the official CLI locally; this script does not install software or change production."
}
$docker = Get-Command docker -ErrorAction SilentlyContinue
if (-not $docker) {
  throw "Docker is unavailable. Supabase CLI db dump runs pg_dump in a container; install/use an existing local Docker engine at no cost before running this script."
}
& $docker.Source info *> $null
if ($LASTEXITCODE -ne 0) {
  throw "Docker engine is not running. No database connection or export was attempted."
}

New-Item -ItemType Directory -Path $backupRoot -Force | Out-Null
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls.exe $backupRoot /inheritance:r /grant:r "$($identity):(OI)(CI)F" "SYSTEM:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "Could not restrict backup-folder permissions. No database connection or export was attempted."
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$outputDirectory = Join-Path $backupRoot "izi-db-export-$stamp"
if (Test-Path -LiteralPath $outputDirectory) {
  throw "Backup directory already exists; refusing to overwrite it."
}
New-Item -ItemType Directory -Path $outputDirectory | Out-Null

# Use an isolated temporary CLI workspace containing only the reviewed config.
# This guarantees there is no supabase/.temp linked-project metadata that could
# cause CLI v3 to ignore SUPABASE_DB_PASSWORD when --remote points elsewhere.
$cliWorkspace = Join-Path $env:TEMP ("izi-db-dump-workspace-" + [guid]::NewGuid().ToString("N"))
$cliSupabaseDir = Join-Path $cliWorkspace "supabase"
New-Item -ItemType Directory -Path $cliSupabaseDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $repoRoot "supabase\config.toml") -Destination (Join-Path $cliSupabaseDir "config.toml")
if (Test-Path -LiteralPath (Join-Path $cliSupabaseDir ".temp")) {
  throw "Temporary CLI workspace unexpectedly contains linked-project metadata."
}

$secureToken = $null
$secureDbPassword = $null
$tokenPointer = [IntPtr]::Zero
$passwordPointer = [IntPtr]::Zero
$plainToken = $null
$plainDbPassword = $null
$priorToken = $env:SUPABASE_ACCESS_TOKEN
$priorDbPassword = $env:SUPABASE_DB_PASSWORD
$success = $false

try {
  $secureToken = Read-Host "Scoped Supabase token (Project settings Read only; entered securely)" -AsSecureString
  if ($null -eq $secureToken -or $secureToken.Length -eq 0) {
    throw "A scoped Supabase token is required."
  }
  $secureDbPassword = Read-Host "Database password for the Singapore PROJECT-IZI database (entered securely; never paste into chat)" -AsSecureString
  if ($null -eq $secureDbPassword -or $secureDbPassword.Length -eq 0) {
    throw "Database password is required for the logical export."
  }

  $tokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
  $passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureDbPassword)
  $plainToken = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPointer)
  $plainDbPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
  # Environment variables are inherited by the CLI process; neither credential
  # is placed in a command-line argument, file, transcript, or repository.
  $env:SUPABASE_ACCESS_TOKEN = $plainToken
  $env:SUPABASE_DB_PASSWORD = $plainDbPassword

  try {
    $project = Invoke-RestMethod -Method Get -Uri $ApiUri -Headers @{ Authorization = "Bearer $plainToken"; Accept = "application/json" } -TimeoutSec 30 -MaximumRedirection 0
  }
  catch {
    $status = $null
    if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
      try { $status = [int]$_.Exception.Response.StatusCode } catch { $status = $null }
    }
    throw "Project identity check failed (HTTP $status). Ensure Project settings Read permission and exact project access."
  }

  if ($project.id -ne $ExpectedProjectRef -or $project.region -ne $ExpectedRegion -or $project.status -ne "ACTIVE_HEALTHY") {
    throw "Project identity/status mismatch. Expected active project $ExpectedProjectRef in $ExpectedRegion; refusing export."
  }
  $postgresVersion = [string]$project.database.version
  if ($postgresVersion -notmatch "^17\.") {
    throw "PostgreSQL major version mismatch ($postgresVersion). Expected PostgreSQL 17.x; refusing export."
  }

  $cliVersion = (& $cli.Source --version 2>&1 | Out-String).Trim()
  if ($LASTEXITCODE -ne 0) {
    throw "Could not read Supabase CLI version."
  }

  $schemaDump = Join-Path $outputDirectory "application-schema.sql"
  $dataDump = Join-Path $outputDirectory "application-data.sql"
  $roleDump = Join-Path $outputDirectory "custom-roles.sql"

  Write-Host "Export 1/3: schema from $ExpectedProjectRef ($ExpectedRegion, PostgreSQL $postgresVersion)."
  & $cli.Source --workdir $cliWorkspace db dump "--remote=$ExpectedProjectRef" "--file=$schemaDump"
  if ($LASTEXITCODE -ne 0) { throw "Schema export failed. Partial output will be removed." }

  Write-Host "Export 2/3: application data."
  & $cli.Source --workdir $cliWorkspace db dump "--remote=$ExpectedProjectRef" --data-only "--file=$dataDump"
  if ($LASTEXITCODE -ne 0) { throw "Data export failed. Partial output will be removed." }

  Write-Host "Export 3/3: custom roles."
  & $cli.Source --workdir $cliWorkspace db dump "--remote=$ExpectedProjectRef" --role-only "--file=$roleDump"
  if ($LASTEXITCODE -ne 0) { throw "Role export failed. Partial output will be removed." }

  $manifestFiles = @()
  foreach ($file in @($schemaDump, $dataDump, $roleDump)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
      throw "Expected export file is missing: $([IO.Path]::GetFileName($file))"
    }
    $item = Get-Item -LiteralPath $file
    if ($item.Length -le 0) {
      throw "Expected export file is empty: $([IO.Path]::GetFileName($file))"
    }
    $firstHash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    $secondHash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($firstHash -ne $secondHash) {
      throw "SHA-256 verification changed while reading $([IO.Path]::GetFileName($file))."
    }
    $manifestFiles += [pscustomobject]@{
      file = [IO.Path]::GetFileName($file)
      size_bytes = $item.Length
      sha256 = $firstHash
    }
  }

  $manifest = [pscustomobject]@{
    project_ref = $ExpectedProjectRef
    region = $ExpectedRegion
    postgres_version = $postgresVersion
    supabase_cli_version = $cliVersion
    exported_at_utc = [DateTime]::UtcNow.ToString("o")
    exports = $manifestFiles
    coverage = @(
      "Application database schema export.",
      "Application table data export.",
      "Custom database roles export."
    )
    excluded_or_separate_recovery = @(
      "Supabase-managed schemas, including auth, storage and extension-created schemas.",
      "Auth identities, password hashes, sessions, MFA providers, and Auth service settings.",
      "Storage object bytes; database metadata does not include the object contents.",
      "Vault secrets and extension-owned managed data.",
      "Deployed Edge Function source/version and runtime secrets; source archive is separate.",
      "PostgREST exposed schemas, extra search path, and service configuration.",
      "Project settings, API keys, network restrictions, Realtime configuration, and Storage service settings.",
      "Scheduler worker state and platform-managed backup/PITR metadata."
    )
    warnings = @(
      "This is an application database logical export, not a full-project backup.",
      "Supabase CLI db dump excludes managed schemas such as auth and storage and extension-created schemas.",
      "Schema, data, and custom roles are exported separately; restore must be tested in a disposable environment.",
      "The script does not perform any production DDL, data write, migration, or restore."
    )
  }

  $manifestPath = Join-Path $outputDirectory "manifest.json"
  $manifest | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $manifestPath -Encoding utf8
  $manifestHash = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant()
  Set-Content -LiteralPath (Join-Path $outputDirectory "manifest.sha256") -Value "$manifestHash  manifest.json" -Encoding ascii
  $manifestHashCheck = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($manifestHash -ne $manifestHashCheck) {
    throw "Manifest SHA-256 verification failed."
  }

  $success = $true
  Write-Host "Application database export completed: $outputDirectory"
  Write-Host "PostgreSQL: $postgresVersion; Supabase CLI: $cliVersion"
  foreach ($entry in $manifestFiles) {
    Write-Host ("{0} | {1} bytes | SHA-256 {2}" -f $entry.file, $entry.size_bytes, $entry.sha256)
  }
  Write-Host "Manifest SHA-256: $manifestHash"
  Write-Host "Store this protected folder privately. Never upload raw SQL dumps to GitHub or chat."
}
finally {
  $env:SUPABASE_ACCESS_TOKEN = $priorToken
  $env:SUPABASE_DB_PASSWORD = $priorDbPassword
  $plainToken = $null
  $plainDbPassword = $null
  if ($tokenPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer) }
  if ($passwordPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer) }
  if ($secureToken) { $secureToken.Dispose() }
  if ($secureDbPassword) { $secureDbPassword.Dispose() }
  if (Test-Path -LiteralPath $cliWorkspace) {
    Remove-Item -LiteralPath $cliWorkspace -Recurse -Force -ErrorAction SilentlyContinue
  }
  if (-not $success -and (Test-Path -LiteralPath $outputDirectory)) {
    Remove-Item -LiteralPath $outputDirectory -Recurse -Force -ErrorAction SilentlyContinue
  }
}
