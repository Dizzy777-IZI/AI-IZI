# PROJECT IZI Dashboard (staged local UI)

A separate first-party consumer for the new IZI izi_market_v2 and bounded wallet snapshot contracts. It is intentionally separate from apps/gmgn_screener, which remains a legacy GMGN-only application.

## Current status

This dashboard is source-only. It is **not deployed** and the current Singapore Supabase project does not yet have the izi-free-ingest Edge Function or the izi_ingestion_runs / izi_onchain_snapshots tables. It will therefore not show live IZI data until the owner approves a separate deployment/migration gate. Do not deploy or apply migrations as part of this UI task.

## Open locally

Open index.html directly in a desktop browser (file://). The Edge Function's staged CORS contract permits the opaque null origin used by a local file. No local web server or paid service is required.

Sign in with the existing Supabase Auth account whose server-managed app_metadata.project_role is izi_owner_console. The page does not expose signup, role changes, secret input, or account administration. The password is cleared from the form after sign-in; access/refresh tokens remain in tab memory only and are discarded on logout or tab close.

config.js contains only the Supabase project URL and a publishable client key. Those values are intended for public clients. Never put a service-role key, secret API key, database password, Helius key, JWT, or other secret in this file.

## Behaviour

- Reads izi_ingestion_runs and owner-scoped izi_onchain_snapshots through the authenticated Supabase Data API. RLS remains the authorization boundary; the client does not send owner_id filters as a substitute for RLS.
- Reads market_candidates from the DexScreener provider and wallet activity from Helius, grouped by a selected ingestion run.
- Revalidates WATCH eligibility in the browser: exact izi_market_v2, status=WATCH, score_eligible=true, evidence_complete=true, and a finite numeric score in [0, 100].
- Keeps incomplete and unranked records visible after eligible WATCH candidates; null values are never coerced into score zero.
- Shows wallet labels as IZI heuristics and preserves the bounded-sample caveat. It does not claim buys, Smart Money, KOL, Sniper, Insider, bundling, or profitability.
- Does not auto-run ingestion. The owner must click Run one ingestion to request one manual cycle. That action is not available in production until the required function and schema have been separately approved and deployed.
- Contains no trading, signing, order, scheduler, key-management, or database-mutation UI.

## Local contract tests

Run these commands from the repository root:

```bash
node --check apps/izi_dashboard/contract.js
node --check apps/izi_dashboard/app.js
node --test apps/izi_dashboard/contract.test.cjs
```
