import unittest
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from izi_solana import (
    PaperLimits,
    PaperSwapEngine,
    PaperJournalError,
    SwapIntent,
    SwapPolicy,
)


# Synthetic public keys only. They are not funded wallets or user addresses.
MINT_A = "So11111111111111111111111111111111111111112"
MINT_B = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOURCE = "11111111111111111111111111111111"
NOW_MS = 1_800_000_000_000
DAY_MS = 86_400_000


class PaperSwapEngineTests(unittest.TestCase):
    def setUp(self):
        self.policy = SwapPolicy(
            mode="PAPER",
            max_slippage_bps=50,
            max_price_impact_bps=Decimal("75"),
            max_quote_age_ms=15_000,
            allowed_source_wallets=frozenset({SOURCE}),
        )
        self.limits = PaperLimits(
            input_mint=MINT_A,
            max_input_per_trade_raw=1_000,
            max_daily_input_raw=1_500,
            max_network_fee_per_trade_lamports=1_000,
            max_daily_network_fee_lamports=1_500,
        )
        self.engine = self.make_engine()

    def make_engine(self, **overrides):
        values = dict(
            policy=self.policy,
            limits=self.limits,
            initial_token_balances={MINT_A: 5_000, MINT_B: 0},
            initial_sol_balance_lamports=10_000,
        )
        values.update(overrides)
        return PaperSwapEngine(**values)

    def intent(self, **overrides):
        values = dict(
            intent_id="paper-swap-001",
            network="mainnet-beta",
            input_mint=MINT_A,
            output_mint=MINT_B,
            input_amount_raw=600,
            minimum_output_raw=1_000,
            quote_timestamp_ms=NOW_MS - 1_000,
            slippage_bps=30,
            price_impact_bps=Decimal("25"),
        )
        values.update(overrides)
        return SwapIntent(**values)

    def simulate(self, engine=None, intent=None, **overrides):
        return (engine or self.engine).simulate(
            intent or self.intent(),
            actual_output_raw=1_200,
            network_fee_lamports=100,
            simulated_at_ms=NOW_MS,
            **overrides,
        )

    def test_successful_paper_fill_updates_synthetic_balances_and_fee(self):
        result = self.simulate()
        self.assertTrue(result.accepted)
        self.assertEqual(result.status, "FILLED")
        self.assertEqual(self.engine.token_balances[MINT_A], 4_400)
        self.assertEqual(self.engine.token_balances[MINT_B], 1_200)
        self.assertEqual(self.engine.sol_balance_lamports, 9_900)
        self.assertFalse(result.can_sign)
        self.assertFalse(result.can_submit)
        self.assertEqual(len(self.engine.journal), 1)

    def test_rejects_non_paper_mode_at_construction(self):
        policy = SwapPolicy(
            mode="AUTONOMOUS",
            max_slippage_bps=50,
            max_price_impact_bps=Decimal("75"),
        )
        with self.assertRaises(ValueError):
            self.make_engine(policy=policy)

    def test_per_trade_input_limit(self):
        result = self.simulate(intent=self.intent(input_amount_raw=1_001))
        self.assertFalse(result.accepted)
        self.assertIn("per-trade input limit", result.reason)
        self.assertEqual(self.engine.token_balances[MINT_A], 5_000)

    def test_input_mint_scope(self):
        result = self.simulate(intent=self.intent(input_mint=SOURCE))
        self.assertFalse(result.accepted)
        self.assertIn("configured scope", result.reason)

    def test_daily_input_limit_is_enforced(self):
        first = self.simulate()
        second = self.simulate(intent=self.intent(intent_id="paper-swap-002"))
        third = self.simulate(intent=self.intent(intent_id="paper-swap-003", input_amount_raw=400))
        self.assertTrue(first.accepted)
        self.assertTrue(second.accepted)
        self.assertFalse(third.accepted)
        self.assertIn("daily input spend limit", third.reason)

    def test_daily_input_limit_resets_on_next_utc_day(self):
        self.assertTrue(self.simulate().accepted)
        result = self.engine.simulate(
            self.intent(intent_id="paper-swap-next-day", quote_timestamp_ms=NOW_MS + DAY_MS - 1_000),
            actual_output_raw=1_200,
            network_fee_lamports=100,
            simulated_at_ms=NOW_MS + DAY_MS,
        )
        self.assertTrue(result.accepted)

    def test_per_trade_fee_limit(self):
        result = self.engine.simulate(
            self.intent(), actual_output_raw=1_200,
            network_fee_lamports=1_001, simulated_at_ms=NOW_MS,
        )
        self.assertFalse(result.accepted)
        self.assertIn("per-trade network fee", result.reason)

    def test_daily_network_fee_limit(self):
        first = self.engine.simulate(
            self.intent(), actual_output_raw=1_200,
            network_fee_lamports=800, simulated_at_ms=NOW_MS,
        )
        second = self.engine.simulate(
            self.intent(intent_id="paper-swap-002"), actual_output_raw=1_200,
            network_fee_lamports=800, simulated_at_ms=NOW_MS,
        )
        self.assertTrue(first.accepted)
        self.assertFalse(second.accepted)
        self.assertIn("daily network fee", second.reason)

    def test_insufficient_input_token_balance(self):
        engine = self.make_engine(initial_token_balances={MINT_A: 100, MINT_B: 0})
        result = self.simulate(engine=engine)
        self.assertFalse(result.accepted)
        self.assertIn("input-token balance", result.reason)

    def test_insufficient_sol_for_network_fee(self):
        engine = self.make_engine(initial_sol_balance_lamports=50)
        result = self.simulate(engine=engine)
        self.assertFalse(result.accepted)
        self.assertIn("SOL balance", result.reason)

    def test_output_below_minimum_rejects_without_state_changes(self):
        result = self.engine.simulate(
            self.intent(), actual_output_raw=999,
            network_fee_lamports=100, simulated_at_ms=NOW_MS,
        )
        self.assertFalse(result.accepted)
        self.assertIn("minimum output", result.reason)
        self.assertEqual(self.engine.token_balances[MINT_A], 5_000)
        self.assertEqual(self.engine.token_balances[MINT_B], 0)
        self.assertEqual(self.engine.sol_balance_lamports, 10_000)

    def test_invalid_simulated_amounts_rejected(self):
        for output, fee in ((True, 10), (0, 10), (1_200, -1), (1_200, True)):
            with self.subTest(output=output, fee=fee):
                engine = self.make_engine()
                result = engine.simulate(
                    self.intent(), actual_output_raw=output,
                    network_fee_lamports=fee, simulated_at_ms=NOW_MS,
                )
                self.assertFalse(result.accepted)
                self.assertEqual(engine.token_balances[MINT_A], 5_000)

    def test_stale_quote_rejected_by_policy(self):
        result = self.simulate(intent=self.intent(quote_timestamp_ms=NOW_MS - 15_001))
        self.assertFalse(result.accepted)
        self.assertIn("stale", result.reason)

    def test_exact_replay_is_idempotent(self):
        first = self.simulate()
        replay = self.simulate()
        self.assertTrue(first.accepted)
        self.assertTrue(replay.accepted)
        self.assertTrue(replay.duplicate)
        self.assertEqual(self.engine.token_balances[MINT_A], 4_400)
        self.assertEqual(self.engine.token_balances[MINT_B], 1_200)
        self.assertEqual(self.engine.sol_balance_lamports, 9_900)
        self.assertEqual(len(self.engine.journal), 1)

    def test_reused_intent_id_with_different_payload_is_rejected(self):
        self.assertTrue(self.simulate().accepted)
        conflict = self.simulate(intent=self.intent(input_amount_raw=700))
        self.assertFalse(conflict.accepted)
        self.assertIn("already used", conflict.reason)
        self.assertEqual(self.engine.token_balances[MINT_A], 4_400)
        self.assertEqual(self.engine.token_balances[MINT_B], 1_200)

    def test_copy_trade_source_event_is_deduplicated(self):
        first = self.simulate(intent=self.intent(
            copy_trade=True, source_wallet=SOURCE, source_signature="1111111111111111111111111111111111111111111111111111111111111111", source_timestamp_ms=NOW_MS - 1_000
        ))
        second = self.simulate(intent=self.intent(
            intent_id="paper-copy-002", copy_trade=True,
            source_wallet=SOURCE, source_signature="1111111111111111111111111111111111111111111111111111111111111111", source_timestamp_ms=NOW_MS - 1_000
        ))
        self.assertTrue(first.accepted)
        self.assertFalse(second.accepted)
        self.assertIn("already simulated", second.reason)

    def test_unlisted_copy_source_is_rejected(self):
        result = self.simulate(intent=self.intent(
            copy_trade=True,
            source_wallet=MINT_A,
            source_signature="2AFv15MNPuA84RmU66xw2uMzGipcVxNpzAffoacGVvjFue3CBmf633fAWuiP9cwL9C3z3CJiGgRSFjJfeEcA6QX",
            source_timestamp_ms=NOW_MS - 1_000,
        ))
        self.assertFalse(result.accepted)
        self.assertIn("not allowlisted", result.reason)

    def test_concurrent_replay_applies_exactly_one_fill(self):
        engine = self.make_engine()
        intent = self.intent()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(
                lambda _: engine.simulate(
                    intent, actual_output_raw=1_200,
                    network_fee_lamports=100, simulated_at_ms=NOW_MS,
                ),
                range(8),
            ))
        self.assertEqual(sum(1 for result in results if result.accepted), 8)
        self.assertEqual(sum(1 for result in results if result.duplicate), 7)
        self.assertEqual(engine.token_balances[MINT_A], 4_400)
        self.assertEqual(engine.token_balances[MINT_B], 1_200)
        self.assertEqual(engine.sol_balance_lamports, 9_900)
        self.assertEqual(len(engine.journal), 1)

    def test_limits_reject_invalid_values(self):
        with self.assertRaises(ValueError):
            PaperLimits(MINT_A, 1_000, 999, 1_000, 1_000)
        with self.assertRaises(ValueError):
            PaperLimits(MINT_A, True, 1_000, 1_000, 1_000)
        with self.assertRaises(ValueError):
            PaperLimits("bad-mint", 1_000, 1_000, 1_000, 1_000)

    def test_initial_balances_must_be_valid(self):
        with self.assertRaises(ValueError):
            self.make_engine(initial_token_balances={MINT_A: -1})
        with self.assertRaises(ValueError):
            self.make_engine(initial_token_balances={MINT_A: True})
        with self.assertRaises(ValueError):
            self.make_engine(initial_token_balances={"bad-mint": 10})

    def test_journal_is_immutable_snapshot(self):
        self.simulate()
        journal = self.engine.journal
        self.assertIsInstance(journal, tuple)
        with self.assertRaises(AttributeError):
            journal.append(journal[0])

    def test_kill_switch_blocks_new_simulations(self):
        self.engine.activate_kill_switch("operator requested stop")
        result = self.simulate(intent=self.intent(intent_id="paper-after-halt"))
        self.assertFalse(result.accepted)
        self.assertIn("kill switch active", result.reason)
        self.assertTrue(self.engine.kill_switch_active)
        self.assertEqual(self.engine.kill_switch_reason, "operator requested stop")
        self.assertEqual(self.engine.token_balances[MINT_A], 5_000)
        self.assertEqual(self.engine.token_balances[MINT_B], 0)

    def test_kill_switch_reason_must_be_present(self):
        with self.assertRaises(ValueError):
            self.engine.activate_kill_switch(" ")

    def test_failed_copy_trade_event_cannot_be_retried_with_new_intent_id(self):
        rejected = self.simulate(intent=self.intent(
            input_amount_raw=1_001,
            copy_trade=True,
            source_wallet=SOURCE,
            source_signature="1" * 64,
            source_timestamp_ms=NOW_MS - 1_000,
        ))
        retry = self.simulate(intent=self.intent(
            intent_id="paper-copy-retry",
            copy_trade=True,
            source_wallet=SOURCE,
            source_signature="1" * 64,
            source_timestamp_ms=NOW_MS - 1_000,
        ))
        self.assertFalse(rejected.accepted)
        self.assertFalse(retry.accepted)
        self.assertIn("already simulated", retry.reason)
        self.assertEqual(self.engine.token_balances[MINT_A], 5_000)

    def test_sqlcipher_paper_journal_survives_restart_and_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "local-paper-journal-test-passphrase"
            first = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            intent = self.intent(intent_id="persistent-paper-001")
            result = first.simulate(
                intent, actual_output_raw=1_200,
                network_fee_lamports=100, simulated_at_ms=NOW_MS,
            )
            self.assertTrue(result.accepted)
            self.assertTrue(first.persistent_journal_enabled)

            reopened = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            self.assertEqual(reopened.token_balances[MINT_A], 4_400)
            self.assertEqual(reopened.token_balances[MINT_B], 1_200)
            self.assertEqual(reopened.sol_balance_lamports, 9_900)
            self.assertEqual(len(reopened.journal), 1)
            replay = reopened.simulate(
                intent, actual_output_raw=1_200,
                network_fee_lamports=100, simulated_at_ms=NOW_MS,
            )
            self.assertTrue(replay.accepted)
            self.assertTrue(replay.duplicate)
            self.assertEqual(reopened.token_balances[MINT_A], 4_400)
            self.assertEqual(len(reopened.journal), 1)

    def test_sqlcipher_journal_file_and_wal_do_not_expose_plaintext(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            engine = self.make_engine(
                journal_path=path,
                journal_passphrase="another-local-paper-journal-passphrase",
            )
            engine.simulate(
                self.intent(intent_id="plaintext-sentinel-paper-intent"),
                actual_output_raw=1_200,
                network_fee_lamports=100,
                simulated_at_ms=NOW_MS,
            )
            self.assertNotEqual(path.read_bytes()[:16], b"SQLite format 3\x00")
            for candidate in (path, Path(str(path) + "-wal")):
                if candidate.exists():
                    self.assertNotIn(b"plaintext-sentinel-paper-intent", candidate.read_bytes())

    def test_sqlcipher_wrong_passphrase_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            self.make_engine(
                journal_path=path,
                journal_passphrase="correct-local-paper-journal-passphrase",
            )
            with self.assertRaises(PaperJournalError):
                self.make_engine(
                    journal_path=path,
                    journal_passphrase="incorrect-local-paper-journal-passphrase",
                )

    def test_sqlcipher_configuration_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "config-bound-paper-journal-passphrase"
            self.make_engine(journal_path=path, journal_passphrase=passphrase)
            changed_limits = PaperLimits(
                input_mint=MINT_A,
                max_input_per_trade_raw=900,
                max_daily_input_raw=1_500,
                max_network_fee_per_trade_lamports=1_000,
                max_daily_network_fee_lamports=1_500,
            )
            with self.assertRaises(PaperJournalError):
                self.make_engine(
                    journal_path=path,
                    journal_passphrase=passphrase,
                    limits=changed_limits,
                )

    def test_kill_switch_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "persistent-paper-kill-switch-passphrase"
            engine = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            engine.activate_kill_switch("persisted operator stop")
            reopened = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            self.assertTrue(reopened.kill_switch_active)
            self.assertEqual(reopened.kill_switch_reason, "persisted operator stop")
            result = reopened.simulate(
                self.intent(intent_id="after-persistent-kill-switch"),
                actual_output_raw=1_200,
                network_fee_lamports=100,
                simulated_at_ms=NOW_MS,
            )
            self.assertFalse(result.accepted)
            self.assertIn("kill switch active", result.reason)

    def test_copy_source_deduplication_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "persistent-paper-source-event-passphrase"
            first = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            source_signature = "1" * 64
            rejected = first.simulate(
                self.intent(
                    intent_id="source-event-first",
                    input_amount_raw=1_001,
                    copy_trade=True,
                    source_wallet=SOURCE,
                    source_signature=source_signature,
                    source_timestamp_ms=NOW_MS - 1_000,
                ),
                actual_output_raw=1_200,
                network_fee_lamports=100,
                simulated_at_ms=NOW_MS,
            )
            self.assertFalse(rejected.accepted)

            reopened = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            retry = reopened.simulate(
                self.intent(
                    intent_id="source-event-second",
                    copy_trade=True,
                    source_wallet=SOURCE,
                    source_signature=source_signature,
                    source_timestamp_ms=NOW_MS - 1_000,
                ),
                actual_output_raw=1_200,
                network_fee_lamports=100,
                simulated_at_ms=NOW_MS,
            )
            self.assertFalse(retry.accepted)
            self.assertIn("already simulated", retry.reason)

    def test_rejected_intent_is_idempotent_across_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "persistent-paper-rejected-intent-passphrase"
            intent = self.intent(intent_id="persistent-rejected-intent", minimum_output_raw=2_000)
            first = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            result = first.simulate(
                intent, actual_output_raw=1_200,
                network_fee_lamports=100, simulated_at_ms=NOW_MS,
            )
            self.assertFalse(result.accepted)

            reopened = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            replay = reopened.simulate(
                intent, actual_output_raw=1_200,
                network_fee_lamports=100, simulated_at_ms=NOW_MS,
            )
            self.assertFalse(replay.accepted)
            self.assertTrue(replay.duplicate)
            self.assertEqual(len(reopened.journal), 1)

    def test_stale_second_process_fails_closed_without_memory_fill(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "persistent-paper-concurrency-passphrase"
            first = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            second = self.make_engine(journal_path=path, journal_passphrase=passphrase)

            first.simulate(
                self.intent(intent_id="writer-one"),
                actual_output_raw=1_200,
                network_fee_lamports=100,
                simulated_at_ms=NOW_MS,
            )
            with self.assertRaises(PaperJournalError):
                second.simulate(
                    self.intent(intent_id="writer-two"),
                    actual_output_raw=1_200,
                    network_fee_lamports=100,
                    simulated_at_ms=NOW_MS,
                )
            self.assertTrue(second.kill_switch_active)
            self.assertEqual(second.token_balances[MINT_A], 5_000)
            self.assertEqual(second.token_balances[MINT_B], 0)

    def test_journal_passphrase_is_required_as_a_pair_with_path(self):
        with self.assertRaises(ValueError):
            self.make_engine(journal_path="paper.sqlite3")
        with self.assertRaises(ValueError):
            self.make_engine(journal_passphrase="some-long-passphrase-without-a-path")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                self.make_engine(
                    journal_path=Path(directory) / "paper.sqlite3",
                    journal_passphrase="too-short",
                )

    def test_daily_caps_restore_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "persistent-daily-caps-test-passphrase"
            first = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            first_result = first.simulate(
                self.intent(intent_id="daily-persist-001"),
                actual_output_raw=1_200,
                network_fee_lamports=800,
                simulated_at_ms=NOW_MS,
            )
            self.assertTrue(first_result.accepted)

            reopened = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            second_result = reopened.simulate(
                self.intent(intent_id="daily-persist-002"),
                actual_output_raw=1_200,
                network_fee_lamports=800,
                simulated_at_ms=NOW_MS,
            )
            self.assertFalse(second_result.accepted)
            self.assertIn("daily network fee limit", second_result.reason)
            self.assertEqual(reopened.token_balances[MINT_A], 4_400)

    def test_sqlcipher_passphrase_and_intent_text_are_not_plaintext(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            passphrase = "secret-paper-journal-test-passphrase"
            marker = "paper-db-plaintext-marker-7f83c9"
            engine = self.make_engine(journal_path=path, journal_passphrase=passphrase)
            engine.simulate(
                self.intent(intent_id=marker),
                actual_output_raw=1_200,
                network_fee_lamports=100,
                simulated_at_ms=NOW_MS,
            )
            encrypted_bytes = path.read_bytes()
            self.assertNotIn(passphrase.encode("utf-8"), encrypted_bytes)
            self.assertNotIn(marker.encode("utf-8"), encrypted_bytes)

    def test_plaintext_sqlite_file_is_refused(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plaintext.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute("CREATE TABLE marker (value TEXT)")
            connection.commit()
            connection.close()
            with self.assertRaises(PaperJournalError):
                self.make_engine(
                    journal_path=path,
                    journal_passphrase="refuse-plaintext-journal-passphrase",
                )

    def test_database_file_has_private_posix_permissions(self):
        import os
        import stat
        if os.name != "posix":
            self.skipTest("POSIX permission check")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper-journal.sqlite3"
            self.make_engine(
                journal_path=path,
                journal_passphrase="private-file-mode-paper-journal-passphrase",
            )
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
