export type JsonObject = Record<string, unknown>;

function asObject(value: unknown): JsonObject {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as JsonObject
    : {};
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

function sumTokenBalances(rows: unknown, owner: string, mint: string): bigint {
  if (!Array.isArray(rows)) return 0n;
  return rows.reduce<bigint>((sum, row) => {
    const item = asObject(row);
    if (item.mint !== mint || item.owner !== owner) return sum;
    const tokenAmount = asObject(item.uiTokenAmount);
    return sum + rawAmount(tokenAmount.amount);
  }, 0n);
}

export function transactionTokenDelta(tx: JsonObject, owner: string, mint: string): bigint {
  const meta = asObject(tx.meta);
  const pre = sumTokenBalances(meta.preTokenBalances, owner, mint);
  const post = sumTokenBalances(meta.postTokenBalances, owner, mint);
  return post - pre;
}