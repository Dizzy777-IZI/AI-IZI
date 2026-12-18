# PROJECT IZI — Supabase backend foundation

Status: implementation foundation in a separate Draft PR. No Supabase project has been linked, no cloud migration has been applied, and no live provider call or transaction has been made by this code change.

## Scope and separation

This Draft branch adds the second PAPER-ledger layer, but no Supabase project has been linked and no data has been uploaded. Supabase is the intended authenticated cloud data backend for PROJECT IZI. It does not replace the local GMGN CLI, the public Bybit collector, or a continuously running execution worker. It provides the authenticated PostgreSQL data plane and REST access. Runtime workers remain separate and must explicitly authenticate.

This work is kept in a branch based on the GMGN read-only PR. It does not modify or merge the existing GMGN PR or the Solana paper-execution PR. The Solana paper engine remains separate from Bybit futures risk and execution.

## Existing local state discovered during audit

- GMGN has a local SQLCipher database with refresh runs (`run_id` and `coverage_json`), deduplicated trade observations (`observation_key`), wallet-stat snapshots, token-flow snapshots linked to refresh runs, paginated wallet-activity events plus cursor state, and token-intelligence snapshots.
- The GMGN HTTP server is restricted to IPv4 loopback. Host/Origin and Fetch Metadata validation are deliberate security controls; do not open this server to the public internet.
- The Bybit public market collector writes ticker snapshots to local SQLite. It does not require private API credentials and has no order-submission function.
- The two local stores are independent. Their files must remain intact until a complete, verified migration and recovery test is approved.

## Cloud schema

The first migration creates user-owned tables for Bybit market ticker snapshots and the existing GMGN observation families, including wallet activity pagination state. Every table has an owner UUID referencing Supabase Auth. Row-level security is enabled; only authenticated users may read or insert rows where owner_id matches the verified Supabase user.

The client uses a publishable key plus a Supabase authenticated-user access token. It refuses secret/service-role keys and exposes only an explicit table allowlist. It supports append-only inserts and owner-scoped GET read-back for Bybit snapshots and the approved GMGN tables. The server verifies the JWT signature and RLS policy; local JWT-claim parsing is only a configuration sanity check, not cryptographic verification.

No UPDATE, DELETE, anonymous policy, or public table grant is created by this migration. Duplicate writes use a unique owner/event key and PostgREST's ignore-duplicates behavior. A repeated batch is safe to retry at the data level; the CLI does not claim that every submitted row was newly inserted.

## First vertical slice: one-way Bybit snapshot sync

The one-shot command reads the existing SQLite database in read-only mode, validates every row, derives a stable SHA-256 event key, and submits batches of at most 100 records. It then reads the same event keys back under the authenticated owner and compares the returned fields. It never deletes or modifies local rows. A sync is limited to 500 records. Numeric values are validated as finite Decimals before transmission. Naive timestamps, malformed symbols, negative volumes/turnover, invalid prices, malformed event keys, and unexpected columns are rejected before network access.

Configuration is read from the current process environment:

- SUPABASE_URL
- SUPABASE_PUBLISHABLE_KEY (or legacy anon key)
- SUPABASE_ACCESS_TOKEN (must be an authenticated-user JWT; do not use service-role credentials)
- SUPABASE_TIMEOUT_SECONDS (optional, 1–30; default 10)

The user ID is derived from the token subject and is also enforced server-side by RLS. Never paste tokens or keys into ChatGPT, commit them, or put them in browser code. Keep them in a local secret manager or a short-lived process environment.

After applying the migration to a user's own Supabase project and signing in through an authenticated application session, run:

    izi-supabase-sync-market --db data/izi-market.sqlite3 --limit 100

The command is one-shot, does not schedule background activity, and never sends trading instructions. It has no automatic retry loop. If a timeout leaves the remote outcome uncertain, the stable event key and unique constraint permit a controlled rerun after checking the project.

## GMGN field-preservation and export contract

The cloud schema mirrors the local observation-store source keys: refresh-run IDs, observation keys, source run IDs, wallet/period/observed-time keys, activity event identity, and per-wallet pagination state. Unix timestamps remain integer seconds. Each JSON-backed observation family retains a checked `record_json` object. Activity P&L preserves the distinction between `cost_usd` and `buy_cost_usd`; token-flow rows reference their source refresh run.

The explicit exporter reads the SQLCipher archive with SQLite `mode=ro` and `query_only=ON`. It checks the cipher version, database integrity, foreign-key consistency, exact source table/column contract, and every JSON object before exporting. Its preflight creates only an in-memory manifest containing per-table row counts and canonical SHA-256 digests; it does not write plaintext export files or modify the source database.

The command defaults to dry-run:

    izi-supabase-export-gmgn --db apps/gmgn_screener/izi_observations.sqlite3

Only an explicit `--upload` argument enables remote writes. The SQLCipher passphrase is prompted through hidden terminal input, while Supabase URL, publishable key, and authenticated-user JWT are read from the local process environment. Never paste those values into ChatGPT or commit them. The exporter inserts tables in dependency order (refresh runs before token-flow rows), uses append-only unique event keys, reads back every batch, and stops on any missing row or field mismatch. If interrupted, a rerun ignores matching duplicates but detects conflicting payloads. The encrypted source remains intact.

Activity pagination state is exported as immutable snapshots: each distinct cursor/page/status checkpoint receives its own event key. A later checkpoint therefore does not overwrite an earlier one. This preserves the state history instead of pretending the local current-state row was an immutable event.

This is an export implementation, not proof that a real cloud archive has been reconciled. No Supabase project has been linked and no actual GMGN rows have been uploaded yet. Before considering historical migration complete, the real account must show matching per-table counts and event-key coverage, and an independent export/read-back digest check must agree.
## GMGN migration boundary

The table-by-table exporter and dry-run manifest are implemented in this branch, but no historical archive has been uploaded to a real Supabase project. Actual migration remains blocked until an authenticated Supabase project is configured locally and the operator explicitly invokes `--upload`. The exporter must then complete batch read-back and full-table owner-scoped count/digest reconciliation for all seven tables. Any missing, extra, or altered remote row stops the run. The local SQLCipher source remains read-only and intact; the local GMGN HTTP server remains loopback-only.

## Solana PAPER and Bybit PAPER journals

The second cloud migration is `supabase/migrations/20261218000200_izi_paper_ledgers.sql`. It creates five separate owner-scoped append-only tables:

- Solana: `solana_paper_journal_events`, `solana_paper_source_events`, and `solana_paper_state_snapshots`.
- Bybit: `bybit_paper_risk_decisions` and `bybit_paper_state_snapshots`.

The cloud schema requires explicit `can_sign=false` and `can_submit=false` in every Solana PAPER event result. Bybit rows require `execution_enabled=false` at both the column and JSON result/state level, isolated margin, leverage no higher than 2x, daily-loss fraction no higher than 0.75%, and market-data age no higher than 15 seconds. The database grants only authenticated SELECT/INSERT with owner RLS; it does not grant UPDATE/DELETE. Unique event keys, intent/decision IDs, source signatures, configuration fingerprints, and journal versions prevent cross-run mixing and duplicate replay.

### Local Bybit journal boundary

`src/izi_bybit_paper/journal.py` is an encrypted SQLCipher journal for **risk decisions only**. The caller supplies the already-evaluated risk input/result; the journal validates the data, stores it append-only, deduplicates decision IDs, persists a kill switch, and protects its local file/sidecars. It has no order, fill, exchange execution, wallet, signing, or authenticated Bybit API method. It does not fabricate fills or claim to model realized P&L. It stores observed risk context (equity, daily-loss fraction, position/order counts and market-data age) from the most recently recorded decision; when no decision exists, `risk_context_observed=false` makes the lack of an observation explicit.

The risk configuration fingerprint can be calculated using `fingerprint_risk_config(config_dict)`; changing the risk configuration requires a separate fingerprint/journal. Reusing an existing journal with a different fingerprint or initial equity fails closed.

### Explicit PAPER synchronization API

No automatic sync is scheduled. The local caller must explicitly request a snapshot and invoke the adapter after a valid authenticated Supabase user session is available. Example API shape:

    from izi_supabase.paper_sync import sync_bybit_paper_snapshot
    snapshot = journal.snapshot()
    result = sync_bybit_paper_snapshot(snapshot, client)

For Solana, pass a read-only snapshot from the existing encrypted `EncryptedPaperJournal` plus the same configuration fingerprint used by the local PAPER engine:

    from izi_supabase.paper_sync import sync_solana_paper_snapshot
    snapshot = engine.journal.snapshot()
    result = sync_solana_paper_snapshot(snapshot, config_fingerprint, client)

Both adapters reconstruct the complete append-only history before upload: a deterministic version-0 baseline, each event/decision version, and an additional version when a kill switch is activated. State event keys are derived from the immutable configuration fingerprint and journal version, not from the wall-clock time of the sync. This means repeated syncs do not create new state rows and a later version never overwrites an earlier one. The adapter appends idempotently, reads every submitted event key back, then compares the full owner-and-fingerprint partition count/digest. A missing or unexpected row stops the operation. No transaction, wallet signature, exchange order, or fill is produced. These are explicit library calls; the current dashboard/server startup does not auto-connect or upload.

The Bybit journal is not an executor and the risk result is not a simulated exchange fill. Its equity/position/order fields are the latest caller-supplied risk context, not a live Bybit account reconciliation. A separate, thoroughly tested fill simulator would be required before claiming Bybit PAPER position/fill tracking. Live trading remains disabled.

## Trading boundary

This migration does not contain signing credentials, transaction builder endpoints, wallet connections, order endpoints, or execution privileges. Solana PAPER records and the Bybit risk foundation remain separate. Live trading remains disabled. No database toggle or model output may activate autonomous signing or submission.

## Verification and limitations

The Python tests use fake HTTP responses, temporary SQLite databases, and an encrypted SQLCipher fixture. They make no real Supabase connection and require no cloud secrets. CI can validate SQLCipher export behavior, PostgreSQL RLS, and offline read-back contracts only. It cannot prove that a future Supabase project has the correct settings, Auth provider, email verification, RLS state after manual edits, regional availability, or free-tier capacity.

Rp0 remains the development target. The project has not been created or linked, so the free-tier limits, inactivity behavior, storage, egress, and quota must be checked against the account's current dashboard before any production data is moved. No claim is made that hosted operations are free without limit.
