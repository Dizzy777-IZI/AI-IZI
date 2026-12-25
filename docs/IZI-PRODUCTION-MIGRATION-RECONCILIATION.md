# PROJECT IZI — production migration and security reconciliation

**Project:** uwbcujjekbxtieockjyd · Singapore ap-southeast-1 · PostgreSQL 17.12.0.009  
**Repository branch:** chore/runtime-source-reconcile-v13 · PR #8 remains Open / Draft / Unmerged.  
**Review type:** source review, disposable PostgreSQL CI, read-only production catalog. No production deployment or mutation.

## Executive decision

| Workstream | Disposition | Reason |
|---|---|---|
| Gate 0 — backup/recovery | **NOT CLOSED** | Organization is Free. No automatic daily backup or PITR is available on Free. No manual export artifact, backup API inventory, or restore test was available to this review. |
| Gate 0 — PostgREST | **NOT CLOSED** | Effective db_schema and db_extra_search_path remain unknown; no scoped Management API token was available. |
| Gate 1 — Vault + pipeline migrations | **SOURCE REVIEWED; WAITING OWNER DECISION** | Forward-only SQL, RLS, Vault grants, and drift-collision atomic rollback are covered by disposable PostgreSQL tests/CI. No production apply. Gate 0 evidence remains a prerequisite. |
| Gate 2 — first deployment rollback | **PACKAGE PREPARED; UNIT TESTED** | Isolated fail-closed bundle requires JWT and trusted app_metadata, then returns 503 without DB/Vault/provider access. Deno tests cover the handler, not the hosted Edge gateway or real CLI delete/deploy operation. |
| Manual ingestion | **NOT RUN** | New functions/tables are absent in production; no live provider test. |
| Scheduler | **NO-GO — SOURCE MIGRATION FAIL-CLOSED** | The scheduler migration now raises IZI_SCHEDULER_NO_GO before any extension, Vault token, cron job, or HTTP request can be created. Production remains unchanged. Real extension/ACL and queue-header risk review is still outstanding. |

## Production inventory (read-only)

Last refreshed on 24 December 2026 WITA:

- Supabase project is ACTIVE_HEALTHY, region ap-southeast-1, PostgreSQL 17.12.
- Organization plan is **Free** (tier_free).
- Migration ledger contains 12 entries. Two source migrations correspond to the first two ledger entries despite file-name/version mismatch. Ten original historical SQL source files remain unavailable. They were not recreated or replayed.
- The current application inventory contains 13 public application tables. All 13 have RLS enabled. This includes the public market ticker snapshot, seven GMGN tables, three Solana PAPER tables, and two Bybit PAPER tables.
- izi_ingestion_runs and izi_onchain_snapshots are absent. Their new sequence/index names are also absent.
- vault.secrets has zero rows. No Helius API key or IZI scheduler bearer is stored.
- Installed extensions include supabase_vault and pgcrypto; pg_cron and pg_net are absent. Schemas cron and net and the cron.job relation are absent.
- Four deployed functions remain: izi-gmgn-console v7, gmgn-readonly v13, izi-market-free v1, and izi-owner-bootstrap v2. izi-free-ingest and izi-provider-credentials are not deployed. The deployed izi-market-free v1 was not replaced.
- Auth has one account with raw_app_meta_data.project_role=izi_owner_console. Its raw_user_meta_data.workspace is set, but the workspace value is user-editable and is no longer used for authorization in the staged code.
- Auth Security Advisor still reports **Leaked Password Protection Disabled**. It was not changed.
- Existing public SECURITY DEFINER RPCs inspected in the production catalog remain owned by postgres; the IZI/GMGN RPC set inspected is restricted to service_role EXECUTE. New Helius/owner RPCs remain absent in production.

No SQL DDL, policy, grant, Auth config, extension, Vault secret, Edge Function, scheduler, or data was changed. No ingestion was run.

## Gate 0 — backup / recovery evidence

### Plan-level evidence

The Supabase organization is confirmed Free. Supabase's current official guidance states:
- Free plan does not receive automatic daily backups.
- Daily automated backups are available on paid plans.
- PITR is an add-on for paid plans, not a Free feature.
- Free projects should export data using the Supabase CLI and store off-site copies.

This means there is no plan-provided daily recovery point or PITR guarantee for this project. This is not a claim that no manually exported file exists; no such file was provided or accessible during this review.

### What is still unknown

- No backup inventory, backup ID, physical-backup timestamp, or last manual export was verifiable through the available project connector.
- No PITR configuration was obtained from the Management API.
- No database export file was available to inspect.
- No restore was performed. There is no restore-test evidence and no RTO can be stated.
- The exact PostgREST exposed schema list and extra search path were not available through SQL. current_setting('pgrst.db_schemas', true) returned NULL on the inspected database connection; NULL is not proof of an empty or secure exposed-schema list.

### Owner-side evidence collectors added

1. scripts/windows/get-izi-gate0-evidence.ps1
   - Fixed to project ref uwbcujjekbxtieockjyd and Singapore region ap-southeast-1; it has no caller-overridable project/output parameters.
   - Uses a secure local prompt for a scoped Supabase PAT. It first GETs the project endpoint and validates exact id/region, then GETs /database/backups and /postgrest. Redirects are disabled; errors are reduced to HTTP status only.
   - Required fine-grained PAT permissions, limited to this project and Read only: Project settings (identity preflight), Backups (backup inventory), and Data API config (PostgREST settings). Corresponding OAuth scope families are database:read and rest:read. Data API config secret-read is not needed.
   - Saves only allowlisted backup metadata and db_schema / db_extra_search_path / max_rows / nonsecret pool settings; it deliberately omits PostgREST jwt_secret, token and credential values.
   - Output is fixed under %LOCALAPPDATA%\PROJECT-IZI\Gate0\Evidence, ACL-restricted to the current Windows user, SYSTEM and Administrators; the repository path is rejected.

2. scripts/windows/export-izi-manual-database-backup.ps1
   - Fixed to the same project and region; it performs a Management API project identity read and verifies ACTIVE_HEALTHY + PostgreSQL 17.x before any dump.
   - Does not run supabase link. It copies only the reviewed supabase/config.toml into a temporary CLI workspace with no linked-project metadata, then calls the CLI with explicit --remote=<project-ref> and --workdir=<isolated-temp-workspace>. This avoids CLI v3 ignoring SUPABASE_DB_PASSWORD when the source checkout is linked to a different project. The temporary workspace is removed after the export attempt. Existing Supabase CLI and running Docker engine are required.
   - Secure local prompts obtain a scoped token with Project settings Read permission and the database password. They are supplied to the CLI child process as environment variables, not command-line arguments or files.
   - Exports application schema, data and custom roles separately; the data-only export uses --use-copy and excludes storage.buckets_vectors, storage.vector_indexes, and storage.buckets_analytics per the official self-hosted restore guide. It hashes each output twice, saves file sizes/SHA-256 in manifest.json, creates manifest.sha256, and re-reads/verifies the manifest digest.
   - Output is fixed under %LOCALAPPDATA%\PROJECT-IZI\Backups, outside the repository, with restrictive Windows ACL. Partial artifacts are deleted on failure. ACL is not encryption: the script does not verify volume encryption. Owner must verify BitLocker/device encryption on the LOCALAPPDATA volume (FullyEncrypted, ProtectionStatus On, 100%) before running/retaining SQL dump files; otherwise use an encrypted drive/container.
   - Does not claim to be a full Supabase project backup. The schema-only dump excludes definitions/migrations for managed schemas such as auth, storage, cron, vault and extension-created schemas. Separately, Supabase's current platform-to-self-hosted restore guide says the CLI data-only dump can include Auth records (password hashes, MFA factors, sessions/refresh tokens) and Storage database metadata. Treat application-data.sql as highly sensitive. The dump does not include Storage object bytes, Vault secret values, Auth provider/service configuration, Edge runtime secrets, PostgREST settings, project/network settings or Realtime configuration. Custom LOGIN role passwords are not included in the role-only export.

### Restore result and Gate 0 decision

**Restore not tested.** There is no backup/export artifact in this environment to restore. The helper scripts are source-prepared; they do not prove a backup exists or that restore works.

The Supabase connector currently available to this session does not expose the Management API backup-list or PostgREST-configuration GET endpoints. Official API references confirm the backup-list operation requires OAuth scope database:read plus fine-grained permission backups_read, while PostgREST configuration requires rest:read plus data_api_config_read; secret-read is not required when only nonsecret fields are needed. SQL current_setting('pgrst.db_schemas', true), current_setting('pgrst.db_extra_search_path', true), and current_setting('pgrst.db_max_rows', true) returned NULL on the connector's database session; these NULL values are not evidence of an empty or safe exposed schema list. No scoped PAT or database password is available to this execution session. The hardened local collector is therefore the required path to retrieve the effective remote settings and produce the dump. No credential is requested through chat.

Gate 0 remains blocked until the owner has:
- captured the Management API JSON report;
- produced the private database export set and SHA-256 manifest;
- restored the application schema/data into a local or disposable environment;
- verified the expected tables, constraints, policies, grants, and application data in that nonproduction restore;
- documented what separate Auth, Storage, Vault, Edge Function, Auth config, and Data API configuration recovery steps are needed.

Never send a Management API token, database password, JWT, API key, Vault value, or raw secret to chat. The JSON evidence file and SHA-256 manifest can be reviewed without sharing database password/token. Do not upload the SQL dumps to a public repository.

## PostgREST / Data API exposure

Actual remote values are still unknown. The new PowerShell evidence collector reads:
- db_schema: schemas exposed through PostgREST.
- db_extra_search_path: extra schema search path.
- max_rows and pool settings.

It intentionally omits jwt_secret.

Until the owner report is available, do not state that net, cron, vault, or extensions is or is not exposed. The SQL catalog proves the current net and cron schemas are absent; it does not prove the remote PostgREST config. Direct database privileges and Data API exposure are separate controls.

Required post-report review:
- public only when needed for app tables and every exposed table has RLS/appropriate grants.
- net, cron, and vault must not be exposed to the Data API.
- extensions should not be exposed unless a specific API use requires it.
- Extra search path must not make privileged internal schemas an unsafe name-resolution surface.
- Confirm effective role grants separately from PostgREST schema settings.

The current Supabase CLI restore guide clarifies that the schema-only file omits managed schema definitions, whereas the data-only file includes eligible data rows from managed Auth and Storage tables. It specifically lists Auth password hashes, MFA factors, active refresh tokens/sessions and Storage metadata. The data-only export must therefore be protected as a credential-bearing artifact even though the schema-only dump excludes auth/storage DDL. Storage object bytes, Vault secrets and platform service settings remain separate. The local restore target should be a fresh Supabase stack (PostgreSQL 17) to provide compatible Auth/Storage managed schemas; a bare PostgreSQL container is not sufficient for this complete data dump. See the current [Supabase restore-from-platform guide](https://github.com/supabase/supabase/blob/master/apps/docs/content/guides/self-hosting/restore-from-platform.mdx).

Read-only PostgreSQL catalog recheck (24 December 2026 WITA):
- The public schema contains 13 ordinary tables and no public views/materialized views in the inspected relation inventory.
- All 13 tables have RLS enabled; none has FORCE ROW LEVEL SECURITY. The table owner is postgres, so owner-role access can bypass RLS as normal PostgreSQL behavior.
- anon has no SELECT privilege on these 13 tables. authenticated has SELECT and INSERT privileges, with both policies owner-scoped to auth.uid() = owner_id; no UPDATE/DELETE privileges were present. service_role has worker-level full table privileges and bypasses RLS by design.
- Schema USAGE: anon/authenticated/service_role have USAGE on public, extensions, auth and storage. anon/authenticated do not have USAGE on vault; service_role does. The net and cron schemas are absent. Extensions installed are pgcrypto, pg_stat_statements, uuid-ossp, plpgsql and supabase_vault; pg_cron and pg_net are not installed.
- These are PostgreSQL catalog grants, not PostgREST exposure settings. The effective db_schema/db_extra_search_path/max_rows are still unverified until the Management API response is captured. In particular, auth/storage/extensions USAGE grants do not prove those schemas are exposed, and must not be treated as proof they are hidden either.

Additional internal grant and non-database inventory audit (read-only, 24 December 2026 WITA):
- `auth`: anon/authenticated have no SELECT/INSERT on the inspected Auth tables. The Auth helper functions `auth.uid()`, `auth.jwt()`, `auth.role()`, and `auth.email()` are executable by anon/authenticated, as expected for Supabase JWT helpers. Do not expose the Auth schema through PostgREST.
- `extensions`: schema USAGE is granted to anon/authenticated. Both `pg_stat_statements` and `pg_stat_statements_info` views have SELECT for anon/authenticated; numerous installed extension functions also have EXECUTE. If `extensions` is listed in PostgREST `db_schema`, this grants an unnecessary API surface, including query-statistics views and extension RPC functions. Effective exposure is **not confirmed** until the Management API result is captured. Treat `extensions` as not suitable for Data API exposure.
- `storage`: schema USAGE is granted to anon/authenticated. Several storage relations (including `buckets` and `objects`) have anon/authenticated grants, and various storage helper functions are executable. This is the internal Storage service schema; it must not be added to PostgREST exposed schemas. Actual Data API exposure remains unknown.
- `vault`: anon/authenticated have no schema USAGE and no SELECT/EXECUTE on inspected Vault secrets/functions; service_role-only access remains in effect.
- A count-only inventory found one Auth user, one Storage bucket marked public, one Storage object metadata row, and zero Vault secrets. The object bytes are held by Storage service and are not in a database SQL dump. The bucket/object content was not fetched or copied. Because the bucket is marked public, its existing access intent should be reviewed by the owner separately; no bucket setting was changed.
- No `net`/`cron` schema, queue/job relations, or installed `pg_net`/`pg_cron` extension was found.

This is PostgreSQL privilege and object inventory, not proof that any of those schemas are exposed through PostgREST. Keep the effective schema configuration unknown until its Management API response is read.

No production API config was changed.

## Historical migration reconciliation

| Production ledger version | Ledger name | Repository source |
|---|---|---|
| 20261218033022 | izi_backend_foundation | 20261218000100_izi_backend.sql — present; filename/version mismatch |
| 20261218033030 | izi_paper_ledgers | 20261218000200_izi_paper_ledgers.sql — present; filename/version mismatch |
| 20261219015932 | enable_pg_net_for_gmgn_readonly | Missing |
| 20261219020149 | restrict_pg_net_to_database_admin | Missing |
| 20261219023352 | remove_temporary_pg_net_diagnostic_extension | Missing |
| 20261219050227 | index_solana_paper_source_intent_fk | Missing |
| 20261219154603 | secure_per_user_gmgn_vault_keys | Missing |
| 20261219155017 | restrict_gmgn_vault_rpc_to_service_role | Missing |
| 20261219180933 | one_time_project_owner_console_bootstrap | Missing |
| 20261219181202 | harden_service_only_gmgn_vault_access | Missing |
| 20261221023404 | create_public_static_console_bucket | Missing |
| 20261221023435 | rotate_expired_owner_bootstrap_link | Missing |

The migration ledger remains the historical truth. Ten missing SQL sources must not be reconstructed from ledger names or guessed statement bodies.

## Gate 1 — final source review

### Vault migration: 20261223000050_helius_free_vault.sql

- Entire migration is wrapped in BEGIN / COMMIT.
- A preflight rejects any pre-existing public function name in the four RPC name set. It fails closed before creating anything.
- Creates four SECURITY DEFINER RPCs: set/get/delete optional Helius key, and resolve unique owner UUID.
- search_path pinned to pg_catalog, needed schema(s), and pg_temp last.
- PUBLIC, anon, and authenticated EXECUTE are revoked; service_role alone receives EXECUTE.
- Vault getter returns the secret only to service-role internal calls. The public credential handler returns a boolean configured state, never the value.
- Owner lookup now trusts only auth.users.raw_app_meta_data.project_role='izi_owner_console'. It no longer reads raw_user_meta_data.workspace.
- The Edge Function authenticates the bearer session with Supabase Auth, checks trusted app_metadata, calls the internal owner resolver, and requires the session UUID to match that unique owner.
- Helius remains optional; no Helius key is created or required by market discovery.

### Pipeline migration: 20261223000300_izi_free_pipeline.sql

- Entire migration is wrapped in BEGIN / COMMIT.
- Preflight fails if either target table, generated identity sequence, or any target named index already exists.
- No CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, or destructive policy replacement is used.
- izi_ingestion_runs: identity PK; owner FK to auth.users(id); unique (owner_id, run_id); status and timestamp checks.
- izi_onchain_snapshots: identity PK; owner/run composite FK; owner/event and owner/run/dataset/index unique keys; provider/dataset/chain/record checks.
- Supporting indexes: owner/time, retention, provider/dataset/time, token/time, captured time, owner/run.
- RLS enabled on both tables. Authenticated can SELECT only rows where owner_id = auth.uid().
- Authenticated has no INSERT/UPDATE/DELETE policy or grant. service_role has only the worker grants and identity sequence privileges.
- Existing Solana PAPER and Bybit tables are not in the migration target set.

### Disposable test coverage

The current repository CI uses disposable PostgreSQL 17 with minimal Auth/Vault contract fixtures. It applies Vault and pipeline migrations, performs RLS smoke checks, and runs the drift script in separate temporary databases. The cron/pg_net interface mocks are no longer installed by this workflow because the scheduler migration is intentionally fail-closed:
- Vault RPC name collision.
- Pipeline table collision.
- Pipeline index-name collision independently.
- Each collision must abort and leave no migration-created partial objects; the pre-existing sentinel object remains unchanged.

This tests transactional rollback and the migration's fail-closed object checks on PostgreSQL 17. It does not prove Supabase-hosted catalog compatibility or production behavior. CI treats the scheduler NO-GO exception as the expected result, then checks that no cron/net schemas, scheduler token RPC, or Vault bearer token were created. No real pg_net/pg_cron extension binary is installed or exercised.

## Gate 2 — first-deployment rollback package

New isolated package:
- rollback-package/supabase/config.toml
- rollback-package/supabase/functions/_shared/fail-closed.ts
- rollback-package/supabase/functions/izi-free-ingest/index.ts
- rollback-package/supabase/functions/izi-provider-credentials/index.ts
- rollback-package/tests/fail-closed_test.ts
- rollback-package/README.md

### Strategy A — delete

Supabase CLI documents supabase functions delete <name> --remote=<project-ref>. Delete removes the deployed function but does not delete the local source. There is no separate pause command in the current CLI subcommand list. Exact owner-authorized commands are in the package README.

**Not executed or empirically tested** against a hosted disposable project. The project has no disposable Supabase branch, and no project-mutating action is authorized in this review.

### Strategy B — fail-closed redeployment

The isolated rollback config sets verify_jwt=true for both functions. The handler:
- requires a JWT at the Edge gateway and independently verifies the bearer against Supabase Auth;
- authorizes only trusted app_metadata.project_role;
- returns 401 without valid session, 403 for non-owner, and 503 FUNCTION_DISABLED for owner;
- never reads request body;
- has no service-role key, PostgREST RPC, database write, Vault, provider, Helius, cron, or trading dependency;
- bounds Auth response size and holds a 5-second timeout through response body consumption.

Deno unit tests with mocked Auth fetch verify owner/other/missing session, CORS/method restriction, no DB/RPC calls, generic failure handling, and timeout through slow body reads.

**Evidence boundary:** this is unit-tested handler behavior, not a live Edge gateway deployment, not Supabase Auth end-to-end, and not an actual remote delete/redeploy test. Do not call the entire rollback lifecycle fully verified yet. The exact source package can be archived and SHA-256 checksummed; deployment itself remains owner-gated.

### Restore original reviewed code after rollback

The README records the CLI commands to deploy reviewed original functions from the repository root using the intended config flags. Restore is not executed. After any future deployment/rollback, verify the Edge Function slug/version, JWT flag, source SHA-256 and endpoint behavior.

## pg_net / pg_cron — evidence and residual risk

Current production project: both extensions absent; no net/cron schema and no scheduler job. There is no current IZI queue or cron exposure. Separately, the source migration is now an unconditional IZI_SCHEDULER_NO_GO guard. Even a future deployment attempt must stop before creating extensions, secrets, jobs, or HTTP requests. This guard does not imply that any staging project has been designated.

Supabase's current pg_net documentation:
- extension registration is in extensions, while runtime API and request queue are in net;
- queue contains URL, headers and body until the worker sends/dequeues the request;
- default response retention is 6 hours;
- objects are platform-managed by supabase_admin, with grants not revocable by project role postgres;
- net schema is not exposed by default through Data API; anon/authenticated are NOLOGIN, but direct database LOGIN roles with schema access can read the queue.
The queue is not RLS-protected. Do not treat Vault encryption at rest as protection after the token has been decrypted into the queued request header.

Supabase-managed pg_cron grants:
- job/history tables and schedule/unschedule functions have platform defaults;
- PUBLIC does not receive schema USAGE by default; postgres is the ordinary project role with cron schema USAGE;
- jobs execute as the scheduling role; ownership controls who can unschedule; a role with BYPASSRLS differs from an ordinary role;
- cron.job_run_details history remains after unscheduling and is not automatically cleaned.

No real pg_net/pg_cron binaries are installed in the disposable CI database. Their real catalog, worker roles and effective grants remain untested. Current CI only verifies the fail-closed source guard has no side effects. Scheduler remains NO-GO.

### Future job-history retention plan

Before activating any scheduler, create a separately reviewed cleanup policy retaining at least 30 days of cron.job_run_details for incident investigation. Cleanup must be narrowly scoped to IZI job IDs, scheduled as the same trusted owner role, and separately tested so it cannot delete unrelated job history. This policy is not installed or scheduled yet.

## Owner decision

1. **Gate 0 evidence:** provide the output JSON from the read-only Management API collector and the SHA-256 manifest from the manual export. Restore those exports only into a local/disposable target; do not restore production.
2. **Gate 1:** decide whether to apply only the two base migrations after backup/restore evidence and the immediate production drift preflight are green.
3. **Gate 2:** decide separately whether to deploy the two new functions after rollback package and source archive checksums are verified; delete/fail-closed commands remain owner-only.
4. **Manual ingestion:** separate approval after successful Gate 1 and Gate 2 verification, no Helius key required, scheduler still off.
5. **Scheduler:** no approval requested; remain NO-GO pending effective exposed-schema config, real extension/ACL validation, queue credential risk decision, and retention plan.
6. **Leaked Password Protection:** separately decide whether to enable; currently disabled and unchanged.

**Status:** Gate 0 not closed; Gate 1 source reviewed and disposable rollback-tested; Gate 2 rollback source package unit-tested but not end-to-end deployed; scheduler remains NO-GO. No production changes.


## Source archive and SHA-256 provenance

A refreshed recovery-source snapshot was recorded at branch commit `eaf4d42b5e2acac18f80af122cf50ce7f4ff7ebc`. The commit contains:
- `recovery-archive/SHA256SUMS.json` and `recovery-archive/SHA256SUMS.txt`: 30 source/config/script artifacts with SHA-256 calculated over exact UTF-8 bytes.
- `recovery-archive/deployed-edge-functions/manifest.json`: production version, `verify_jwt`, creation/update metadata, and Supabase platform `ezbr_sha256` for the four deployed Edge Functions.
- Archived deployed entrypoints under `recovery-archive/deployed-edge-functions/{slug}/v{version}/index.ts`.

The Supabase platform digest (`ezbr_sha256`) is retained separately from the SHA-256 of the archived raw `index.ts` source. These digests have different subjects and are not interchangeable. The four archived deployed sources were scanned for literal service-role keys, JWTs, `sb_secret` values and hard-coded GMGN X-APIKEY values; none were detected by the source scan. This is a source recovery copy, not a full Edge Function deployment bundle (runtime secrets/configuration are intentionally excluded).

Primary file checksum table:

| File | SHA-256 | Gate / purpose |
|---|---|---|
| `20261223000050_helius_free_vault.sql` | `bd2a435376dbeb1c0e0789b1f7544c39d628505298a0744005f050830a9b8c74` | Gate 1 — Vault RPCs |
| `20261223000300_izi_free_pipeline.sql` | `1aeae794ce328a00c6b526827d2f629e5f1a15f6a1e685c5105f9384638e17f4` | Gate 1 — pipeline tables |
| `20261223000400_izi_free_scheduler.sql` | `fba81ba6ca9ca40c7e67f952d1feb2bd1acdbf0bd6fea8e3e20936e7f146e2e0` | Future scheduler gate; DO NOT APPLY |
| `izi-provider-credentials/index.ts` | `db360075179f5e49f5bcc8dd560e06fb1bb132e0bb944098d3f806a351082f4c` | Gate 2 |
| `izi-free-ingest/index.ts` | `849647fe83b10a50f4d2498c41c976ade260df6c54862faea9df10438c016942` | Gate 2 / manual ingestion |
| `rollback-package/supabase/functions/_shared/fail-closed.ts` | `36c068ac1fe3d76da56a5d7ed4114b8168672265a9cfeff28ccbdefa2d095326` | Gate 2 rollback |

The full transitive runtime dependencies, rollback tests/config, Gate 0 helper scripts and four deployed Edge Function source files are listed in the machine-readable manifest. The checksums describe files as they existed at source snapshot commit `2ffe22c...`; later documentation/manifest commits do not change those source bytes. Re-fetch and recompute before any future approval if source files change.

## CI evidence on source snapshot

Commit `2ffe22c885b016879e4baf56c57a77e668121408` completed both GitHub workflows successfully:
- Repository checks run `51528183537`: Python migration/RLS + drift and complete offline tests **Success**; Windows SQLCipher/encryption and Solana journal history tests **Success**; Deno Edge Function type-check and rollback handler tests **Success**.
- Windows smoke run `51528183555`: PowerShell syntax parsing of both Gate 0 scripts, launcher safety checks, and deterministic offline collector smoke **Success**.

These are CI/disposable evidence, not live restore, PostgREST Management API, real extension-binary, hosted Edge rollback, or production ingestion evidence.
