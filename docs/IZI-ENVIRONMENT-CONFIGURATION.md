# PROJECT IZI — environment configuration

This document defines source-level separation between development, staging, and production. It does not select a project, authorize a deployment, or grant permission to change Supabase.

## Current project decision

- Singapore project remains production and read-only.
- EU project is only a staging candidate. It is not configured or selected by this source.
- No Supabase target is selected by default.
- PR #8 remains Open / Draft / Unmerged.
- Scheduler remains NO-GO.

Do not infer staging authorization from the presence of environment variables or this document. The owner must designate the exact target separately before any nonproduction Supabase action.

## Dashboard configuration

The local dashboard does not embed a Supabase project URL or key in committed source. Generate apps/izi_dashboard/runtime-config.js with apps/izi_dashboard/build-config.cjs using these environment variables:

- IZI_ENVIRONMENT: exactly development, staging, or production.
- IZI_SUPABASE_PROJECT_REF: expected 20-character Supabase project reference, or local for the local Supabase development stack.
- IZI_SUPABASE_URL: exact URL for that project.
- IZI_SUPABASE_PUBLISHABLE_KEY: public sb_publishable_ API key.

For the local stack only, development + local + http://127.0.0.1:54321 is accepted. Hosted URLs must be HTTPS and their hostname must exactly equal the project-ref.supabase.co host. The builder has no default ref, host, key, Singapore URL, or EU URL. Missing/invalid settings and mismatched URL/ref fail the build.

The generated runtime file contains only the public publishable key and is ignored by Git. Never supply a sb_secret_ key, service-role key/JWT, database password, Helius key, access/refresh token, or other secret to the dashboard builder. Do not commit or upload the generated runtime file.

## Edge Function configuration

The worker reads the platform-provided Supabase runtime values:
- SUPABASE_URL
- SUPABASE_PUBLISHABLE_KEYS (preferred JSON key map, default key)
- legacy SUPABASE_PUBLISHABLE_KEY or SUPABASE_ANON_KEY only when the key map is absent.

It also requires explicit function-side configuration:
- IZI_ENVIRONMENT
- IZI_EXPECTED_PROJECT_REF
- IZI_ALLOWED_ORIGINS (JSON array of exact allowed origins).

The expected project ref must match the hostname in SUPABASE_URL. Hosted targets require HTTPS. A local development endpoint is accepted only with project ref local, a loopback or local Kong host, and a development environment. CORS origins must be exact; wildcard is rejected. The opaque null origin is allowed only for explicit local development.

The runtime validator accepts a public publishable key or a legacy JWT whose decoded role is exactly anon; it rejects service-role JWTs. Missing/malformed settings return a generic 503 configuration error before authentication, provider calls, or database operations. Server-side worker credentials remain server-side and are not part of browser configuration.

supabase/functions/.env.example is a local-only example. Do not copy local values into a hosted project implicitly. Supabase CLI/platform environment values for a project must be scoped through that project's official settings; actual changes require separate explicit owner approval.

## Scheduler safety

supabase/migrations/20261223000400_izi_free_scheduler.sql is currently an unconditional IZI_SCHEDULER_NO_GO guard. It raises before creating extensions, schemas, Vault secrets, cron jobs, or HTTP requests. Do not apply it as a configuration mechanism. A future scheduler requires:
1. Owner designation of exact environment/project.
2. Separate design and source review for environment-specific URL/key/token handling.
3. Real pg_cron/pg_net catalog and ACL evidence.
4. Acceptance/mitigation of queue-header exposure and a tested retention policy.
5. Explicit owner approval for the exact migration/deployment scope.

Until all of those are resolved, the scheduler stays NO-GO.

## CI contract

CI exercises:
- local/staging/production environment validation;
- missing/invalid/mismatched project configuration;
- public-key-only validation, including rejection of service-role credentials;
- exact CORS allowlists;
- scheduler migration fails with the expected NO-GO error and creates no cron/net schemas or scheduler token;
- migrations and RLS contract tests against disposable PostgreSQL 17.

Passing CI validates source contracts only. It does not deploy a function, set Supabase environment values, select the EU project as staging, or make the hosted runtime live.


## Other runtime consumers and intentional fixed-target helpers

The izi-provider-credentials Edge Function uses the same project-runtime validator as izi-free-ingest; it does not embed a Singapore URL, publishable key or CORS origin. Auth and internal RPC reads remain bounded and time-limited through response-body consumption.

The isolated rollback package includes its own copy of that validator. Both fail-closed entrypoints require the same environment/project/origin settings and use only URL and public key values supplied by the target project's Supabase runtime. The CLI commands in rollback-package/README.md are intentionally pinned to the Singapore production project for an owner-authorized production rollback only; this package must not be used as a staging deployment template.

The Gate 0 evidence and backup scripts intentionally pin the Singapore production project reference and region. They do not accept caller-selected project targets. This is a safety property for production recovery tools, not an application runtime default. Regression tests assert that this identity pin and GET-only behavior remain. The recovery archive is historical evidence and must not be copied into a new runtime deployment.


## Other runtime consumers and intentional fixed-target helpers

The izi-provider-credentials Edge Function uses the same project-runtime validator as izi-free-ingest; it does not embed a Singapore URL, publishable key or CORS origin. Auth and internal RPC reads are bounded and time-limited through response-body consumption.

The isolated rollback package includes its own copy of that validator. Both fail-closed entrypoints require the same environment/project/origin settings and use only URL and public key values supplied by the target project's Supabase runtime. The CLI commands in rollback-package/README.md are intentionally pinned to the Singapore production project for an owner-authorized production rollback only; this package must not be used as a staging deployment template.

The Gate 0 evidence and backup scripts intentionally pin the Singapore production project reference and region. They do not accept caller-selected project targets. This is a safety property for production recovery tools, not an application runtime default. Regression tests assert that this identity pin and GET-only behavior remain. The recovery archive is historical evidence and must not be copied into a new runtime deployment.
