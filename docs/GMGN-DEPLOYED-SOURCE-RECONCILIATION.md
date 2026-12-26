# PROJECT IZI — Deployed GMGN runtime source and reconciliation

**Audit date:** 23 December 2026 (Asia/Makassar)
**Supabase project:** `uwbcujjekbxtieockjyd` (Singapore, Free plan)
**Repository base:** `feat/supabase-paper-ledgers` at `0b7e5b26c2df1efe64293ef0b11d6a3f43457865`
**Deployed Edge Function:** `gmgn-readonly` v13
**Deployed source SHA-256:** `81dc34204861aa7521ee54dc86223ead4541d9fa111916513d95d81da566cd22`

## Why this branch exists

The deployed Supabase Edge Function had advanced to v13, but the GitHub repository did not contain the runtime source under `supabase/functions/gmgn-readonly/`. This branch records the exact source fetched from Supabase so that future reviews, diffs, tests, and restores can be based on the code that is actually deployed rather than remembered snippets.

The source snapshot is not a new deployment and does not change production.

## Verified runtime contract

- Supabase Edge Function state: ACTIVE, version 13, `verify_jwt=true`.
- Gateway base URL in code: `https://openapi.gmgn.ai`.
- User identity is derived from a Bearer JWT after the Edge gateway verifies JWTs (`verify_jwt=true`).
- GMGN API Key is retrieved per user only through `izi_get_gmgn_api_key` in Supabase Vault.
- No `Deno.env.get("GMGN_API_KEY")` fallback exists in this deployed source.
- `configure_key` calls GMGN `GET /v1/user/info` before storing the submitted API Key with `izi_set_gmgn_api_key`.
- The GMGN API Key is never returned to the browser; `key_status` exposes only whether a key is configured.
- Vault RPC execution is restricted in PostgreSQL to `service_role`; `anon` and `authenticated` cannot execute the key RPCs.
- The gateway contains no swap/order/strategy-write implementation. Only the explicitly listed read/query actions are accepted.
- `token_top_holders` maps to `GET /v1/market/token_top_holders`; `token_top_traders` maps to `GET /v1/market/token_top_traders`.

## Live data status at audit time

Database checks returned:
- Auth users: 1
- GMGN Vault secret names matching `izi_gmgn_api_key_%`: 0
- `gmgn_refresh_runs`: 0 rows
- `gmgn_trade_observations`: 0 rows
- `gmgn_token_intelligence_snapshots`: 0 rows

Therefore, this source being deployed is not evidence of a successful GMGN Query or live ingestion. Live status remains blocked until a valid owner-created Query API Key is accepted by GMGN and a response is persisted.

## Applied migration vs repository source drift

Supabase reports these 12 applied migration records:

| Applied version | Applied name | Source file currently present on base branch |
|---|---|---|
| 20261218033022 | izi_backend_foundation | Related schema file exists, but filename timestamp differs |
| 20261218033030 | izi_paper_ledgers | Related schema file exists, but filename timestamp differs |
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

The base branch contains only two SQL migration source files:
- `20261218000100_izi_backend.sql`
- `20261218000200_izi_paper_ledgers.sql`

The first two applied migration records have equivalent names but different timestamps from the repository filenames. This is migration-history drift. The remaining ten migration definitions are not present as files on the audited branch.

**Do not recreate missing migrations from names alone or reapply them.** Before database rebuild/restore automation, recover the exact DDL from version control/backup where possible, then compare it to live catalog definitions and write forward-only, idempotent reconciliation migrations. The current production database is the reference state until that process is reviewed.

## Server-side scheduler readiness

At audit time:
- `pg_cron` is not installed.
- `pg_net` is not installed.
- `cron.job` and `net.http_request_queue` are absent.
- Supabase Vault is installed.

The recommended future architecture is Supabase Cron (`pg_cron`) + `pg_net` + a dedicated, narrowly authenticated Edge Function. The function must read the owner's GMGN API Key from Vault, query only official GMGN read-only endpoints, and persist records with explicit owner scope. The scheduled caller's privileged Supabase credential must remain in Vault and never be placed in source, browser code, logs, or a public GitHub repository.

Do not schedule ingestion until a valid GMGN Query API Key has been verified and the scheduler function has passed review. Do not pass a service-role JWT to the current user-scoped `gmgn-readonly` handler: it requires a verified `authenticated` user JWT and derives the owner from that JWT. A separate service-to-service entry point is required.

## Security and operational limitations

- Query API Key creation is an authenticated action on the owner's GMGN account; there is no safe backend-only way to mint or retrieve an account credential without that authorization.
- No GMGN key, Supabase secret, password, JWT, wallet secret, or owner bootstrap token is included in this branch.
- Query-only permission is required. Do not configure Trading permission or a GMGN signing private key.
- This branch is documentation/source reconciliation only. It does not change Supabase schema, Edge Functions, Vault, scheduled jobs, production configuration, or data.

## Official references

- GMGN Agent API guide: https://docs.gmgn.ai/index/gmgn-agent-api
- GMGN Skills client implementation: https://github.com/GMGNAI/gmgn-skills/blob/main/src/client/OpenApiClient.ts
- Supabase function scheduling: https://supabase.com/docs/guides/functions/schedule-functions
- Supabase pg_net: https://supabase.com/docs/guides/database/extensions/pg_net

## Re-verification on current PR head — 23 December 2026

This section supersedes any assumption that the earlier audit is still current. Read-only checks were repeated against the current PR head `e1655ff501d5352ae2421a4e080cd04ca37ebce8` and the live Supabase project.

### GitHub evidence

- PR #8 remains Open, Draft, and unmerged.
- Current head: `e1655ff501d5352ae2421a4e080cd04ca37ebce8`.
- Exact-head CI: `AI-IZI repository checks` passed all three jobs (`python-tests`, `deno-edge-function-check`, `windows-gmgn-encryption`).
- Exact-head CI: `PROJECT IZI Windows PowerShell collector smoke test` passed `windows-powershell-smoke`.
- The exact-head checks validate repository/CI behavior only; they do not prove the free ingestion pipeline is deployed or live.

### Live Supabase inventory

Read-only Supabase management and catalog queries returned:

- Project `uwbcujjekbxtieockjyd` is `ACTIVE_HEALTHY`, region `ap-southeast-1`, PostgreSQL 17.
- Applied migration ledger still contains the same 12 records listed in the table above.
- Public schema contains 13 base tables. All 13 report RLS enabled.
- Neither `izi_ingestion_runs` nor `izi_onchain_snapshots` exists in `public`.
- Active Edge Functions are `izi-gmgn-console` v7, `gmgn-readonly` v13, `izi-market-free` v1, and `izi-owner-bootstrap` v2.
- Neither `izi-free-ingest` nor `izi-provider-credentials` is deployed.
- `supabase_vault` is installed. `pg_cron` and `pg_net` are not installed; the `cron` schema is absent.
- No live scheduler job can therefore be considered active from this project state.

### Current blocker and safe next step

The free ingestion implementation remains repository-staged and CI-tested, but is not deployed. The production migration ledger contains 12 historical entries while the current PR branch contains only five SQL migration files; the first two have different timestamps from the corresponding applied records, and the ten remaining historical definitions are not present as source files on this branch.

This is a migration-history reconciliation blocker, not a failing CI test. Do not apply the three new free-pipeline migrations to production, install extensions, deploy functions, create a cron job, reset the database, or fabricate historical migration files to make the ledger appear aligned.

The next engineering task is to recover the exact missing historical migration definitions from trusted repository history/backups where possible, then compare their effects with the live PostgreSQL catalog. If exact historical source cannot be recovered, document the irrecoverable gap and design a reviewed, forward-only reconciliation path based on the actual live schema. No production mutation is authorized by this audit.


## Historical migration source search (24 December 2026)

A second GitHub history search was completed for all ten migration filenames missing from the production ledger. The search covered the current working branch's path history, all nine branch tips, and the changed-file lists of PRs #1–#7. Each exact missing filename returned zero commits on the working branch; no matching SQL file was found at any branch tip or in the historical PR file lists. Only the two original schema migrations are present in the prior Supabase feature chain. The newer free-pipeline migrations in PR #8 are new migrations and cannot be treated as replacements for the ten historical migration definitions.

The production ledger remains authoritative. Catalog objects and current function definitions can be inspected to design a forward-only reconciliation, but they cannot reconstruct the exact original migration scripts or guarantee replay equivalence. Do not fabricate or replay those ten missing migrations.


## Authenticated-user verification hardening — 26 December 2026 WITA

The legacy `gmgn-readonly` source now resolves each bearer session with the target project's `GET /auth/v1/user` endpoint using the platform publishable key before using the returned user ID for per-user Vault lookups. The response is bounded and time-limited. The function no longer treats a locally decoded JWT payload as the source of user identity. The original bearer token is still passed to PostgREST for RLS-scoped row writes; the service-role credential remains server-side for Vault RPC only. The Supabase function config explicitly sets `verify_jwt = true` for `gmgn-readonly` as a separate gateway-level boundary.

This is source and CI hardening only. It does not change the deployed Edge Function, Vault RPCs, user accounts, keys or database. The legacy GMGN console remains a separate per-user, read-only application and is not coupled to the new IZI market pipeline.
