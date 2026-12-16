import importlib.util
import json
import os
import sqlite3
import unittest
from unittest import mock
import tempfile
from pathlib import Path

TEST_DB_PASSPHRASE = "unit-test-only-passphrase-never-use-in-production"
SERVER_PATH = Path(__file__).with_name("server.py")
SPEC = importlib.util.spec_from_file_location("izi_gmgn_server", SERVER_PATH)
SERVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SERVER)


class GMGNScreenerTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_800_000_000

    def trade(self, wallet, side, amount, timestamp, symbol="ALPHA", address="token-a"):
        return {
            "wallet": wallet,
            "wallet_name": "",
            "twitter": "",
            "tags": ["smart_degen"],
            "token_address": address,
            "symbol": symbol,
            "token_name": symbol,
            "token_created_at": None,
            "side": side,
            "amount_usd": amount,
            "price_usd": None,
            "timestamp": timestamp,
            "is_open_or_close": 0,
            "position_action": "OPEN_OR_ADD",
            "tx_hash": "",
            "category": "smartdegen",
        }

    def test_net_flow_is_buys_minus_sells(self):
        trades = [
            self.trade("w1", "buy", 120, self.now - 100),
            self.trade("w2", "buy", 50, self.now - 50),
            self.trade("w3", "buy", 30, self.now - 20),
            self.trade("w4", "sell", 25, self.now - 10),
            self.trade("old", "buy", 500, self.now - 7200),
        ]
        result = SERVER.aggregate_tokens(trades, self.now, 3600)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["buy_usd"], 200.0)
        self.assertEqual(result[0]["sell_usd"], 25.0)
        self.assertEqual(result[0]["net_flow_usd"], 175.0)
        self.assertEqual(result[0]["wallet_count"], 4)
        self.assertEqual(result[0]["buyer_count"], 3)
        self.assertEqual(result[0]["seller_count"], 1)
        self.assertAlmostEqual(result[0]["buy_pressure_pct"], 88.89, places=2)
        self.assertTrue(result[0]["flow_accumulation_candidate"])

    def test_accumulation_candidate_requires_three_distinct_buyers(self):
        trades = [
            self.trade("w1", "buy", 100, self.now - 100),
            self.trade("w2", "buy", 80, self.now - 80),
            self.trade("w3", "sell", 10, self.now - 60),
        ]
        result = SERVER.aggregate_tokens(trades, self.now, 3600)[0]
        self.assertEqual(result["buyer_count"], 2)
        self.assertFalse(result["flow_accumulation_candidate"])

    def test_cluster_requires_three_distinct_wallets_same_side(self):
        trades = [
            self.trade("w1", "buy", 10, self.now - 100),
            self.trade("w2", "buy", 20, self.now - 80),
            self.trade("w3", "buy", 30, self.now - 60),
            self.trade("w1", "buy", 40, self.now - 30),
        ]
        signals = SERVER.cluster_signals(trades, self.now)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0]["wallet_count"], 3)
        self.assertEqual(signals[0]["strength"], "STRONG")

    def test_two_wallets_do_not_form_strong_cluster(self):
        trades = [
            self.trade("w1", "buy", 10, self.now - 100),
            self.trade("w2", "buy", 20, self.now - 80),
        ]
        self.assertEqual(SERVER.cluster_signals(trades, self.now), [])

    def test_cluster_does_not_mix_buy_and_sell(self):
        trades = [
            self.trade("w1", "buy", 10, self.now - 100),
            self.trade("w2", "buy", 20, self.now - 80),
            self.trade("w3", "sell", 30, self.now - 60),
            self.trade("w4", "sell", 40, self.now - 50),
        ]
        self.assertEqual(SERVER.cluster_signals(trades, self.now), [])

    def test_cluster_sort_handles_missing_usd_volume(self):
        trades = [
            self.trade("a1", "buy", None, self.now - 120, address="token-a"),
            self.trade("a2", "buy", None, self.now - 100, address="token-a"),
            self.trade("a3", "buy", None, self.now - 80, address="token-a"),
            self.trade("b1", "buy", 10, self.now - 120, address="token-b"),
            self.trade("b2", "buy", 20, self.now - 100, address="token-b"),
            self.trade("b3", "buy", 30, self.now - 80, address="token-b"),
        ]
        signals = SERVER.cluster_signals(trades, self.now)
        self.assertEqual(len(signals), 2)
        self.assertEqual(signals[0]["address"], "token-b")
        self.assertEqual(signals[0]["volume_usd"], 60.0)
        self.assertIsNone(signals[1]["volume_usd"])

    def test_normalise_trade_reads_smartmoney_wallet_and_token_fields(self):
        payload = {
            "maker": "wallet123",
            "side": "buy",
            "base_address": "token123",
            "amount_usd": "19.5",
            "timestamp": self.now,
            "is_open_or_close": 0,
            "maker_info": {"name": "Trader", "tags": ["smart_degen"]},
            "base_token": {"symbol": "TEST", "token_create_time": self.now - 500},
        }
        result = SERVER.normalise_trade(payload, "smartdegen")
        self.assertEqual(result["wallet"], "wallet123")
        self.assertEqual(result["token_address"], "token123")
        self.assertEqual(result["symbol"], "TEST")
        self.assertEqual(result["amount_usd"], 19.5)
        self.assertEqual(result["tags"], ["smart_degen"])

    def test_missing_amount_is_not_fabricated(self):
        trade = self.trade("w1", "buy", None, self.now - 20)
        result = SERVER.aggregate_tokens([trade], self.now, 3600)
        self.assertIsNone(result[0]["buy_usd"])
        self.assertIsNone(result[0]["net_flow_usd"])
        self.assertEqual(result[0]["unpriced_trade_count"], 1)

    def test_non_finite_provider_numbers_are_rejected(self):
        self.assertIsNone(SERVER.dec("NaN"))
        self.assertIsNone(SERVER.dec("Infinity"))
        self.assertIsNone(SERVER.number("1e10000"))
        self.assertIsNone(SERVER.side_flow_usd([{"amount_usd": "1e10000"}]))

    def test_provider_json_rejects_nonstandard_and_overflowing_numbers(self):
        with self.assertRaises(ValueError):
            json.loads('{"value":NaN}', parse_constant=SERVER.reject_nonstandard_json_constant)
        with self.assertRaises(ValueError):
            json.loads('{"value":Infinity}', parse_constant=SERVER.reject_nonstandard_json_constant)
        with self.assertRaises(ValueError):
            json.loads('{"value":1e10000}', parse_float=SERVER.parse_finite_json_float)
        self.assertEqual(
            json.loads('{"value":1.25}', parse_float=SERVER.parse_finite_json_float)["value"],
            1.25,
        )

    def test_analysis_outputs_never_emit_infinite_float_values(self):
        from gmgn_analysis import daily_realized_pnl, normalise_token_dossier, parse_created_tokens
        pnl = daily_realized_pnl([{
            "event_type": "sell", "timestamp": self.now, "token_address": "token-a",
            "cost_usd": "1e10000", "buy_cost_usd": "0", "gas_usd": "1e10000",
        }])
        self.assertIsNone(pnl["days"][0]["gross_realized_pnl_usd"])
        self.assertEqual(pnl["days"][0]["coverage"], "INCOMPLETE_NUMERIC_RANGE")
        dossier = normalise_token_dossier(
            {"price": {"price": "1e10000"}, "circulating_supply": "1e10000"},
            {}, {}, {"list": []}
        )
        self.assertIsNone(dossier["market_cap_usd"])
        self.assertIsNone(dossier["price_usd"])
        creator = parse_created_tokens({"tokens": [{
            "token_address": "t1", "market_cap": "1e10000", "token_ath_mc": "1e10000"
        }]})
        self.assertIsNone(creator["tokens"][0]["market_cap_usd"])
        json.dumps({"pnl": pnl, "dossier": dossier, "creator": creator}, allow_nan=False)

    def test_chain_specific_address_validation_accepts_wallet_and_token_formats(self):
        from gmgn_analysis import validate_chain_address
        sol_wallet = "11111111111111111111111111111111"
        evm_address = "0x" + "a1" * 20
        self.assertEqual(validate_chain_address("sol", sol_wallet), sol_wallet)
        for chain in ("eth", "base", "bsc"):
            self.assertEqual(validate_chain_address(chain, evm_address), evm_address)

    def test_chain_specific_address_validation_rejects_flags_and_mismatched_addresses(self):
        from gmgn_analysis import validate_chain_address
        invalid_values = ("--wallet", "not-an-address", "0x" + "z" * 40, "0" * 44)
        for value in invalid_values:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_chain_address("sol", value)
        with self.assertRaises(ValueError):
            validate_chain_address("eth", "11111111111111111111111111111111")

    def test_cli_commands_reject_untrusted_address_values(self):
        from gmgn_analysis import activity_command, created_tokens_command
        with self.assertRaises(ValueError):
            activity_command("sol", "--wallet")
        with self.assertRaises(ValueError):
            activity_command("sol", "11111111111111111111111111111111", "--help")
        with self.assertRaises(ValueError):
            created_tokens_command("sol", "--raw")

    def test_activity_command_rejects_option_like_or_controlled_cursor_values(self):
        from gmgn_analysis import activity_command
        wallet = "11111111111111111111111111111111"
        for cursor in ("--help", "cursor with spaces", "cursor" + chr(10) + "header"):
            with self.subTest(cursor=cursor):
                with self.assertRaises(ValueError):
                    activity_command("sol", wallet, cursor)

    def test_local_api_request_guard_blocks_cross_origin_and_dns_rebinding(self):
        port = 8787
        same_origin = {
            "Host": "127.0.0.1:8787",
            "Origin": "http://127.0.0.1:8787",
            "Sec-Fetch-Site": "same-origin",
        }
        self.assertTrue(SERVER.allow_local_api_request(same_origin, port, require_origin=True))
        cross_origin = {**same_origin, "Origin": "http://attacker.example"}
        self.assertFalse(SERVER.allow_local_api_request(cross_origin, port, require_origin=True))
        cross_site = {**same_origin, "Sec-Fetch-Site": "cross-site"}
        self.assertFalse(SERVER.allow_local_api_request(cross_site, port))
        rebinding = {**same_origin, "Host": "attacker.example:8787", "Origin": "http://attacker.example:8787"}
        self.assertFalse(SERVER.allow_local_api_request(rebinding, port))
        wrong_port = {**same_origin, "Host": "127.0.0.1:8788"}
        self.assertFalse(SERVER.allow_local_api_request(wrong_port, port))
        self.assertFalse(SERVER.allow_local_api_request(
            {"Host": "127.0.0.1:8787", "Sec-Fetch-Site": "same-origin"},
            port, require_origin=True
        ))

    def test_local_server_refuses_public_bind_addresses(self):
        self.assertEqual(SERVER.validate_loopback_bind_host("127.0.0.1"), "127.0.0.1")
        for host in ("0.0.0.0", "192.168.1.10", "localhost"):
            with self.subTest(host=host):
                with self.assertRaises(ValueError):
                    SERVER.validate_loopback_bind_host(host)

    def test_live_route_validation_happens_before_cli_configuration_check(self):
        with self.assertRaises(ValueError):
            SERVER.sync_wallet_activity_page("sol", "--version")
        with self.assertRaises(ValueError):
            SERVER.inspect_token_base("sol", "--raw")
        with self.assertRaises(ValueError):
            SERVER.inspect_token_holders("sol", "not-a-solana-address")

    def test_query_only_environment_removes_signing_key_variables(self):
        filtered = SERVER.query_only_environment({
            "PATH": "/usr/bin",
            "GMGN_API_KEY": "api-key-placeholder",
            "GMGN_API_SECRET": "api-secret-placeholder",
            "GMGN_AUTH_KEY": "auth-key-placeholder",
            "GMGN_AUTH_TOKEN": "auth-token-placeholder",
            "GMGN_ACCESS_TOKEN": "access-token-placeholder",
            "GMGN_PRIVATE_KEY": "private-key-placeholder",
            "GMGN_PRIVATE_KEY_PATH": "/tmp/private-key-placeholder",
        })
        self.assertEqual(filtered["PATH"], "/usr/bin")
        for secret_name in (
            "GMGN_API_KEY", "GMGN_API_SECRET", "GMGN_AUTH_KEY", "GMGN_AUTH_TOKEN",
            "GMGN_ACCESS_TOKEN", "GMGN_PRIVATE_KEY", "GMGN_PRIVATE_KEY_PATH",
        ):
            self.assertNotIn(secret_name, filtered)

    def test_summary_uses_selected_flow_window(self):
        trades = [
            self.trade("w1", "buy", 120, self.now - 100),
            self.trade("w2", "sell", 25, self.now - 10),
            self.trade("old", "buy", 500, self.now - 7200),
        ]
        result = SERVER.summarise_window(trades, self.now, 3600)
        self.assertEqual(result["wallets_observed"], 2)
        self.assertEqual(result["trades_observed"], 2)
        self.assertEqual(result["buy_volume_usd"], 120.0)
        self.assertEqual(result["sell_volume_usd"], 25.0)
        self.assertEqual(result["net_flow_usd"], 95.0)

    def test_wallet_quality_score_is_transparent_and_covered(self):
        profile = {
            "pnl": 0.5,
            "winrate": 0.6,
            "realized_profit": 100,
            "buy_count": 15,
            "sell_count": 15,
        }
        created_at = int(SERVER.time.time()) - 200 * 86400
        result = SERVER.wallet_quality(profile, 20, created_at)
        self.assertEqual(result["grade"], "A")
        self.assertEqual(result["coverage_pct"], 100.0)
        self.assertEqual(result["score"], 82.5)
        self.assertIn("not GMGN score", result["method"])

    def test_wallet_quality_withholds_score_when_data_coverage_is_low(self):
        result = SERVER.wallet_quality({"realized_profit": 10}, 0, None)
        self.assertIsNone(result["score"])
        self.assertEqual(result["grade"], "INSUFFICIENT")
        self.assertEqual(result["coverage_pct"], 25.0)

    def test_local_daily_budget_blocks_second_full_refresh(self):
        original_path = SERVER.QUOTA_STATE_PATH
        original_limit = SERVER.DAILY_BUDGET_UNITS
        with tempfile.TemporaryDirectory() as directory:
            SERVER.QUOTA_STATE_PATH = Path(directory) / "quota.json"
            SERVER.DAILY_BUDGET_UNITS = 4
            try:
                first = SERVER.reserve_daily_budget(4)
                self.assertEqual(first["used_units"], 4)
                self.assertEqual(first["remaining_units"], 0)
                with self.assertRaises(SERVER.GMGNError) as raised:
                    SERVER.reserve_daily_budget(4)
                self.assertEqual(raised.exception.code, "GMGN_LOCAL_DAILY_BUDGET")
            finally:
                SERVER.QUOTA_STATE_PATH = original_path
                SERVER.DAILY_BUDGET_UNITS = original_limit

    def test_smartdegen_category_requires_explicit_tag(self):
        original = SERVER.cli_json
        SERVER.cli_json = lambda args: {
            "list": [
                {
                    "maker": "11111111111111111111111111111111",
                    "side": "buy",
                    "base_address": "So11111111111111111111111111111111111111112",
                    "amount_usd": "10",
                    "timestamp": self.now,
                    "maker_info": {"tags": ["smart_degen"]},
                    "base_token": {"symbol": "SMART"},
                },
                {
                    "maker": "11111111111111111111111111111111",
                    "side": "buy",
                    "base_address": "So11111111111111111111111111111111111111112",
                    "amount_usd": "20",
                    "timestamp": self.now,
                    "maker_info": {"tags": ["whale"]},
                    "base_token": {"symbol": "WHALE"},
                },
                {
                    "maker": "11111111111111111111111111111111",
                    "side": "buy",
                    "base_address": "So11111111111111111111111111111111111111112",
                    "amount_usd": "30",
                    "timestamp": self.now,
                    "maker_info": {"tags": []},
                    "base_token": {"symbol": "UNVERIFIED"},
                },
            ]
        }
        try:
            result = SERVER.smartmoney_trades("sol", "smartdegen", limit=10)
        finally:
            SERVER.cli_json = original
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["wallet"], "11111111111111111111111111111111")



    def test_wallet_stats_single_object_does_not_parse_common_as_wallet(self):
        payload = {"realized_profit": "3", "winrate": "0.6", "pnl": "0.1",
                   "common": {"name": "Wallet"}}
        result = SERVER.normalise_wallet_stats(payload, ["wallet-a"])
        self.assertEqual(list(result), ["wallet-a"])
        self.assertEqual(result["wallet-a"]["common"]["name"], "Wallet")

    def test_wallet_stats_batch_list_maps_by_order(self):
        result = SERVER.normalise_wallet_stats(
            [{"realized_profit": "3"}, {"realized_profit": "-1"}], ["wallet-a", "wallet-b"])
        self.assertEqual(result["wallet-a"]["realized_profit"], "3")
        self.assertEqual(result["wallet-b"]["realized_profit"], "-1")

    def test_stats_command_keeps_period_flag(self):
        wallet = "11111111111111111111111111111111"
        self.assertEqual(SERVER.wallet_stats_command("sol", [wallet], "7d"),
            ["portfolio", "stats", "--chain", "sol", "--wallet", wallet, "--period", "7d", "--raw"])

    def test_wallet_stats_command_rejects_flags_and_batches_over_40(self):
        with self.assertRaises(ValueError):
            SERVER.wallet_stats_command("sol", ["--wallet"], "7d")
        wallets = ["11111111111111111111111111111111"] * 41
        with self.assertRaises(ValueError):
            SERVER.wallet_stats_command("sol", wallets, "7d")

    def test_accumulation_requires_opening_buy_wallets_and_complete_usd(self):
        trades = [self.trade("a", "buy", 100, self.now - 10),
                  self.trade("b", "buy", 80, self.now - 20),
                  self.trade("c", "buy", 50, self.now - 30)]
        self.assertTrue(SERVER.aggregate_tokens(trades, self.now, 3600)[0]["flow_accumulation_candidate"])
        trades[2]["position_action"] = None
        self.assertFalse(SERVER.aggregate_tokens(trades, self.now, 3600)[0]["flow_accumulation_candidate"])
        trades[2]["position_action"] = "OPEN_OR_ADD"
        trades[2]["amount_usd"] = None
        self.assertFalse(SERVER.aggregate_tokens(trades, self.now, 3600)[0]["flow_accumulation_candidate"])

    def test_wallet_common_created_at_is_labeled_first_funded(self):
        trade = self.trade("w1", "buy", 10, self.now - 10)
        wallet = SERVER.build_wallets([trade], {
            "w1": {"realized_profit": 10, "common": {"created_at": self.now - 1000}}
        }, "30d")[0]
        self.assertEqual(wallet["wallet_first_funded_at"], self.now - 1000)
        self.assertEqual(wallet["stats_period"], "30d")
        self.assertNotIn("wallet_created_at", wallet)

    def test_observation_database_is_encrypted_and_wrong_key_is_rejected(self):
        from observation_store import ObservationStore, ObservationStoreError
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "encrypted-observations.sqlite3"
            store = ObservationStore(database, passphrase=TEST_DB_PASSPHRASE)
            connection = store._connect()
            try:
                connection.execute(
                    "INSERT INTO refresh_runs "
                    "(chain, category, period, flow_window, observed_at, trade_records_returned, "
                    "wallet_profiles_enriched, coverage_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ("sol", "smartdegen", "7d", "1h", 100, 1, 1, '{"coverage":"test-private-value"}'),
                )
                connection.commit()
            finally:
                connection.close()
            raw_bytes = database.read_bytes()
            self.assertNotEqual(raw_bytes[:16], b"SQLite format 3\x00")
            self.assertNotIn(b"test-private-value", raw_bytes)
            with self.assertRaises(ObservationStoreError):
                ObservationStore(database, passphrase="incorrect-test-passphrase-do-not-use")
            reopened = ObservationStore(database, passphrase=TEST_DB_PASSPHRASE)
            self.assertEqual(reopened.summary("sol")["refresh_runs"], 1)

    def test_plaintext_sqlite_database_is_migrated_without_losing_rows(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "legacy-observations.sqlite3"
            legacy = sqlite3.connect(database)
            legacy.execute("PRAGMA journal_mode=WAL")
            legacy.execute("CREATE TABLE private_legacy_rows (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
            legacy.execute("INSERT INTO private_legacy_rows(value) VALUES (?)", ("historical-wallet-record",))
            legacy.commit()
            legacy.close()

            ObservationStore(database, passphrase=TEST_DB_PASSPHRASE)
            self.assertNotEqual(database.read_bytes()[:16], b"SQLite format 3\x00")
            encrypted = ObservationStore(database, passphrase=TEST_DB_PASSPHRASE)
            connection = encrypted._connect()
            try:
                row = connection.execute(
                    "SELECT value FROM private_legacy_rows WHERE id = 1"
                ).fetchone()
            finally:
                connection.close()
            self.assertEqual(row["value"], "historical-wallet-record")
            # SQLCipher WAL pages are encrypted too; the WAL may be recreated
            # when the encrypted store reopens. Verify no legacy plaintext data
            # remains in the WAL rather than incorrectly requiring no WAL file.
            wal_path = Path(str(database) + "-wal")
            if wal_path.exists():
                self.assertNotIn(b"historical-wallet-record", wal_path.read_bytes())

    def test_database_startup_refuses_non_interactive_passphrase_input(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "non-interactive.sqlite3"
            fake_stdin = mock.Mock()
            fake_stdin.isatty.return_value = False
            with mock.patch.object(SERVER.sys, "stdin", fake_stdin):
                with mock.patch.object(SERVER.getpass, "getpass") as prompt:
                    with self.assertRaisesRegex(RuntimeError, "interactive terminal"):
                        SERVER._database_passphrase(str(database))
                    prompt.assert_not_called()
            self.assertFalse(database.exists())

    def test_database_startup_creates_new_passphrase_only_after_hidden_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "new-encrypted.sqlite3"
            fake_stdin = mock.Mock()
            fake_stdin.isatty.return_value = True
            with mock.patch.object(SERVER.sys, "stdin", fake_stdin):
                with mock.patch.object(
                    SERVER.getpass, "getpass",
                    side_effect=[TEST_DB_PASSPHRASE, TEST_DB_PASSPHRASE],
                ) as prompt:
                    result = SERVER._database_passphrase(str(database))
            self.assertEqual(result, TEST_DB_PASSPHRASE)
            self.assertEqual(prompt.call_count, 2)
            self.assertFalse(database.exists())

    def test_database_startup_prompts_once_for_existing_encrypted_database(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "existing-encrypted.sqlite3"
            ObservationStore(database, passphrase=TEST_DB_PASSPHRASE)
            fake_stdin = mock.Mock()
            fake_stdin.isatty.return_value = True
            with mock.patch.object(SERVER.sys, "stdin", fake_stdin):
                with mock.patch.object(
                    SERVER.getpass, "getpass", return_value=TEST_DB_PASSPHRASE
                ) as prompt:
                    result = SERVER._database_passphrase(str(database))
            self.assertEqual(result, TEST_DB_PASSPHRASE)
            prompt.assert_called_once()

    def test_database_startup_mismatched_confirmation_does_not_create_database(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "mismatch.sqlite3"
            fake_stdin = mock.Mock()
            fake_stdin.isatty.return_value = True
            with mock.patch.object(SERVER.sys, "stdin", fake_stdin):
                with mock.patch.object(
                    SERVER.getpass, "getpass",
                    side_effect=[TEST_DB_PASSPHRASE, "different-passphrase-value"],
                ):
                    with self.assertRaisesRegex(RuntimeError, "do not match"):
                        SERVER._database_passphrase(str(database))
            self.assertFalse(database.exists())

    def test_short_database_passphrase_is_rejected_before_file_creation(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "must-not-exist.sqlite3"
            with self.assertRaises(ValueError):
                ObservationStore(database, passphrase="too-short")
            self.assertFalse(database.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX file permission check")
    def test_observation_database_file_is_owner_only(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "private-wallet-history.sqlite3"
            store = ObservationStore(database, passphrase=TEST_DB_PASSPHRASE)
            self.assertEqual(database.stat().st_mode & 0o777, 0o600)
            connection = store._connect()
            try:
                connection.execute(
                    "INSERT INTO refresh_runs "
                    "(chain, category, period, flow_window, observed_at, trade_records_returned, "
                    "wallet_profiles_enriched, coverage_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ("sol", "smartdegen", "7d", "1h", 1, 0, 0, "{}"),
                )
            finally:
                connection.close()
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(database) + suffix)
                if sidecar.exists():
                    self.assertEqual(sidecar.stat().st_mode & 0o777, 0o600)

    def test_sqlite_store_deduplicates_trade_and_records_snapshots(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "izi.sqlite3", passphrase=TEST_DB_PASSPHRASE)
            trade = self.trade("wallet-a", "buy", 100, self.now - 60)
            trade["tx_hash"] = "tx-1"
            wallet = {"address": "wallet-a", "stats_period": "7d", "quality_score": 80,
                      "quality_grade": "A", "quality_coverage_pct": 100,
                      "realized_profit_usd": 10, "observed_buys": 1, "observed_sells": 0}
            token = {"address": "token-a", "symbol": "ALPHA", "buy_usd": 100, "sell_usd": 0,
                     "net_flow_usd": 100, "buyer_count": 1, "seller_count": 0,
                     "buy_pressure_pct": 100, "buy_count": 1, "sell_count": 0,
                     "flow_accumulation_candidate": False}
            store.record_snapshot("sol", "smartdegen", "7d", "1h", self.now, [trade], [wallet], [token])
            store.record_snapshot("sol", "smartdegen", "7d", "1h", self.now + 1, [trade], [wallet], [token])
            summary = store.summary("sol")
            self.assertEqual(summary["trade_observations"], 1)
            self.assertEqual(summary["refresh_runs"], 2)
            self.assertEqual(len(store.wallet_history("sol", "WALLET-A")), 2)
            self.assertEqual(len(store.token_history("sol", "TOKEN-A")), 2)

    def test_historical_accumulation_requires_three_open_position_wallets(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "izi.sqlite3", passphrase=TEST_DB_PASSPHRASE)
            trades = [self.trade("a", "buy", 100, self.now - 120),
                      self.trade("b", "buy", 80, self.now - 90),
                      self.trade("c", "buy", 60, self.now - 60)]
            store.record_snapshot("sol", "smartdegen", "7d", "1h", self.now, trades, [], [])
            signals = store.accumulation_candidates("sol", "smartdegen", now=self.now)
            self.assertEqual(len(signals), 1)
            self.assertEqual(signals[0]["opening_buyer_count"], 3)


    def test_activity_command_builds_bounded_page_and_cursor(self):
        from gmgn_analysis import activity_command
        self.assertEqual(
            activity_command("sol", "11111111111111111111111111111111", "cursor-2", 999),
            ["portfolio", "activity", "--chain", "sol", "--wallet", "11111111111111111111111111111111",
             "--limit", "100", "--raw", "--cursor", "cursor-2"],
        )

    def test_activity_page_reads_activities_envelope_and_transfer_types(self):
        from gmgn_analysis import parse_activity_page
        payload = {"data": {"activities": [
            {"event_type": "sell", "tx_hash": "tx-1", "timestamp": self.now,
             "token": {"address": "token-a", "symbol": "ALPHA"},
             "cost_usd": "160", "buy_cost_usd": "110", "gas_usd": "1"},
            {"type": "transferIn", "tx_hash": "tx-2", "timestamp": self.now - 10,
             "token": {"address": "token-a", "symbol": "ALPHA"}, "cost_usd": "999"},
            {"event_type": "buy", "timestamp": None, "token": {"address": "token-a"}},
            "malformed",
        ], "next": "cursor-next"}}
        result = parse_activity_page(payload, "sol", "wallet-a")
        self.assertEqual(len(result["events"]), 2)
        self.assertEqual(result["events"][0]["event_type"], "sell")
        self.assertEqual(result["events"][1]["event_type"], "transfer_in")
        self.assertEqual(result["next_cursor"], "cursor-next")
        self.assertEqual(result["rows_rejected"], 2)

    def test_activity_daily_pnl_uses_sell_cost_basis_and_excludes_transfers(self):
        from gmgn_analysis import daily_realized_pnl
        events = [
            {"event_type": "buy", "timestamp": self.now - 100, "cost_usd": "100"},
            {"event_type": "sell", "timestamp": self.now, "cost_usd": "160",
             "buy_cost_usd": "110", "gas_usd": "2"},
            {"event_type": "transfer_in", "timestamp": self.now - 5, "cost_usd": "1000"},
        ]
        result = daily_realized_pnl(events)
        self.assertEqual(result["gross_realized_pnl_total_usd"], 50.0)
        self.assertEqual(result["transfer_events_excluded"], 1)
        self.assertEqual(result["days"][0]["gross_realized_pnl_usd"], 50.0)
        self.assertIsNone(result["days"][0].get("net_realized_pnl_usd"))

    def test_activity_pnl_withholds_day_when_sell_basis_is_missing(self):
        from gmgn_analysis import daily_realized_pnl
        events = [
            {"event_type": "sell", "timestamp": self.now, "cost_usd": "50",
             "buy_cost_usd": None},
        ]
        result = daily_realized_pnl(events)
        self.assertIsNone(result["gross_realized_pnl_total_usd"])
        self.assertIsNone(result["days"][0]["gross_realized_pnl_usd"])
        self.assertEqual(result["days"][0]["incomplete_sell_events"], 1)

    def test_token_dossier_separates_wallet_concentration_from_pool_addresses(self):
        from gmgn_analysis import normalise_token_dossier
        holder_rows = [
            {"address": f"wallet-{i}", "addr_type": 0, "amount_percentage": "0.01"}
            for i in range(10)
        ]
        holder_rows.append({"address": "pool-a", "addr_type": 2, "amount_percentage": "0.30"})
        dossier = normalise_token_dossier(
            {"address": "token-a", "symbol": "ALPHA", "price": {"price": "2"},
             "circulating_supply": "1000000", "migration_market_cap": "500000",
             "liquidity": "100000", "locked_ratio": "0.25"},
            {"top_10_holder_rate": "0.40", "burn_status": "none"},
            {"liquidity": "100000", "exchange": "raydium"},
            {"list": holder_rows},
        )
        self.assertAlmostEqual(dossier["top_10_wallet_concentration_pct"], 10.0)
        self.assertAlmostEqual(dossier["top_holder_sample_supply_pct"], 40.0)
        self.assertEqual(dossier["regular_wallet_rows_returned"], 10)
        self.assertEqual(dossier["lp_lock_status"], "NOT_CONFIRMED_BY_DOCUMENTED_FIELDS")
        self.assertEqual(dossier["market_cap_usd"], 2000000.0)
        self.assertEqual(dossier["market_cap_source"], "derived_current_price_times_circulating_supply")
        self.assertEqual(dossier["migration_market_cap_usd"], 500000.0)

    def test_token_dossier_never_turns_empty_holders_into_zero_risk(self):
        from gmgn_analysis import normalise_token_dossier
        dossier = normalise_token_dossier({}, {}, {}, {"list": []})
        self.assertEqual(dossier["holder_distribution_status"], "NO_DATA")
        self.assertIsNone(dossier["top_10_wallet_concentration_pct"])
        self.assertIsNone(dossier["top_10_holder_rate_security"])
        self.assertIsNone(dossier["top_holder_sample_supply_pct"])
        self.assertIsNone(dossier["sampled_suspicious_wallets"])

    def test_token_dossier_preserves_explicit_zero_security_hold_rates(self):
        from gmgn_analysis import normalise_token_dossier
        dossier = normalise_token_dossier(
            {"stat": {"dev_team_hold_rate": "0.25", "creator_hold_rate": "0.40"}},
            {"dev_team_hold_rate": "0", "creator_balance_rate": 0},
            {},
            {"list": []},
        )
        self.assertEqual(dossier["dev_team_hold_rate"], 0.0)
        self.assertEqual(dossier["creator_hold_rate"], 0.0)

    def test_token_dossier_falls_back_only_when_primary_hold_rates_are_missing(self):
        from gmgn_analysis import normalise_token_dossier
        dossier = normalise_token_dossier(
            {"stat": {"dev_team_hold_rate": "0.25", "creator_hold_rate": "0.40"}},
            {},
            {},
            {"list": []},
        )
        self.assertEqual(dossier["dev_team_hold_rate"], 0.25)
        self.assertEqual(dossier["creator_hold_rate"], 0.40)

    def test_shared_funder_pattern_is_not_labeled_common_ownership(self):
        from gmgn_analysis import shared_funder_clusters
        clusters = shared_funder_clusters([
            {"address": "a", "funding_source_address": "funder"},
            {"address": "b", "funding_source_address": "funder"},
            {"address": "c", "funding_source_address": "funder"},
        ])
        self.assertEqual(len(clusters), 1)
        self.assertEqual(clusters[0]["wallet_count"], 3)
        self.assertIn("NOT_PROOF_OF_COMMON_CONTROL", clusters[0]["interpretation"])

    def test_activity_sync_persists_cursor_and_daily_pnl(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "activity.sqlite3", passphrase=TEST_DB_PASSPHRASE)
            event = {
                "token_address": "token-a", "symbol": "ALPHA", "event_type": "sell",
                "timestamp": self.now, "tx_hash": "tx-realized", "cost_usd": "160",
                "buy_cost_usd": "110", "gas_usd": "2",
            }
            state = store.record_activity_page("sol", "wallet-a", self.now,
                [event], "cursor-next", 1, 0, None)
            self.assertEqual(state["pages_read"], 1)
            self.assertEqual(state["next_cursor"], "cursor-next")
            history = store.wallet_activity_history("sol", "wallet-a")
            self.assertEqual(history["daily_pnl"]["gross_realized_pnl_total_usd"], 50.0)
            next_state = store.record_activity_page("sol", "wallet-a", self.now + 1,
                [], None, 0, 0, "cursor-next")
            self.assertEqual(next_state["status"], "COMPLETE_FOR_RETURNED_SAMPLE")
            self.assertEqual(next_state["pages_read"], 2)

    def test_activity_sync_rejects_stale_cursor_and_caps_three_pages(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "activity.sqlite3", passphrase=TEST_DB_PASSPHRASE)
            state = store.record_activity_page("sol", "wallet-a", self.now, [], "cursor-1", 0, 0, None)
            with self.assertRaises(ValueError):
                store.record_activity_page("sol", "wallet-a", self.now + 1, [], "cursor-2", 0, 0, "wrong")
            state = store.record_activity_page("sol", "wallet-a", self.now + 2, [], "cursor-2", 0, 0, "cursor-1")
            state = store.record_activity_page("sol", "wallet-a", self.now + 3, [], "cursor-3", 0, 0, "cursor-2")
            self.assertEqual(state["status"], "PAGE_CAP_REACHED")
            with self.assertRaises(ValueError):
                store.record_activity_page("sol", "wallet-a", self.now + 4, [], None, 0, 0, "cursor-3")

    def test_token_intelligence_snapshot_roundtrip(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "token.sqlite3", passphrase=TEST_DB_PASSPHRASE)
            store.record_token_intelligence("sol", "token-a", self.now,
                {"symbol": "ALPHA", "holders": [{"address": "wallet-a"}]})
            history = store.token_intelligence_history("sol", "TOKEN-A")
            self.assertEqual(history[0]["dossier"]["symbol"], "ALPHA")

    def test_holder_route_weight_is_rejected_by_default_four_unit_budget(self):
        original_path = SERVER.QUOTA_STATE_PATH
        original_limit = SERVER.DAILY_BUDGET_UNITS
        with tempfile.TemporaryDirectory() as directory:
            SERVER.QUOTA_STATE_PATH = Path(directory) / "quota.json"
            SERVER.DAILY_BUDGET_UNITS = 4
            try:
                with self.assertRaises(SERVER.GMGNError) as raised:
                    SERVER.reserve_daily_budget(5)
                self.assertEqual(raised.exception.code, "GMGN_LOCAL_DAILY_BUDGET")
                self.assertFalse(SERVER.QUOTA_STATE_PATH.exists())
            finally:
                SERVER.QUOTA_STATE_PATH = original_path
                SERVER.DAILY_BUDGET_UNITS = original_limit


    def test_created_tokens_command_sorts_by_ath_without_extra_calls(self):
        from gmgn_analysis import created_tokens_command
        self.assertEqual(
            created_tokens_command("sol", "11111111111111111111111111111111"),
            ["portfolio", "created-tokens", "--chain", "sol", "--wallet", "11111111111111111111111111111111",
             "--order-by", "token_ath_mc", "--direction", "desc", "--raw"],
        )

    def test_created_tokens_uses_aggregate_counts_not_sample_array_length(self):
        from gmgn_analysis import parse_created_tokens
        result = parse_created_tokens({"data": {
            "open_count": 3, "inner_count": 2, "open_ratio": "0.6",
            "creator_ath_info": {"token_symbol": "BEST", "ath_mc": "1000000"},
            "tokens": [{"token_address": "t1", "token_symbol": "ONE", "is_open": True,
                        "token_ath_mc": "500000"}],
        }})
        self.assertEqual(result["declared_total_created"], 5)
        self.assertEqual(result["tokens_returned"], 1)
        self.assertTrue(result["token_rows_may_be_truncated"])
        self.assertEqual(result["creator_ath_info"]["token_symbol"], "BEST")

    def test_current_market_cap_is_not_confused_with_migration_market_cap(self):
        from gmgn_analysis import normalise_token_dossier
        dossier = normalise_token_dossier(
            {"price": {"price": "0.25"}, "circulating_supply": "4000000",
             "migration_market_cap": "900000"},
            {}, {}, {"list": []}
        )
        self.assertEqual(dossier["market_cap_usd"], 1000000.0)
        self.assertEqual(dossier["migration_market_cap_usd"], 900000.0)

    def test_wallet_builds_shared_funder_source_from_common_profile(self):
        trade = self.trade("wallet-a", "buy", 10, self.now - 10)
        wallet = SERVER.build_wallets([trade], {
            "wallet-a": {"common": {"fund_from_address": "source-wallet"}}
        })[0]
        self.assertEqual(wallet["funding_source_address"], "source-wallet")


    def test_wallet_funding_label_is_not_used_as_a_funder_address(self):
        trade = self.trade("wallet-a", "buy", 10, self.now - 10)
        wallet = SERVER.build_wallets([trade], {
            "wallet-a": {"common": {"fund_from": "centralized_exchange_label"}}
        })[0]
        self.assertEqual(wallet["funding_source_address"], "")


    def test_restart_activity_sample_keeps_old_events_and_pnl_history(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "activity.sqlite3", passphrase=TEST_DB_PASSPHRASE)
            first_event = {
                "token_address": "token-a", "symbol": "ALPHA", "event_type": "sell",
                "timestamp": self.now - 100, "tx_hash": "tx-old", "cost_usd": "160",
                "buy_cost_usd": "110", "gas_usd": "2",
            }
            store.record_activity_page("sol", "wallet-a", self.now - 50,
                [first_event], "cursor-1", 1, 0, None)
            store.record_activity_page("sol", "wallet-a", self.now - 40,
                [], "cursor-2", 0, 0, "cursor-1")
            store.record_activity_page("sol", "wallet-a", self.now - 30,
                [], "cursor-3", 0, 0, "cursor-2")
            self.assertEqual(store.activity_sync_state("sol", "wallet-a")["status"], "PAGE_CAP_REACHED")

            restarted = store.restart_activity_sample("sol", "wallet-a", self.now)
            self.assertEqual(restarted["pages_read"], 0)
            self.assertIsNone(restarted["next_cursor"])
            self.assertEqual(restarted["status"], "NOT_STARTED")

            second_event = {
                "token_address": "token-a", "symbol": "ALPHA", "event_type": "sell",
                "timestamp": self.now, "tx_hash": "tx-new", "cost_usd": "70",
                "buy_cost_usd": "65", "gas_usd": "1",
            }
            store.record_activity_page("sol", "wallet-a", self.now,
                [second_event], None, 1, 0, None)
            history = store.wallet_activity_history("sol", "wallet-a")
            self.assertEqual(history["pnl_history_coverage"]["stored_event_count"], 2)
            self.assertEqual(history["daily_pnl"]["gross_realized_pnl_total_usd"], 55.0)
            self.assertEqual(history["sync"]["pages_read"], 1)

if __name__ == "__main__":
    unittest.main()
