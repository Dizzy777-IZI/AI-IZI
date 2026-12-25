# PROJECT IZI — first-deployment rollback package

This isolated Supabase CLI project contains fail-closed entrypoints for the two new functions that have no prior production version. The rollback CLI commands below are intentionally pinned to the Singapore production project for an explicitly authorized production rollback only; this package is not a staging deployment template. The rollback CLI commands below are intentionally pinned to the Singapore production project for an explicitly authorized production rollback only; this package is not a staging deployment template.

## Behavior

Both entrypoints:
- require a valid caller JWT at the Edge gateway (`verify_jwt=true`);
- verify the session again against Supabase Auth `/auth/v1/user`;
- authorize only the server-managed `app_metadata.project_role=izi_owner_console` claim;
- return HTTP 503 `FUNCTION_DISABLED` for the owner;
- return 401 for missing/invalid sessions and 403 for other users;
- do not read request bodies, call PostgREST/database RPCs, read/write Vault, access providers, create jobs, or submit transactions;
- use the project URL and public publishable key supplied by that project's Supabase runtime environment plus the caller's bearer token;
- require IZI_ENVIRONMENT, IZI_EXPECTED_PROJECT_REF, and IZI_ALLOWED_ORIGINS to match that runtime; missing or mismatched configuration returns ROLLBACK_CONFIG_UNAVAILABLE;
- allow CORS only for exact configured origins; opaque null origin is valid only in explicit local development.

A valid session is still authenticated, but all application operations are deliberately disabled.

## Strategy A — delete the first-deployment function

Official Supabase CLI support:
```powershell
supabase --workdir .\rollback-package functions delete izi-free-ingest --remote=uwbcujjekbxtieockjyd --yes
supabase --workdir .\rollback-package functions delete izi-provider-credentials --remote=uwbcujjekbxtieockjyd --yes
```

Deleting a function removes the deployed function, not its local source. Verify the functions are absent with `supabase functions list --remote=uwbcujjekbxtieockjyd` and probe the URLs to confirm they no longer execute. Supabase does not expose a separate pause/disable switch in the CLI; deletion is the documented removal strategy. These commands change the hosted project and must only be run after explicit owner authorization. They were not run in this review.

## Strategy B — redeploy fail-closed entrypoint (preferred for a controlled 503)

The isolated config pins both functions to `verify_jwt=true`. Use the package root as CLI workdir so it does not accidentally deploy the ordinary source tree:
```powershell
supabase --workdir .\rollback-package functions deploy izi-free-ingest --remote=uwbcujjekbxtieockjyd --use-api --yes
supabase --workdir .\rollback-package functions deploy izi-provider-credentials --remote=uwbcujjekbxtieockjyd --use-api --yes
```

Expected checks after owner-authorized deployment:
- no Authorization header: gateway 401;
- invalid JWT: gateway or handler 401;
- valid non-owner: 403 `PROJECT_IZI_OWNER_REQUIRED`;
- valid owner: 503 `FUNCTION_DISABLED`;
- no request reaches a database RPC, Vault function, market provider, Helius, or scheduler.

## Restore original reviewed code after rollback

Only after owner authorization and a new Gate 2 decision, deploy the reviewed main source from the repository root at the exact approved commit:
```powershell
supabase --workdir . functions deploy izi-provider-credentials --remote=uwbcujjekbxtieockjyd --use-api --yes
supabase --workdir . functions deploy izi-free-ingest --remote=uwbcujjekbxtieockjyd --use-api --yes
```

The root `supabase/config.toml` restores the intended flags: provider credentials `verify_jwt=true`; ingestion `verify_jwt=false` with the application's own owner-session check. Confirm deployed slugs, versions, source digests and JWT flags afterwards. Do not deploy the scheduler.

## Limits

The tests in `tests/fail-closed_test.ts` execute the handlers locally with a fake Auth response and a mocked fetch. They prove handler behavior and absence of DB/Vault calls from the stub. They do not exercise the hosted Edge gateway, Supabase Auth, network routing, or the CLI delete API on a disposable Supabase instance. No real function deployment/delete was performed. Treat endpoint deletion verification as an owner-run step after any future authorized deployment.

Do not put service-role keys, database passwords, JWTs, personal access tokens or real API keys in this package.
