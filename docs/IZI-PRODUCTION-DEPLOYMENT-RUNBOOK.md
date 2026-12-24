# PROJECT IZI — zero-cost production deployment runbook

**Review source baseline:** `e81fc62856eb52be9416ad293a4d40836a2dac44` on `chore/runtime-source-reconcile-v13`.  
**Production target:** `PROJECT-IZI-Singapore` / `uwbcujjekbxtieockjyd` / `ap-southeast-1` / PostgreSQL 17.12.  
**Review date:** 24 December 2026 WITA. **Budget:** Rp0.

## Authorization boundary

PR #8 must remain Open, Draft and Unmerged. This runbook is a review package only.

- Gate 0 is read-only and does not need permission to change production because it makes no changes.
- Gate 1 requires a separate explicit owner approval for exactly the two base migrations listed below.
- Gate 2 requires a separate explicit owner approval for exactly the two new Edge Functions listed below.
- Scheduler activation is a separate later gate and is currently NO-GO.
- No approval is implied by completing a checklist. No production action is authorized by this document.

No production changes have been made during this review.

## Current state

- Production migration ledger: 12 historical entries. Ten historical SQL files remain unavailable and must not be recreated or replayed.
- 13 existing public tables have RLS enabled; new ingestion tables are absent.
- Vault exists, has zero secret rows, and is managed by `supabase_admin`.
- `pg_cron`, `pg_net`, `cron` and `net` are absent.
- Existing Edge Functions: `izi-gmgn-console` v7, `gmgn-readonly` v13, `izi-market-free` v1, `izi-owner-bootstrap` v2.
- `izi-provider-credentials` and `izi-free-ingest` are not deployed.
- Leaked Password Protection is disabled (Auth warning); unchanged.
- Backup/recovery point is not verified. No backup inventory or restore-test evidence was available through the connected project tools. This is a Gate 1 blocker.
- The effective PostgREST exposed-schema list was not available through SQL. It must be checked in project API settings before any future pg_net activation.

## Gate 0 — read-only production preflight

**Purpose:** capture a factual production baseline and verify recoverability before owner considers any write.

Checklist:
1. Confirm project ref, region, engine version and ACTIVE_HEALTHY state.
2. Export/read the 12-row migration ledger. Preserve all ten missing historical entries as unreconstructed history.
3. Inventory all public tables, columns/types, primary/foreign/unique/check constraints, indexes, owners, identity sequences, RLS flags and policies.
4. Inventory public SECURITY DEFINER functions: signature, owner, pinned search_path, EXECUTE ACL, and whether PUBLIC/anon/authenticated can execute.
5. Inventory Vault schema/table/view ownership, grants and secret names/counts only; never select or print secret values.
6. Inventory extension names, versions and extnamespace; inspect extension-owned schemas, relations, functions, grantors and ACLs.
7. Inventory `cron.job`, `cron.job_run_details`, `net.http_request_queue`, `net._http_response`, pg_net worker role and all current jobs. Current project has none because both extensions are absent.
8. Inventory Edge Function slugs, versions, verify_jwt flags and source digests. Preserve `izi-market-free` v1; do not overwrite it.
9. Record Auth Security Advisor findings. Leaked Password Protection is currently disabled; owner decides whether to change it separately.
10. Obtain a verified backup/recovery point and documented restore procedure from Supabase project backup controls. If backup availability or restore evidence cannot be verified, stop before Gate 1.
11. Verify PostgREST exposed schemas using project API settings/Management API. Do not infer this from `pg_namespace`.
12. Record exact PR head, CI run IDs, migration Git blob SHA-1s, and final source bundle digests.

**Gate 0 result this review:** production inventory is substantially read, but backup/recovery evidence and exposed-schema configuration remain unverified. Gate 0 is therefore **partially complete**, not green.

## Gate 1 — base migration approval

**Exact scope:** only these files, in this order:

1. `supabase/migrations/20261223000050_helius_free_vault.sql`
2. `supabase/migrations/20261223000300_izi_free_pipeline.sql`

Before applying:
- Gate 0 backup/recovery blocker must be cleared.
- Re-fetch exact source at the approved PR head and verify checksums.
- Re-run catalog drift checks immediately before apply. The migration fails closed if Vault RPC names, pipeline tables, identity sequences or index names already exist.
- Confirm the ten missing historical migrations are not being replayed.
- Confirm no PAPER or Bybit table, policy, function, data, or extension is in the migration target list.

Expected changes if approved:
- Four new public SECURITY DEFINER RPCs for optional Helius key storage/status and owner lookup. Their search_path is pinned; EXECUTE is restricted to service_role. An end-user cannot call Vault RPCs directly.
- Two new public tables: ingestion run summaries and provider/on-chain snapshots, with owner FK, composite run FK, unique/check constraints and supporting indexes.
- RLS enabled on both tables. Authenticated gets owner-scoped SELECT only. service_role receives worker write/retention permissions.
- No Helius key is created or required. No scheduler, pg_cron or pg_net is installed by Gate 1.

After apply, verify:
- Exact table columns/types, constraints, indexes, sequences and owners.
- RLS and owner SELECT isolation for two distinct users.
- Authenticated cannot INSERT/UPDATE/DELETE; anon cannot SELECT.
- service_role has only the required worker grants.
- Four RPC signatures, SECURITY DEFINER, owners, search_path and ACLs.
- Existing PAPER/Bybit tables, policies, data and functions are unchanged.

**Rollback:** before any ingestion rows exist, use a separately reviewed rollback migration after checking dependencies. After data exists, preserve data and disable the worker; do not drop or truncate automatically.

## Gate 2 — Edge Function deployment approval

**Exact scope and order:**

1. `izi-provider-credentials` — `verify_jwt=true`.
2. `izi-free-ingest` — `verify_jwt=false`, because the handler performs its own owner-session verification and supports a later scheduler token. With the scheduler disabled, only a verified owner session should be accepted.

Source dependencies:
- Both functions import shared modules from `supabase/functions/_shared/`.
- Re-fetch all transitive imports and `supabase/config.toml` at the exact approved SHA. Deploy the same source bytes that passed Deno CI.
- Do not deploy over `izi-market-free` v1 or any other existing function.

Security/runtime checks:
- Owner session is validated through Supabase Auth; the resulting session user must match the unique PROJECT IZI owner resolved server-side.
- Credential writes accept only the intended action, validate and verify Helius keys, and return only configured status—not the key.
- The ingestion worker requires owner authentication or a future cron token; no unauthenticated public ingestion path is intended.
- CORS allows only the expected null/file origin and project Supabase origin; verify the actual owner UI origin before production use.
- Request bodies and Auth/Vault responses are byte-bounded. Helius and market provider responses are bounded.
- Auth/Vault/database internal fetches now have explicit 8-second abort timeouts; market/Helius requests have bounded timeouts.
- Public error codes are allowlisted. Raw provider messages, credential-bearing Helius URLs and runtime exception messages must not be returned or persisted.
- Runtime prerequisites: `SUPABASE_URL` and server-side `SUPABASE_SECRET_KEYS` (preferred) or legacy `SUPABASE_SERVICE_ROLE_KEY`. Never expose or print their values. The publishable key embedded in the source is public, not a service secret.
- No Helius key is required for market ingestion. Do not add one during Gate 2.

Rollback prerequisite:
- These two functions do not currently exist in production, so there is no previous deployed version to restore.
- Before Gate 2 approval, prepare and test a fail-closed rollback artifact (or a documented supported disable/delete procedure) for both slugs. Record the exact source/version digest and operator steps.
- If deploy verification fails, immediately disable or replace the new endpoint with the fail-closed artifact. Do not relax JWT, owner checks, CORS or error handling.

After deploy, verify:
- Deployed versions and source digest match the approved bundle.
- `verify_jwt` flags match the values above.
- Runtime environment variable names are present without displaying values.
- Authenticated owner can read status; non-owner and missing-session requests are denied.
- No Helius key is configured.
- Do not run ingestion yet; that is Gate 3.

## Manual ingestion readiness — Gate 3, not authorized here

After separate approval for Gate 1 and Gate 2, perform one manual ingestion with no Helius key and scheduler still off.

Expected evidence:
1. Owner session is accepted; another user and no-session request are denied.
2. DexScreener real discovery executes and is attributed as the primary market source.
3. DexPaprika and GeckoTerminal outcomes are recorded as cross-check/fallback, not mislabeled as primary data.
4. Each stored row includes provider, dataset, event key, observed epoch and captured timestamp.
5. Missing/invalid provider values remain null; no synthetic fixture is marked live.
6. A missing Helius key yields `awaiting_free_helius_key` and does not block market discovery.
7. Run status reflects real provider success/partial/failure and candidate count.
8. Persisted rows, response JSON and logs contain no API key, bearer, credential URL or raw provider body.
9. Database row counts and run summary reconcile to actual provider outcomes.
10. Zero candidates or failed market discovery is not reported as a successful run.

No live provider request or production ingestion was performed during this review.

## Scheduler activation — later Gate 4, currently NO-GO

The scheduler migration is not included in Gate 1 or Gate 2.

Supabase's pg_net implementation creates its runtime API/queue in schema `net` even when the extension is registered under `extensions`. Supabase also documents that pg_net objects are owned by `supabase_admin`; REVOKE as `postgres` cannot remove platform-issued PUBLIC grants. The request queue stores headers until send, so bearer headers must be treated as readable by database LOGIN roles.

Before any future scheduler approval:
- Validate actual `pg_extension.extnamespace`, `net.http_post` signature, queue relations, object owners, ACL grantors, worker role and `cron` catalog on a disposable environment with the real extension binaries.
- Confirm `net` is not exposed through the Data API.
- Ensure no untrusted direct database LOGIN roles exist.
- Explicitly accept the transient queued bearer exposure or design a safer authentication approach.
- Confirm no unrelated Database Webhooks/jobs depend on pg_net/pg_cron.
- Only after a successful manual ingestion and separate owner approval may a 30-minute schedule be considered.

Supabase-managed pg_cron objects are owned by `supabase_admin`; PUBLIC grants exist on job/history tables and schedule/unschedule functions, but PUBLIC has no `cron` schema USAGE. The default schema access is for `postgres`. Jobs execute as the role that scheduled them; `postgres` cannot unschedule another role's job. To stop this worker safely, disable it with `cron.alter_job(job_id, active := false)`, then call `cron.unschedule(job_id)` as the owning role (`postgres` for this migration). Unscheduling leaves `cron.job_run_details` history behind.

The current CI mock models these documented owner/grant semantics and verifies the job owner, active state, disable and unschedule path. It does not install real pg_net/pg_cron and is not evidence of actual hosted extension catalog, worker, or ACL behavior.

## Recovery and no-go rules

- No backup/recovery evidence: no Gate 1.
- Schema drift, unknown existing object, unexpected grants or function signature: stop; do not force migration.
- Failed RLS isolation or unexpected authenticated write access: stop.
- Function source digest mismatch or missing runtime secrets: do not deploy.
- No known rollback artifact/version: do not approve Gate 2.
- Provider failures, zero candidates, missing timestamps or mock-as-live data: stop ingestion.
- Scheduler queue exposure not mitigated/accepted: scheduler remains off.
- Never remove existing extensions without checking webhooks and unrelated jobs.
- Do not delete historical migration records or reconstruct missing historical SQL.

## Owner decision package

The owner decisions are separate and specific:

1. **Gate 1:** approve or reject applying only the two base migrations after backup evidence and final catalog preflight are green.
2. **Gate 2:** approve or reject deploying only `izi-provider-credentials` and `izi-free-ingest` after rollback artifacts and source digest verification are complete.
3. **Auth setting:** separately decide whether to enable Leaked Password Protection; no change is bundled into Gate 1 or Gate 2.
4. **Scheduler:** no approval requested now; it remains NO-GO pending a separate queue-security review.

**Current disposition:** deployment reviewed with blockers; not production-live. No gate executed.
