# PROJECT IZI — Gate 0–2 deployment and recovery runbook

**Project:** uwbcujjekbxtieockjyd · Singapore ap-southeast-1 · PostgreSQL 17.12  
**Branch:** chore/runtime-source-reconcile-v13 · PR #8 Open / Draft / Unmerged  
**Cost target:** Rp0.  
**Purpose:** evidence and explicit owner decisions only. This runbook does not authorize production actions.

## Authorization boundary

- Gate 0 evidence collection is read-only, except the manual logical-export script creates files on the owner's local computer.
- Gate 1 migration apply requires its own explicit owner approval after Gate 0 is complete.
- Gate 2 first deployment requires a separate explicit owner approval and reviewed rollback artifact.
- Manual ingestion and scheduler activation are later, separate decisions.
- No migration, function deploy/delete, extension, scheduler, secret, Auth setting, API schema, grant, policy, or production data was changed in this review.

## Current production baseline

| Item | Verified state |
|---|---|
| Plan | Free |
| Project/region | uwbcujjekbxtieockjyd / ap-southeast-1 |
| PostgreSQL | 17.12 |
| Migration ledger | 12 entries; ten historical SQL sources missing |
| Public app tables | 13, all RLS enabled |
| New IZI ingestion tables | Absent |
| Vault | Zero secrets |
| pg_cron / pg_net | Not installed |
| cron / net schemas | Absent |
| New Edge Functions | Not deployed |
| Existing functions | izi-gmgn-console v7, gmgn-readonly v13, izi-market-free v1, izi-owner-bootstrap v2 |
| Leaked Password Protection | Disabled; not changed |
| Backup inventory / PITR | Not verified via Management API |
| PostgREST exposed schemas | Not verified via Management API |

## Gate 0 — backup/recovery and API configuration

### What Free plan actually provides

Supabase's current published guidance says Free projects do **not** receive automatic daily backups. Automated daily backups are available on Pro/Team/Enterprise; PITR is an add-on for paid plans. For Free projects, Supabase recommends manual CLI database exports kept off-site.

Therefore:
- There is no plan-guaranteed daily backup or automatic retention window to rely on for this Free project.
- PITR cannot be assumed available on the current plan.
- No actual backup ID, last backup timestamp, physical-backup range, PITR status, retention duration, or restore point was verified in this review.
- No dump or restore test was performed. Gate 0 remains NOT CLOSED.

### Step A — read-only Management API evidence

Run from Windows PowerShell in a trusted local checkout:

    .\scripts\windows\get-izi-gate0-evidence.ps1

The script asks for a **scoped Supabase Personal Access Token** through the local secure prompt. It first verifies the project identity and region, then makes only these HTTPS GET requests:
- GET /v1/projects/uwbcujjekbxtieockjyd (identity preflight)
- GET /v1/projects/uwbcujjekbxtieockjyd/database/backups
- GET /v1/projects/uwbcujjekbxtieockjyd/postgrest

Grant the token only these fine-grained permissions, all **Read only**, limited to this project:
- Project settings — Read (identity preflight)
- Backups — Read (backup inventory)
- Data API config — Read (PostgREST settings)

The corresponding OAuth scope families documented by Supabase are `database:read` for backup inventory and `rest:read` for PostgREST configuration. Do not grant the Data API config secret-read permission. The script's saved JSON allowlists the nonsecret fields and deliberately omits the PostgREST `jwt_secret`, token, and all credential values. HTTP errors are reduced to status codes; response bodies are not saved or logged. Redirects are disabled. It performs no POST/PATCH/PUT/DELETE.

The documented backup response provides `region`, `walg_enabled`, `pitr_enabled`, a `backups[]` list with `id`, `is_physical_backup`, `status`, and `inserted_at`, plus earliest/latest physical-backup Unix timestamps. It does not define an explicit retention-days field or an explicit "manual vs automatic" label; do not infer either from the list. A missing/empty list means the endpoint returned no listed backup rows at collection time, not that a manual export file cannot exist.

The documented PostgREST response includes `db_schema`, `max_rows`, `db_extra_search_path`, pool settings, and `jwt_secret`. The helper records `max_rows` as `db_max_rows` in its sanitized report and omits `jwt_secret`.

Output location is fixed to `%LOCALAPPDATA%\PROJECT-IZI\Gate0\Evidence` and its ACL is restricted to the current Windows account, SYSTEM, and local Administrators. It refuses an output path within the repository and refuses to continue if the project id or region differs from the expected Singapore project.

Review these values:
- Does the API list any actual backup rows? Is status COMPLETED?
- Is pitr_enabled true or false?
- Are physical backup earliest/latest timestamps present?
- Is net, cron, or vault present in db_schema (must not be exposed)?
- Is extensions included? If so, document why and whether needed.
- What is db_extra_search_path? This is not identical to the exposed schema list.
- A successful backup-list response proves metadata only, not that a restore works.

If a 401/403 is returned, the PAT is missing the exact scope or project access. Do not broaden scopes; grant only the listed permissions on this one project and rerun.

### Step B — manual Free-tier application database export

Run:

    .\scripts\windows\export-izi-manual-database-backup.ps1

The script is pinned to the exact Singapore project; it does **not** run `supabase link` or change project-link metadata. It:
1. Requires an existing Supabase CLI and running Docker engine; it does not install tools or upgrade any plan.
2. Uses a secure local prompt for a scoped token with Project settings Read permission (identity preflight only) and a separate secure prompt for the database password. Credentials are passed to the CLI process through environment variables, not command-line arguments or files.
3. Verifies project id, region, ACTIVE_HEALTHY status, and PostgreSQL 17.x before export.
4. Copies only the reviewed `supabase/config.toml` into a temporary CLI workspace with no linked-project metadata, then exports schema, data, and custom roles using explicit `--remote=uwbcujjekbxtieockjyd` and `--workdir=<isolated-temp-workspace>`. The data-only export uses `--use-copy` and excludes `storage.buckets_vectors`, `storage.vector_indexes`, and `storage.buckets_analytics` per Supabase's self-hosted restore guide. This avoids CLI v3 behavior that can ignore `SUPABASE_DB_PASSWORD` when the repository is linked to a different project. The temporary workspace is removed after the export attempt.
5. Calculates and re-reads SHA-256 for each file, writes a JSON manifest and a separate manifest SHA-256 file, then verifies the manifest hash.
6. Stores the export under `%LOCALAPPDATA%\PROJECT-IZI\Backups` with a restrictive Windows ACL. Failed partial exports are removed. No dump or manifest is written to the Git repository. **ACL is not encryption:** the script does not verify volume encryption. Before running it, verify the drive containing `%LOCALAPPDATA%` is BitLocker/device-encrypted. A read-only PowerShell check is `Get-BitLockerVolume -MountPoint (Split-Path -Qualifier $env:LOCALAPPDATA) | Format-List MountPoint,VolumeStatus,ProtectionStatus,EncryptionPercentage`. Expect `FullyEncrypted`, `ProtectionStatus On`, and `EncryptionPercentage 100`. If the cmdlet is unavailable or encryption is not confirmed, do not retain SQL dumps on that volume; use an encrypted drive/container instead.

**Critical scope warning — schema and data are different:**
- The schema-only dump omits definitions/migrations for Supabase-managed schemas such as `auth`, `storage`, `cron`, `vault`, and extension-owned schemas. The target Supabase local stack provides its own managed schemas.
- The CLI `--data-only` export can still include rows from managed schemas. Supabase's current platform-to-self-hosted restore guide explicitly states that the data dump includes Auth user/identity data (password hashes, MFA factors, sessions/refresh tokens) and Storage database metadata. Treat `application-data.sql` as highly sensitive even when public application tables are empty.
- Storage object bytes are stored by the Storage service/object store, not in PostgreSQL; the SQL dump cannot restore the file contents.
- The role-only dump includes supported custom role definitions, but passwords for custom LOGIN roles are not included. Supabase's reserved roles are managed by the target stack.
- Vault secret values, Auth provider/service configuration, JWT/API keys, SMTP settings, Edge runtime secrets, PostgREST configuration, project/network settings, and Realtime settings require separate recovery. Managed-schema policies/triggers that the owner custom-created on `auth`/`storage` tables also need separate review/recovery if any exist.

Therefore the three SQL files are a logical database export, not a full-project backup. The current owner's Auth and Storage data may be in the data-only file; its actual contents and coverage must be confirmed by a successful export and restore. Never share the raw files.

Current Vault is verified empty. Four deployed older Edge Functions have a source-only archive, but their runtime secrets/configuration are separate. Do not export or share tokens, passwords, API keys or Vault values.

### Step C — restore validation

A backup is not validated until it is restored into a nonproduction target and inspected. Once the owner has an export:
Use a fresh local Supabase stack with PostgreSQL 17.x, not a bare PostgreSQL container: the data-only file can contain rows from managed Auth/Storage schemas, and those schemas must already exist on the target. Keep the local stack bound to localhost/private Docker networking and never expose it publicly.

After verifying the backup manifest, perform the following only against the disposable local target:

1. Save these privilege-reset statements as a temporary `privileges.sql` file. They apply only to the local disposable target and must be run before the dump files:
   ```sql
   alter default privileges for role postgres in schema public
     revoke all on tables from anon, authenticated, service_role;
   alter default privileges for role postgres in schema public
     revoke all on sequences from anon, authenticated, service_role;
   alter default privileges for role postgres in schema public
     revoke all on functions from anon, authenticated, service_role;
   ```
2. Restore in order: privilege reset, custom roles, schema, then data. The command below must point to a local target through IZI_RESTORE_DATABASE_URL. It must never contain the production connection string:
   ```powershell
   psql --single-transaction --set ON_ERROR_STOP=1 `
     --file privileges.sql `
     --file custom-roles.sql `
     --file application-schema.sql `
     --command 'SET session_replication_role = replica' `
     --file application-data.sql `
     --dbname $env:IZI_RESTORE_DATABASE_URL
   ```
3. Verify the target PG version, CLI/local Supabase image versions, schema and column/type inventory, constraints, foreign keys, indexes, sequences, functions, extensions, grants, RLS/policies, and row counts for every exported public table. Compare counts with the source inventory collected immediately before the export. Also count Auth users and Storage metadata without printing personal fields, hashes, tokens, or object names.
4. Record exit status and follow with SQL checks. A successful `psql` exit code alone is not restore evidence. Investigate missing Auth/Storage tables or columns as a managed-service version mismatch; do not silently delete COPY sections or suppress errors.
5. The data-only dump excludes `storage.buckets_vectors`, `storage.vector_indexes`, and `storage.buckets_analytics` per the official guide. Storage object bytes, Vault secret values, custom policies/triggers on managed Auth/Storage tables, Edge runtime secrets, PostgREST configuration, and project-level settings still require separate recovery.

Supabase documentation recommends PostgreSQL 17 for the self-hosted stack and describes this exact roles/schema/data restore order. Follow its version-mismatch and managed-schema caveats before treating the local target as a valid recovery test: [Restore a Platform Project to Self-Hosted](https://supabase.com/docs/guides/self-hosting/restore-from-platform).
- Restore only into a local Supabase stack or disposable PostgreSQL target, never into the Singapore production project.
- Reconcile dependencies that the CLI intentionally excludes; in particular Auth schema/functions and extension prerequisites.
- Verify the application schema, columns/types, primary/foreign/unique/check constraints, indexes, owners, grants, RLS policies, and application data row counts.
- Verify that owner authentication and configuration recovery procedures are separately documented.
- Preserve the SHA-256 manifest and record the restore target/version/date.

No restore command is run by this review because no actual export artifact is available. Until a restore test passes, Gate 0 is NOT CLOSED.

## Gate 0 — PostgREST schema review

Do not infer remote exposed schemas from pg_namespace or from the local supabase/config.toml. The effective remote values must come from the Management API/Dashboard.

After Step A, verify:
- public is the only application schema exposed unless another schema is intentionally required.
- net, cron, and vault are not in exposed schemas.
- extensions is not exposed without a documented API requirement.
- Every table in exposed schemas has RLS and correct object grants.
- Extra search path does not introduce privileged internal schemas into an unsafe function-resolution path.
- Database grants and Data API exposure are reviewed independently.

Additional read-only catalog risk findings (24 December 2026 WITA):
- `extensions` has schema USAGE for anon/authenticated; `pg_stat_statements` and `pg_stat_statements_info` views are selectable by those roles, and many installed extension functions have EXECUTE grants. If `extensions` were exposed through PostgREST, the API could expose query-statistics views and extension RPCs. Do not expose it without a documented need.
- `storage` has schema USAGE and some table/function grants for anon/authenticated. Do not expose the internal Storage schema through PostgREST. Supabase Storage APIs use their own service layer.
- `vault` denies schema USAGE and inspected secret/function privileges to anon/authenticated; service_role access remains.
- Count-only inventory: one Auth user, one public Storage bucket, one Storage object metadata row, and zero Vault secrets. Auth data and Storage metadata may be carried by the CLI data-only dump (treat the data file as highly sensitive); Storage object bytes are not included. Bucket/object content was not fetched or separately backed up.
- These are PostgreSQL grants and object counts, not effective PostgREST configuration. The actual `db_schema` and `db_extra_search_path` remain unknown until the GET /postgrest result is captured.

No production setting was changed.

## Gate 1 — base migrations (reviewed, not approved/applied)

Exact order and scope:

1. supabase/migrations/20261223000050_helius_free_vault.sql
2. supabase/migrations/20261223000300_izi_free_pipeline.sql

Expected effects:
- Four new SECURITY DEFINER RPCs for optional Helius key set/get/delete and unique owner resolution.
- Owner identity uses only trusted raw_app_meta_data.project_role=izi_owner_console; user-editable raw_user_meta_data is no longer an authorization input.
- RPC search paths are pinned; PUBLIC/anon/authenticated EXECUTE revoked; service_role EXECUTE granted.
- Two new public tables, owner FK, composite run FK, unique/check constraints, six indexes, RLS.
- Authenticated has owner-scoped SELECT only, no application write permission; service_role has worker CRUD permissions.
- No PAPER/Bybit table or data is altered. No Helius key or scheduler is created by Gate 1.

Disposable validation:
- Gate 1 migrations execute in disposable PostgreSQL 17 CI against a minimal Auth/Vault mock. The scheduler migration is not applied as an active schedule; CI asserts the deliberate IZI_SCHEDULER_NO_GO failure and verifies no cron/net schema or scheduler token is created.
- RLS tests prove owner A cannot read owner B snapshots and authenticated cannot write.
- Drift test creates conflicting RPC/table/index names in separate temporary databases. The migration must fail and leave no migration-created objects or mutate the pre-existing sentinel. This is a real disposable PostgreSQL transaction test, not production.

Gate 1 approval requires Gate 0 export/recovery evidence and the final source SHA/checksum review. No production migration has been applied.

## Source environment audit — 2026-12-26 WITA

The staged izi-free-ingest and izi-provider-credentials workers now share the same project/environment validator. Both consume the Supabase-provided SUPABASE_URL and publishable-key environment, and require explicit IZI_ENVIRONMENT, IZI_EXPECTED_PROJECT_REF, and exact IZI_ALLOWED_ORIGINS. Neither contains a Singapore endpoint/key literal. The provider-credentials Auth and internal RPC reads now use a bounded timeout through complete response-body consumption.

The isolated rollback package has its own copy of the same runtime validator. Its fail-closed entrypoints derive URL, public key, and allowed origins from the target project's Supabase runtime. The rollback handler now requires a nonempty exact origin allowlist and does not implicitly allow every opaque null origin. CLI rollback commands remain deliberately pinned to Singapore production and are production-only owner-authorized actions, not staging commands.

The Gate 0 Windows evidence/export scripts intentionally retain their fixed Singapore production project reference and region. They are dedicated GET-only recovery helpers and must not accept caller-selected targets; this fixed identity is a safety guard, not an application environment default. The recovery archive remains an immutable historical capture, not active deployable configuration. Regression tests preserve these distinctions.

## Source environment audit — 2026-12-26 WITA

The staged izi-free-ingest and izi-provider-credentials workers now share the same project/environment validator. Both consume the Supabase-provided SUPABASE_URL and publishable-key environment, and require explicit IZI_ENVIRONMENT, IZI_EXPECTED_PROJECT_REF, and exact IZI_ALLOWED_ORIGINS. Neither contains a Singapore endpoint/key literal. Provider-credentials Auth and internal RPC reads use a bounded timeout through complete response-body consumption.

The isolated rollback package has its own copy of the same runtime validator. Its fail-closed entrypoints derive URL, public key, and allowed origins from the target project's Supabase runtime. The rollback handler requires a nonempty exact origin allowlist and does not implicitly allow every opaque null origin. CLI rollback commands remain deliberately pinned to Singapore production and are production-only owner-authorized actions, not staging commands.

The Gate 0 Windows evidence/export scripts intentionally retain their fixed Singapore production project reference and region. They are dedicated GET-only recovery helpers and must not accept caller-selected targets; this fixed identity is a safety guard, not an application environment default. The recovery archive remains an immutable historical capture, not active deployable configuration. Regression tests preserve these distinctions.

## Gate 2 — Edge Functions (reviewed, rollback package prepared)

Exact production source:
- supabase/functions/izi-provider-credentials/index.ts — intended verify_jwt=true.
- supabase/functions/izi-free-ingest/index.ts is configured verify_jwt=false in the root config because the handler validates a signed-in owner session itself. The future scheduler-token path is not enabled: the scheduler migration is a fail-closed NO-GO guard and no cron token/job exists. This remains a source-level gateway decision; the rollback package deliberately forces verify_jwt=true for both functions.

Security fix:
- Both functions authenticate session with Auth /auth/v1/user.
- Owner check uses only server-managed app_metadata.project_role, not user-editable user_metadata.workspace.
- The session user UUID must equal the unique database owner lookup result.
- Both use bounded Auth/Vault/DB requests, timeouts, CORS restrictions, allowlisted public errors, and no key in public responses.

### First-deployment rollback

There is no previous production version for these new functions. The rollback source is archived separately at rollback-package/.

**Strategy A — delete function (CLI-supported; not executed):**

    supabase --workdir .\rollback-package functions delete izi-free-ingest --remote=uwbcujjekbxtieockjyd --yes
    supabase --workdir .\rollback-package functions delete izi-provider-credentials --remote=uwbcujjekbxtieockjyd --yes

Supabase CLI documents function deletion. Deletion removes the deployed function but leaves local source. A separate pause command is not listed in the current CLI reference. A deleted endpoint should be verified with a fresh request and supabase functions list; this operation has not been executed/tested against a hosted disposable project.

**Strategy B — fail-closed redeployment (unit-tested):**

    supabase --workdir .\rollback-package functions deploy izi-free-ingest --remote=uwbcujjekbxtieockjyd --use-api --yes
    supabase --workdir .\rollback-package functions deploy izi-provider-credentials --remote=uwbcujjekbxtieockjyd --use-api --yes

Both rollback entries require JWT, recheck the Auth session, allow only trusted app_metadata owner, and return 503 FUNCTION_DISABLED for the owner. They never read body or access database/Vault/provider/Helius/scheduler/trading code.

CI runs deno check on both entrypoints and unit tests with mocked Auth fetch:
- no JWT → 401;
- invalid JWT/Auth user → 401;
- nonowner even with forged user_metadata → 403;
- owner → 503 FUNCTION_DISABLED;
- only Auth /user fetch is performed, no database/RPC request;
- bad Origin/method rejected;
- request error details do not escape;
- Auth body-read timeout remains active until bounded response completes.

**Verification boundary:** unit tests do not deploy a real function, exercise the hosted Edge JWT gateway, call live Supabase Auth, or validate remote CLI deletion. Gate 2 rollback is source- and unit-test-reviewed, not end-to-end verified. The owner must not treat this as a tested remote rollback.

### Restore original source after a rollback

After a separate owner decision to restore application behavior:

    supabase --workdir . functions deploy izi-provider-credentials --remote=uwbcujjekbxtieockjyd --use-api --yes
    supabase --workdir . functions deploy izi-free-ingest --remote=uwbcujjekbxtieockjyd --use-api --yes

Then verify deployed versions, JWT settings, source checksums and endpoint behavior. Do not deploy scheduler.

## Scheduler — separate Gate 4, NO-GO

Current project has no pg_cron/pg_net, no net/cron schema and no jobs. No production activation.

Supabase's documented managed extension behavior:
- pg_net extension registration resides in extensions, while runtime functions/request queue reside in net.
- queued request rows contain URL, headers and body until the worker processes them. Responses are retained for a bounded period (default 6 hours); the queue's processing time is not a fixed guaranteed TTL.
- pg_net extension objects are managed by supabase_admin; app owner postgres cannot revoke grants granted by that owner. The queue is not protected by RLS.
- net is not Data-API exposed by default, but database LOGIN roles with schema access can inspect queue headers. This Data API property must be verified against the project's effective PostgREST configuration.
- pg_cron has managed grants: PUBLIC object grants on jobs/history and schedule/unschedule functions, while schema USAGE remains restricted by default. Jobs run as the scheduling role; ownership controls unschedule. cron.job_run_details remains after unscheduling and is not automatically retained/cleaned.

Future retention design: preserve at least 30 days of IZI job run history, then use a narrowly scoped cleanup for IZI job IDs only. Test the retention query against a disposable pg_cron-compatible database before adding any cleanup job. Do not delete unrelated job history. This retention job is not in production or current migration.

The previous CI pg_net/cron mock was only an interface simulation, not real extension evidence. It is no longer applied by the current workflow. Current CI expects the scheduler migration to fail with IZI_SCHEDULER_NO_GO and verifies that no cron/net schema, cron-token RPC, or Vault scheduler bearer token is created. This is source/CI evidence only; it does not certify hosted extension ACLs. A future scheduler requires a separate source design, real extension binary/catalog audit, queue-header risk decision, retention policy, and explicit owner approval. Keep scheduler NO-GO.

## Owner decision list — separate approvals

1. **Gate 0 evidence:** run the read-only Management API collector and manual export helper. Share only JSON metadata and SHA-256 manifest, not credentials or dump contents. Restore the export in nonproduction and provide the result.
2. **Gate 1:** decide whether to apply only the two base migrations after backup/restore evidence and the immediate production drift preflight are green.
3. **Gate 2:** decide whether to deploy only the two Edge Functions after source archive/checksum and rollback package review. Delete/fail-closed commands remain owner-only.
4. **Manual ingestion:** separate approval after successful Gate 1 and Gate 2 verification; one run, no Helius key required, scheduler still off.
5. **Scheduler:** no approval requested; remain NO-GO pending effective exposed-schema config, real extension/ACL evidence, queue credential risk decision, and retention plan.
6. **Leaked Password Protection:** separately decide whether to enable; currently disabled and unchanged.

**Current decision:** Gate 0 is open; Gate 1 is source/disposable-test reviewed; Gate 2 rollback is unit-tested only; scheduler remains NO-GO. No production actions were taken.


## Recovery source archive and SHA-256 verification

The refreshed source recovery snapshot is commit `eaf4d42b5e2acac18f80af122cf50ce7f4ff7ebc` on the PR branch. Review:
- `recovery-archive/SHA256SUMS.json` or `recovery-archive/SHA256SUMS.txt` for SHA-256 of 30 migration, Edge source, shared dependency, rollback, script, and archived deployed function files.
- `recovery-archive/deployed-edge-functions/manifest.json` for the deployed versions, `verify_jwt`, platform `ezbr_sha256`, and capture timestamps of the four currently deployed Edge Functions.
- Archived original function source by slug/version under `recovery-archive/deployed-edge-functions/`.

The platform `ezbr_sha256` and the SHA-256 for the stored raw entrypoint file are distinct hashes. The manifest keeps both; do not compare them as if they were the same object. This archive intentionally does not include secrets or runtime environment values. It is source for recovery/reprovisioning, not a restorable Supabase project backup.

### CI at the original source-code snapshot

Exact original code snapshot commit: `2ffe22c885b016879e4baf56c57a77e668121408`. Later Gate 0 script hardening has its own Windows smoke run and refreshed checksums; it is not the same code snapshot.

- Repository workflow `51528183537`: all three jobs Success (Python tests including drift/RLS and full offline suite; Windows SQLCipher/encryption plus idempotent history sync; Deno type checks and fail-closed rollback tests).
- Windows workflow `51528183555`: Success (both PowerShell Gate 0 scripts parsed, launcher checks, offline PowerShell collector smoke).

The current source review and rollback test passed CI. No remote backup export, restore, Edge function delete/redeploy, production migration, or manual ingestion was performed. Later documentation-only/checksum-manifest commits may trigger new CI; use the actual latest PR head/status before any owner decision.


## Gate 0 — hardened helper status (24 December 2026 WITA)

Both Gate 0 scripts were tightened on the PR branch:
- fixed project reference and Singapore region; no caller-provided target parameter;
- explicit project identity preflight before backup, PostgREST or dump access;
- GET-only Management API requests with redirects disabled and status-only failures;
- explicit allowlist for PostgREST output (no jwt_secret);
- fixed local output locations under LOCALAPPDATA, outside the repository, with restrictive Windows ACLs;
- backup export uses explicit --remote reference without supabase link, verifies PostgreSQL 17.x and project ACTIVE_HEALTHY, and records per-file + manifest SHA-256;
- backup export requires an existing Docker engine because the Supabase CLI runs pg_dump in a container; it stops before database access if Docker is unavailable.
The latest Windows smoke workflow adds static contracts for these protections. These checks do not constitute execution of the scripts against the owner's machine, Management API, or production database.


### Important recovery correction — CLI data-only semantics

The schema-only dump excludes Supabase-managed schema definitions, but the CLI data-only export is not limited to `public`. Supabase's current platform-to-self-hosted restore guide says the data dump includes Auth and Storage records, including Auth password hashes/MFA/session-refresh data and Storage metadata. This is distinct from the schema dump's managed-schema exclusions. The export helper's manifest now records that sensitivity explicitly, and its console warning states that ACL restriction is not encryption.

For restore testing, use a disposable local Supabase stack (PostgreSQL 17 by default), not a bare PostgreSQL container lacking Auth/Storage managed schemas. Follow the current official restore sequence: reset target default privileges for `anon`, `authenticated`, and `service_role`; restore roles; restore schema; set `session_replication_role = replica` for the data import where appropriate; then verify object grants/RLS. The source dump is plain SQL and is compatible across PostgreSQL versions, but service-managed schema versions/extensions can still differ, so a disposable test is mandatory. See [Supabase restore-from-platform guide](https://github.com/supabase/supabase/blob/master/apps/docs/content/guides/self-hosting/restore-from-platform.mdx).
