"""Offline contract tests for the staged Supabase GMGN cron ingestion design."""

from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1]
FN = (ROOT / "supabase/functions/gmgn-ingest-cron/index.ts").read_text(encoding="utf-8")
DDL = (ROOT / "supabase/migrations/20261223000100_gmgn_ingestion_snapshot_tables.sql").read_text(encoding="utf-8")
CRON_DDL = (ROOT / "supabase/migrations/20261223000200_gmgn_ingestion_scheduler.sql").read_text(encoding="utf-8")


class GmgnCronContractTests(unittest.TestCase):
    def test_cron_authentication_uses_vault_token_and_constant_time_compare(self):
        self.assertIn('req.headers.get("x-izi-cron-token")', FN)
        self.assertIn("constantTimeEqual(suppliedToken, expectedToken)", FN)
        self.assertIn('"izi_get_gmgn_ingest_cron_token"', FN)
        self.assertIn("UNAUTHORIZED_CRON_CALL", FN)

    def test_owner_and_api_key_are_server_derived(self):
        self.assertIn('"izi_get_project_izi_owner_id"', FN)
        self.assertIn('"izi_get_gmgn_api_key"', FN)
        self.assertNotIn("input.owner_id", FN)
        self.assertNotIn('Deno.env.get("GMGN_API_KEY")', FN)

    def test_only_read_only_gmgn_datasets_are_configured(self):
        self.assertIn('/v1/user/smartmoney', FN)
        self.assertIn('/v1/user/kol', FN)
        self.assertIn('/v1/market/rank', FN)
        self.assertIn('/v1/market/token_top_holders', FN)
        self.assertIn("nestedToken.address", FN)
        for tag in ("smart_degen", "renowned", "sniper", "rat_trader", "bundler"):
            self.assertIn(tag, FN)
        for route in ("/v1/trade/swap", "/v1/trade/strategy/create", "/v1/trade/strategy/cancel"):
            self.assertNotIn(route, FN)
        self.assertIn("GMGN_HTTP_429", FN)
        self.assertIn("upstreamIpBlocked", FN)
        self.assertIn("upstreamKeyInvalid", FN)

    def test_api_key_is_sent_only_as_header(self):
        self.assertIn('"X-APIKEY": apiKey', FN)
        self.assertNotIn("apiKey +", FN)
        self.assertIn('query.set("timestamp"', FN)
        self.assertIn('query.set("client_id"', FN)

    def test_raw_records_are_stored_without_relabeling_source_data(self):
        self.assertIn("record_json: { source: \"gmgn\", dataset, record }", FN)
        self.assertIn('"market_rank"', FN)
        self.assertIn('"gmgn_source_snapshots"', FN)

    def test_owner_tables_are_read_only_for_authenticated_clients(self):
        self.assertIn("enable row level security", DDL.lower())
        self.assertIn("for select to authenticated", DDL.lower())
        self.assertIn("grant select on public.gmgn_source_snapshots to authenticated", DDL.lower())
        self.assertNotIn("grant insert on public.gmgn_source_snapshots to authenticated", DDL.lower())
        self.assertIn("revoke all on public.gmgn_source_snapshots from public, anon, authenticated", DDL.lower())

    def test_scheduler_uses_vault_and_30_minute_cron(self):
        self.assertIn("vault.create_secret", CRON_DDL)
        self.assertIn("vault.decrypted_secrets", CRON_DDL)
        self.assertIn("create extension if not exists pg_net with schema extensions;", CRON_DDL)
        self.assertIn("'*/30 * * * *'", CRON_DDL)
        self.assertIn("gmgn-ingest-cron", CRON_DDL)
        self.assertIn("izi-gmgn-ingest-30m", CRON_DDL)
        self.assertNotIn("izi-gmgn-ingest-15m", CRON_DDL)
        self.assertIn("revoke all on schema cron, net from public, anon, authenticated", CRON_DDL.lower())
        self.assertIn("revoke all on all tables in schema cron, net from public, anon, authenticated", CRON_DDL.lower())

    def test_ingestion_volume_and_retention_are_bounded(self):
        owner_lookup = FN.index('callServiceRpc("izi_get_project_izi_owner_id")')
        cleanup = FN.index("await cleanupExpiredData(ownerId);")
        key_lookup = FN.index('callServiceRpc("izi_get_gmgn_api_key"')
        self.assertLess(owner_lookup, cleanup)
        self.assertLess(cleanup, key_lookup)
        self.assertIn("const MAX_RECORDS = 12;", FN)
        self.assertIn("const MAX_HOLDER_CANDIDATES = 2;", FN)
        self.assertIn("const TAGGED_HOLDER_LIMIT = 3;", FN)
        self.assertIn("const MIN_REQUEST_GAP_MS = 1_250;", FN)
        self.assertIn("const SOURCE_RETENTION_DAYS = 14;", FN)
        self.assertIn("const RUN_RETENTION_DAYS = 90;", FN)
        self.assertIn("const MAX_RECORD_BYTES = 4_096;", FN)
        self.assertIn("idx_gmgn_source_snapshots_received_at", DDL)
        self.assertIn("idx_gmgn_ingestion_runs_finished_at", DDL)
        self.assertIn("await cleanupExpiredData(ownerId);", FN)
        self.assertIn('owner_id: "eq." + ownerId', FN)
        self.assertIn('owner_id: "eq." + ownerId', FN)
        self.assertIn('"GMGN_HTTP_429"', FN)
        self.assertIn("GMGN_HTTP_429", FN)
        self.assertIn("dataset: \"tagged_holders\"", FN)
        self.assertNotIn("gmgn_token_intelligence_snapshots", FN)


if __name__ == "__main__":
    unittest.main()
