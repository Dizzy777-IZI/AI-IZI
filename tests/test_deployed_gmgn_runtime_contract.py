"""Static security contract tests for the audited deployed GMGN Edge Function snapshot."""

from pathlib import Path
import unittest


SOURCE_PATH = Path(__file__).parents[1] / "supabase" / "functions" / "gmgn-readonly" / "index.ts"
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")


class DeployedGmgnRuntimeContractTests(unittest.TestCase):
    def test_standard_bearer_header_is_parsed(self):
        self.assertIn(r'authorization.match(/^Bearer\s+([A-Za-z0-9._-]+)$/i)', SOURCE)
        self.assertIn("const userJwt = userJwtMatch[1];", SOURCE)

    def test_gmgn_key_has_no_environment_fallback(self):
        self.assertNotIn('Deno.env.get("GMGN_API_KEY")', SOURCE)
        self.assertIn('"izi_get_gmgn_api_key"', SOURCE)

    def test_key_is_verified_before_vault_storage(self):
        verify = SOURCE.index("const tested = await testGmgnApiKey(submittedKey);")
        store = SOURCE.index('"izi_set_gmgn_api_key"', verify)
        self.assertLess(verify, store)

    def test_api_key_never_returns_to_browser(self):
        key_status = SOURCE.index('if (action === "key_status")')
        next_action = SOURCE.index('if (action === "disconnect_key")', key_status)
        status_block = SOURCE[key_status:next_action]
        self.assertIn("configured: Boolean(storedKey)", status_block)
        self.assertNotIn("api_key:", status_block)
        self.assertNotIn("storedKey,", status_block)

    def test_token_holders_and_traders_are_query_routes(self):
        self.assertIn('path: "/v1/market/token_top_holders"', SOURCE)
        self.assertIn('path: "/v1/market/token_top_traders"', SOURCE)

    def test_no_swap_or_strategy_write_route(self):
        forbidden = (
            "/v1/trade/swap",
            "/v1/trade/multi_swap",
            "/v1/trade/strategy/create",
            "/v1/trade/strategy/cancel",
        )
        for route in forbidden:
            self.assertNotIn(route, SOURCE)

    def test_official_gmgn_openapi_and_query_auth(self):
        self.assertIn('const GMGN_BASE = "https://openapi.gmgn.ai";', SOURCE)
        self.assertIn('"X-APIKEY": apiKey', SOURCE)
        self.assertIn('query.set("timestamp", String(timestamp));', SOURCE)
        self.assertIn('query.set("client_id", clientId);', SOURCE)


if __name__ == "__main__":
    unittest.main()
