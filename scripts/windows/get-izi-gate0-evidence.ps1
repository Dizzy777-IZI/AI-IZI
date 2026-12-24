[CmdletBinding()]
param(
  [string]$ProjectRef = "uwbcujjekbxtieockjyd",
  [string]$OutputPath = (Join-Path $HOME ("Documents\PROJECT-IZI-Gate0-Evidence-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".json"))
)

$ErrorActionPreference = "Stop"
$baseUri = "https://api.supabase.com/v1/projects/$ProjectRef"
$secureToken = Read-Host "Supabase scoped Personal Access Token (not a database password)" -AsSecureString
if ($null -eq $secureToken -or $secureToken.Length -eq 0) {
  throw "A scoped Management API token is required to retrieve Gate 0 evidence."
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
      return [pscustomobject]@{ ok = $true; http_status = 200; data = (Invoke-RestMethod -Method Get -Uri $Uri -Headers $headers -TimeoutSec 30) }
    }
    catch {
      $status = $null
      if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
        $status = [int]$_.Exception.Response.StatusCode
      }
      return [pscustomobject]@{ ok = $false; http_status = $status; data = $null }
    }
  }

  $backupRaw = Invoke-ReadOnlyEvidenceGet -Uri "$baseUri/database/backups"
  $postgrestRaw = Invoke-ReadOnlyEvidenceGet -Uri "$baseUri/postgrest"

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
    # Deliberately omit jwt_secret and all secret-bearing fields from the saved file.
    $postgrestSummary = [pscustomobject]@{
      db_schema = $postgrestRaw.data.db_schema
      db_extra_search_path = $postgrestRaw.data.db_extra_search_path
      max_rows = $postgrestRaw.data.max_rows
      db_pool = $postgrestRaw.data.db_pool
      db_pool_acquisition_timeout = $postgrestRaw.data.db_pool_acquisition_timeout
      db_pool_max_lifetime = $postgrestRaw.data.db_pool_max_lifetime
      db_pool_max_idletime = $postgrestRaw.data.db_pool_max_idletime
    }
  }

  $report = [pscustomobject]@{
    project_ref = $ProjectRef
    collected_at_utc = [DateTime]::UtcNow.ToString("o")
    access_mode = "Management API GET only; no production changes"
    required_scopes = @{
      backups = "database:read + backups_read"
      postgrest = "rest:read + data_api_config_read"
    }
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
      "This report does not contain a database dump or prove a restore.",
      "A successful backup-list response proves only the metadata returned by the Management API.",
      "PostgREST settings are recorded without jwt_secret."
    )
  }

  $parent = Split-Path -Parent $OutputPath
  if ($parent -and -not (Test-Path $parent)) {
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
  }
  $report | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $OutputPath -Encoding utf8
  Write-Host "Read-only evidence saved to: $OutputPath"
  Write-Host "Backup metadata verified: $($backupRaw.ok) (HTTP $($backupRaw.http_status))"
  Write-Host "PostgREST config verified: $($postgrestRaw.ok) (HTTP $($postgrestRaw.http_status))"
  if (-not $backupRaw.ok -or -not $postgrestRaw.ok) {
    Write-Warning "One or more scopes/endpoints were not accessible. The report records this without exposing the response body."
  }
}
finally {
  if ($headers) { $headers.Clear() }
  if ($plainToken) { $plainToken = $null }
  if ($tokenPointer -ne [IntPtr]::Zero) {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer)
  }
  if ($secureToken) { $secureToken.Dispose() }
}
