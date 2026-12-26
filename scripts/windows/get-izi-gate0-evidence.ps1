#Requires -Version 7.0
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ExpectedProjectRef = "uwbcujjekbxtieockjyd"
$ExpectedRegion = "ap-southeast-1"
$ApiBase = "https://api.supabase.com/v1/projects/$ExpectedProjectRef"

if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
  throw "LOCALAPPDATA is unavailable. Run this script from a normal Windows user session."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$evidenceRoot = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "PROJECT-IZI\Gate0\Evidence"))
$repoPrefix = $repoRoot.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
if ($evidenceRoot.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase) -or $evidenceRoot.Equals($repoRoot, [StringComparison]::OrdinalIgnoreCase)) {
  throw "Evidence output must remain outside the Git repository."
}

New-Item -ItemType Directory -Path $evidenceRoot -Force | Out-Null
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls.exe $evidenceRoot /inheritance:r /grant:r "$($identity):(OI)(CI)F" "SYSTEM:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "Could not restrict evidence-folder permissions. No API request was made."
}

$outputPath = Join-Path $evidenceRoot ("gate0-evidence-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".json")
if (Test-Path -LiteralPath $outputPath) {
  throw "Evidence file already exists; refusing to overwrite it."
}

$secureToken = Read-Host "Scoped Supabase Management API token (entered securely; never paste it into chat)" -AsSecureString
if ($null -eq $secureToken -or $secureToken.Length -eq 0) {
  throw "A scoped Management API token is required."
}

$tokenPointer = [IntPtr]::Zero
$plainToken = $null
$headers = $null
try {
  $tokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
  $plainToken = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPointer)
  $headers = @{ Authorization = "Bearer $plainToken"; Accept = "application/json" }

  function Invoke-ReadOnlyEvidenceGet {
    param([Parameter(Mandatory)][string]$Uri)
    try {
      $value = Invoke-RestMethod -Method Get -Uri $Uri -Headers $headers -TimeoutSec 30 -MaximumRedirection 0
      return [pscustomobject]@{ ok = $true; http_status = 200; data = $value }
    }
    catch {
      $status = $null
      if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
        try { $status = [int]$_.Exception.Response.StatusCode } catch { $status = $null }
      }
      return [pscustomobject]@{ ok = $false; http_status = $status; data = $null }
    }
  }

  # Identity is checked first against the official project endpoint. The ref is
  # immutable in this script, and region/id mismatches stop the collector.
  $projectRaw = Invoke-ReadOnlyEvidenceGet -Uri $ApiBase
  if (-not $projectRaw.ok) {
    throw "Project identity check failed (HTTP $($projectRaw.http_status)). Ensure Project settings Read permission is enabled for this project."
  }
  if ($projectRaw.data.id -ne $ExpectedProjectRef -or $projectRaw.data.region -ne $ExpectedRegion) {
    throw "Project identity mismatch. Expected $ExpectedProjectRef in $ExpectedRegion; refusing to query backup or PostgREST endpoints."
  }

  $backupRaw = Invoke-ReadOnlyEvidenceGet -Uri "$ApiBase/database/backups"
  $postgrestRaw = Invoke-ReadOnlyEvidenceGet -Uri "$ApiBase/postgrest"

  $backupSummary = $null
  if ($backupRaw.ok) {
    $backupRows = @()
    foreach ($item in @($backupRaw.data.backups)) {
      $backupRows += [pscustomobject]@{
        id = $item.id
        status = $item.status
        is_physical_backup = $item.is_physical_backup
        inserted_at_utc = $item.inserted_at
      }
    }
    $physical = $backupRaw.data.physical_backup_data
    $backupSummary = [pscustomobject]@{
      region = $backupRaw.data.region
      walg_enabled = $backupRaw.data.walg_enabled
      pitr_enabled = $backupRaw.data.pitr_enabled
      backups = $backupRows
      earliest_physical_backup_date_unix = $physical.earliest_physical_backup_date_unix
      latest_physical_backup_date_unix = $physical.latest_physical_backup_date_unix
    }
  }

  $postgrestSummary = $null
  if ($postgrestRaw.ok) {
    # The API also returns jwt_secret. Only allowlisted nonsecret fields enter
    # this object; jwt_secret is never written to disk or console.
    $postgrestSummary = [pscustomobject]@{
      db_schema = $postgrestRaw.data.db_schema
      db_extra_search_path = $postgrestRaw.data.db_extra_search_path
      db_max_rows = $postgrestRaw.data.max_rows
      db_pool = $postgrestRaw.data.db_pool
      db_pool_acquisition_timeout = $postgrestRaw.data.db_pool_acquisition_timeout
      db_pool_max_lifetime = $postgrestRaw.data.db_pool_max_lifetime
      db_pool_max_idletime = $postgrestRaw.data.db_pool_max_idletime
    }
  }

  $report = [pscustomobject]@{
    project = [pscustomobject]@{
      project_ref = $ExpectedProjectRef
      region = $projectRaw.data.region
      status = $projectRaw.data.status
      postgres_version = $projectRaw.data.database.version
    }
    collected_at_utc = [DateTime]::UtcNow.ToString("o")
    access_mode = "Management API GET only; no production changes"
    required_fine_grained_permissions = @(
      "Project settings: Read only (project identity preflight)",
      "Backups: Read only (list all backups)",
      "Data API config: Read only (get PostgREST configuration)"
    )
    backups = [pscustomobject]@{
      http_status = $backupRaw.http_status
      verified = $backupRaw.ok
      result = $backupSummary
    }
    postgrest = [pscustomobject]@{
      http_status = $postgrestRaw.http_status
      verified = $postgrestRaw.ok
      result = $postgrestSummary
    }
    limitations = @(
      "This report contains backup metadata only; it is not a database dump and does not prove restore capability.",
      "A successful backup-list response proves only the metadata returned by the Management API.",
      "PostgREST jwt_secret is intentionally omitted."
    )
  }

  $json = $report | ConvertTo-Json -Depth 10
  Set-Content -LiteralPath $outputPath -Value $json -Encoding utf8
  Write-Host "Read-only evidence saved locally: $outputPath"
  Write-Host "Backup metadata verified: $($backupRaw.ok) (HTTP $($backupRaw.http_status))"
  Write-Host "PostgREST config verified: $($postgrestRaw.ok) (HTTP $($postgrestRaw.http_status))"
  Write-Host "Project identity verified: $ExpectedProjectRef / $ExpectedRegion"
  if (-not $backupRaw.ok -or -not $postgrestRaw.ok) {
    Write-Warning "One or more read scopes/endpoints were not accessible. The report records status only; no response body or secret is emitted."
  }
}
finally {
  if ($headers) { $headers.Clear() }
  $headers = $null
  $plainToken = $null
  if ($tokenPointer -ne [IntPtr]::Zero) {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer)
  }
  if ($secureToken) { $secureToken.Dispose() }
}
