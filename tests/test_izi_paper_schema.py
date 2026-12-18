from __future__ import annotations

from pathlib import Path
import unittest


class SupabasePaperMigrationTests(unittest.TestCase):
    def test_migration_creates_five_separate_owner_scoped_ledgers(self):
        path = Path(__file__).resolve().parents[1] / "supabase/migrations/20261218000200_izi_paper_ledgers.sql"
        sql = path.read_text(encoding="utf-8").lower()
        tables = (
            "solana_paper_journal_events",
            "solana_paper_source_events",
            "solana_paper_state_snapshots",
            "bybit_paper_risk_decisions",
            "bybit_paper_state_snapshots",
        )
        self.assertEqual(sql.count("create table if not exists public."), 5)
        self.assertEqual(sql.count("drop policy if exists %i on public.%i"), 2)
        self.assertIn("auth.users(id) on delete cascade", sql)
        self.assertIn("(select auth.uid()) = owner_id", sql)
        self.assertIn("enable row level security", sql)
        self.assertIn("v_policy_name := v_table_name || '_select_own';", sql)
        self.assertIn("v_policy_name := v_table_name || '_insert_own';", sql)
        policy_tables = sql.split("v_table_names text[] := array[", 1)[1].split("];", 1)[0]
        for table in tables:
            with self.subTest(table=table):
                self.assertIn("create table if not exists public." + table, sql)
                self.assertIn("'" + table + "'", policy_tables)
        self.assertIn("references public.solana_paper_journal_events(owner_id, config_fingerprint, intent_id)", sql)
        self.assertIn("unique (owner_id, config_fingerprint, source_wallet, source_signature)", sql)
        self.assertIn("unique (owner_id, risk_config_fingerprint, decision_id)", sql)
        self.assertIn("unique (owner_id, config_fingerprint, journal_version)", sql)
        self.assertIn("unique (owner_id, risk_config_fingerprint, snapshot_version)", sql)
        self.assertIn("revoke all on table public.%i from anon", sql)
        self.assertIn("revoke all on table public.%i from public", sql)
        self.assertNotIn("grant update", sql)
        self.assertNotIn("grant delete", sql)

    def test_cloud_schema_requires_explicit_false_signing_and_execution_claims(self):
        path = Path(__file__).resolve().parents[1] / "supabase/migrations/20261218000200_izi_paper_ledgers.sql"
        sql = path.read_text(encoding="utf-8").lower()
        self.assertIn("result_json ? 'can_sign'", sql)
        self.assertIn("result_json ? 'can_submit'", sql)
        self.assertIn("risk_result_json ? 'execution_enabled'", sql)
        self.assertIn("state_json ? 'execution_enabled'", sql)
        self.assertIn("check (execution_enabled = false)", sql)
        self.assertIn("leverage numeric not null check (leverage > 0 and leverage <= 2)", sql)
        self.assertIn("daily_loss_fraction numeric not null check (daily_loss_fraction between 0 and 0.0075)", sql)
        self.assertIn("market_data_age_seconds integer not null check (market_data_age_seconds between 0 and 15)", sql)
        self.assertIn("margin_mode text not null check (margin_mode = 'isolated')", sql)

    def test_bybit_state_snapshot_contract_and_postgres_fixture_are_consistent(self):
        migration = Path(__file__).resolve().parents[1] / "supabase/migrations/20261218000200_izi_paper_ledgers.sql"
        smoke = Path(__file__).resolve().parents[1] / "supabase/tests/paper_rls_smoke.sql"
        sql = migration.read_text(encoding="utf-8").lower()
        fixture = smoke.read_text(encoding="utf-8").lower()
        self.assertIn("(state_json ->> 'journal_version')::bigint = snapshot_version", sql)
        self.assertIn("(state_json ->> 'decision_count')::bigint = snapshot_version - case when kill_switch_active then 1 else 0 end", sql)
        self.assertIn('"journal_version":1,"decision_count":1,"risk_context_observed":true,"mode":"paper_risk_decisions_only"', fixture)
        self.assertNotIn('"account_state_observed"', fixture)

    def test_paper_postgres_smoke_covers_all_tables_and_append_only_rights(self):
        path = Path(__file__).resolve().parents[1] / "supabase/tests/paper_rls_smoke.sql"
        sql = path.read_text(encoding="utf-8").lower()
        for table in (
            "solana_paper_journal_events",
            "solana_paper_source_events",
            "solana_paper_state_snapshots",
            "bybit_paper_risk_decisions",
            "bybit_paper_state_snapshots",
        ):
            with self.subTest(table=table):
                self.assertIn("'" + table + "'", sql)
        self.assertIn("has_table_privilege('authenticated'", sql)
        self.assertIn("has_table_privilege('anon'", sql)
        self.assertIn("update public.%i set received_at = received_at", sql)
        self.assertIn("delete from public.%i", sql)
        self.assertIn("missing can_sign/can_submit flags", sql)
        self.assertIn("missing risk_result_json execution_enabled flag", sql)
        self.assertIn("missing risk_result_json reason", sql)
        self.assertIn("cross-owner bybit paper insert", sql)


if __name__ == "__main__":
    unittest.main()
