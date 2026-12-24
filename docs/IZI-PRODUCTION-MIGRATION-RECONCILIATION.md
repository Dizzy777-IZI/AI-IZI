# PROJECT IZI — production migration reconciliation

**Review basis:** PR #8 head `577b7b8476b9b79702d7499244c189bbbbdd30a3` and read-only Supabase Singapore project `uwbcujjekbxtieockjyd`, PostgreSQL 17.12; checked 24 December 2026 WITA.

## Decision

The live migration ledger is authoritative. It contains 12 entries. Two repository migration files correspond to the first two ledger entries (their filenames/timestamps differ); ten historical SQL sources are not available in the repository history searched. Do not recreate fake historical migrations from ledger statement text or replay any historical SQL.

No production migration, DDL, extension, Edge Function, scheduler, Auth setting, secret, or data was changed in this review.

## Ledger reconciliation

| Version | Production ledger name | Source status |
|---|---|---|
| 20261218033022 | izi_backend_foundation | `20261218000100_izi_backend.sql` found; filename/version mismatch |
| 20261218033030 | izi_paper_ledgers | `20261218000200_izi_paper_ledgers.sql` found; filename/version mismatch |
| 20261219015932 | enable_pg_net_for_gmgn_readonly | Missing historical SQL |
| 20261219020149 | restrict_pg_net_to_database_admin | Missing historical SQL |
| 20261219023352 | remove_temporary_pg_net_diagnostic_extension | Missing historical SQL |
| 20261219050227 | index_solana_paper_source_intent_fk | Missing historical SQL |
| 20261219154603 | secure_per_user_gmgn_vault_keys | Missing historical SQL |
| 20261219155017 | restrict_gmgn_vault_rpc_to_service_role | Missing historical SQL |
| 20261219180933 | one_time_project_owner_console_bootstrap | Missing historical SQL |
| 20261219181202 | harden_service_only_gmgn_vault_access | Missing historical SQL |
| 20261221023404 | create_public_static_console_bucket | Missing historical SQL |
| 20261221023435 | rotate_expired_owner_bootstrap_link | Missing historical SQL |

## Search performed

Checked all nine reachable branch tips returned by GitHub (PR #8 branch, main, foundation branches, and migration-import branch), recursively inspected Git trees for SQL files, and reviewed changed filenames in PRs #1–#7. PR #5/#6 contain the backend foundation migration source and PR #7 contains the PAPER ledger migration source; PRs #1–#4 do not add SQL migrations. No other historical SQL artifact was found.

The ledger statement bodies prove recorded statements but do not fully replace original source files, transaction context, exact deployment order, or review history. Keep the ten missing files explicitly unreconstructed.

## Live catalog facts (read-only)

- 12 migration ledger rows present.
- Thirteen existing public application tables have RLS enabled: `market_ticker_snapshots`, seven `gmgn_*` tables, three Solana PAPER tables, and two Bybit PAPER tables.
- `public.izi_ingestion_runs` and `public.izi_onchain_snapshots` are absent.
- Exactly one PROJECT IZI owner metadata match exists; identity data omitted here.
- `vault.secrets` has zero rows.
- `supabase_vault` installed; `pg_cron` and `pg_net` absent. `cron` and `net` schemas and `cron.job` are absent.
- Four Edge Functions active: `izi-gmgn-console` v7, `gmgn-readonly` v13, `izi-market-free` v1, `izi-owner-bootstrap` v2. The two new pipeline functions are absent.
- Supabase Auth security check reports Leaked Password Protection disabled. Not changed.

## Forward-only design for owner review

1. `20261223000050_helius_free_vault.sql`: add service-role-only optional Helius Vault RPCs and the owner lookup needed to test authenticated manual calls before cron activation.
2. `20261223000300_izi_free_pipeline.sql`: create owner-scoped ingestion run and provider snapshot tables, indexes/constraints, authenticated owner-read RLS, and service-role write/delete permissions.
3. `20261223000400_izi_free_scheduler.sql`: install pg_cron/pg_net, generate a private cron bearer in Vault, restrict app roles on scheduler/network schemas, and create the 30-minute schedule. This is the activation migration and must be last.

Re-check live table/column definitions, constraints, FKs, indexes, functions, ownership, grants, and RLS/policies immediately before any approved apply. Stop on unexpected pre-existing objects.

### Rollback boundaries

- Before ingestion writes, remove pipeline tables/indexes/policies only through a specifically reviewed rollback after dependency checks.
- After records exist, do not drop tables/truncate as automatic rollback; export evidence and prefer disabling the worker.
- Remove the cron job before considering extension cleanup; never drop extensions used by unrelated jobs/webhooks.
- Vault secret deletion is explicit owner action, not automatic rollback. No Helius key is needed for market-only ingestion.
- Edge Function rollback means redeploying a previously recorded source/version.
- Missing historical migrations are not rollback targets and must not be replayed.

**Status:** design-only review. No production migration was applied.
