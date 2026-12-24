# PROJECT IZI — zero-cost production deployment runbook

**Status:** draft for explicit owner approval only; not executed.
**Project:** `PROJECT-IZI-Singapore` / `uwbcujjekbxtieockjyd` / Singapore.
**Budget:** Rp0. No paid APIs, credits, VPS, proxy, GMGN plan, or subscriptions.

## Boundary

PR #8 stays Open, Draft, and unmerged. Production deployment is separate approval. This document does not authorize migrations, deploys, extensions/schedules, Auth changes, secrets, or production writes.

## Components

| Component | Source | Dependency | Runtime/secrets | Security |
|---|---|---|---|---|
| Helius Vault RPC | `20261223000050_helius_free_vault.sql` | Supabase Vault | No Helius key required initially | RPC execute service_role only |
| Market/run tables | `20261223000300_izi_free_pipeline.sql` | Base Vault migration | Supabase runtime | Owner SELECT RLS; service_role writes/deletes |
| `izi-provider-credentials` | `supabase/functions/izi-provider-credentials/index.ts` + shared modules | Vault RPCs | Supabase URL + service/secret runtime key; publishable key | verify_jwt=true + explicit owner-role verification |
| `izi-free-ingest` | `supabase/functions/izi-free-ingest/index.ts` + shared modules | Owner lookup + both tables | Supabase URL + service/secret runtime key; cron token only after scheduler migration | verify_jwt=false; handler enforces owner JWT or cron token |
| Optional market relay | `supabase/functions/izi-market-free/index.ts` | Independent | Publishable key | verify_jwt=true; production currently v1 |
| Scheduler | `20261223000400_izi_free_scheduler.sql` | Passing manual ingestion; pg_cron, pg_net, Vault | Random cron token generated in Vault | 30-minute job; constant-time token check |

Verify the Edge runtime exposes `SUPABASE_URL` and either `SUPABASE_SECRET_KEYS` or legacy `SUPABASE_SERVICE_ROLE_KEY`; never print their values. Never commit a service key, Helius key, or cron bearer. Publishable key is not server-side authorization.

Helius remains optional. The first market ingestion must run without a Helius key.

## Ordered deployment gates

### Gate 0 — read-only preflight

1. Owner explicitly approves this deployment and the exact PR source.
2. Re-check production migration ledger, schema, grants, RLS/policies, extensions, function versions, Auth findings, Vault names, cron state. Stop on drift.
3. Verify a restorable backup/recovery point through project backup controls.
4. Record source SHA, file checksums, CI results, and migration plan. Do not recreate the ten missing historical migrations.

### Gate 1 — base migrations (owner approval required)

Apply `20261223000050_helius_free_vault.sql` then `20261223000300_izi_free_pipeline.sql`. Verify exact columns, constraints, FKs, indexes, RLS, grants, and function signatures. Authenticated users must have owner-scoped SELECT only; service_role owns ingestion writes/deletes; Vault RPC execute must be service_role only. No scheduler should exist yet.

The owner lookup RPC is included in the first migration so manual owner-authenticated testing works before enabling cron.

### Gate 2 — deploy Edge Functions (owner approval required)

Deploy `izi-provider-credentials` first and `izi-free-ingest` second. Preserve checked-in `verify_jwt` flags and handler-level owner checks. Verify deployed versions/source hashes and all bundled `_shared` dependencies. Test timeouts, bounded request/response sizes, CORS, error allowlists, and environment variable presence without revealing values. Do not deploy optional `izi-market-free` over current production v1 without a separate behavior review.

Recovery: restore a previously recorded Edge Function source/version; do not relax Auth/authorization or re-expose provider errors to make deployment pass.

### Gate 3 — first manual market ingestion (scheduler stays off)

Invoke `izi-free-ingest` once with the authenticated owner session and no Helius key. Verify:
1. The actual Edge Function runs and returns truthful `succeeded`, `partial`, or `failed`.
2. Real DexScreener market discovery executes; DexPaprika/GeckoTerminal outcomes reflect actual calls and failures.
3. Run rows land in `izi_ingestion_runs`; snapshots land in `izi_onchain_snapshots`.
4. Each snapshot has provider, dataset, observed epoch, and captured timestamp.
5. Missing market values remain null, never fabricated or silently converted to zero.
6. No mock fixture is represented as live data.
7. Helius absence does not stop market ingestion; wallet layer states `awaiting_free_helius_key`.
8. `result_json`, snapshots, logs, and public JSON contain no key, credential URL, raw exception, or provider body.
9. Run status and row counts match actual provider outcomes. Zero candidates is not a successful ingestion.
10. Timestamps and attribution match actual provider retrieval—not unit fixtures or CI.

Stop and leave cron disabled if market providers fail or results cannot be reconciled. Respect provider cooldowns; do not rapid-loop retries.

### Gate 4 — scheduler activation (separate owner approval)

Only after Gate 3 succeeds, separately approve and apply `20261223000400_izi_free_scheduler.sql`. It installs pg_cron/pg_net, creates a random Vault bearer, and schedules every 30 minutes. Verify exactly one active job named `izi-free-ingest-30m` with schedule `*/30 * * * *`; inspect cron run details and Edge logs for real outcomes and absence of secrets.

**Queue caution:** Supabase notes that pg_net writes decrypted request headers into its request queue until send. Database principals able to read that queue may inspect transient headers. Restrict DB and `net` schema access to trusted admins; Vault does not protect a token after it is placed in queued HTTP headers. See https://supabase.com/docs/guides/functions/schedule-functions.

## Retention

- Snapshots: 14 days; ingestion run summaries: 90 days.
- Cleanup is owner-scoped and occurs before provider calls; only service_role can delete.
- Record cap 4 KiB; upstream responses are bounded before parsing.
- Test retention conditions and review row counts before first production cleanup.

## Free provider policy

DexScreener is primary market discovery; DexPaprika is best-effort keyless cross-check (max two token lookups/run); GeckoTerminal provides bounded new-pool discovery/fallback (max two fallback calls/run). Helius is optional for on-chain intelligence only. GMGN is not a pipeline dependency. No paid credits/services.

## Rollback

1. Stop/disable cron first and confirm no further enqueue.
2. Disable the worker or redeploy its previously recorded version while preserving data.
3. Do not drop tables or delete snapshots/runs automatically; export evidence before any approved destructive action.
4. Keep Helius key absent unless separately opted-in; deleting a later configured key requires deliberate owner action.
5. Remove pg_cron/pg_net only after checking all unrelated project dependencies.
6. Use a new reviewed rollback/forward migration if needed; do not edit the production ledger or replay unavailable history.

## Go / no-go

Go only after explicit owner approval, clean live catalog comparison, Deno + PostgreSQL/RLS tests, verified deployed versions, reconciled first real ingestion, and no unresolved critical security issue. No-go on schema drift, secret leakage, mock-as-live data, Helius dependency for market ingestion, incorrect 429/5xx classification, or unverifiable run outcome.

**Current state:** runbook prepared only. Production remains unchanged; automated scheduling is not ready for activation.
