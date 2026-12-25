# PROJECT IZI Dashboard (staged local UI)

A separate first-party consumer for the new IZI izi_market_v2 and bounded wallet snapshot contracts. It is intentionally separate from apps/gmgn_screener, which remains a legacy GMGN-only application.

## Current status

This dashboard is source-only and is not deployed. The current Singapore Supabase project does not yet have the izi-free-ingest Edge Function or the izi_ingestion_runs / izi_onchain_snapshots tables. It will not show live IZI data until the owner approves a separate deployment/migration gate. Do not deploy or apply migrations as part of this UI task.

No Supabase project is selected by default. The EU project is not configured as staging unless the owner explicitly designates it.

## Environment configuration

The dashboard no longer contains a committed project URL or API key. Generate an ignored runtime-config.js file from explicit environment variables before opening the UI.

PowerShell example for a local Supabase development stack:

    $env:IZI_ENVIRONMENT = "development"
    $env:IZI_SUPABASE_PROJECT_REF = "local"
    $env:IZI_SUPABASE_URL = "http://127.0.0.1:54321"
    $env:IZI_SUPABASE_PUBLISHABLE_KEY = "<local publishable key>"
    node .\apps\izi_dashboard\build-config.cjs

For a hosted development, staging, or production project, use the exact environment label, project reference, project URL, and publishable key selected by the owner. The builder rejects a URL whose hostname does not match the supplied project reference. There are no project defaults or Singapore/EU fallbacks.

The generated runtime-config.js contains only the public publishable key and is excluded by .gitignore. Never set a service-role/secret key, database password, Helius key, access token, or other secret in dashboard configuration. Do not commit the generated file.

Open index.html directly in a desktop browser (file://) after generating the runtime configuration. The function-side CORS allowlist must separately include the exact "null" origin for local file access. No local web server or paid service is required.

## Edge Function environment binding

The worker reads SUPABASE_URL and SUPABASE_PUBLISHABLE_KEYS from the Supabase runtime. It also requires explicit IZI_ENVIRONMENT, IZI_EXPECTED_PROJECT_REF, and IZI_ALLOWED_ORIGINS values. The URL hostname must match the expected project reference. The allowed-origin setting is a JSON array of exact origins; wildcard origins are rejected. Local example values are in supabase/functions/.env.example.

Missing, malformed, or cross-project configuration disables the worker with a generic service-configuration failure. No default project, project key, or cross-environment fallback is used.

## Behaviour

- Reads izi_ingestion_runs and owner-scoped izi_onchain_snapshots through the authenticated Supabase Data API. RLS remains the authorization boundary; the client does not send owner_id filters as a substitute for RLS.
- Reads market_candidates from the DexScreener provider and wallet activity from Helius, grouped by a selected ingestion run.
- Revalidates WATCH eligibility in the browser: exact izi_market_v2, status=WATCH, score_eligible=true, evidence_complete=true, and a finite numeric score in [0, 100].
- Keeps incomplete and unranked records visible after eligible WATCH candidates; null values are never coerced into score zero.
- Shows wallet labels as IZI heuristics and preserves the bounded-sample caveat. It does not claim buys, Smart Money, KOL, Sniper, Insider, bundling, or profitability.
- Does not auto-run ingestion. The owner must click Run one ingestion to request one manual cycle. That action is not available until the required function and schema have been separately approved and deployed.
- Contains no trading, signing, order, scheduler, key-management, or database-mutation UI.

## Local contract tests

Run these commands from the repository root:

    node --check apps/izi_dashboard/runtime-config-contract.js
    node --check apps/izi_dashboard/config.js
    node --check apps/izi_dashboard/build-config.cjs
    node --check apps/izi_dashboard/app.js
    node --test apps/izi_dashboard/contract.test.cjs apps/izi_dashboard/config.test.cjs
