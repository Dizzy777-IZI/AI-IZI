from __future__ import annotations

import base64
from pathlib import Path
import json
import sqlite3
import tempfile
import time
import unittest
import urllib.error
import uuid

from izi_supabase.client import (
    SupabaseAuthenticationError, SupabaseConfig, SupabaseConfigurationError,
    SupabasePolicyError, SupabaseRequestError, SupabaseRestClient,
    SupabaseSchemaError, SupabaseTransientError,
)
from izi_supabase.market_sync import MarketSyncError, read_market_snapshots, sync_market_database
from izi_supabase.sync_market import main as supabase_sync_main


def make_jwt(claims):
    payload = base64.urlsafe_b64encode(
        json.dumps(claims, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    return "header." + payload + ".signature"


def make_config(**overrides):
    user_id = str(uuid.uuid4())
    values = {
        "SUPABASE_URL": "https://project-test.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test_key",
        "SUPABASE_ACCESS_TOKEN": make_jwt({
            "sub": user_id, "role": "authenticated", "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        }),
        "SUPABASE_TIMEOUT_SECONDS": "10",
    }
    values.update(overrides)
    return SupabaseConfig.from_env(values)


def market_record(**overrides):
    record = {
        "event_key": "a" * 64, "source_record_id": 1,
        "captured_at_utc": "2026-12-18T00:00:00+00:00",
        "symbol": "BTCUSDT", "last_price": "90000.1",
        "turnover_24h": "123456", "volume_24h": "1.234",
        "price_change_24h_pct": "-0.5", "funding_rate": "0.0001",
        "open_interest_value": None, "bid_price": "89999.9",
        "ask_price": "90000.2", "next_funding_time_ms": 1800000000000,
    }
    record.update(overrides)
    return record


class FakeResponse:
    def __init__(self, status=201, payload=b""):
        self.status = status
        self.payload = payload

    def getcode(self):
        return self.status

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class SupabaseClientTests(unittest.TestCase):
    def test_config_requires_all_values_and_authenticated_user_jwt(self):
        with self.assertRaises(SupabaseConfigurationError):
            SupabaseConfig.from_env({})
        self.assertEqual(len(make_config().owner_id), 36)

    def test_config_rejects_external_http_and_url_credentials(self):
        urls = (
            "http://project.supabase.co", "https://user:password@project.supabase.co",
            "https://project.supabase.co/path", "https://project.supabase.co?query=1",
        )
        for url in urls:
            with self.subTest(url=url), self.assertRaises(SupabaseConfigurationError):
                make_config(SUPABASE_URL=url)

    def test_config_allows_loopback_http_for_local_supabase_only(self):
        self.assertEqual(make_config(SUPABASE_URL="http://127.0.0.1:54321").base_url,
                         "http://127.0.0.1:54321")

    def test_config_rejects_service_role_and_secret_keys(self):
        service_role = make_jwt({"role": "service_role", "sub": str(uuid.uuid4())})
        for key in ("sb_secret_not-for-local-use", service_role):
            with self.subTest(key=key), self.assertRaises(SupabaseConfigurationError):
                make_config(SUPABASE_PUBLISHABLE_KEY=key)

    def test_config_rejects_non_authenticated_or_expired_access_tokens(self):
        user_id = str(uuid.uuid4())
        tokens = (
            make_jwt({"sub": user_id, "role": "anon", "exp": int(time.time()) + 3600}),
            make_jwt({"sub": user_id, "role": "service_role", "exp": int(time.time()) + 3600}),
            make_jwt({"sub": user_id, "role": "authenticated", "exp": int(time.time()) - 1}),
        )
        for token in tokens:
            with self.subTest(token=token), self.assertRaises(SupabaseConfigurationError):
                make_config(SUPABASE_ACCESS_TOKEN=token)

    def test_config_rejects_bad_or_mismatched_user_claim(self):
        invalid_claims = (
            {"sub": "not-a-uuid", "role": "authenticated", "aud": "authenticated",
             "exp": int(time.time()) + 3600},
            {"sub": str(uuid.uuid4()), "role": "authenticated", "aud": "anon",
             "exp": int(time.time()) + 3600},
            {"sub": str(uuid.uuid4()), "role": "authenticated", "aud": "authenticated"},
            {"sub": str(uuid.uuid4()), "role": "authenticated", "aud": "authenticated",
             "exp": "not-a-number"},
        )
        for token in ("not-a-jwt", *(make_jwt(claims) for claims in invalid_claims)):
            with self.subTest(token=token), self.assertRaises(SupabaseConfigurationError):
                make_config(SUPABASE_ACCESS_TOKEN=token)

    def test_post_uses_user_jwt_publishable_key_and_owner_scope(self):
        config, captured = make_config(), {}

        def fake_open(request, timeout):
            captured.update(request=request, timeout=timeout)
            return FakeResponse()

        submitted = SupabaseRestClient(config, opener=fake_open).insert_market_ticker_snapshots([market_record()])
        request = captured["request"]
        self.assertEqual(submitted, 1)
        self.assertEqual(request.method, "POST")
        self.assertIn("/rest/v1/market_ticker_snapshots?", request.full_url)
        self.assertEqual(request.get_header("Apikey"), config.publishable_key)
        self.assertEqual(request.get_header("Authorization"), "Bearer " + config.access_token)
        self.assertIn("resolution=ignore-duplicates", request.get_header("Prefer"))
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body[0]["owner_id"], config.owner_id)
        self.assertEqual(body[0]["event_key"], "a" * 64)
        self.assertEqual(captured["timeout"], 10)

    def test_insert_is_batched_to_at_most_100_rows(self):
        batches = []

        def fake_open(request, timeout):
            batches.append(len(json.loads(request.data.decode("utf-8"))))
            return FakeResponse()

        client = SupabaseRestClient(make_config(), opener=fake_open)
        client.insert_market_ticker_snapshots([
            market_record(event_key=f"{index:064x}", source_record_id=index + 1)
            for index in range(205)
        ])
        self.assertEqual(batches, [100, 100, 5])

    def test_empty_batch_does_not_contact_supabase(self):
        client = SupabaseRestClient(make_config(), opener=lambda *_a, **_k: self.fail("network must not be called"))
        self.assertEqual(client.insert_market_ticker_snapshots([]), 0)

    def test_invalid_market_record_is_rejected_before_network(self):
        invalid = (
            market_record(event_key="not-a-hash"), market_record(last_price="NaN"),
            market_record(symbol="BTC/USDT"), market_record(captured_at_utc="2026-12-18T00:00:00"),
            market_record(source_record_id=True), market_record(extra_secret="must-not-be-forwarded"),
            market_record(ask_price="-1"), market_record(next_funding_time_ms=True),
            market_record(next_funding_time_ms=1.5), market_record(next_funding_time_ms=1 << 63),
        )
        for record in invalid:
            with self.subTest(record=record), self.assertRaises(SupabaseRequestError):
                SupabaseRestClient(
                    make_config(),
                    opener=lambda *_a, **_k: self.fail("invalid record reached network"),
                ).insert_market_ticker_snapshots([record])

    def test_http_errors_are_classified_without_echoing_provider_body(self):
        mapping = {
            401: SupabaseAuthenticationError, 403: SupabasePolicyError,
            404: SupabaseSchemaError, 429: SupabaseTransientError,
            503: SupabaseTransientError, 400: SupabaseRequestError,
        }
        for status, expected in mapping.items():
            def failing_open(request, timeout, code=status):
                raise urllib.error.HTTPError(request.full_url, code, "provider detail may contain secrets", {}, None)

            with self.subTest(status=status), self.assertRaises(expected):
                SupabaseRestClient(make_config(), opener=failing_open).insert_market_ticker_snapshots([market_record()])

    def test_transport_error_does_not_retry_or_expose_request_details(self):
        calls = []

        def failing_open(_request, timeout):
            calls.append(timeout)
            raise TimeoutError("sensitive request detail")

        with self.assertRaises(SupabaseTransientError):
            SupabaseRestClient(make_config(), opener=failing_open).insert_market_ticker_snapshots([market_record()])
        self.assertEqual(len(calls), 1)


class SupabaseReadBackTests(unittest.TestCase):
    def test_market_readback_uses_authenticated_owner_and_compares_values(self):
        config = make_config()
        expected = SupabaseRestClient._validate_market_record(market_record())
        remote = {
            "id": 77,
            "owner_id": config.owner_id,
            "received_at": "2026-12-18T00:00:01+00:00",
            **expected,
            "last_price": 90000.1,
            "turnover_24h": 123456,
            "volume_24h": 1.234,
            "funding_rate": 0.0001,
            "bid_price": 89999.9,
            "ask_price": 90000.2,
        }
        captured = {}

        def fake_open(request, timeout):
            captured.update(request=request, timeout=timeout)
            return FakeResponse(200, json.dumps([remote]).encode("utf-8"))

        verified = SupabaseRestClient(config, opener=fake_open).verify_market_ticker_snapshots([market_record()])
        self.assertEqual(verified, 1)
        request = captured["request"]
        self.assertEqual(request.get_method(), "GET")
        self.assertIn("/rest/v1/market_ticker_snapshots?", request.full_url)
        self.assertIn(config.owner_id, request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer " + config.access_token)

    def test_market_readback_fails_when_remote_row_is_missing_or_different(self):
        config = make_config()
        empty = SupabaseRestClient(
            config, opener=lambda *_a, **_k: FakeResponse(200, b"[]")
        )
        with self.assertRaises(SupabaseRequestError):
            empty.verify_market_ticker_snapshots([market_record()])

        record = SupabaseRestClient._validate_market_record(market_record())
        remote = {"owner_id": config.owner_id, **record, "last_price": "1"}
        changed = SupabaseRestClient(
            config,
            opener=lambda *_a, **_k: FakeResponse(200, json.dumps([remote]).encode("utf-8")),
        )
        with self.assertRaises(SupabaseRequestError):
            changed.verify_market_ticker_snapshots([market_record()])

    def test_market_readback_rejects_remote_owner_mismatch(self):
        record = SupabaseRestClient._validate_market_record(market_record())
        remote = {"owner_id": str(uuid.uuid4()), **record}
        client = SupabaseRestClient(
            make_config(),
            opener=lambda *_a, **_k: FakeResponse(200, json.dumps([remote]).encode("utf-8")),
        )
        with self.assertRaises(SupabasePolicyError):
            client.verify_market_ticker_snapshots([market_record()])

    def test_gmgn_allowlisted_insert_and_readback_use_user_owner(self):
        config = make_config()
        record = {
            "event_key": "b" * 64,
            "source_run_id": 1,
            "chain": "sol",
            "category": "smartdegen",
            "period": "7d",
            "flow_window": "1h",
            "observed_at_epoch_s": 1700000000,
            "trade_records_returned": 10,
            "wallet_profiles_enriched": 5,
            "coverage_json": {"trade_records_returned": 10},
        }
        calls = []

        def fake_open(request, timeout):
            calls.append(request)
            if request.get_method() == "POST":
                body = json.loads(request.data.decode("utf-8"))
                self.assertEqual(body[0]["owner_id"], config.owner_id)
                return FakeResponse(201)
            remote = {"id": 10, "owner_id": config.owner_id, "received_at": "2026-12-18T00:00:00+00:00", **record}
            return FakeResponse(200, json.dumps([remote]).encode("utf-8"))

        client = SupabaseRestClient(config, opener=fake_open)
        self.assertEqual(client.insert_gmgn_records("gmgn_refresh_runs", [record]), 1)
        self.assertEqual(client.verify_gmgn_records("gmgn_refresh_runs", [record]), 1)
        self.assertEqual([request.get_method() for request in calls], ["POST", "GET"])
        self.assertTrue(all(config.access_token in request.get_header("Authorization") for request in calls))

    def test_gmgn_insert_rejects_unknown_table_incomplete_row_and_owner_override(self):
        client = SupabaseRestClient(
            make_config(), opener=lambda *_a, **_k: self.fail("invalid row reached network")
        )
        with self.assertRaises(SupabaseRequestError):
            client.insert_gmgn_records("arbitrary_table", [])
        valid = {
            "event_key": "c" * 64,
            "source_run_id": 1,
            "chain": "sol",
            "category": "smartdegen",
            "period": "7d",
            "flow_window": "1h",
            "observed_at_epoch_s": 1700000000,
            "trade_records_returned": 1,
            "wallet_profiles_enriched": 1,
            "coverage_json": {},
        }
        with self.assertRaises(SupabaseRequestError):
            client.insert_gmgn_records("gmgn_refresh_runs", [{**valid, "owner_id": str(uuid.uuid4())}])
        with self.assertRaises(SupabaseRequestError):
            client.insert_gmgn_records("gmgn_refresh_runs", [{**valid, "extra": "not-approved"}])

    def test_gmgn_readback_rejects_duplicate_or_unrequested_event_keys(self):
        config = make_config()
        record = {
            "event_key": "d" * 64,
            "source_run_id": 1,
            "chain": "sol",
            "category": "smartdegen",
            "period": "7d",
            "flow_window": "1h",
            "observed_at_epoch_s": 1700000000,
            "trade_records_returned": 1,
            "wallet_profiles_enriched": 1,
            "coverage_json": {},
        }
        remote = {"owner_id": config.owner_id, **record}
        client = SupabaseRestClient(
            config,
            opener=lambda *_a, **_k: FakeResponse(
                200, json.dumps([remote, remote]).encode("utf-8")
            ),
        )
        with self.assertRaises(SupabaseRequestError):
            client.verify_gmgn_records("gmgn_refresh_runs", [record])


    def test_full_gmgn_table_audit_uses_keyset_pagination_and_order_independent_digest(self):
        from urllib.parse import parse_qs, urlsplit
        from izi_supabase.integrity import RecordDigest

        config = make_config()
        records = [
            {
                "event_key": f"{index:064x}",
                "source_run_id": index + 1,
                "chain": "sol",
                "category": "smartdegen",
                "period": "7d",
                "flow_window": "1h",
                "observed_at_epoch_s": 1700000000 + index,
                "trade_records_returned": 1,
                "wallet_profiles_enriched": 1,
                "coverage_json": {"count": index},
            }
            for index in range(1, 102)
        ]
        remote = [
            {"id": index, "owner_id": config.owner_id, "received_at": "2026-12-18T00:00:00+00:00", **record}
            for index, record in enumerate(records, start=1)
        ]
        requests = []

        def fake_open(request, timeout):
            requests.append(request)
            query = parse_qs(urlsplit(request.full_url).query)
            after = query.get("event_key", [""])[0]
            after = after.removeprefix("gt.")
            rows = [row for row in remote if row["event_key"] > after][:100]
            return FakeResponse(200, json.dumps(rows).encode("utf-8"))

        client = SupabaseRestClient(config, opener=fake_open)
        audit = client.audit_gmgn_table("gmgn_refresh_runs")
        digest = RecordDigest()
        for record in records:
            digest.update(record)
        self.assertEqual(audit, {"row_count": 101, "sha256": digest.hexdigest()})
        self.assertEqual(len(requests), 2)
        self.assertIn("order=event_key.asc", requests[0].full_url)

    def test_full_gmgn_table_audit_rejects_rows_outside_owner_scope(self):
        config = make_config()
        record = {
            "event_key": "e" * 64,
            "source_run_id": 1,
            "chain": "sol",
            "category": "smartdegen",
            "period": "7d",
            "flow_window": "1h",
            "observed_at_epoch_s": 1700000000,
            "trade_records_returned": 1,
            "wallet_profiles_enriched": 1,
            "coverage_json": {},
        }
        remote = {"owner_id": str(uuid.uuid4()), **record}
        client = SupabaseRestClient(
            config,
            opener=lambda *_a, **_k: FakeResponse(200, json.dumps([remote]).encode("utf-8")),
        )
        with self.assertRaises(SupabasePolicyError):
            client.audit_gmgn_table("gmgn_refresh_runs")


class LocalMarketSyncTests(unittest.TestCase):
    def make_database(self, directory):
        path = Path(directory) / "market.sqlite3"
        connection = sqlite3.connect(path)
        connection.execute("""
            CREATE TABLE market_ticker_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                captured_at_utc TEXT NOT NULL, symbol TEXT NOT NULL,
                last_price TEXT NOT NULL, turnover_24h TEXT NOT NULL,
                volume_24h TEXT NOT NULL, price_change_24h_pct TEXT NOT NULL,
                funding_rate TEXT, open_interest_value TEXT, bid_price TEXT,
                ask_price TEXT, next_funding_time_ms INTEGER
            )
        """)
        connection.execute(
            """INSERT INTO market_ticker_snapshots
            (captured_at_utc, symbol, last_price, turnover_24h, volume_24h,
             price_change_24h_pct, funding_rate, open_interest_value, bid_price,
             ask_price, next_funding_time_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("2026-12-18T00:00:00+00:00", "BTCUSDT", "90000", "1000", "2", "-0.5",
             "0.0001", None, "89999", "90001", 1800000000000),
        )
        connection.commit()
        connection.close()
        return path

    def test_read_sync_is_read_only_and_produces_stable_event_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.make_database(directory)
            first, second = read_market_snapshots(path), read_market_snapshots(path)
            self.assertEqual(first, second)
            self.assertEqual(len(first), 1)
            self.assertEqual(first[0]["symbol"], "BTCUSDT")
            self.assertEqual(first[0]["last_price"], "90000")
            self.assertEqual(len(first[0]["event_key"]), 64)
            connection = sqlite3.connect(path)
            try:
                self.assertEqual(connection.execute(
                    "SELECT COUNT(*) FROM market_ticker_snapshots"
                ).fetchone()[0], 1)
            finally:
                connection.close()

    def test_sync_submits_only_validated_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path, captured = self.make_database(directory), []

            test_case = self

            class FakeClient:
                def insert_market_ticker_snapshots(self, records):
                    captured.extend(records)
                    return len(records)

                def verify_market_ticker_snapshots(self, records):
                    test_case.assertEqual(records, captured)
                    return len(records)

            self.assertEqual(sync_market_database(path, FakeClient()), 1)
            self.assertEqual(captured[0]["symbol"], "BTCUSDT")

    def test_missing_database_table_and_bad_data_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(MarketSyncError):
                read_market_snapshots(Path(directory) / "missing.sqlite3")
            empty = Path(directory) / "empty.sqlite3"
            sqlite3.connect(empty).close()
            with self.assertRaises(MarketSyncError):
                read_market_snapshots(empty)
            path = self.make_database(directory)
            connection = sqlite3.connect(path)
            connection.execute("UPDATE market_ticker_snapshots SET last_price='NaN'")
            connection.commit()
            connection.close()
            with self.assertRaises(MarketSyncError):
                read_market_snapshots(path)

    def test_limits_reject_booleans_and_out_of_range_values(self):
        for limit in (True, 0, 501, "10"):
            with self.subTest(limit=limit), self.assertRaises(MarketSyncError):
                read_market_snapshots("ignored", limit)


class MigrationSecurityTests(unittest.TestCase):
    def test_migration_scopes_every_table_with_authenticated_owner_rls(self):
        sql_path = Path(__file__).resolve().parents[1] / "supabase/migrations/20261218000100_izi_backend.sql"
        sql = sql_path.read_text(encoding="utf-8").lower()
        tables = (
            "market_ticker_snapshots", "gmgn_refresh_runs", "gmgn_trade_observations",
            "gmgn_wallet_stat_snapshots", "gmgn_token_flow_snapshots",
            "gmgn_activity_events", "gmgn_activity_sync_state",
            "gmgn_token_intelligence_snapshots",
        )
        self.assertIn("auth.users(id) on delete cascade", sql)
        self.assertIn("(select auth.uid()) = owner_id", sql)
        self.assertIn("enable row level security", sql)
        self.assertIn("v_policy_name := v_table_name || '_select_own';", sql)
        self.assertIn("v_policy_name := v_table_name || '_insert_own';", sql)
        self.assertEqual(sql.count("drop policy if exists %i on public.%i"), 2)
        self.assertIn("foreach v_table_name in array v_table_names loop", sql)
        for table in tables:
            with self.subTest(table=table):
                self.assertIn("create table if not exists public." + table, sql)
                self.assertIn("'" + table + "'", sql)
        self.assertIn("revoke all on table public.%i from anon", sql)
        self.assertIn("revoke all on table public.%i from public", sql)
        self.assertNotIn("grant select, insert to anon", sql)
        # Preserve native ObservationStore source semantics for later export.
        for source_field in (
            "source_run_id bigint", "coverage_json jsonb", "observation_key text",
            "observed_at_epoch_s bigint", "record_json jsonb", "cost_usd numeric",
            "buy_cost_usd numeric", "next_cursor text", "pages_read integer",
            "last_synced_at_epoch_s bigint", "first_sync_at_epoch_s bigint",
            "constraint gmgn_activity_sync_owner_event_unique unique (owner_id, event_key)",
        ):
            with self.subTest(source_field=source_field):
                self.assertIn(source_field, sql)
        self.assertIn("references public.gmgn_refresh_runs(owner_id, source_run_id)", sql)
        self.assertEqual(sql.count("create table if not exists public."), 8)
        self.assertTrue(sql.rstrip().endswith("end $izi_policy$;"))
        self.assertNotIn("\\n),\\n    chain text not null", sql)


if __name__ == "__main__":
    unittest.main()
