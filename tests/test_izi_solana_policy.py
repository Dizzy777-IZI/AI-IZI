import unittest
from decimal import Decimal

from izi_solana import SwapIntent, SwapPolicy, evaluate_swap_intent


# Synthetic public keys only. They are not funded wallets or user addresses.
MINT_A = "So11111111111111111111111111111111111111112"
MINT_B = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOURCE = "11111111111111111111111111111111"


class SolanaPaperPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now_ms = 1_800_000_000_000
        self.policy = SwapPolicy(
            mode="PAPER",
            max_slippage_bps=50,
            max_price_impact_bps=Decimal("75"),
            max_quote_age_ms=15_000,
            allowed_source_wallets=frozenset({SOURCE}),
        )

    def intent(self, **overrides):
        values = dict(
            intent_id="paper-test-001",
            network="mainnet-beta",
            input_mint=MINT_A,
            output_mint=MINT_B,
            input_amount_raw=100_000_000,
            minimum_output_raw=10_000,
            quote_timestamp_ms=self.now_ms - 1_000,
            slippage_bps=30,
            price_impact_bps=Decimal("25"),
        )
        values.update(overrides)
        return SwapIntent(**values)

    def test_paper_intent_is_approved_but_never_executable(self):
        result = evaluate_swap_intent(self.intent(), self.policy, now_ms=self.now_ms)
        self.assertTrue(result.approved)
        self.assertFalse(result.can_sign)
        self.assertFalse(result.can_submit)
        self.assertTrue(result.simulated_only)

    def test_default_mode_fails_closed(self):
        result = evaluate_swap_intent(self.intent(), now_ms=self.now_ms)
        self.assertFalse(result.approved)
        self.assertFalse(result.can_sign)
        self.assertFalse(result.can_submit)

    def test_non_paper_modes_cannot_approve_signing(self):
        for mode in ("READ_ONLY", "DEVNET", "PHANTOM_APPROVAL", "AUTONOMOUS"):
            with self.subTest(mode=mode):
                policy = SwapPolicy(
                    mode=mode,
                    max_slippage_bps=50,
                    max_price_impact_bps=Decimal("75"),
                )
                result = evaluate_swap_intent(self.intent(), policy, now_ms=self.now_ms)
                self.assertFalse(result.approved)
                self.assertFalse(result.can_sign)
                self.assertFalse(result.can_submit)

    def test_missing_thresholds_reject(self):
        policy = SwapPolicy(mode="PAPER")
        result = evaluate_swap_intent(self.intent(), policy, now_ms=self.now_ms)
        self.assertFalse(result.approved)

    def test_stale_quote_rejected(self):
        result = evaluate_swap_intent(
            self.intent(quote_timestamp_ms=self.now_ms - 15_001),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(result.approved)

    def test_future_quote_rejected(self):
        result = evaluate_swap_intent(
            self.intent(quote_timestamp_ms=self.now_ms + 1),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(result.approved)

    def test_slippage_above_threshold_rejected(self):
        result = evaluate_swap_intent(
            self.intent(slippage_bps=51), self.policy, now_ms=self.now_ms
        )
        self.assertFalse(result.approved)

    def test_price_impact_above_threshold_rejected(self):
        result = evaluate_swap_intent(
            self.intent(price_impact_bps=Decimal("75.01")),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(result.approved)

    def test_non_finite_price_impact_rejected(self):
        result = evaluate_swap_intent(
            self.intent(price_impact_bps=Decimal("NaN")),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(result.approved)

    def test_invalid_or_equal_mints_rejected(self):
        self.assertFalse(
            evaluate_swap_intent(
                self.intent(input_mint="not-a-mint"), self.policy, now_ms=self.now_ms
            ).approved
        )
        self.assertFalse(
            evaluate_swap_intent(
                self.intent(output_mint=MINT_A), self.policy, now_ms=self.now_ms
            ).approved
        )

    def test_invalid_amounts_rejected(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value):
                result = evaluate_swap_intent(
                    self.intent(input_amount_raw=value), self.policy, now_ms=self.now_ms
                )
                self.assertFalse(result.approved)

    def test_copy_trade_requires_allowlisted_source_and_signature(self):
        missing = evaluate_swap_intent(
            self.intent(copy_trade=True, source_wallet=SOURCE, source_signature=None, source_timestamp_ms=self.now_ms - 1_000),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(missing.approved)

        unlisted = evaluate_swap_intent(
            self.intent(
                copy_trade=True,
                source_wallet=MINT_A,
                source_signature="1111111111111111111111111111111111111111111111111111111111111111",
                source_timestamp_ms=self.now_ms - 1_000,
            ),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(unlisted.approved)

    def test_allowlisted_copy_trade_is_still_paper_only(self):
        result = evaluate_swap_intent(
            self.intent(
                copy_trade=True,
                source_wallet=SOURCE,
                source_signature="1111111111111111111111111111111111111111111111111111111111111111",
                source_timestamp_ms=self.now_ms - 1_000,
            ),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertTrue(result.approved)
        self.assertFalse(result.can_sign)
        self.assertFalse(result.can_submit)

    def test_policy_cannot_extend_quote_freshness_ceiling(self):
        with self.assertRaises(ValueError):
            SwapPolicy(mode="PAPER", max_quote_age_ms=15_001)

    def test_invalid_slippage_policy_rejected(self):
        with self.assertRaises(ValueError):
            SwapPolicy(mode="PAPER", max_slippage_bps=10_001)

    def test_default_disabled_mode_cannot_be_overridden_by_intent(self):
        result = evaluate_swap_intent(
            self.intent(), SwapPolicy(mode="AUTONOMOUS"), now_ms=self.now_ms
        )
        self.assertFalse(result.approved)
        self.assertFalse(result.can_sign)
        self.assertFalse(result.can_submit)

    def test_public_keys_must_decode_to_32_bytes(self):
        self.assertFalse(
            evaluate_swap_intent(
                self.intent(input_mint="1" * 31), self.policy, now_ms=self.now_ms
            ).approved
        )

    def test_copy_signature_must_decode_to_64_bytes(self):
        invalid = evaluate_swap_intent(
            self.intent(copy_trade=True, source_wallet=SOURCE, source_signature="1" * 63, source_timestamp_ms=self.now_ms - 1_000),
            self.policy,
            now_ms=self.now_ms,
        )
        valid = evaluate_swap_intent(
            self.intent(copy_trade=True, source_wallet=SOURCE, source_signature="1" * 64, source_timestamp_ms=self.now_ms - 1_000),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(invalid.approved)
        self.assertTrue(valid.approved)

    def test_extreme_timestamps_rejected(self):
        too_large = 253_402_300_800_000
        result = evaluate_swap_intent(
            self.intent(quote_timestamp_ms=too_large - 1_000),
            self.policy,
            now_ms=too_large,
        )
        self.assertFalse(result.approved)

    def test_stale_and_future_copy_source_events_rejected(self):
        kwargs = dict(
            copy_trade=True,
            source_wallet=SOURCE,
            source_signature="1" * 64,
        )
        stale = evaluate_swap_intent(
            self.intent(**kwargs, source_timestamp_ms=self.now_ms - 30_001),
            self.policy,
            now_ms=self.now_ms,
        )
        future = evaluate_swap_intent(
            self.intent(**kwargs, source_timestamp_ms=self.now_ms + 1),
            self.policy,
            now_ms=self.now_ms,
        )
        self.assertFalse(stale.approved)
        self.assertTrue("stale" in stale.reason or "future" in stale.reason)
        self.assertFalse(future.approved)
        self.assertIn("future", future.reason)


if __name__ == "__main__":
    unittest.main()
