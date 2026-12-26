"""Static security contract tests for the audited deployed GMGN Edge Function snapshot."""

from pathlib import Path
import unittest


SOURCE_PATH = Path(__file__).parents[1] / "supabase" / "functions" / "gmgn-readonly" / "index.ts"
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")


class DeployedGmgnRuntimeContractTests(unittest.TestCase):
    def test_standard_bearer_header_is_parsed_by_shared_auth_resolver(self):
        owner_session = (Path(__file__).parents[1] / "supabase/functions/_shared/owner-session.ts").read_text(encoding="utf-8")
        self.assertIn(r'authorization?.match(/^Bearer\s+([A-Za-z0-9._-]+)$/i)', owner_session)
        self.assertIn("resolveSupabaseUserFromBearer(", SOURCE)
        self.assertIn("const userJwt = userJwtMatch[1];", SOURCE)

    def test_bearer_identity_is_resolved_by_auth_api_before_privileged_vault_calls(self):
        self.assertIn("resolveSupabaseUserFromBearer", SOURCE)
        self.assertIn('Deno.env.get("SUPABASE_URL") ?? ""', SOURCE)
        self.assertIn('getPublishableKey() ?? ""', SOURCE)
        self.assertIn("const ownerId = await resolveAuthenticatedUserId(authorizationHeader);", SOURCE)
        self.assertNotIn("function extractUserId(", SOURCE)
        self.assertNotIn("payload.sub", SOURCE)
        handler = SOURCE[SOURCE.index("export async function handleGmgnReadonlyRequest(req: Request): Promise<Response>"):]
        owner_auth = handler.index("resolveAuthenticatedUserId(authorizationHeader)")
        vault_read = handler.index("getUserGmgnApiKey(ownerId)")
        self.assertLess(owner_auth, vault_read)

    def test_user_jwt_remains_the_identity_for_rls_scoped_writes(self):
        self.assertIn("const userJwt = userJwtMatch[1];", SOURCE)
        self.assertIn('Authorization: "Bearer " + userJwt', SOURCE)
        self.assertIn("resolution=ignore-duplicates,return=minimal", SOURCE)

    def test_gateway_jwt_verification_is_explicit_in_supabase_config(self):
        config = (Path(__file__).parents[1] / "supabase/config.toml").read_text(encoding="utf-8")
        section = config.split("[functions.gmgn-readonly]", 1)[1].split("[", 1)[0]
        self.assertIn("verify_jwt = true", section)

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

    def test_request_and_response_streams_are_byte_bounded(self):
        self.assertIn("MAX_REQUEST_BYTES = 32_768", SOURCE)
        self.assertIn("MAX_GMGN_RESPONSE_BYTES = 2_000_000", SOURCE)
        self.assertIn("MAX_GMGN_KEY_TEST_RESPONSE_BYTES = 256_000", SOURCE)
        self.assertIn("readBoundedText(new Response(req.body)", SOURCE)
        self.assertIn("MAX_GMGN_KEY_TEST_RESPONSE_BYTES,", SOURCE)
        self.assertIn("readBoundedText(upstream", SOURCE)
        self.assertIn("fetchBoundedText(", SOURCE)
        self.assertNotIn("req.json()", SOURCE)
        self.assertNotIn("response.text()", SOURCE)
        self.assertNotIn("response.json()", SOURCE)
        self.assertNotIn("upstream.text()", SOURCE)

    def test_provider_and_database_error_bodies_are_never_forwarded(self):
        self.assertNotIn("envelope?.message", SOURCE)
        self.assertNotIn("envelope?.error", SOURCE)
        self.assertNotIn("envelope?.data", SOURCE)
        self.assertNotIn("tested.message.slice", SOURCE)
        self.assertNotIn("const detail = (await response.text())", SOURCE)
        self.assertIn("safePersistenceErrorCode(error)", SOURCE)
        self.assertIn("Raw provider details are not exposed.", SOURCE)
        self.assertIn("Raw database details are not exposed.", SOURCE)

    def test_official_gmgn_openapi_and_query_auth(self):
        self.assertIn('const GMGN_BASE = "https://openapi.gmgn.ai";', SOURCE)
        self.assertIn('"X-APIKEY": apiKey', SOURCE)
        self.assertIn('query.set("timestamp", String(timestamp));', SOURCE)
        self.assertIn('query.set("client_id", clientId);', SOURCE)

    def test_request_handler_is_testable_without_starting_the_edge_server(self):
        self.assertIn(
            "export async function handleGmgnReadonlyRequest(req: Request): Promise<Response>",
            SOURCE,
        )
        self.assertIn(
            "if (import.meta.main) {\\n  Deno.serve(handleGmgnReadonlyRequest);\\n}",
            SOURCE,
        )


if __name__ == "__main__":
    unittest.main()
