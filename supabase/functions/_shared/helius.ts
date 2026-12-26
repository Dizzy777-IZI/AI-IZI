export type JsonObject = Record<string, unknown>;

function asObject(value: unknown): JsonObject {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as JsonObject
    : {};
}

function positiveSafeInteger(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0
    ? value
    : null;
}

// Helius chain metadata is JSON numeric data. Do not coerce strings, fractions,
// unsafe integers, zero, or negative values into time/slot evidence.
export function safeUnixTimestampSeconds(value: unknown): number | null {
  return positiveSafeInteger(value);
}

export function safeSolanaSlot(value: unknown): number | null {
  return positiveSafeInteger(value);
}

// SPL mint decimals are an unsigned 8-bit field. Preserve a legitimate zero,
// but never turn missing, malformed, fractional, or out-of-range values into 0.
export function safeTokenDecimals(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 && value <= 255
    ? value
    : null;
}

// null means the provider omitted or malformed the cursor field; callers must fail closed.
export function hasMoreHeliusWalletHistory(paginationToken: unknown): boolean | null {
  if (paginationToken === null) return false;
  if (typeof paginationToken === "string" && paginationToken.length > 0) return true;
  return null;
}

export function rawAmount(value: unknown): bigint {
  if (typeof value === "string" && /^\d+$/.test(value)) return BigInt(value);
  if (typeof value === "number" && Number.isSafeInteger(value) && value >= 0) return BigInt(value);
  return 0n;
}

function tokenAccountInfo(account: JsonObject): JsonObject {
  const data = asObject(account.data);
  const parsed = asObject(data.parsed);
  return asObject(parsed.info);
}

export interface AggregatedHolder {
  owner: string;
  raw_amount: string;
  token_accounts: string[];
}

export function aggregateLargestOwners(
  largestAccounts: JsonObject[],
  accountValues: unknown[],
): AggregatedHolder[] {
  if (accountValues.length !== largestAccounts.length) {
    throw new Error("HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH");
  }
  const byOwner = new Map<string, { amount: bigint; accounts: string[] }>();
  for (let index = 0; index < largestAccounts.length; index += 1) {
    const largest = largestAccounts[index];
    const address = typeof largest.address === "string" ? largest.address.trim() : "";
    const account = asObject(accountValues[index]);
    if (!address || !account) continue;
    const info = tokenAccountInfo(account);
    const owner = typeof info.owner === "string" ? info.owner.trim() : "";
    if (!owner) continue;
    const tokenAmount = asObject(info.tokenAmount);
    const amount = rawAmount(tokenAmount.amount ?? largest.amount);
    if (amount <= 0n) continue;
    const current = byOwner.get(owner) ?? { amount: 0n, accounts: [] };
    current.amount += amount;
    current.accounts.push(address);
    byOwner.set(owner, current);
  }
  return Array.from(byOwner.entries())
    .map(([owner, value]) => ({ owner, raw_amount: value.amount.toString(), token_accounts: value.accounts }))
    .sort((left, right) => {
      const a = BigInt(left.raw_amount);
      const b = BigInt(right.raw_amount);
      return a === b ? 0 : a > b ? -1 : 1;
    });
}

function sumTokenBalances(rows: unknown, owner: string, mint: string): bigint | null {
  if (!Array.isArray(rows)) return null;
  let sum = 0n;
  for (const row of rows) {
    const item = asObject(row);
    if (typeof item.mint !== "string") return null;
    if (item.mint !== mint) continue;
    if (typeof item.owner !== "string" || !item.owner) return null;
    if (item.owner !== owner) continue;
    const tokenAmount = asObject(item.uiTokenAmount);
    const amount = tokenAmount.amount;
    if (!(typeof amount === "string" && /^\d+$/.test(amount)) &&
        !(typeof amount === "number" && Number.isSafeInteger(amount) && amount >= 0)) return null;
    sum += rawAmount(amount);
  }
  return sum;
}

export function transactionTokenDelta(tx: JsonObject, owner: string, mint: string): bigint | null {
  const meta = asObject(tx.meta);
  const pre = sumTokenBalances(meta.preTokenBalances, owner, mint);
  const post = sumTokenBalances(meta.postTokenBalances, owner, mint);
  if (pre === null || post === null) return null;
  return post - pre;
}

export function walletSampleCandidateTags(
  historicalUnusableMetadata: number,
  recentUnusableMetadata: number,
  secondsAfterPool: number | null,
  recentPositiveChanges: number,
  recentNetDelta: bigint,
): string[] {
  const tags: string[] = [];
  // Earliest-first history supports launch timing; latest-first history supports
  // recent repeated inflows. A partial window cannot establish its own label.
  if (
    historicalUnusableMetadata === 0 &&
    secondsAfterPool !== null && secondsAfterPool >= 0 && secondsAfterPool <= 120
  ) {
    tags.push("early_entry_candidate");
  }
  if (
    recentUnusableMetadata === 0 &&
    recentPositiveChanges >= 2 &&
    recentNetDelta > 0n
  ) {
    tags.push("repeat_positive_balance_inflow_candidate");
  }
  return tags;
}
