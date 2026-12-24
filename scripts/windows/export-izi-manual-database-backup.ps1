[CmdletBinding()]
param(
  [string]$ProjectRef = "uwbcujjekbxtieockjyd",
  [string]$OutputDirectory = (Join-Path $HOME ("Documents\PROJECT-IZI-Manual-Database-Export-" + (Get-Date -Format "yyyyMMdd-HHmmss")))
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$cli = Get-Command supabase -ErrorAction SilentlyContinue
if (-not $cli) {
  throw "Supabase CLI is not installed. Use the official Supabase CLI; this script does not install software or change production."
}

New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$schemaDump = Join-Path $OutputDirectory "application-schema.sql"
$dataDump = Join-Path $OutputDirectory "application-data.sql"
$roleDump = Join-Path $OutputDirectory "custom-roles.sql"

Push-Location $repoRoot
try {
  Write-Host "Linking the local CLI workspace to $ProjectRef (local project-ref metadata only)."
  Write-Host "The CLI may request the database password interactively. Never paste it into chat or source control."
  & supabase link --project-ref $ProjectRef
  if ($LASTEXITCODE -ne 0) { throw "supabase link failed; no database dump was started." }

  Write-Host "Creating schema-only export..."
  & supabase db dump --remote=$ProjectRef --file=$schemaDump
  if ($LASTEXITCODE -ne 0) { throw "Schema export failed." }

  Write-Host "Creating data-only export..."
  & supabase db dump --remote=$ProjectRef --data-only --file=$dataDump
  if ($LASTEXITCODE -ne 0) { throw "Data export failed." }

  Write-Host "Creating custom-role export..."
  & supabase db dump --remote=$ProjectRef --role-only --file=$roleDump
  if ($LASTEXITCODE -ne 0) { throw "Role export failed." }
}
finally {
  Pop-Location
}

$files = @($schemaDump, $dataDump, $roleDump)
$manifestFiles = @()
foreach ($file in $files) {
  if (-not (Test-Path $file) -or (Get-Item $file).Length -le 0) {
    throw "Expected export is missing or empty: $file"
  }
  $hash = Get-FileHash -LiteralPath $file -Algorithm SHA256
  $manifestFiles += [pscustomobject]@{
    file = [IO.Path]::GetFileName($file)
    size_bytes = (Get-Item $file).Length
    sha256 = $hash.Hash.ToLowerInvariant()
  }
}
$manifest = [pscustomobject]@{
  project_ref = $ProjectRef
  exported_at_utc = [DateTime]::UtcNow.ToString("o")
  exports = $manifestFiles
  warnings = @(
    "Supabase CLI db dump excludes managed schemas including auth, storage, and extension-created schemas.",
    "The default schema dump has no data; data and role exports were requested separately.",
    "This is an application-schema logical export, not a full Supabase project backup.",
    "It does not capture Auth users/passwords/sessions, Storage object bytes, Vault secrets, Edge Function deployments, Auth settings, PostgREST configuration, or project secrets.",
    "No restore was attempted by this script. Restore must be verified on an isolated disposable project/database before Gate 1."
  )
}
$manifestPath = Join-Path $OutputDirectory "manifest.json"
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $manifestPath -Encoding utf8
Write-Host "Exports and SHA-256 manifest saved to: $OutputDirectory"
Write-Host "Do not upload this folder to a public repository. Store it in encrypted private storage."
