# PROJECT IZI — production migration reconciliation

**Audit basis:** source branch `chore/runtime-source-reconcile-v13`, reviewed source/test head `8d05addc312ee8a17f885189bf29f796459f8148`; Supabase project `uwbcujjekbxtieockjyd`, Singapore (`ap-southeast-1`), PostgreSQL 17.12.  
**Production inspection:** read-only, 24 December 2026 WITA. This document records a preflight review, not deployment authorization.

## Decision

**Gate 1 source review: conditionally reviewed, not approved to apply. Gate 2: source review only, not approved to deploy. Scheduler activation: NO-GO.**

No production DDL, migration, extension, Edge Function deployment, scheduler, secret, Auth setting, or data was changed. Production ingestion was not run.

The migration ledger is authoritative. It has 12 historical entries. Two source files correspond to the first two ledger entries despite filename/version mismatch. Ten historical SQL sources remain missing and were not reconstructed or replayed.

## Historical ledger reconciliation

| Ledger version | Production name | Repository source |
|---|---|---|
| 20261218033022 | izi_backend_foundation | `20261218000100_izi_backend.sql` — present; filename/version mismatch |
| 20261218033030 | izi_paper_ledgers | `20261218000200_izi_paper_ledgers.sql` — present; filename/version mismatch |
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

The prior search covered reachable branch tips, recursive Git trees, migration-path history and PR #1–#7 changed paths. Ledger statement bodies do not substitute for original SQL, transaction context, deployment order or review history.

## Current production facts — read-only

- Project is `ACTIVE_HEALTHY`, Singapore, PostgreSQL 17.12.
- Ledger: 12 entries.
- Public application tables: 13; all 13 have RLS enabled. This includes the market snapshot, seven GMGN tables, three Solana PAPER tables and two Bybit PAPER tables. Existing owner-read/owner-insert policies use `auth.uid() = owner_id`.
- `izi_ingestion_runs`, `izi_onchain_snapshots` and their identity sequences/indexes are absent.
- `vault.secrets` contains zero rows. `supabase_vault` and `pgcrypto` are installed. Vault schema and objects are owned by `supabase_admin`; the `extensions` schema is owned by `postgres`.
- Installed extensions include `pgcrypto` in `extensions` and `supabase_vault` in `vault`; `pg_cron` and `pg_net` are absent. Schemas `cron` and `net`, and `cron.job`, are absent.
- Existing public IZI/GMGN SECURITY DEFINER RPCs are owned by `postgres` and have service-role-only EXECUTE ACLs. The four new Helius/owner RPC names are absent.
- Edge Functions: `izi-gmgn-console` v7 (`verify_jwt=false`), `gmgn-readonly` v13 (`true`), `izi-market-free` v1 (`true`), `izi-owner-bootstrap` v2 (`false`). `izi-provider-credentials` and `izi-free-ingest` are not deployed.
- Vault secret row count is zero. No Helius key or cron bearer exists.
- Auth Security Advisor reports **Leaked Password Protection Disabled** (warning). Not changed.
- The database role catalog includes platform-managed LOGIN roles. Supabase's pg_net security guidance says queued request headers can be read by database LOGIN roles. Current pg_net is absent, so there is no current IZI queue/token exposure.
- Backup/recovery point: **not verified**. The available project/database connector did not expose backup inventory or restore-test evidence. Do not assume a recoverable backup exists.
- The effective PostgREST exposed-schema setting was not readable through the available database query. Verify through Supabase API settings/Management API before any scheduler activation.

## Forward migration review

### 1. `20261223000050_helius_free_vault.sql`

- Four SECURITY DEFINER RPCs: set/get/delete optional Helius key and resolve the unique PROJECT IZI owner.
- Pinned search paths include `pg_catalog` first and `pg_temp` last.
- Preflight fails if any of the four public RPC names already exist, avoiding silent `CREATE OR REPLACE` takeover.
- EXECUTE is revoked from PUBLIC, anon and authenticated; granted only to service_role.
- Vault data access is inside the definer functions. The getter returns a key only to the service-role caller; the Edge Function returns only configured/not-configured status.
- SQL length validation is 16–256 characters; the credential Edge Function applies a stricter trimmed `[A-Za-z0-9_-]` allowlist and verifies the key before storage.
- The RPC takes owner ID as an argument, but only service_role can call it. The Edge Function derives the owner from the authenticated session and compares it with the database owner lookup before passing the ID. This is not an end-user callable RPC.
- Helius remains optional; no key is required for market ingestion.

### 2. `20261223000300_izi_free_pipeline.sql`

- `izi_ingestion_runs`: identity PK, owner FK to `auth.users(id)`, UUID run ID, unique (owner_id, run_id), status/result checks and timestamp check.
- `izi_onchain_snapshots`: identity PK, composite FK (owner_id, run_id) to ingestion runs, unique owner/event and owner/run/dataset/index keys, provider/dataset/chain/record checks.
- Six indexes support owner/time reads, provider/dataset lookup, token/time lookup, run lookup and retention.
- RLS is enabled. Authenticated receives SELECT only, with owner_id = auth.uid() policies on both tables. No authenticated INSERT/UPDATE/DELETE policy or grant is created.
- service_role receives run SELECT/INSERT/UPDATE/DELETE and snapshot SELECT/INSERT/DELETE; identity sequence USAGE/SELECT is granted to service_role.
- Tables are created without `IF NOT EXISTS`; a preflight aborts if either table, identity sequence or named index already exists. Index creation is not `IF NOT EXISTS`; existing policy replacement is not attempted. This is deliberate fail-closed behavior: drift must be reconciled separately.
- Snapshot owner integrity is transitively enforced by the composite FK to a run whose owner_id references auth.users.
- The worker's retention deletes are owner-scoped; snapshots target 14 days and run summaries 90 days. No production rows exist yet.

### 3. `20261223000400_izi_free_scheduler.sql` — not approved / blocked

Supabase's current documentation distinguishes the extension registration namespace from its runtime objects:

- `pg_net` is registered under `extensions`, while functions and queue objects live in schema `net`.
- `pg_cron` is registered under `pg_catalog`, while jobs and run history live in schema `cron`.
- The migration now checks extension namespace expectations, `net.http_post(text,jsonb,jsonb,jsonb,integer)`, `net.http_request_queue`, `net._http_response`, `cron.job`, `cron.job_run_details`, and `cron.schedule(text,text,text)` before scheduling. It fails on an existing scheduler job or token RPC.
- The CI mock now models separate `extensions` and `net` schemas and the actual five-argument pg_net function shape. It does **not** install the real pg_net/pg_cron binaries or prove the hosted extension catalog/worker behavior. CI's extension statements are deliberately stripped and replaced with mocks. Do not describe this as a real-extension disposable PostgreSQL integration test.
- **Critical platform constraint:** Supabase documents that pg_net objects are owned by `supabase_admin`, and `REVOKE` issued as `postgres` cannot remove grants that `supabase_admin` issued. PUBLIC grants on net schema/tables/functions may remain. The previous migration's misleading net/cron REVOKE statements have been removed. A pg_net request queue stores URL, headers and body until send; treat bearer headers as readable by any database LOGIN role. Do not assume Vault protects a token after it is queued.
- The current project has multiple platform-managed LOGIN roles. Their internal operational access is platform-controlled. Any future user-created direct-LOGIN role must be treated as able to inspect queued headers.
- Before scheduler activation, verify `net` is not in the Data API exposed schemas, inspect actual pg_net ACL grantors and worker role, confirm there are no untrusted direct database LOGIN roles, and explicitly accept the transient queue-token exposure. The exposed-schema setting and actual pg_net catalog cannot be checked while the extension is absent.
- Scheduler is not part of Gate 1 or Gate 2. It must remain unapplied and disabled until a separate security decision after manual ingestion.

## Disposable test boundary

CI currently runs PostgreSQL migration/RLS tests with a minimal Auth/Vault/cron/pg_net mock. The tests validate the migration SQL against the mock contract, RLS isolation, owner RPC permissions, pinned search paths and expected managed pg_net ACL semantics. They do not establish compatibility with the hosted extension binaries, Supabase's actual extension owner/grants, project backup restore, deployed Edge runtime secrets, or real provider calls.

## Gate assessment

| Gate | Assessment | Remaining blocker |
|---|---|---|
| Gate 0 — read-only production preflight | Partially complete | Backup/recovery evidence unavailable; PostgREST exposed schemas not verified |
| Gate 1 — Vault + pipeline migrations | Source reviewed, not approved | Requires verified backup/recovery point and immediate pre-apply catalog drift check |
| Gate 2 — Edge Functions | Source reviewed, not approved | New functions absent; no prior deployed version exists for rollback; deployment bundle/runtime verification still required |
| Manual ingestion | Not proven | No production deployment or live ingestion; owner session and real provider outcomes untested |
| Scheduler | NO-GO | Managed pg_net queue ACL/token exposure and real extension catalog not validated |

## Checksums

GitHub Contents API blob SHA-1 values for the reviewed migration files at source/test baseline `8d05addc312ee8a17f885189bf29f796459f8148`:

| File | Git blob SHA-1 |
|---|---|
| `20261223000050_helius_free_vault.sql` | `efd34ebb41b3d8039f163fc0835ab9552da2647e` |
| `20261223000300_izi_free_pipeline.sql` | `be0143ceb1eb9bc7cf4b1b65647ccc0d57405b52` |
| `20261223000400_izi_free_scheduler.sql` | `dbd513edaa8e749ed1cdf13f22650c5098f2504f` |

Re-fetch and recompute all file checksums at the final PR head before any future approval. These are Git blob SHA-1 identifiers, not SHA-256 file digests.

## Rollback boundary

- Before ingestion writes, a separately reviewed rollback may remove new pipeline objects only after dependency checks.
- After data exists, do not drop tables or truncate automatically; preserve/export evidence and disable the worker.
- Do not drop pg_net/pg_cron if any unrelated webhook or job depends on them.
- Vault secret deletion is an explicit owner action.
- The two new Edge Functions have no existing production version to restore. A fail-closed rollback artifact and exact deployment bundle must be prepared before Gate 2 approval.
- Never recreate or replay the ten missing historical migrations.

**Status:** forward-only source reviewed with blockers documented. Production unchanged. No gate was executed.
