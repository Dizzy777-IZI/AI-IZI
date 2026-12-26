import { assertEquals, assertThrows } from "jsr:@std/assert@1";
import { aggregateLargestOwners, hasMoreHeliusWalletHistory, rawAmount, safeSolanaSlot, safeTokenDecimals, safeUnixTimestampSeconds, transactionTokenDelta, walletSampleCandidateTags } from "./helius.ts";

function parsedAccount(owner: string, amount: string) {
  return { data: { parsed: { info: { owner, tokenAmount: { amount } } } } };
}

Deno.test("aggregates multiple largest token accounts owned by the same wallet", () => {
  const largest = [
    { address: "account-a1", amount: "600" },
    { address: "account-b1", amount: "500" },
    { address: "account-a2", amount: "250" },
  ];
  const values = [parsedAccount("wallet-a", "600"), parsedAccount("wallet-b", "500"), parsedAccount("wallet-a", "250")];
  assertEquals(aggregateLargestOwners(largest, values), [
    { owner: "wallet-a", raw_amount: "850", token_accounts: ["account-a1", "account-a2"] },
    { owner: "wallet-b", raw_amount: "500", token_accounts: ["account-b1"] },
  ]);
});

Deno.test("skips unavailable account results without shifting owner/account alignment", () => {
  const largest = [
    { address: "account-a", amount: "100" },
    { address: "account-b", amount: "90" },
    { address: "account-c", amount: "80" },
  ];
  const values = [parsedAccount("wallet-a", "100"), null, parsedAccount("wallet-c", "80")];
  assertEquals(aggregateLargestOwners(largest, values), [
    { owner: "wallet-a", raw_amount: "100", token_accounts: ["account-a"] },
    { owner: "wallet-c", raw_amount: "80", token_accounts: ["account-c"] },
  ]);
});

Deno.test("uses largest-account raw amount when parsed token amount is absent", () => {
  const owners = aggregateLargestOwners(
    [{ address: "account-a", amount: "12345" }],
    [{ data: { parsed: { info: { owner: "wallet-a", tokenAmount: {} } } } }],
  );
  assertEquals(owners[0].raw_amount, "12345");
});

Deno.test("fails closed when getMultipleAccounts result count is misaligned", () => {
  assertThrows(() => aggregateLargestOwners([{ address: "account-a", amount: "1" }], []), Error, "HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH");
});

Deno.test("calculates token balance delta only for the requested owner and mint", () => {
  const delta = transactionTokenDelta({ meta: {
    preTokenBalances: [
      { owner: "wallet-a", mint: "mint-a", uiTokenAmount: { amount: "100" } },
      { owner: "wallet-b", mint: "mint-a", uiTokenAmount: { amount: "900" } },
      { owner: "wallet-a", mint: "mint-b", uiTokenAmount: { amount: "700" } },
    ],
    postTokenBalances: [
      { owner: "wallet-a", mint: "mint-a", uiTokenAmount: { amount: "450" } },
      { owner: "wallet-b", mint: "mint-a", uiTokenAmount: { amount: "1000" } },
    ],
  } }, "wallet-a", "mint-a");
  assertEquals(delta, 350n);
});

Deno.test("handles a token account closing as a negative balance delta", () => {
  assertEquals(transactionTokenDelta({ meta: {
    preTokenBalances: [{ owner: "wallet-a", mint: "mint-a", uiTokenAmount: { amount: "10" } }],
    postTokenBalances: [],
  } }, "wallet-a", "mint-a"), -10n);
});

Deno.test("does not infer token inflows or outflows from missing or malformed metadata", () => {
  const balance = { owner: "wallet-a", mint: "mint-a", uiTokenAmount: { amount: "10" } };
  assertEquals(transactionTokenDelta({}, "wallet-a", "mint-a"), null);
  assertEquals(transactionTokenDelta({ meta: { postTokenBalances: [balance] } }, "wallet-a", "mint-a"), null);
  assertEquals(transactionTokenDelta({ meta: { preTokenBalances: [balance] } }, "wallet-a", "mint-a"), null);
  assertEquals(transactionTokenDelta({ meta: {
    preTokenBalances: [], postTokenBalances: [{ ...balance, owner: undefined }],
  } }, "wallet-a", "mint-a"), null);
  assertEquals(transactionTokenDelta({ meta: {
    preTokenBalances: [], postTokenBalances: [{ ...balance, uiTokenAmount: { amount: "invalid" } }],
  } }, "wallet-a", "mint-a"), null);
  assertEquals(transactionTokenDelta({ meta: {
    preTokenBalances: [], postTokenBalances: [balance],
  } }, "wallet-a", "mint-a"), 10n);
});

Deno.test("uses the historical sample only for early-entry and the recent sample for repeated inflows", () => {
  assertEquals(walletSampleCandidateTags(0, 0, 30, 2, 100n), [
    "early_entry_candidate", "repeat_positive_balance_inflow_candidate",
  ]);
  assertEquals(walletSampleCandidateTags(1, 0, 30, 2, 100n), [
    "repeat_positive_balance_inflow_candidate",
  ]);
  assertEquals(walletSampleCandidateTags(0, 1, 30, 2, 100n), [
    "early_entry_candidate",
  ]);
  assertEquals(walletSampleCandidateTags(0, 0, -1, 2, 100n), [
    "repeat_positive_balance_inflow_candidate",
  ]);
  assertEquals(walletSampleCandidateTags(0, 0, 30, 2, -1n), [
    "early_entry_candidate",
  ]);
});
Deno.test("accepts only nonnegative integer raw token amounts", () => {
  assertEquals(rawAmount("123"), 123n);
  assertEquals(rawAmount(-1), 0n);
  assertEquals(rawAmount("1.5"), 0n);
  assertEquals(rawAmount(Number.MAX_SAFE_INTEGER + 1), 0n);
});

Deno.test("accepts only positive safe-integer Helius block timestamps", () => {
  assertEquals(safeUnixTimestampSeconds(1_735_689_600), 1_735_689_600);
  assertEquals(safeUnixTimestampSeconds(0), null);
  assertEquals(safeUnixTimestampSeconds(-1), null);
  assertEquals(safeUnixTimestampSeconds(1_735_689_600.5), null);
  assertEquals(safeUnixTimestampSeconds("1735689600"), null);
  assertEquals(safeUnixTimestampSeconds(Number.MAX_SAFE_INTEGER + 1), null);
  assertEquals(safeUnixTimestampSeconds(Number.POSITIVE_INFINITY), null);
});

Deno.test("accepts only positive safe-integer Solana slots", () => {
  assertEquals(safeSolanaSlot(300_000_000), 300_000_000);
  assertEquals(safeSolanaSlot(0), null);
  assertEquals(safeSolanaSlot(-1), null);
  assertEquals(safeSolanaSlot(300_000_000.25), null);
  assertEquals(safeSolanaSlot("300000000"), null);
  assertEquals(safeSolanaSlot(Number.MAX_SAFE_INTEGER + 1), null);
});

Deno.test("validates Helius wallet history pagination cursors before deciding whether a recent sample is needed", () => {
  assertEquals(hasMoreHeliusWalletHistory(null), false);
  assertEquals(hasMoreHeliusWalletHistory("123:45"), true);
  assertEquals(hasMoreHeliusWalletHistory(""), null);
  assertEquals(hasMoreHeliusWalletHistory(undefined), null);
  assertEquals(hasMoreHeliusWalletHistory(123), null);
});


Deno.test("preserves valid SPL mint decimals and leaves missing or malformed decimals null", () => {
  assertEquals(safeTokenDecimals(0), 0);
  assertEquals(safeTokenDecimals(9), 9);
  assertEquals(safeTokenDecimals(255), 255);
  for (const value of [null, undefined, "9", "", true, -1, 256, 1.5, Number.NaN, Number.POSITIVE_INFINITY, Number.MAX_SAFE_INTEGER + 1]) {
    assertEquals(safeTokenDecimals(value), null);
  }
});
