"""Cross-tree contracts against accidental project and credential defaults.

Gate 0 scripts intentionally pin the verified Singapore production target.
Recovery-archive files are historical captures, not active deployment sources.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_REF = "uwbcujjekbxtieockjyd"
PRODUCTION_REGION = "ap-southeast-1"
FRONTEND = (
    "apps/izi_dashboard/index.html", "apps/izi_dashboard/config.js",
    "apps/izi_dashboard/runtime-config-contract.js", "apps/izi_dashboard/app.js",
    "apps/izi_dashboard/contract.js",
)
EDGE_ENTRYPOINTS = (
    "supabase/functions/izi-free-ingest/index.ts",
    "supabase/functions/izi-provider-credentials/index.ts",
    "supabase/functions/izi-market-free/index.ts",
    "supabase/functions/gmgn-readonly/index.ts",
)
ROLLBACK_ENTRYPOINTS = (
    "rollback-package/supabase/functions/izi-free-ingest/index.ts",
    "rollback-package/supabase/functions/izi-provider-credentials/index.ts",
)
GATE0_SCRIPTS = (
    "scripts/windows/get-izi-gate0-evidence.ps1",
    "scripts/windows/export-izi-manual-database-backup.ps1",
)
LOCAL_OPERATOR_SCRIPTS = (
    "scripts/windows/Invoke-IZILocalOperatorPreflight.ps1",
    "scripts/windows/start-izi-collector.ps1",
)
CI_WORKFLOWS = (
    ".github/workflows/izi-bybit-market-data.yml",
    ".github/workflows/izi-bybit-readonly.yml",
    ".github/workflows/izi-features.yml",
    ".github/workflows/izi-market-inference.yml",
    ".github/workflows/izi-risk-engine.yml",
)

def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")

class IziEnvironmentSourceContractTests(unittest.TestCase):
    def test_frontend_sources_have_no_project_or_secret_defaults(self):
        for path in FRONTEND:
            with self.subTest(path=path):
                source = read(path)
                self.assertNotIn(PRODUCTION_REF, source)
                self.assertIsNone(re.search(r"https://[a-z0-9]{20}\.supabase\.co", source))
                self.assertIsNone(re.search(r"sb_secret_[A-Za-z0-9_-]{8,}", source))
                self.assertIsNone(re.search(r"sb_publishable_[A-Za-z0-9_-]{20,}", source))
                self.assertNotIn("SUPABASE_SERVICE_ROLE_KEY", source)
                self.assertNotIn("SUPABASE_SECRET_KEYS", source)
                self.assertNotIn("service_role", source.lower())

    def test_dashboard_generated_runtime_is_ignored_and_stale_file_removed(self):
        self.assertIn("apps/izi_dashboard/runtime-config.js", read(".gitignore").splitlines())
        builder = read("apps/izi_dashboard/build-config.cjs")
        self.assertIn("fs.rmSync(outputPath, { force: true })", builder)
        self.assertIn("runtime-config.js", read("apps/izi_dashboard/index.html"))

    def test_active_edge_entrypoints_have_no_project_or_public_key_literals(self):
        for path in EDGE_ENTRYPOINTS:
            with self.subTest(path=path):
                source = read(path)
                self.assertNotIn(PRODUCTION_REF, source)
                self.assertIsNone(re.search(r"https://[a-z0-9]{20}\.supabase\.co", source))
                self.assertIsNone(re.search(r"sb_publishable_[A-Za-z0-9_-]{20,}", source))
                self.assertIsNone(re.search(r"sb_secret_[A-Za-z0-9_-]{8,}", source))
        for path in ("supabase/functions/izi-free-ingest/index.ts",
                     "supabase/functions/izi-provider-credentials/index.ts"):
            source = read(path)
            self.assertIn("resolveProjectRuntimeConfig", source)
            self.assertIn("IZI_EXPECTED_PROJECT_REF", source)
            self.assertIn("IZI_ALLOWED_ORIGINS", source)
            self.assertIn("SERVER_CONFIGURATION_UNAVAILABLE", source)

    def test_rollback_is_self_contained_and_uses_the_same_runtime_validator(self):
        self.assertEqual(
            read("rollback-package/supabase/functions/_shared/project-runtime-config.ts"),
            read("supabase/functions/_shared/project-runtime-config.ts"),
        )
        for path in ROLLBACK_ENTRYPOINTS:
            source = read(path)
            self.assertNotIn(PRODUCTION_REF, source)
            self.assertIsNone(re.search(r"https://[a-z0-9]{20}\.supabase\.co", source))
            self.assertIsNone(re.search(r"sb_publishable_[A-Za-z0-9_-]{20,}", source))
            self.assertIn("resolveProjectRuntimeConfig", source)
            self.assertIn("allowedOrigins:", source)
        fail_closed = read("rollback-package/supabase/functions/_shared/fail-closed.ts")
        self.assertIn("allowedOrigins: readonly string[]", fail_closed)
        self.assertNotIn('?? "null"', fail_closed)
        self.assertIn("ROLLBACK_CONFIG_UNAVAILABLE", fail_closed)

    def test_gate0_helpers_remain_fixed_identity_read_only(self):
        for path in GATE0_SCRIPTS:
            source = read(path)
            self.assertIn(f'$ExpectedProjectRef = "{PRODUCTION_REF}"', source)
            self.assertIn(f'$ExpectedRegion = "{PRODUCTION_REGION}"', source)
            self.assertIn("Invoke-RestMethod -Method Get", source)
            self.assertIn("param()", source)
            self.assertNotRegex(source, r"(?im)^\s*param\s*\([^)]*(?:ExpectedProjectRef|ProjectRef|ExpectedRegion|RemoteProject)[^)]*\)")
            self.assertIn("Project identity", source)
        exporter = read("scripts/windows/export-izi-manual-database-backup.ps1")
        self.assertIn('"--remote=$ExpectedProjectRef"', exporter)
        self.assertIn("refusing export", exporter.lower())

    def test_rollback_commands_are_production_only_owner_authorized(self):
        guide = read("rollback-package/README.md")
        self.assertIn("production-only rollback", guide.lower())
        self.assertIn("--remote=" + PRODUCTION_REF, guide)
        self.assertIn("explicit owner authorization", guide.lower())
        self.assertIn("IZI_EXPECTED_PROJECT_REF", guide)
        self.assertIn("IZI_ALLOWED_ORIGINS", guide)

    def test_python_supabase_client_uses_environment_and_rejects_privileged_credentials(self):
        source = read("src/izi_supabase/client.py")
        self.assertNotIn(PRODUCTION_REF, source)
        self.assertIsNone(re.search(r"https://[a-z0-9]{20}\.supabase\.co", source))
        self.assertIsNone(re.search(r"sb_publishable_[A-Za-z0-9_-]{20,}", source))
        self.assertIn("source = os.environ if environ is None else environ", source)
        self.assertIn('source.get("SUPABASE_URL"', source)
        self.assertIn('source.get("SUPABASE_PUBLISHABLE_KEY"', source)
        self.assertIn('if key.startswith("sb_secret_"):', source)
        self.assertIn('claims.get("role") != "authenticated"', source)
        tests = read("tests/test_izi_supabase.py")
        self.assertIn("test_config_rejects_service_role_and_secret_keys", tests)
        self.assertIn("test_config_rejects_external_http_and_url_credentials", tests)
        self.assertIn("test_config_allows_loopback_http_for_local_supabase_only", tests)

    def test_local_operator_scripts_have_no_hosted_project_or_credential_defaults(self):
        for path in LOCAL_OPERATOR_SCRIPTS:
            with self.subTest(path=path):
                source = read(path)
                self.assertNotIn(PRODUCTION_REF, source)
                self.assertIsNone(re.search(r"https://[a-z0-9]{20}\.supabase\.co", source))
                self.assertIsNone(re.search(r"sb_publishable_[A-Za-z0-9_-]{20,}", source))
                self.assertIsNone(re.search(r"sb_secret_[A-Za-z0-9_-]{8,}", source))
                self.assertNotIn("SUPABASE_SERVICE_ROLE_KEY", source)

    def test_ci_workflows_have_no_hosted_project_or_published_key_defaults(self):
        for path in CI_WORKFLOWS:
            with self.subTest(path=path):
                source = read(path)
                self.assertNotIn(PRODUCTION_REF, source)
                self.assertIsNone(re.search(r"https://[a-z0-9]{20}\.supabase\.co", source))
                self.assertIsNone(re.search(r"sb_publishable_[A-Za-z0-9_-]{20,}", source))
                self.assertIsNone(re.search(r"sb_secret_[A-Za-z0-9_-]{8,}", source))

    def test_pg17_and_scheduler_no_go_contract_remains(self):
        workflow = read(".github/workflows/izi-ci.yml")
        self.assertIn("image: postgres:17", workflow)
        self.assertIn("IZI_SCHEDULER_NO_GO", workflow)
        self.assertIn("IZI_SCHEDULER_NO_GO", read("supabase/migrations/20261223000400_izi_free_scheduler.sql"))

if __name__ == "__main__":
    unittest.main()
