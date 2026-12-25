"""Offline source contracts for the free, provider-separated PROJECT IZI pipeline."""

from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1]
FN = (ROOT / "supabase/functions/izi-free-ingest/index.ts").read_text(encoding="utf-8")
CREDENTIALS = (ROOT / "supabase/functions/izi-provider-credentials/index.ts").read_text(encoding="utf-8")
DDL = (ROOT / "supabase/migrations/20261223000300_izi_free_pipeline.sql").read_text(encoding="utf-8")
DEX = (ROOT / "supabase/functions/_shared/dexscreener.ts").read_text(encoding="utf-8")
VAULT_DDL = (ROOT / "supabase/migrations/20261223000050_helius_free_vault.sql").read_text(encoding="utf-8")
PROVIDER_ERRORS = (ROOT / "supabase/functions/_shared/provider-errors.ts").read_text(encoding="utf-8")
RUNTIME_CONFIG = (ROOT / "supabase/functions/_shared/project-runtime-config.ts").read_text(encoding="utf-8")
CRON_DDL = (ROOT / "supabase/migrations/20261223000400_izi_free_scheduler.sql").read_text(encoding="utf-8")

class IziFreeIngestionContractTests(unittest.TestCase):
    def test_run_status_fails_when_all_market_discovery_fails(self):
        self.assertIn("deriveIngestionRunStatus", FN)
        status_tests = (ROOT / "supabase/functions/_shared/ingestion-status_test.ts").read_text(encoding="utf-8")
        self.assertIn("market discovery failure with no candidates as failed", status_tests)
        self.assertIn("partial discovery with usable candidates as partial", status_tests)

    def test_deployed_market_proxy_security_hardening_is_staged(self):
        legacy_proxy = (ROOT / "supabase/functions/izi-market-free/index.ts").read_text(encoding="utf-8")
        security = (ROOT / "supabase/functions/_shared/market-proxy-security.ts").read_text(encoding="utf-8")
        self.assertIn("readBoundedRequestText(req, MAX_REQUEST_BYTES)", legacy_proxy)
        self.assertIn("hasWellFormedBearerAuthorization(authorization)", legacy_proxy)
        self.assertIn("readBoundedText(upstream, MAX_RESPONSE_BYTES)", legacy_proxy)
        self.assertIn("REQUEST_TIMEOUT_MS", legacy_proxy)
        self.assertIn("clearTimeout(timeout)", legacy_proxy)
        self.assertNotIn('"Access-Control-Allow-Origin": "*"', legacy_proxy)
        self.assertNotIn("await upstream.text()", legacy_proxy)
        self.assertNotIn("await req.json()", legacy_proxy)
        self.assertIn("ALLOWED_MARKET_PROXY_ORIGINS", security)
        self.assertIn("REQUEST_BODY_TOO_LARGE", security)

    def test_market_ingestion_has_no_gmgn_key_dependency(self):
        self.assertIn('const DEX_BASE = "https://api.dexscreener.com";', FN)
        self.assertIn("normalizeDexScreenerPair", FN)
        self.assertIn("scoreDexScreenerPair", FN)
        self.assertIn("readBoundedText(response, maxBytes)", FN)
        self.assertIn("if (!response.ok)", FN)
        self.assertIn("UPSTREAM_INVALID_JSON", FN)
        self.assertNotIn("await response.text()", FN)
        self.assertIn('const PAPRIKA_BASE = "https://api.dexpaprika.com";', FN)
        self.assertIn("crossCheckWithDexPaprika", FN)
        self.assertIn("canUseDexPaprikaPriceForCrossCheck", FN)
        self.assertIn("PARTIAL_NO_KEYLESS_PRICE", FN)
        self.assertIn("comparablePaprikaRows", FN)
        self.assertIn("normalizeGeckoFallback(payload, mint", FN)
        self.assertIn("normalizeGeckoTerminalToken", (ROOT / "supabase/functions/_shared/geckoterminal-fallback.ts").read_text(encoding="utf-8"))
        self.assertIn("market_validation_fallback", FN)
        self.assertIn('Accept: "application/json;version=20230203"', FN)
        self.assertIn("fallback_error", FN)
        self.assertIn("failed_fallbacks", FN)
        self.assertIn("MAX_CROSSCHECK_CANDIDATES,\n    );", FN)
        self.assertIn('"market_validation"', FN)
        self.assertIn("dexpaprika", DDL)
        self.assertIn("geckoterminal", FN)
        self.assertIn("geckoterminal", DDL)
        self.assertIn("/token-profiles/latest/v1", FN)
        self.assertIn("/token-boosts/latest/v1", FN)
        self.assertIn("Promise.allSettled", FN)
        self.assertIn("PAIR_DATA_UNAVAILABLE", FN)
        self.assertIn("INVALID_RESPONSE_SCHEMA", FN)
        self.assertIn("PAIR_DATA_SCHEMA_INVALID", FN)
        self.assertIn("dexDiscoveryErrors", FN)
        self.assertIn("geckoDiscoveryErrors", FN)
        self.assertIn("ok: dexDiscoveryErrors.length === 0", FN)
        self.assertIn("ok: geckoDiscoveryErrors.length === 0", FN)
        self.assertNotIn("discovery.errors.length === 0", FN)
        self.assertIn("failed_primary", FN)
        self.assertIn("partial_fallback_used", FN)
        self.assertIn("/tokens/v1/solana/", FN)
        self.assertNotIn("GMGN_API_KEY", FN)
        self.assertNotIn("openapi.gmgn.ai", FN)
        self.assertIn("awaiting_free_helius_key", FN)
        self.assertIn('contract_security: "NOT_CHECKED"', FN)

    def test_discovery_interleaves_profiles_and_boosts_without_starvation(self):
        self.assertIn("mergeDiscoveryCandidates(", FN)
        self.assertIn("geckoNewPoolRows", FN)
        self.assertIn("/networks/solana/new_pools", FN)
        self.assertIn('provider: "geckoterminal"', FN)
        self.assertIn('provider: "dexscreener"', FN)
        self.assertIn('insertSnapshots(\n      ownerId, runId, "geckoterminal", "market_candidates"', FN)
        gecko_parser = (ROOT / "supabase/functions/_shared/geckoterminal-discovery.ts").read_text(encoding="utf-8")
        self.assertIn("discovery_pool_address", gecko_parser)
        self.assertIn("discovery_pool_created_at", gecko_parser)
        gecko_parser = (ROOT / "supabase/functions/_shared/geckoterminal-discovery.ts").read_text(encoding="utf-8")
        self.assertIn("item.id.startsWith(\"solana_\")", gecko_parser)
        self.assertIn("Boolean(symbol)", gecko_parser)
        self.assertIn('"geckoterminal", "market_candidates", geckoEvidenceRows, observedAt, 100', FN)
        gecko_tests = (ROOT / "supabase/functions/_shared/geckoterminal-discovery_test.ts").read_text(encoding="utf-8")
        self.assertIn("non-quote Solana token", gecko_tests)
        self.assertIn("ignores invalid or quote-only", gecko_tests)
        self.assertIn("MAX_CANDIDATES * 10", FN)
        discovery_tests = (ROOT / "supabase/functions/_shared/discovery-candidates_test.ts").read_text(encoding="utf-8")
        self.assertIn("interleaves", discovery_tests)
        self.assertIn("merges source labels", discovery_tests)

    def test_vault_migration_is_covered_by_ci_round_trip_and_permissions(self):
        smoke = (ROOT / "supabase/tests/helius_vault_smoke.sql").read_text(encoding="utf-8")
        self.assertIn("izi_set_helius_api_key", smoke)
        self.assertIn("izi_get_helius_api_key", smoke)
        self.assertIn("service_role", smoke)
        self.assertIn("untrusted role can execute Vault RPC", smoke)
        self.assertIn("authenticated", smoke)
        self.assertIn("security definer", VAULT_DDL.lower())
        self.assertIn("search_path=pg_catalog,%pg_temp", smoke)
        self.assertIn("untrusted role can directly read Vault storage", smoke)
        self.assertIn("raw_app_meta_data ->> 'project_role' = 'izi_owner_console'", VAULT_DDL)
        self.assertNotIn("raw_user_meta_data", VAULT_DDL)
        self.assertIn("isProjectIziOwnerUser", CREDENTIALS)
        self.assertIn("isProjectIziOwnerUser", FN)
        self.assertNotIn("user_metadata", CREDENTIALS)
        self.assertNotIn("user_metadata", FN)

    def test_helius_errors_never_leak_request_urls_or_credentials(self):
        self.assertIn('heliusFailureResult(String(candidate.token_address ?? ""), error)', FN)
        self.assertIn("isHeliusAccessBlocked(error)", FN)
        self.assertIn("requestHeliusJsonRpc(", FN)
        helius_http = (ROOT / "supabase/functions/_shared/helius-http.ts").read_text(encoding="utf-8")
        self.assertIn("assertHeliusHttpOk(response)", helius_http)
        self.assertIn("readBoundedText", helius_http)
        self.assertIn("normalizeGeckoFallback(payload, mint", FN)
        self.assertIn("providerErrorCode(paprikaError)", FN)
        self.assertIn("providerErrorCode(geckoError)", FN)
        self.assertIn("skipped_no_eligible_watch_candidates", FN)
        self.assertIn("heliusCredentialErrorCode(error)", CREDENTIALS)
        self.assertIn("HELIUS_REQUEST_FAILED", (ROOT / "supabase/functions/_shared/provider-errors.ts").read_text(encoding="utf-8"))
        self.assertIn("api-key=secret-value", (ROOT / "supabase/functions/_shared/provider-errors_test.ts").read_text(encoding="utf-8"))
        self.assertNotIn("error_code: message.slice(0, 100)", FN)

    def test_helius_key_is_optional_verified_and_vault_scoped(self):
        self.assertIn("izi_get_helius_api_key", FN)
        self.assertIn("izi_get_helius_api_key", CREDENTIALS)
        self.assertIn("izi_set_helius_api_key", CREDENTIALS)
        self.assertIn("izi_set_helius_api_key", VAULT_DDL)
        self.assertIn("izi_delete_helius_api_key", VAULT_DDL)
        self.assertIn("await verifyHeliusApiKey(apiKey)", CREDENTIALS)
        helius_http = (ROOT / "supabase/functions/_shared/helius-http.ts").read_text(encoding="utf-8")
        self.assertIn('method:"getHealth"', helius_http)
        self.assertIn("maxResponseBytes:32_768", helius_http)
        self.assertIn("HELIUS_VERIFY_FAILED", helius_http)
        self.assertNotIn("return json({ ok: true, api_key:", CREDENTIALS)

    def test_wallet_analysis_uses_documented_read_only_methods(self):
        self.assertIn("getTokenLargestAccounts", FN)
        self.assertIn("aggregateLargestOwners", FN)
        self.assertIn("HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH", FN)
        self.assertIn("largestWithAddress", FN)
        self.assertIn("transactionTokenDelta", FN)
        self.assertIn("getMultipleAccounts", FN)
        self.assertIn("getTokenSupply", FN)
        self.assertIn("getTransactionsForAddress", FN)
        self.assertIn("tokenTransfer: { mint }", FN)
        self.assertIn("isHeliusAccessBlocked(error)", FN)
        self.assertIn('^HELIUS_HTTP_(401|402|403|429)_RPC_', PROVIDER_ERRORS)
        provider_error_tests = (ROOT / "supabase/functions/_shared/provider-errors_test.ts").read_text(encoding="utf-8")
        for status in (
            "HELIUS_HTTP_401_RPC_-32001",
            "HELIUS_HTTP_402_RPC_unknown",
            "HELIUS_HTTP_403_RPC_-32001",
            "HELIUS_HTTP_429_RPC_-32005",
        ):
            self.assertIn(status, provider_error_tests)

    def test_izi_heuristics_are_not_misrepresented_as_gmgn_labels(self):
        helius = (ROOT / "supabase/functions/_shared/helius.ts").read_text(encoding="utf-8")
        self.assertIn("walletSampleCandidateTags(", FN)
        self.assertIn("early_entry_candidate", helius)
        self.assertIn("repeat_positive_balance_inflow_candidate", helius)
        self.assertIn("same_slot_entry_cluster_candidate", FN)
        self.assertIn("IZI-derived candidates only; not GMGN Smart Money/KOL/Sniper/Insider/Bundled labels", FN)
        self.assertNotIn('"smart_degen"', FN)
        self.assertNotIn('"renowned"', FN)
        self.assertNotIn('"bundler"', FN)

    def test_market_and_wallet_usage_are_bounded(self):
        self.assertIn("const MAX_CANDIDATES = 12;", FN)
        self.assertIn("const MAX_CROSSCHECK_CANDIDATES = 2;", FN)
        self.assertIn("const MAX_HOLDER_WALLETS_PER_TOKEN = 3;", FN)
        self.assertIn("const MAX_WALLET_TRANSACTIONS = 50;", FN)
        self.assertIn('fetchWalletWindow("asc")', FN)
        self.assertIn('historical.hasMore ? await fetchWalletWindow("desc") : historical', FN)
        self.assertIn("historical_analysis_completeness", FN)
        self.assertIn("recent_analysis_completeness", FN)
        self.assertIn("net_raw_token_delta_in_recent_sample", FN)
        self.assertIn("hasMoreHeliusWalletHistory(historyResult.paginationToken)", FN)
        self.assertIn('historical.hasMore ? await fetchWalletWindow("desc") : historical', FN)
        self.assertIn("const SOURCE_RETENTION_DAYS = 14;", FN)
        self.assertIn("const RUN_RETENTION_DAYS = 90;", FN)
        self.assertIn("const MAX_RECORD_BYTES = 4_096;", FN)
        self.assertIn("await cleanupExpired(ownerId);", FN)

    def test_retention_is_owner_scoped_and_runs_before_providers(self):
        cleanup = FN.index("await cleanupExpired(ownerId);")
        discover = FN.index("await discoverCandidates();")
        self.assertLess(cleanup, discover)
        self.assertIn('owner_id: "eq." + ownerId', FN)

    def test_scheduler_migration_is_exercised_as_a_fail_closed_no_go_gate(self):
        smoke = (ROOT / "supabase/tests/izi_free_scheduler_smoke.sql").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/izi-ci.yml").read_text(encoding="utf-8")
        self.assertIn("IZI_SCHEDULER_NO_GO", CRON_DDL)
        self.assertIn("IZI_SCHEDULER_NO_GO", workflow)
        self.assertIn("to_regnamespace('cron')", smoke)
        self.assertIn("to_regnamespace('net')", smoke)
        self.assertIn("izi_helius_ingest_cron_token", smoke)
        self.assertNotIn("cron_ci_mock.sql", workflow)

    def test_scheduler_migration_has_no_deployable_target_or_side_effects(self):
        self.assertIn("RAISE EXCEPTION", CRON_DDL)
        self.assertIn("IZI_SCHEDULER_NO_GO", CRON_DDL)
        self.assertNotIn("vault.create_secret", CRON_DDL)
        self.assertNotIn("cron.schedule", CRON_DDL)
        self.assertNotIn("uwbcujjekbxtieockjyd", CRON_DDL)
        self.assertNotIn("sb_publishable_", CRON_DDL)

    def test_runtime_environment_is_project_bound_and_public_key_only(self):
        self.assertIn("IZI_EXPECTED_PROJECT_REF", RUNTIME_CONFIG)
        self.assertIn("SUPABASE_PUBLISHABLE_KEYS", RUNTIME_CONFIG)
        self.assertIn("IZI_ALLOWED_ORIGINS", RUNTIME_CONFIG)
        self.assertIn('payload.role === "anon"', RUNTIME_CONFIG)
        credentials = (ROOT / "supabase/functions/izi-provider-credentials/index.ts").read_text(encoding="utf-8")
        self.assertIn("resolveProjectRuntimeConfig", FN)
        self.assertIn("resolveProjectRuntimeConfig", credentials)
        self.assertIn("fetchBoundedText", credentials)
        self.assertNotIn("uwbcujjekbxtieockjyd", FN)
        self.assertNotIn("uwbcujjekbxtieockjyd", credentials)
        self.assertNotIn("sb_publishable_", FN)
        self.assertNotIn("SUPABASE_SERVICE_ROLE_KEY", RUNTIME_CONFIG)

    def test_postgresql_17_is_the_documented_and_ci_contract(self):
        workflow = (ROOT / ".github/workflows/izi-ci.yml").read_text(encoding="utf-8")
        reconciliation = (ROOT / "docs/IZI-PRODUCTION-MIGRATION-RECONCILIATION.md").read_text(encoding="utf-8")
        runbook = (ROOT / "docs/IZI-PRODUCTION-DEPLOYMENT-RUNBOOK.md").read_text(encoding="utf-8")
        self.assertIn("image: postgres:17", workflow)
        self.assertIn("PostgreSQL 17", reconciliation)
        self.assertIn("PostgreSQL 17", runbook)
        self.assertNotIn("PostgreSQL 16", reconciliation)
        self.assertNotIn("PostgreSQL 16", runbook)

    def test_rls_and_owner_scope(self):
        self.assertIn("enable row level security", DDL.lower())
        self.assertIn("owner_id = auth.uid()", DDL)
        self.assertIn("grant select on public.izi_onchain_snapshots to authenticated", DDL)
        self.assertNotIn("grant insert on public.izi_onchain_snapshots to authenticated", DDL)
        self.assertIn("from public, anon, authenticated", DDL)

    def test_gate1_migrations_fail_closed_and_rollback_on_catalog_drift(self):
        drift_test = (ROOT / "scripts/ci/test-izi-migration-drift.sh").read_text(encoding="utf-8")
        self.assertIn("20261223000050_helius_free_vault.sql", drift_test)
        self.assertIn("20261223000300_izi_free_pipeline.sql", drift_test)
        self.assertIn("EXPECTED_DRIFT_FAILURE", drift_test)
        self.assertIn("izi_onchain_snapshots", drift_test)
        self.assertIn("ROLLBACK", drift_test.upper())

    def test_market_v2_consumers_require_contract_valid_watch_candidates(self):
        for reason in (
            "PAIR_DATA_UNAVAILABLE",
            "PAIR_DATA_SCHEMA_INVALID",
            "NO_BASE_TOKEN_PAIR_DATA",
        ):
            self.assertIn(f'incompleteDexScreenerScreening("{reason}")', FN)
        self.assertNotIn('status: "INCOMPLETE", score: 0', FN)
        self.assertIn("score: null", DEX)
        self.assertIn("score_eligible: false", DEX)
        self.assertIn("formula_version === MARKET_FORMULA_VERSION", DEX)
        self.assertIn("score >= 0 && score <= 100", DEX)
        self.assertIn("rankEligibleDexScreenerCandidates(result)", FN)
        self.assertNotIn("toNumber(asObject(b.screening)?.score)", FN)
        self.assertEqual(FN.count(".filter(isEligibleDexScreenerCandidate)"), 2)
        self.assertIn("market_screening_summary: marketScreeningSummary", FN)
        self.assertIn("skipped_no_eligible_watch_candidates", FN)

    def test_wallet_snapshots_expose_bounded_window_scope_and_heuristic_limits(self):
        helius = (ROOT / "supabase/functions/_shared/helius.ts").read_text(encoding="utf-8")
        self.assertIn("safeTokenDecimals(supplyValue.decimals)", FN)
        self.assertIn("export function safeTokenDecimals", helius)
        for field in (
            "candidate_tags",
            "analysis_completeness",
            "historical_analysis_completeness",
            "recent_analysis_completeness",
            "historical_window_has_more",
            "recent_window_has_more",
            "analysis_completeness_scope",
        ):
            self.assertIn(field, FN)
        self.assertIn("bounded_sample_only_not_lifetime_history", FN)
        self.assertIn("positive balance changes may be transfers", FN)
        self.assertIn("not verified buys or swaps", FN)
        self.assertIn("Same-slot entries are a coordination candidate, not proof of bundling", FN)
        self.assertNotIn("repeated_positive_balance_inflow", FN)
        self.assertNotIn("repeat_positive_inflow_candidate", FN)

    def test_pipeline_has_no_transaction_execution_routes(self):
        forbidden = ("/v1/trade/swap", "/v1/trade/strategy/create", "sendTransaction", "sendBundle")
        for item in forbidden:
            self.assertNotIn(item, FN)


if __name__ == "__main__":
    unittest.main()
