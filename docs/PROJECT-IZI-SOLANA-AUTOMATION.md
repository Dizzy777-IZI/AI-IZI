# PROJECT IZI — Solana Wallet and Execution Automation

**Status:** architecture and safety specification only. This document does not connect a wallet, import a key, sign or submit a transaction, perform a swap, or enable copy-trading.

This work is deliberately separate from:
- **GMGN Smart Wallet Radar:** public/read-only wallet research and observations.
- **Bybit derivatives engine:** separate exchange account, contract, margin, and risk domain.

A Solana token swap is not the same risk model as a Bybit perpetual position. Their credentials, execution adapters, limits, journals, and kill switches must not be shared.

## Product objective

PROJECT IZI may eventually:
1. Observe public Solana wallet activity and identify candidate actions.
2. Filter source-wallet events and tokens before considering a copy-trade.
3. obtain a current swap quote and build an unsigned transaction.
4. Validate the transaction and its decoded instructions against deterministic policy.
5. Sign and submit only through a separately provisioned signer.
6. Reconcile the signature, finality, token balances, fees, and realized outcome.
7. Stop safely on stale data, ambiguous transaction status, policy failure, or signer/provider errors.

**NO_TRADE is a valid outcome.** A copied wallet's action is a signal, not an instruction that must be duplicated.

## Wallet roles and key custody

### A. Observation wallet — current supplied public address

The existing public wallet address may be used only as an observation identifier for read-only balances, token accounts, transaction history, and GMGN research after the existing local CLI setup is confirmed.

- A public address is not a signing credential.
- This role must not request a seed phrase, private key, wallet export, or signature.
- It must not be promoted into an execution wallet merely because it is already known to IZI.

### B. Phantom interactive wallet

The first wallet-signing integration, if added, should use the official Phantom provider / Solana Wallet Standard (or the documented Phantom deeplink flow).

- The private key remains within Phantom; IZI receives only the public key and transaction signature/result.
- The wallet displays the transaction for the user to approve.
- This mode is **not unattended automation**: a human approval is expected for each signing request.
- The app must show the network, input/output mint, exact input amount, minimum output, estimated fees, slippage, route/programs, and destination before requesting approval.
- Disconnecting the wallet must stop new signing requests.

### C. Autonomous signer — a later, separate capability

True unattended signing requires a separate, purpose-created execution wallet and a signer service controlled by the operator. It must not use the user's primary Phantom wallet or any key pasted into ChatGPT.

Preferred design:
- Generate a new dedicated wallet locally for the intended network; do not import the primary wallet.
- Keep signing material in an OS-protected keystore or a separately reviewed external signer. Do not put raw secrets in Git, browser storage, logs, ordinary config files, or chat.
- Expose a narrow signing interface to the execution service, not a general-purpose private-key export/import endpoint.
- The signer validates the complete transaction and decoded instructions, including allowed program IDs, token accounts, mint addresses, amounts, destination, and fee limits. Reject unknown or additional instructions.
- Fund the wallet only with an explicitly capped test/live balance. A dedicated signer key can still move all assets controlled by that key; limits in application code are not a substitute for limiting the wallet's funded balance.
- Signer availability must be revocable. A process crash, lost signer, or uncertain transaction state must not cause blind retries.

No private key or seed phrase is to be provided to ChatGPT, placed in a GitHub issue/PR, or added to the GMGN CLI configuration.

## Execution pipeline

1. **Signal intake:** identify source wallet, chain, observed transaction signature, token mints, side, raw amount, slot/block time, and data source.
2. **Source validation:** accept only explicitly allowlisted source wallets; ignore unsupported programs, transfers, liquidity changes, unknown instruction layouts, stale events, and duplicate signatures.
3. **Token validation:** verify mint/account ownership and decimals; check liquidity, pool state, token authorities and relevant risk metadata. Missing or conflicting data means reject.
4. **Quote-only stage:** request a fresh Jupiter quote without a taker wallet. Do not cache a quote for execution or treat a quote as an order.
5. **Transaction build:** only after all research gates pass, request/build an unsigned transaction for the dedicated execution wallet.
6. **Pre-sign policy:** decode every instruction and verify the route, programs, mints, token accounts, exact spend cap, minimum received amount, slippage/price impact, network/cluster, recent blockhash, expiry, and fee ceiling. Reject unknown instructions or changes between quote and signing.
7. **Signing:** Phantom mode requires an explicit wallet approval. Autonomous mode requires the isolated signer and all configured hard limits to pass.
8. **Submission:** submit once with a stable local intent ID. On timeout, reconcile signature status and balances before retrying; do not assume the transaction failed.
9. **Settlement:** wait for the required commitment/finality, verify actual token deltas and fees, reconcile against chain state, then append the result to the journal.
10. **Audit:** record source event, quote, policy inputs, decoded instruction summary, signer mode, signature, confirmation, actual spend/receive, fees, and errors. Never record secret key material.

## Copy-trading rules

- Source wallets are public observations, not trusted operators. Each source must be explicitly allowlisted and have a recorded rationale.
- Deduplicate by source transaction signature and destination intent ID.
- Do not mirror transfers, token approvals, liquidity operations, bridge actions, unknown programs, or multi-instruction bundles that cannot be decoded completely.
- Do not copy a trade after the freshness window expires or when the source transaction's meaning is ambiguous.
- Do not scale size directly from the source wallet's balance or transaction amount. Use the user's separately configured risk budget and a deterministic position-sizing rule.
- Reject tokens with missing mint metadata, insufficient liquidity, suspicious authorities, excessive price impact, or unverifiable route data.
- A copy-trade must pass the same policy checks as a manually proposed swap. Copy-trading never bypasses the kill switch or signer policy.

## Hard safety states

The initial implementation must expose explicit states:

| Mode | Allowed behavior |
|---|---|
| `DISABLED` | No wallet connection, transaction build, signing, or submission. |
| `READ_ONLY` | Public address and market-data queries only. |
| `PAPER` | Simulated decisions and fills; no signing or RPC submission. |
| `DEVNET` | Test-network transactions only with a dedicated test wallet and explicit local opt-in. No mainnet endpoint or key. |
| `PHANTOM_APPROVAL` | Mainnet transaction may be prepared, but every signature requires an explicit Phantom user approval. Not autonomous. |
| `AUTONOMOUS` | Reserved for a later release; disabled by default and unavailable until all release gates are met. |

The current repository remains in `READ_ONLY` for GMGN and `PAPER` for execution. No environment variable, URL parameter, UI toggle, model output, or wallet connection may enable `AUTONOMOUS`.

## Required risk controls before any live swap

Solana spot swaps need their own policy; Bybit's derivatives limits do not automatically apply.

Before a live release, define and hard-code independently:
- maximum spend per transaction and per token;
- maximum total daily spend and daily realized loss;
- maximum portfolio exposure and concurrent open token positions;
- allowed quote/base mints and token/program allowlists;
- maximum slippage, price impact, network fee, priority fee, and route fee;
- minimum liquidity and maximum event age;
- loss handling, partial/failed transaction handling, and emergency exit procedure.

Until these limits are set, reviewed, and tested, the effective live spend limit is **zero**. No arbitrary default amount should be inferred from the user's previously mentioned trading capital.

## Delivery gates

### Gate 0 — Preserve existing read-only behavior
Complete the existing GMGN local CLI setup and the single read-only wallet observation test. Validate returned data, local quota accounting, and result consistency. Do not mix this with transaction testing.

### Gate 1 — Paper executor
**Status: implemented with optional encrypted persistence; live execution remains disabled.**

The current branch contains:
- deterministic swap-intent policy validation;
- a simulator scoped to one explicitly configured input mint;
- explicit per-trade and per-UTC-day input and network-fee ceilings;
- synthetic token/SOL balance changes only after all checks pass;
- idempotency for intent IDs and copy-source event deduplication within the encrypted journal, with a 30-second maximum source-event age;
- a thread-safe append-only SQLCipher journal that can restore simulated balances, daily counters, prior intents, source-event markers, and kill-switch state after restart;
- optimistic version checks that fail closed if another process has changed the journal since this engine loaded it;
- a one-way kill switch persisted in the encrypted journal;
- an in-memory mode for isolated unit tests when no journal path/passphrase is supplied.

For local persistent use, the caller must provide both `journal_path` and a passphrase of at least 20 characters to `PaperSwapEngine`. The passphrase is held in process memory only; it is not saved in the database, environment, or config file. Store it separately in a trusted password manager. Losing it makes the encrypted paper history unrecoverable. Wrong passphrases, changed simulator limits/configuration, or stale concurrent-process state fail closed.

Offline tests cover stale quotes/source events, limits, insufficient synthetic balances, minimum output, duplicate events, concurrent retries, emergency halt, encrypted-file checks, wrong passphrases, configuration mismatch, and recovery after restart.

Important limitations:
- This is a paper simulator, not a live risk engine. It does not value tokens in USD, calculate realized PnL, model actual pool execution or token taxes, prove route quality, or verify on-chain settlement.
- Base58 checks validate only alphabet and decoded byte length. They do not prove that an address exists, that a signature is cryptographically valid, or that the source wallet actually signed the referenced transaction. A future live signal-ingestion service must verify successful on-chain execution and signer/source-wallet association before any copy-trade decision.
- It has no RPC access, transaction builder, wallet connection, signing, or submission API.
- The paper kill switch does not replace a separately reviewed live kill switch or signer isolation.

### Gate 2 — Devnet signer
### Gate 2 — Devnet signer
Generate a separate test wallet locally. Add a devnet-only signer adapter and test transaction construction, instruction decoding, signature verification, confirmation, and failure recovery. No production wallet, GMGN private key, or mainnet endpoint is allowed.

### Gate 3 — Phantom interactive approval
Add the official wallet connection/signing flow in a separate browser component. Keep private keys inside Phantom. Display a human-readable transaction preview and require the user to approve each signature. Test disconnect, rejected approval, wrong network, stale blockhash, and changed transaction contents.

### Gate 4 — Forward dry-run and security review
Observe real public signals and live quotes without signing or sending. Measure quote drift, liquidity, expected vs actual executable prices, failed/expired routes, fees, and simulated outcomes. Independently review the transaction decoder, signer boundary, key custody, RPC configuration, and emergency controls.

### Gate 5 — Restricted autonomous pilot
Only consider a dedicated, low-balance wallet after all previous gates pass, exact risk limits are approved, signer controls are externally reviewed, and an explicit one-time operator activation is recorded. Keep the wallet separate from the primary Phantom wallet. Maintain a global kill switch and automatic fail-closed behavior. This gate is not authorized by the current change.

## Current implementation status

- GMGN remains read-only and local-only; its query subprocess strips GMGN signing/private-key environment variables.
- The existing public Phantom address is observation-only. No private key has been supplied or requested.
- The repository contains an optional SQLCipher-backed PAPER swap simulator. No Solana transaction builder, RPC client, wallet connector, signer, live swap executor, or copy-trading executor is enabled.
- Existing Bybit autonomous-trading blueprint and risk engine remain separate. The Bybit risk engine is paper-only and is not a Solana spot risk policy.
- This change must remain a Draft PR. It must not be merged into `main`, deployed, or used to activate live execution without a separately reviewed approval.

## Official technical references

- Solana wallets and signatures: https://solana.com/developers/docs/core/wallets
- Phantom Solana Wallet Standard: https://docs.phantom.com/developer-powertools/solana-wallet-standard
- Phantom `signAndSendTransaction`: https://docs.phantom.com/phantom-deeplinks/provider-methods/signandsendtransaction
- Jupiter Swap API V2 overview: https://developers.jup.ag/docs/swap
- Jupiter Order and Execute flow: https://developers.jup.ag/docs/swap/order-and-execute
