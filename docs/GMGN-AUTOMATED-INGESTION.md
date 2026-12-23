# PROJECT IZI — Automated GMGN ingestion design

**Status:** implementation staged in Draft PR #8; not deployed to Supabase production.
**Audit date:** 23 December 2026 (Asia/Makassar).
**Provider:** official GMGN OpenAPI; Query / Read-only only.

## Objective

Remove dependence on an always-open browser console after the owner has configured one valid GMGN Query API Key. The existing owner-scoped Vault remains the sole store for the GMGN credential. A server-side schedule should query official read-only feeds, preserve raw GMGN record labels, and write owner-scoped data to Supabase.

## Staged components

| Component | File | Purpose |
|---|---|---|
| Runtime source snapshot | supabase/functions/gmgn-readonly/index.ts | Exact active v13 code, for reproducible review |
| Cron ingestion worker | supabase/functions/gmgn-ingest-cron/index.ts | Validates a separate Vault-backed scheduler token, resolves the single PROJECT IZI owner server-side, reads that owner's GMGN key from Vault, and makes read-only requests |
| Snapshot schema | supabase/migrations/20261223000100_gmgn_ingestion_snapshot_tables.sql | Owner-scoped run status + raw source snapshots |
| Scheduler schema | supabase/migrations/20261223000200_gmgn_ingestion_scheduler.sql | Supabase-only setup of pg_cron/pg_net, random Vault token and 30-minute job |
| RLS test | supabase/tests/gmgn_ingestion_rls_smoke.sql | Confirms one authenticated owner sees only their own records and cannot insert |
| Offline contract tests | tests/test_gmgn_cron_contract.py | Checks source auth, routes, and policy contracts |

## Data collection

The staged job queries three endpoints, sequentially:
- GET /v1/user/smartmoney
- GET /v1/user/kol
- GET /v1/market/rank with Solana 1h volume-descending and not_wash_trading filter.

The worker waits at least 1,250 ms between all GMGN calls. The official GMGN token skill documents a Free-tier rate/capacity of 5/5, while token-holder queries carry weight 5; the 1.25-second gap conservatively stays below one weighted holder request per second. HTTP 401/403/429, an invalid-key envelope, an IP/whitelist rejection, or a rate-limit envelope stops the remaining calls immediately; no retry loop is used. API responses are validated for success envelopes, bounded to 2 MB, and limited to 12 raw rows per main feed. Each serialized record is capped at 4 KiB; an oversized record fails that dataset rather than silently truncating source evidence. The schedule runs every 30 minutes. Source snapshots are retained for 14 days and run summaries for 90 days; expired data is removed at the start of each worker invocation, before attempting to retrieve the GMGN key. Cleanup is owner-scoped. This means the retention cap still runs while a key is missing or temporarily rejected. If cleanup fails, ingestion stops rather than growing the database without a retention guarantee. Source JSON is retained so labels and original upstream fields are not replaced by DEX Screener labels or inferred classifications.

The worker writes one owner-scoped run row with success / partial / failed status; each original main-feed row; and token-holder snapshots for the two highest-ranked market candidates using all five official GMGN wallet tags: smart_degen (Smart Money), renowned (KOL), sniper, rat_trader (insider) and bundler. Each tag query stores up to three original holder records, with the source token address and requested tag attached as metadata. This makes the Sniper, Insider and Bundled labels discoverable without synthesizing labels or copying market-rank data into a second table. Scheduled collection deliberately avoids duplicating market-rank records into the existing token-intelligence table.

It does not rewrite Smart Money/KOL wallet lists into trade records. Existing trade observation tables are reserved for records that actually describe trades. No private signing key, swap, order, strategy write or trading route is used.

## Free-tier storage budget

At the configured maximum, each cycle stores up to 36 main-feed records plus 30 tagged-holder records. With 48 cycles/day and 14-day snapshot retention, this is at most 44,352 source rows. The 4 KiB per-record cap bounds serialized source payloads to about 173 MiB over the retention window, before PostgreSQL row/index overhead. The live project database was 12 MB when measured. Supabase Free currently includes a 500 MB database-size quota; the retention cap, record cap and per-cycle query cap are designed to leave room for database overhead and the existing journals. Actual database size must still be monitored; this is a usage budget, not a promise that every possible JSON shape fits indefinitely.

## Scheduler authentication and secret handling

The scheduler migration creates a random 256-bit hexadecimal token at apply time and places it in Supabase Vault. A narrowly scoped SECURITY DEFINER RPC can return that token only to service_role. The cron SQL obtains it from vault.decrypted_secrets and passes it in a private header. The Edge Function compares the supplied and expected tokens in constant time.

The Edge Function's server-side Supabase key is read from injected SUPABASE_SECRET_KEYS (with legacy service-role JWT fallback). Opaque sb_secret_ values are sent in the apikey header only; an Authorization Bearer header is added only for a legacy JWT-shaped key. The scheduled request itself carries only the public publishable key plus the separate random cron token; it never carries the service key.

**pg_net caveat:** requests wait in net.http_request_queue until dispatch, and the queue contains request headers. The cron token exists in that transient queue while pending. The project has no human database login beyond provider-controlled administrative roles, and the token is high entropy, but the queue behavior is a real trust boundary. This needs final security review before production use. The migration registers pg_net in the Supabase `extensions` schema (while its HTTP queue/API remain in the `net` namespace) and explicitly revokes schema, table, sequence and function privileges on both `cron` and `net` from PUBLIC, anon and authenticated roles. Keep those schemas out of PostgREST exposure. Database-owner roles can still inspect in-flight requests; the request is sent and removed asynchronously after commit.

## Preconditions before deployment

1. The owner supplies a valid GMGN Query / Read-only API Key through the local console. No key is accepted via ChatGPT or GitHub.
2. gmgn-readonly.configure_key validates it against GMGN GET /v1/user/info before storing it in Vault.
3. A live read-only API response is confirmed and key status reports configured.
4. Reconcile all live Supabase migration history with repository source. The production database has 12 applied migration records while the feature branch currently has only two original schema files plus new proposed files. Several exact migration definitions are missing; do not invent/replay them.
5. Review staged DDL and function source; run full CI and a Supabase-specific dry-run/validation where possible.
6. Obtain explicit owner approval before applying any migration, deploying the scheduled function or creating cron jobs.

## Verified as of this PR

- Current Supabase deployed gmgn-readonly: ACTIVE v13, verify_jwt=true.
- Owner account: 1.
- GMGN Vault keys matching izi_gmgn_api_key_%: 0.
- Main GMGN ingestion tables: 0 rows.
- pg_cron and pg_net are not installed in the production project.
- Therefore the proposed automated ingestion is not running and PROJECT IZI is not live-connected to GMGN.

## Current CI

The generic PostgreSQL schema/RLS and offline contract tests are part of GitHub Actions. The workflow also runs Deno 2.9.9 type-checks against the deployed GMGN v13 snapshot and the staged cron worker. The Supabase-specific scheduler migration is deliberately excluded from generic PostgreSQL execution because it depends on Vault, pg_cron and pg_net. CI passing does not prove GMGN connectivity or prove the hosted Supabase scheduler was installed.

## References

- GMGN Agent API: https://docs.gmgn.ai/index/gmgn-agent-api
- GMGN official API client: https://github.com/GMGNAI/gmgn-skills/blob/main/src/client/OpenApiClient.ts
- Supabase scheduling: https://supabase.com/docs/guides/functions/schedule-functions
- Supabase pg_net: https://supabase.com/docs/guides/database/extensions/pg_net
- Supabase Cron: https://supabase.com/docs/guides/cron
- GMGN token and wallet tags: https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-token/SKILL.md