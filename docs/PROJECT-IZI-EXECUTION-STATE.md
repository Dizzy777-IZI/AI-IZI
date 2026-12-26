# PROJECT IZI — Execution State

> Persistent execution checkpoint. Read this file together with `AGENTS.md` before choosing the next task.
> Never store credentials, tokens, JWTs, API keys, database passwords, raw dumps, private data, or secret values here.
> Status vocabulary: DONE · VERIFIED BUT NOT LIVE · IN PROGRESS · BLOCKED · FAILED · NOT STARTED.

## 1. Project baseline

**Checkpoint timestamp:** 2026-12-24 21:58 WITA  
**Repository:** `Dizzy777-IZI/AI-IZI`  
**Default branch:** `main`  
**Primary PR:** [#8](https://github.com/Dizzy777-IZI/AI-IZI/pull/8)  
**Working branch:** `chore/runtime-source-reconcile-v13`  
**Base branch:** `feat/supabase-paper-ledgers`  
**Verified baseline head:** `244511b14945939dba6827f137c4ddebf98b3248`  
**PR status:** Open · Draft · Unmerged · Mergeable  
**Production project:** `uwbcujjekbxtieockjyd` · Singapore `ap-southeast-1` · PostgreSQL `17.12.0.009` · Free organization · engineering budget Rp0.

The SHA above is the exact PR head inspected before this execution-state file was created. The file-creation commit will advance the branch and trigger new PR CI. Do not create another documentation-only commit merely to chase a self-referential SHA; on the next material implementation/checkpoint change, roll this record forward to the then-current head and its exact CI results.

### CI on verified baseline head

All four jobs below completed successfully for `244511b14945939dba6827f137c4ddebf98b3248`:

| Workflow run | Job | Result | Scope |
|---|---|---|---|
| [51538753608](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51538753608) | `python-tests` | Success | PostgreSQL migration/RLS and repository/offline tests |
| [51538753608](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51538753608) | `deno-edge-function-check` | Success | Edge Function type checks and unit tests |
| [51538753608](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51538753608) | `windows-gmgn-encryption` | Success | Windows SQLCipher/encryption and offline tests |
| [51538753616](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51538753616) | `windows-powershell-smoke` | Success | PowerShell parsing, safety contracts, offline launcher smoke |

These are CI/disposable-environment results, not proof of a production deployment, live ingestion, a production database backup, or a PostgreSQL 17 restore. Re-check CI for the new head after this file is committed.

## 2. Product and operating decisions

- GMGN OpenAPI is not a dependency; the paid/minimum-balance route is excluded.
- Free market path: DexScreener discovery, DexPaprika keyless cross-check, bounded GeckoTerminal fallback.
- Helius is optional for on-chain wallet/holder enrichment, never a prerequisite for market discovery.
- IZI heuristics must remain explicitly IZI-derived; never fabricate data or relabel heuristics as GMGN Smart Money/KOL/Sniper/Insider/Bundled.
- Engineering and maintenance budget remains Rp0. No paid provider, VPS, proxy, paid plan, subscription, or card.
- Keep work on `chore/runtime-source-reconcile-v13` and PR #8 Open/Draft/Unmerged unless the owner explicitly changes that instruction.
- Production is read-only unless a specific production mutation is separately approved. No trading, signing, orders, scheduler activation, or automated execution.

## 3. Completed work and evidence

| Work item | Status | Result and evidence | Code / evidence reference |
|---|---|---|---|
| Repository instruction and continuity inspection | DONE | Read `AGENTS.md`, `docs/AI_OPERATOR_PROMPT.md`, `docs/IZI-FREE-PIPELINE.md`, and `docs/IZI-FREE-ONCHAIN-INGESTION.md`; confirmed this state file did not exist at the baseline head. | Baseline head `244511b14945939dba6827f137c4ddebf98b3248` |
| PR #8 and branch baseline | DONE | Confirmed working branch, base, latest head, and Open/Draft/Unmerged state through GitHub. | PR #8 metadata; baseline head above |
| Current-head CI verification | DONE | All 4 jobs listed above passed on the exact baseline head. | Runs `51538753608`, `51538753616` |
| Free provider pipeline | VERIFIED BUT NOT LIVE | Source/docs and offline tests exist for DexScreener, DexPaprika, GeckoTerminal, and optional Helius. Do not infer production ingestion from this. | `docs/IZI-FREE-PIPELINE.md`; `docs/IZI-FREE-ONCHAIN-INGESTION.md` |
| Gate 0 read-only evidence collector | VERIFIED BUT NOT LIVE | Fixed project/region, GET-only Management API calls, allowlisted nonsecret PostgREST fields, and protected local output are implemented. The script has not run on the owner's Windows machine. | `scripts/windows/get-izi-gate0-evidence.ps1`; blob `5a894284494dc1f4097e319a38818fbcced41198` |
| Gate 0 logical database exporter | VERIFIED BUT NOT LIVE | Fixed target and PostgreSQL 17 preflight; secure local prompts; isolated CLI workspace; `--remote`; COPY data export; Storage table exclusions; SHA-256 manifest; restrictive ACL; explicit warning that ACL is not encryption and Auth data is sensitive. No owner-machine export has been produced. | `scripts/windows/export-izi-manual-database-backup.ps1`; blob `85b02ff978d1ed642ed3358334cc82acf7f26372` |
| Windows collector launcher | VERIFIED BUT NOT LIVE | Existing launcher runs the public-data collector with no API key/secret or trading commands. | `scripts/windows/start-izi-collector.ps1`; blob `ef04faead89dacc7707ecb518ab7a3448d5b958f` |
| Windows static/offline validation | DONE (CI scope only) | PowerShell parser, Gate 0 safety assertions, launcher credential/trading scan, and deterministic offline collector smoke passed. This does not execute against the owner's workstation or production. | `.github/workflows/izi-windows-collector-smoke.yml`; blob `7b8f3debaee1744c8708c18d15b00e2c8e48ed9b`; run `51538753616` |
| Gate 1 source/migration review | DONE (source/disposable test scope) | Vault and free-pipeline migrations are staged; transaction/drift/atomicity and RLS tests are reported passing in disposable CI. No production migration was applied. | Current PR head; run `51538753608` |
| Gate 2 rollback handler | VERIFIED BUT NOT LIVE | Fail-closed handler/package and Deno unit tests exist and pass. No hosted Edge Gateway end-to-end test, deployment, or remote delete/redeploy was performed. | Current PR head; run `51538753608` |
| Production catalog review | DONE (read-only snapshot) | PR evidence records 13 public application tables, zero rows in each at audit time, RLS enabled for all, no anon SELECT, authenticated owner-scoped SELECT/INSERT, and no UPDATE/DELETE grants. Internal schema grants and object counts are documented separately. | PR #8 evidence; read-only snapshot dated 2026-12-24 WITA |
| Source checksum reconciliation | DONE (source files only) | Source-script byte hashes were checked against the recovery archive manifests. These are not database dump checksums. | `recovery-archive/SHA256SUMS.json`, `recovery-archive/SHA256SUMS.txt` |

## 4. Pending work

| Work item | Status | Why it is pending | Dependency / next step | Success condition |
|---|---|---|---|---|
| Capture actual Supabase backup metadata | BLOCKED | The current Supabase connector does not expose the required Management API GET endpoint; no owner-scoped PAT is present in this session. | Run the existing Gate 0 collector locally using a short-lived scoped read-only token entered only at its secure prompt. | Sanitized report records project identity and actual backup-list fields/status. |
| Capture effective PostgREST configuration | BLOCKED | Actual `db_schema`, extra search path, row limit and pool settings remain unverified; database-session `current_setting` NULL is not proof of exposure state. | Same Gate 0 collector; allow only Project settings Read + Data API config Read; no secret-read permission. | Sanitized report includes allowlisted nonsecret values and excludes `jwt_secret`. |
| Produce private logical database export | BLOCKED | No owner-machine export, SQL files, or database backup manifest exist in this session. | Run the existing exporter locally with approved scoped token and database password secure prompts, after verifying the target and encrypted output volume. | Export files created outside the repository; each file re-read and SHA-256 verified; manifest exists; raw dump stays private. |
| Restore test on compatible local/disposable stack | BLOCKED | No export artifact or PostgreSQL 17-compatible restore environment is available in this session. A bare PostgreSQL container alone is not a complete substitute for Supabase-managed Auth/Storage schemas. | Restore only after export, into a fresh local/disposable Supabase-compatible PostgreSQL 17 stack; never production. | Verify schema, types, row counts, constraints, indexes, sequences, grants, RLS/policies and extension compatibility. |
| Build a unified local operator harness | NOT STARTED | Existing Windows scripts are separate; there is no confirmed local terminal bridge or connected coding agent in this session. | First establish an official, owner-controlled Windows execution path. Then design a no-auto-install preflight/operator entrypoint that reports tools and versions before optional tasks. | Runs locally with least privilege, deterministic exit codes, safe logs, no secret persistence, and Windows CI coverage. |
| Gate 1 production migration | BLOCKED / NOT AUTHORIZED | Passing source tests do not authorize production writes. | Requires Gate 0 recovery evidence, drift preflight, and separate explicit owner approval for the exact migration and target. | Approved migration applied once with before/after evidence and rollback path. |
| Gate 2 hosted rollback end-to-end verification | BLOCKED | No disposable Supabase branch/project is available; hosted deployment/deletion mutates project state. | Requires a suitable disposable environment and separate explicit owner approval. | Verify gateway/auth behavior and rollback lifecycle without affecting production. |
| Manual live ingestion | NOT STARTED | Depends on Gate 1/Gate 2 and a separate owner decision; live data must not be inferred from CI. | Only proceed after gates and separate approval. | Actual ingested records with provider provenance and owner-scoped security verified. |
| Scheduler / automatic ingestion | BLOCKED — NO-GO | `pg_cron`/`pg_net` are absent; queue credential exposure, real extension ACLs and retention plan are unresolved. | Keep disabled. Review schema exposure, real extension behavior, least-privilege role and at least 30-day job-history retention before asking for approval. | Separate security review and explicit owner approval; otherwise remain off. |

## 5. Blockers and available execution paths

### Verified execution environment in this session

- Container OS: Linux x86_64.
- Available: Git, Python 3, Node.js/npm, GitHub connector, Supabase connector.
- Not installed: PowerShell 7, Supabase CLI, Docker/Podman, `psql`, `pg_dump`, `pg_restore`, PostgreSQL server/initdb, Deno, GitHub CLI (`gh`), Codex/Claude/Aider/OpenCode/Gemini/Cursor/VS Code CLI.
- No environment-variable names for Supabase, database, Docker, or GitHub credentials were present; no credential values were inspected or logged.
- No owner Windows filesystem/terminal session or Computer Use connection is exposed to this execution session. Do not imply cloud shell access equals owner-PC access.

### Safe fallback order

1. Use an officially connected owner-controlled local Windows terminal if one becomes available.
2. Use ChatGPT Desktop/Computer Use only when an actual supported connection is exposed and explicitly authorized for the specific local task.
3. Use an already-installed, owner-approved local coding agent with PowerShell access.
4. Use GitHub/Supabase connectors for actions they explicitly support; keep production operations read-only.
5. Use existing reviewed PowerShell scripts with secure local prompts.
6. Manual owner steps only when no automated path exists.

Do not install unknown agents, run unverified installers, expose remote-shell ports, or request administrator rights when standard-user permissions suffice. Do not put credentials into command-line arguments, files, repository commits, logs, or chat.

### Material blockers

- **Local execution access:** no attached Windows environment; prevents actual PowerShell execution, local Supabase CLI/Docker export, and PG17 restore.
- **Management API access:** current connector surface does not supply the backup-list and PostgREST configuration GET operations; actual values remain unknown until owner-side scoped read-only collector runs.
- **Backup/restore evidence:** code and CI are not a backup; no real export file or restore verification exists.
- **Disposable Supabase environment:** branches list was empty at last project audit; do not create a paid branch/project or change plan to work around this.

## 6. Owner decisions and approval ledger

### Confirmed project constraints

- Rp0 engineering/maintenance budget; no paid API/provider, VPS, proxy, plan upgrade, subscription or card.
- GMGN paid API route rejected; Helius remains optional.
- Keep PR #8 Open/Draft/Unmerged.
- No production mutation, live trading, wallet signing, or scheduler activation by default.
- Credentials must never be sent through chat. Use official authorization and local secure prompts.

### Approved intent vs. still requiring separate approval

- **Requested/authorized scope:** read-only Management API evidence collection and a private local logical export/restore test, provided credentials stay in local secure prompts and restore target is nonproduction. This is not evidence that either operation has already run.
- **Not approved by general access authorization:** production migrations/deployments, data deletion or mutation, Auth changes, RLS/grant/policy changes, production secrets, scheduler activation, spending, wallet signing, or trades.
- Every production mutation requires a new decision naming the exact action, target, impact, risks and recovery path.

## 7. Session execution checkpoint

**Last completed checkpoint:** inspected the current PR baseline and exact-head CI; confirmed the permanent state file was missing; read repository operating instructions and required product/operator docs; checked existing Windows scripts and current execution environment; initialized this file.

**Current result:** baseline is verified. No production, Auth, RLS, secrets, scheduler, migration, deployment, ingestion, restore, or trading change was made.

**Next highest-priority task:** obtain an official owner-controlled Windows PowerShell 7 execution path (without opening a remote shell to the internet), then run the existing read-only Gate 0 collector and private exporter locally. Do not rebuild these scripts or repeat their passing static CI; first capture their real owner-machine outputs. Follow with a nonproduction PostgreSQL 17 restore test.

**Continuation rule:** when returning, fetch PR #8 and its current head again, read this file and `AGENTS.md`, check CI only for that exact head, compare actual file/status changes, and resume the first unresolved dependency above. Do not rerun completed tests unless relevant code changed or their evidence is stale.

## 8. Follow-up checkpoint — 2026-12-24 23:22 WITA

### Exact-head verification

- Inspected PR #8 at head `e296b1d423a4af4943507e21274a1f406a649db0` (commit message: `docs(izi): add persistent execution state checkpoint`).
- PR confirmed Open, Draft, Unmerged, and mergeable; base remains `feat/supabase-paper-ledgers`.
- Exact-head repository workflow run [51600063238](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51600063238): completed / success. Jobs: `deno-edge-function-check`, `python-tests`, and `windows-gmgn-encryption` — all success.
- Exact-head Windows smoke run [51600063249](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51600063249): completed / success. Job: `windows-powershell-smoke` — success.
- No failed jobs or logs require root-cause analysis. These are CI checks only, not owner-machine script execution or Gate 0 evidence.
- Re-fetched and confirmed the following tracked files have unchanged blob SHAs: Gate 0 collector `5a894284494dc1f4097e319a38818fbcced41198`; database exporter `85b02ff978d1ed642ed3358334cc82acf7f26372`; public-data launcher `ef04faead89dacc7707ecb518ab7a3448d5b958f`; Windows smoke workflow `7b8f3debaee1744c8708c18d15b00e2c8e48ed9b`.

### Current execution host — rechecked

- Host is Linux x86_64, not the owner's Windows device.
- Present: `git`, `python3`, `node`, `npm`.
- Absent: `pwsh`, `powershell`, Supabase CLI, Docker, Podman, `psql`, `pg_dump`, `pg_restore`, PostgreSQL server/`initdb`, Deno, GitHub CLI, Codex CLI, Cursor, Aider, OpenCode, and VS Code CLI.
- No environment variable names with Supabase/database/PostgreSQL/Docker/GitHub prefixes were present; values were not inspected.
- No owner-PC filesystem, PowerShell session, local terminal bridge, or Computer Use action is exposed to this browser session. The cloud terminal is not the owner machine.

### Official local execution options assessed

1. **Preferred when available — ChatGPT Desktop Computer Use on Windows.** OpenAI documents Windows/macOS desktop support in supported regions. It requires the desktop app, a thinking effort above Instant, and enabling Settings → Computer use → Any App (or following the app's install/setup prompt). Windows operation uses the active foreground desktop. This feature is not connected to the current browser session; availability must be checked in the desktop app. Official guide: https://learn.chatgpt.com/docs/computer-use
2. **Fallback — local Codex CLI.** OpenAI documents local terminal work and ChatGPT sign-in; Codex is included on Free with limited usage. This is an optional owner-controlled local agent, not a connection currently available to this session and not a reason to redesign the existing scripts. Official guide: https://learn.chatgpt.com/docs/codex/cli and https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan
3. **Not selected — persistent self-hosted GitHub Actions runner on the owner's everyday PC.** GitHub runners receive and execute assigned workflow jobs; although they communicate outbound to GitHub, this creates a remote job-execution surface on the owner machine. Do not install one on the everyday PC for Gate 0. Reconsider only with an isolated, disposable VM/ephemeral runner and a separate security review. Official reference: https://docs.github.com/en/actions/reference/runners/self-hosted-runners

### Gate 0 status and next execution

- Gate 0 remains **NOT CLOSED**. No Management API backup-list/PostgREST response, private SQL export, owner-machine SHA-256 manifest, or PG17 restore evidence was produced.
- The two existing Windows scripts remain **VERIFIED BUT NOT LIVE**; their static parsing/safety tests remain DONE for the exact CI head above.
- Local Windows execution and PG17 restore remain **BLOCKED** by the missing owner-controlled local connection and absent export artifact. Do not repeat CI or recreate scripts.
- No Supabase production mutation, migration, deployment, secret/Auth/RLS/grant change, scheduler activation, spend, trading, signing, or transaction occurred.

**Next highest-priority task:** connect this same conversation to ChatGPT Desktop Computer Use on the owner's Windows device if the feature is available and authorized. Then inspect the existing PowerShell 7 / Supabase CLI / Docker prerequisites once and execute the existing read-only Gate 0 collector and private exporter through their secure local prompts. If Computer Use is unavailable, use an already-installed owner-approved local terminal agent or existing scripts as the final manual fallback. Restore only after a private export exists, and only into a disposable Supabase-compatible PostgreSQL 17 environment.

## 9. Local Operator bootstrap and Gate 0 security hardening — 2026-12-25 WITA

### Baseline and current-head CI

- Inspected PR #8 after the previous checkpoint. Implementation parent head: `42ed71256973075f3ad585896de3fd2c9561ec6c`.
- PR #8 remains Open / Draft / Unmerged; base `feat/supabase-paper-ledgers).
- Exact-head repository run [51621951125](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51621951125): `python-tests`, `deno-edge-function-check`, `windows-gmgn-encryption` all Success.
- Exact-head Windows smoke run [51621950958](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51621950958): `windows-powershell-smoke` Success.
- Total exact-head CI: **4/4 Success**. The Windows smoke parsed all three scripts, passed Local Operator and BitLocker static assertions, and completed the deterministic offline launcher smoke. This is CI evidence, not actual execution on the owner's computer.

### Local Operator implementation (source committed; not yet run locally)

- Added `scripts/windows/Invoke-IZILocalOperatorPreflight.ps1`, blob `b7cc88b1b7cefdbc9532e83fb47e967e28f1ae3e`.
- Read-only inventory covers Windows/PowerShell, Git, Node/npm, Codex, Supabase CLI, Docker, PostgreSQL client/server utilities, Deno and GitHub CLI version/presence; Docker Engine reachability via the local Windows named pipe; Docker Compose version; Git branch/head and dirty-path count (without listing local file names); ChatGPT/Codex app/process presence without reading auth stores; IPv4 loopback bind availability for ports 54320–54329; LOCALAPPDATA disk capacity and BitLocker.
- The preflight performs no installation, network request, credential-store inspection, database connection or data access. It writes a timestamped JSON report outside the repository at `%LOCALAPPDATA%\PROJECT-IZI\Operator\Reports`, with restrictive ACL.
- Status: **VERIFIED BUT NOT LIVE** — PowerShell parsing and static safety contract pass in Windows CI; the preflight has not run on the owner's Windows device and no local inventory report exists.

### Export encryption fail-closed guard

- Updated `scripts/windows/export-izi-manual-database-backup.ps1`, blob `e454a00d7fd08bff90ac48a092130986877d63a3`.
- Before backup-directory creation, credentials prompts, API access, or CLI execution, it now requires `Get-BitLockerVolume` on the exact fixed backup volume and verifies `VolumeStatus=FullyEncrypted`, `ProtectionStatus=On`, and `EncryptionPercentage=100`. Missing cmdlet, access/query errors, absent result, or any other state stops export with an explicit no-export error.
- Existing collector is unchanged: `scripts/windows/get-izi-gate0-evidence.ps1`, blob `5a894284494dc1f4097e319a38818fbcced41198`.
- Windows workflow updated to parse and statically verify the preflight and the exporter guard, blob `c6f45b0fcc5736195c0f0628488b35c33bbc6c77`.
- Status: source/CI safety contract **DONE**; owner-volume BitLocker state **BLOCKED / NOT CHECKED** because no local Windows connection is available. Exporter is fail-closed; do not bypass it.

### Live Supabase read-only recheck

- Supabase connector rechecked project `uwbcujjekbxtieockjyd`: `ACTIVE_HEALTHY`, Singapore `ap-southeast-1`, PostgreSQL `17.12.0.009).
- Organization `jxithxxmdsfjwrowpcgd` remains Free (`tier_free`); branches list remains empty.
- Connector tool list does not include the Management API backup-list or PostgREST-configuration GET operations. No PAT was available in this session.
- No actual backup metadata or PostgREST settings were captured. No private SQL dump or database backup SHA-256 manifest exists. No restore was run.

### Official local-agent availability correction

- Current OpenAI documentation says the new ChatGPT desktop app is available globally on Windows/macOS and includes Chat, Work and Codex. Codex is included in Free with limited usage; **Codex Cloud is not included in Free**. The previous section's Computer Use setup/menu text is historical and should not be treated as the only current path.
- The intended Windows path is the official new ChatGPT desktop app → Codex mode → open the existing local repository. An already-installed official Codex CLI is an alternative. Current official Codex CLI release shown by the OpenAI changelog on 2026-12-23 is `0.180.0`; its documented npm package is `@openai/codex@0.180.0). **No installation or authentication was performed.** The owner's Windows software state is unknown; do not install until local access and current prerequisites are visible and the per-user installation impact is explained.
- Official references:
  - New desktop app: https://help.openai.com/en/articles/20001276-moving-to-the-new-chatgpt-desktop-app
  - Codex plan availability: https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan
  - Codex CLI: https://learn.chatgpt.com/docs/codex/cli
  - Codex CLI version changelog: https://learn.chatgpt.com/docs/changelog
  - BitLocker query fields and mount-point syntax: https://learn.microsoft.com/en-us/powershell/module/bitlocker/get-bitlockervolume

### Execution host and blockers

- This session remains a Linux cloud execution environment, not the owner's Windows machine. No owner-PC terminal/filesystem or connected Computer Use/Codex-local bridge is exposed. No PowerShell, Docker, Supabase CLI, PG17 local tools or BitLocker report can be run here.
- Local Operator is **VERIFIED BUT NOT LIVE**. Gate 0 metadata/export/restore remain **BLOCKED**.
- No credential was read or printed; no software was installed; no production mutation, deployment, migration, Auth/RLS/grant/config/secret change, scheduler action, spending, trading, signing or transaction occurred.

**Next priority:** connect this conversation to the owner-controlled Windows ChatGPT desktop Codex workspace (or an already-installed official Codex CLI) with access restricted to the repository folder. Run the new read-only local preflight first; preserve any dirty working tree. Proceed to the existing Management API collector only after confirming the actual tools and token scope. Run the exporter only after its BitLocker guard passes. Restore only after a real private export exists, and only in a fresh disposable Supabase-compatible PostgreSQL 17 environment.

## 10. Discovery provenance cap fix — 2026-12-25 WITA

### Implementation
- Reviewed the current `mergeDiscoveryCandidates` implementation and found a provenance-loss edge case: once the unique-candidate limit was reached, iteration stopped before later feeds could add source labels or GeckoTerminal pool evidence to an already-selected mint.
- Updated `supabase/functions/_shared/discovery-candidates.ts` so the unique-mint cap remains strict while already-selected mints continue to collect source provenance/evidence from every feed.
- Added a regression case in `supabase/functions/_shared/discovery-candidates_test.ts` proving that a later GeckoTerminal feed can enrich an already-selected mint after the cap is full, while a new mint beyond the cap is still rejected.
- Implementation commit: `b8e9ae4f2766ce6bf9c3cf989403e437a2c914c7` (`fix(izi): preserve discovery provenance at candidate cap`).

### Verification
- Re-fetched both modified files from the working branch and verified the new implementation and regression test are present.
- PR #8 remained Open / Draft / Unmerged; branch remained `chore/runtime-source-reconcile-v13`.
- GitHub Actions for implementation SHA `b8e9ae4f2766ce6bf9c3cf989403e437a2c914c7` were triggered: repository checks run `51708845795` and Windows smoke run `51708845700`. At the time of this checkpoint update, both were still In Progress; do not mark them passed until their exact-head conclusions are verified.
- No local Windows task, Supabase Production mutation, migration, deployment, scheduler activation, secret change, or trading action was performed.

**Next action:** verify all GitHub Actions against the current PR head after this checkpoint commit. Continue with the next independent remote implementation task; keep owner-PC Gate 0 backup/export/restore work blocked until a supported local Windows execution path is actually attached.

## 11. Base-token screening and evidence retention — 2026-12-25 WITA

- Corrected DexScreener pair selection to use only pairs whose base token matches the candidate. Quote-only matches remain INCOMPLETE to avoid attributing another token's price and trade direction.
- Retained discovery evidence through pair lookup success, failure and missing-pair paths. The earlier candidate-cap fix remains in place.
- Rejected invalid, negative and fractional trade counts from WATCH evidence, and added regression tests.
- Twelve targeted tests passed using a local Node TypeScript compatibility harness. Native Deno checks are covered by the GitHub Actions run for the implementation commit.
- No live ingestion, production changes or trading occurred.

## 12. Wallet sample metadata safety — 2026-12-25 WITA

- Base-token screening commit `c862e73e9ce78e4f3915d5bb53e89ecb1b79ea98` passed all four exact-head CI jobs in runs 51709120706 and 51709120656.
- Missing or malformed token-balance metadata now yields an unknown delta. Partial wallet samples retain their completeness indicator and do not generate candidate tags or same-slot clusters.
- Added regression tests for missing metadata and suppressed tags. Nine Helius tests passed through the local Node compatibility harness and 16 Python ingestion contract tests passed. Native Deno and full CI verification follow on the implementation commit.
- Balance changes may include transfers. No live ingestion or production changes were performed.


## 13. Helius transaction time and slot validation — 2026-12-25 WITA

- Fixed a provenance-quality gap where Helius `blockTime` and `slot` were coerced with generic number conversion before they could influence early-entry and same-slot cluster labels.
- Added `safeUnixTimestampSeconds` and `safeSolanaSlot`; only positive safe-integer JSON numbers are accepted. Numeric strings, fractions, nonpositive values, unsafe integers and non-finite values are treated as unavailable.
- Wallet first-observed timestamps and slots now use these validators; same-slot clusters exclude records with invalid/missing slots.
- Regression coverage was added for valid values and malformed values, including fractions, strings, zero, negatives, unsafe integers and Infinity.
- Implementation commit: `c79e3b67b3871685ae8800a27c8d8c9e12a9941f` (`fix(izi): validate wallet chain time and slot metadata`).
- Exact-head CI passed 4/4: repository run [51713130129](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51713130129) (Python, Deno and Windows SQLCipher) and Windows smoke run [51713130068](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51713130068).
- No live ingestion, production data change, deployment, migration, scheduler activation or trading occurred.

## 14. Market-provider identity and numeric validation — 2026-12-25 WITA

- DexPaprika normalization now requires the returned token `id` to exactly match the requested Solana mint; GeckoTerminal normalization requires `data.attributes.address` to match the requested mint.
- Negative market values are normalized to `null`; buy/sell counts must be nonnegative safe integers. Invalid values contribute to `missing_fields` and partial completeness rather than being treated as usable evidence.
- Added regression tests for provider token-identity mismatch, negative market values, and fractional/negative trade counts. New mismatch codes are retained only through the safe provider-error allowlist.
- Implementation commit: `6b32d332adb5c635aefcc452e2ed6c699fd35957` (`fix(izi): validate market provider token identity`).
- Exact-head CI passed 4/4: repository run [51713283287](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51713283287) and Windows smoke run [51713283307](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51713283307).
- No production configuration, database, migration, deployment or live-ingestion change occurred.

## 15. Strict JSON numeric-type validation for market providers — 2026-12-25 WITA

- DexPaprika and GeckoTerminal metric parsers now accept only finite JSON numbers or nonempty numeric strings. They no longer coerce booleans, whitespace-only strings, objects or other JSON types into numeric market values.
- Added provider-specific regression tests for boolean, whitespace and object inputs; invalid values remain `null` and the record remains partial.
- Implementation commit: `97a7f325594162642029da53c97ef39e264ef6d8` (`fix(izi): reject coerced provider metric values`).
- Exact-head CI passed 4/4: repository run [51713478452](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51713478452) and Windows smoke run [51713478454](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51713478454).
- No live ingestion, Supabase production mutation, migration, deployment or trading occurred.

## 16. Remote engineering checkpoint — implementation head 97a7f325 — 2026-12-25 WITA

- At this checkpoint, implementation head was `97a7f325594162642029da53c97ef39e264ef6d8` on `chore/runtime-source-reconcile-v13`; base remained `feat/supabase-paper-ledgers`.
- PR #8 remains Open / Draft / Unmerged. Exact-head CI passed 4/4 in repository run `51713478452` and Windows smoke run `51713478454`.
- Re-fetched and verified the current implementation/test files from GitHub after pushing the commits. The changes are staged source only; no function deployment or production migration was run.
- Read-only Supabase recheck: project `uwbcujjekbxtieockjyd` is `ACTIVE_HEALTHY`, Singapore `ap-southeast-1`, PostgreSQL `17.12.0.009`, Free tier. The 13 public application tables returned by the connector all had RLS enabled and zero rows at the time of this read-only check.
- Local Windows PowerShell/BitLocker, Management API backup evidence, private database export and PostgreSQL 17 restore remain separate Gate 0 dependencies; none is proven by GitHub CI or these remote source changes.
- No production DDL, DML, Auth/RLS/grant/config/secret change, deployment, scheduler activation, live ingestion, wallet signing or trade occurred.


## 17. Internal RPC/Auth response-body timeout hardening — 2026-12-25 WITA

- Found that the previous worker `fetchWithTimeout` cleared its AbortController timer immediately after response headers arrived. The subsequent bounded body reads in `rpcService` and `resolveSessionOwner` therefore were not covered by the advertised request timeout.
- Added shared `fetchBoundedText`: one AbortController timeout remains active across request headers and successful response-body consumption; responses are byte-bounded; non-success and 204 bodies are cancelled without parsing or retaining untrusted details; aborts are reduced to `UPSTREAM_TIMEOUT`.
- Switched the internal Supabase RPC and Auth user lookup callsites to the new helper with 65,536-byte and 32,768-byte limits respectively. REST write/delete/update calls that request `return=minimal` do not read bodies and remain unchanged.
- Added deterministic regression tests for successful bounded reads, cancellation of non-success bodies, a stalled response body that must abort, and invalid timeout rejection before network invocation.
- Implementation commit: `55411c66ab559450ec13768dbddee2a23a7d586f` (`fix(izi): keep internal response body reads timed`).
- Exact-head CI passed 4/4: repository run [51714057829](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51714057829) and Windows smoke run [51714057779](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51714057779).
- No production deployment, migration, database write, Auth/RLS/grant change, scheduler activation, live ingestion or trading occurred.

## 18. Current remote engineering checkpoint — 2026-12-25 WITA

- Current source head: `55411c66ab559450ec13768dbddee2a23a7d586f` on `chore/runtime-source-reconcile-v13`; base is `feat/supabase-paper-ledgers`.
- PR #8 remains Open / Draft / Unmerged. All four exact-head CI jobs passed: `python-tests`, `deno-edge-function-check`, `windows-gmgn-encryption`, and `windows-powershell-smoke`. Evidence: repository run `51714057829`; Windows smoke run `51714057779`.
- Implementation commits `c79e3b67`, `6b32d332`, `97a7f325`, and `55411c66` are on the branch with regression tests and have been re-fetched from GitHub.
- Source remains staged only. No Supabase Edge Function was deployed; no production schema, data, Auth, RLS, grants, PostgREST configuration, project secret, scheduler or trading state was changed.
- Gate 0 remains NOT CLOSED. Owner-Windows preflight/BitLocker, actual Management API backup/PostgREST evidence, private encrypted database export, SHA-256 backup manifest and PostgreSQL 17 disposable restore remain unverified and are not satisfied by CI.

## 19. Market-score eligibility and wallet evidence-window audit — 2026-12-25 WITA

- Audited `izi_market_v2` and found that its numeric score was still emitted when the screening status was `INCOMPLETE`. The formula includes pool age, but pool-creation time was not part of the completeness gate.
- Screening now requires a valid positive pool timestamp, positive price, liquidity, 1h volume, valid buy/sell counts, and the existing numeric thresholds before exposing a numeric score. Incomplete or threshold-failing records emit `score: null` and `score_eligible: false`; a missing timestamp is explicitly recorded as `pool_creation_time_missing`.
- Added Deno regression tests for incomplete metrics, insufficient trade sample, missing pool age, and eligible WATCH scoring.
- Audited wallet history and found that the previous `sortOrder: "asc"` request returned the oldest bounded transactions; the repeated-inflow label was therefore being computed from historical transactions rather than current activity.
- Wallet analysis now uses the oldest-first sample for launch timing and same-slot evidence, plus a newest-first sample for recent positive balance inflows when Helius reports a pagination cursor. If the first page is the complete history, it is reused instead of making a duplicate request.
- Renamed the repeated-wallet label to `repeat_positive_balance_inflow_candidate`. This describes observed balance changes, not verified buys or swaps; transfers may also produce these changes. Historical and recent sample completeness are tracked separately.
- Added regression tests for independent historical/recent sample gates and pagination-cursor validation; the Python source contract now checks the actual sample-selection logic.
- Recalculated worst-case Helius Free usage for two eligible tokens: up to 63 credits/token, 126 credits/run, and approximately 181,440 credits over 30 days at one run every 30 minutes (about 18.1% of a 1-million-credit monthly allowance). This is a configured upper-bound estimate, not measured usage.
- Implementation commits: `98bd330da9e3ecd4bfc26168bd5cc7e0936a41fd` and `86b3b01fae3a60c95727b84bd34d4551a283a6ed`; test-contract correction: `af622b4b07a28250acdc9697f3a0dc5b0d23f6b1`.
- Exact-head CI passed 4/4 on `af622b4b07a28250acdc9697f3a0dc5b0d23f6b1`: repository run [51725420649](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51725420649) (Python, Deno and Windows SQLCipher) and Windows smoke run [51725420637](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51725420637).
- PR #8 remains Open / Draft / Unmerged. The implementation remains staged source only; no Supabase production migration, deployment, live ingestion, scheduler activation, secret/configuration change, or trading action occurred.
- Gate 0 remains NOT CLOSED: owner-Windows BitLocker/preflight, Management API evidence, private export/checksum manifest, and PostgreSQL 17 disposable restore have not been executed.

## 20. Downstream market and wallet contract hardening — 2026-12-25 WITA

- Continued from checkpoint `af3d50fb338ba435342e8c7b219e153b014059fb`; verified PR #8 branch `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`, Open / Draft / Unmerged.
- Audited repository consumers of `screening.score`, `screening.status`, `score_eligible`, `formula_version`, `candidate_tags`, and wallet sample completeness fields. No first-party UI in this repository currently consumes the new `izi_market_v2` / IZI wallet heuristics contract; `apps/gmgn_screener` is a separate GMGN read-only feed and was intentionally not changed.
- Found three `izi-free-ingest` fallback paths that marked `INCOMPLETE` candidates with `score: 0`, plus a sorting comparator that converted null/missing scores to zero. Replaced fallback payloads with an explicit `INCOMPLETE`, `score: null`, `score_eligible: false`, `evidence_complete: false`, `formula_version: izi_market_v2` contract.
- Added reusable screening eligibility and stable ranking helpers. Only a `WATCH` candidate with `score_eligible: true`, `evidence_complete: true`, exact `izi_market_v2` formula version, and finite numeric score in [0, 100] enters ranking. Ineligible/unranked candidates retain discovery order after the eligible group; null is not coerced to zero. The scoring formula itself was not changed.
- Applied the same strict eligibility predicate to bounded market cross-check selection and Helius wallet-analysis selection. Added `market_screening_summary` to the ingestion API response and persisted run summary with total, eligible WATCH, incomplete, and unranked counts.
- Wallet records now include `historical_window_has_more`, `recent_window_has_more`, and `analysis_completeness_scope = bounded_sample_only_not_lifetime_history`. Policy text explicitly states that positive balance deltas may be transfers and are not verified buys/swaps, Smart Money, coordination, or profit. Existing candidate tag names and historical/recent sample logic were retained.
- Added Deno regression coverage for null-score fallbacks, formula/score eligibility, stable ranking/ties, and summary classification. Added Python source-contract coverage for the downstream screening and wallet metadata, and updated two assertions to reflect the stricter status/label contracts.
- Updated `docs/IZI-FREE-PIPELINE.md` and `docs/IZI-FREE-ONCHAIN-INGESTION.md` with the downstream ranking/API contract, UI/legacy-GMGN separation, wallet pagination fields, bounded-sample completeness semantics, and transfer caveats. No SQL migration was added.
- Implementation commit: `1e76e6f1fcc6a76499ac59532db2eec55e701f50`. Regression-test and pipeline documentation commit: `04c5f46291e80a0cfc32da38a7cd3e61ad6a0ae0`.
- Exact-head CI passed 4/4 on `04c5f46291e80a0cfc32da38a7cd3e61ad6a0ae0`: repository run [51727486675](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51727486675) (Python, Deno, Windows SQLCipher) and Windows smoke run [51727486621](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51727486621). The preceding implementation-only head exposed two stale Python source assertions; both were corrected in the test/docs commit and the full test jobs then passed.
- Changes are staged source only. No Supabase production migration, deployment, live ingestion, scheduler activation, Auth/RLS/grant/config/secret change, production data mutation, wallet signing, trading, merge, or Draft-to-Ready action occurred. PR #8 remains Open / Draft / Unmerged.
- Gate 0 remains NOT CLOSED and is separate from this task: Windows owner-local execution, BitLocker verification, Management API evidence, encrypted private database export, SHA-256 backup manifest, and PostgreSQL 17 disposable restore remain unverified.
## 21. Local snapshot consumer and PostgreSQL 17 runtime contract verification — 2026-12-25 WITA

- Continued from section 20 at exact parent `ce10b079c7c4e114914971976f6fb2470ba73859`; verified branch `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`, PR #8 Open / Draft / Unmerged.
- Added the first-party staged local dashboard under `apps/izi_dashboard`, kept separate from the legacy `apps/gmgn_screener` GMGN-only app. The dashboard authenticates the existing owner account and requires server-managed `app_metadata.project_role = izi_owner_console`; database reads remain subject to owner-scoped RLS. No owner_id filter is used as an authorization substitute.
- The UI reads `izi_ingestion_runs` and DexScreener `market_candidates` / Helius `wallet_activity` snapshots. It revalidates the strict `izi_market_v2` eligibility contract in the browser: WATCH, score_eligible=true, evidence_complete=true, exact formula version, and finite numeric score in [0, 100]. INCOMPLETE and UNRANKED remain distinct, visible and unscored; eligible WATCH items sort descending with stable ties.
- Wallet candidate labels are rendered only as IZI heuristics with historical/recent bounded-window metadata. No claim of verified purchase, Smart Money, KOL, Sniper, Insider, bundling, coordination, or profitability is made. No trading, signing, credential-management, role-management, signup, or scheduler controls were introduced. Dashboard tokens are held in tab memory rather than localStorage; the owner must explicitly request a single manual ingestion cycle after the required schema/function are available. No auto-ingestion runs on load.
- Added `apps/izi_dashboard/contract.test.cjs` with six Node contract tests covering strict eligibility, null-score handling, INCOMPLETE/UNRANKED distinction, stable ordering/ties, snapshot wrapper/provenance extraction, candidate summary, and persisted run summary. Local Node execution passed **6/6**; the same test is included in Linux and Windows workflow jobs.
- Expanded `supabase/tests/izi_free_pipeline_rls_smoke.sql` to seed disposable fixtures for eligible WATCH, INCOMPLETE/null score, invalid WATCH/unranked, DexPaprika + GeckoTerminal validation, GeckoTerminal discovery, and bounded Helius wallet samples. It validates persisted `market_screening_summary`, snapshot payload shape, provider coexistence, unique record indices, least-privilege writes, and isolation between two Auth owners. Transaction is rolled back after test.
- Changed the repository CI's disposable PostgreSQL service from major version 16 to 17 to match the target project's PostgreSQL major version. This is GitHub Actions test infrastructure only; no production migration or database change was made.
- Commit `ce10b079c7c4e114914971976f6fb2470ba73859` (`feat(izi): add local snapshot dashboard and runtime contract tests`) contains the UI, RLS/persistence regression, PG17 workflow update, and pipeline documentation update.
- Exact-head CI for `ce10b07`: repository jobs `python-tests` (including PostgreSQL 17 migration/RLS smoke and dashboard Node tests) and `deno-edge-function-check` completed **Success** in run [51731243558](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51731243558). The `windows-gmgn-encryption` job and separate `windows-powershell-smoke` job were still **Queued** at the last check (run [51731243590](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51731243590)); no Windows pass or failure is claimed until GitHub reports a completed conclusion.
- **Hosted runtime remains NOT VERIFIED / BLOCKED:** read-only Supabase inspection confirms the Singapore project is ACTIVE_HEALTHY but has no development branches, no `izi_ingestion_runs` / `izi_onchain_snapshots` tables, and no deployed `izi-free-ingest` function (only legacy/older functions are active). No suitable disposable nonproduction project/branch was found. Therefore the dashboard is staged source and cannot yet read live IZI snapshots or invoke a deployed worker. Do not deploy the worker or apply the migration to production as a workaround; first establish a verified genuinely zero-cost nonproduction target and its explicit deployment gate.
- No production deployment, migration, table creation, Auth/RLS/grant/config/secret change, scheduler activation, provider invocation, live ingestion, signing, trade, merge, or Draft-to-Ready transition was performed. PR #8 remains Open / Draft / Unmerged. Gate 0 is unchanged and remains NOT CLOSED.

## 22. Environment-separated runtime source and scheduler NO-GO — 2026-12-25 WITA

- Continued from section 21 using the verified PR #8 branch head 8964904a. Final implementation head for this work is 4db59bcb29b57fae970ba8085ee33d8624dcf922 on chore/runtime-source-reconcile-v13; base remains feat/supabase-paper-ledgers.
- PR #8 remains Open / Draft / Unmerged. The branch was advanced only through source, tests, workflow, and documentation commits. No merge, Ready-for-Review, or branch change occurred.
- Added explicit dashboard environment build configuration under apps/izi_dashboard. The committed Singapore project URL/key have been removed from config.js. build-config.cjs requires IZI_ENVIRONMENT, IZI_SUPABASE_PROJECT_REF, IZI_SUPABASE_URL, and IZI_SUPABASE_PUBLISHABLE_KEY; runtime-config.js is generated locally and ignored by Git. A failed rebuild removes any stale generated runtime-config.js so a prior environment cannot remain active after invalid configuration. The validator rejects missing/unknown environments, malformed keys, secret/service-role credentials, non-loopback local HTTP targets, and URL/project-ref mismatch. No Singapore or EU fallback is present.
- Added a shared Edge Function project-runtime-config validator. The staged worker now reads the Supabase-provided SUPABASE_URL and publishable-key environment, requires IZI_ENVIRONMENT, IZI_EXPECTED_PROJECT_REF, and an exact IZI_ALLOWED_ORIGINS JSON allowlist, and verifies the URL host against the expected 20-character project reference. Legacy anon JWT compatibility is limited to decoded role=anon; service-role JWTs are rejected. Missing or invalid configuration returns a generic 503 before authentication, provider or database work. The service-role/secret worker credential path remains server-side and was not moved into the browser.
- Added local-only supabase/functions/.env.example and docs/IZI-ENVIRONMENT-CONFIGURATION.md. The EU project remains only a candidate; no project is selected or configured as staging by this change. Any hosted environment settings still require separate owner approval.
- Replaced the active scheduler migration body with a deliberate unconditional IZI_SCHEDULER_NO_GO exception. It creates no pg_cron/pg_net extension, schema, Vault token, cron job, or HTTP request. CI now expects this failure and tests the absence of scheduler side effects; the prior cron/pg_net interface mock is no longer installed by the CI workflow. Scheduler remains NO-GO.
- Corrected the stale PostgreSQL 16 CI statements in docs/IZI-PRODUCTION-DEPLOYMENT-RUNBOOK.md and docs/IZI-PRODUCTION-MIGRATION-RECONCILIATION.md to PostgreSQL 17, consistent with the repository workflow service image postgres:17. Added regression assertions for the PG17 documentation/workflow contract.
- Added dashboard runtime config tests covering local development, development/staging/production separation, missing or invalid environment, mismatched URL/ref, invalid/secret keys, non-loopback HTTP, and no committed-project fallback. Added Deno tests for project binding, local-only null-origin support, allowed origins, anon-key compatibility, and service-role rejection.
- Implementation commit: fef98b247382de1fda2e1128ca38c3b951952c3f. Dashboard contract test correction: 4db59bcb29b57fae970ba8085ee33d8624dcf922.
- Exact-head repository CI passed all 3 jobs on 4db59bcb in run [51741261613](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51741261613): python-tests, deno-edge-function-check, and windows-gmgn-encryption — all Success. This includes disposable PostgreSQL 17 migration/RLS/drift checks, dashboard Node contracts, complete offline tests, Deno type-check and unit tests, and Windows SQLCipher/encryption/integration tests.
- Exact-head Windows smoke workflow [51741261772](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51741261772) completed windows-powershell-smoke — Success. Total exact-head workflow result: 4/4 jobs Success.
- Verification boundary: this is source/CI evidence only. No Supabase Management API/connector read, project setting, database, Auth, RLS, grant, Vault, secret, migration execution, Edge Function deployment, scheduler activation, ingestion, or trading action was performed in this session.
- Singapore remains production and read-only. EU remains an undesignated staging candidate. Hosted runtime remains NOT VERIFIED / NOT LIVE; no hosted worker or dashboard connection is claimed. Gate 0 remains NOT CLOSED with owner-local encrypted export and disposable PostgreSQL 17 restore evidence still outstanding. Scheduler remains NO-GO.
- No Phase 2 action was initiated or authorized by this implementation session.

- Final environment-builder hardening: writeRuntimeConfig removes a previously generated runtime-config.js if validation or file writing fails; the new Node regression test proves an invalid environment switch cannot leave an old project configuration active. This was added after the first 4/4 CI pass and is included in the final source commit below.

## 23. Cross-tree environment and credential source audit — 2026-12-26 WITA

- Started from the re-verified PR #8 HEAD bde1514bdf238e3440e321375bad1aa3067d877d; branch chore/runtime-source-reconcile-v13, base feat/supabase-paper-ledgers. Current implementation head is a3c34a0b86f8d8f2c89d77b8b0725f033e9e286f.
- PR #8 remains Open / Draft / Unmerged. Changes in this session were limited to source, regression tests, workflow and documentation.
- Audited the local dashboard, shared project runtime contract, main free-ingest worker, provider-credentials worker, other active Edge Function entrypoints, isolated rollback package, Gate 0 Windows helpers, relevant Python Supabase client, environment docs, production runbook, recovery-package README, CI and execution-state. The recovery archive was treated as immutable historical capture, not an active deployment source.
- Found and removed the remaining static Singapore publishable-key and CORS-origin defaults from supabase/functions/izi-provider-credentials/index.ts. It now consumes the same validated Supabase project URL/public-key runtime and requires explicit IZI_ENVIRONMENT, IZI_EXPECTED_PROJECT_REF, and exact IZI_ALLOWED_ORIGINS. Missing/mismatched config returns a generic 503 before handling the request. Auth and Vault RPC fetches use fetchBoundedText, keeping the timeout active through bounded body consumption.
- Found the same static project/key defaults in both isolated rollback entrypoints. They now use a self-contained copy of the shared runtime validator; that copy is byte-identical to the main worker helper. The rollback handler requires a nonempty exact origin allowlist, emits CORS headers only for a listed origin, and no longer implicitly permits every opaque null origin. Opaque null remains restricted to explicit local development by the shared validator.
- Added cross-tree regression coverage for browser-executable frontend sources, all four active Edge entrypoints, both rollback entrypoints, generated dashboard runtime-file ignore/stale-file cleanup, project/key hardcodes, and consistency of the rollback validator. Extended the scan to the Python Supabase REST client (explicit environment URL/key, authenticated-user JWT, rejection of secret/service-role credentials), local operator launcher/preflight scripts, and IZI CI workflows; existing source-contract tests explicitly include provider-credentials.
- The two Gate 0 evidence/export scripts intentionally retain the immutable Singapore production project reference and region. Their top-level parameter block is empty; tests disallow project-ref/region/remote override parameters and require Management API GET-only behavior plus the explicit CLI --remote identity. This is an intentional production recovery boundary, not an application environment default. Rollback CLI commands are documented as production-only owner-authorized operations, not staging configuration.
- Updated the rollback README, environment configuration guide and production runbook to distinguish runtime configuration from the pinned production recovery tools and historical recovery archive.
- Exact-head repository workflow run [51817829821](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51817829821) on a3c34a0: python-tests, deno-edge-function-check, and windows-gmgn-encryption all completed Success. Python coverage includes the new cross-tree scan, 159 offline unit tests, disposable PostgreSQL 17 migration/RLS/drift checks and the expected scheduler NO-GO/no-side-effect assertion. Deno checks include both active workers and isolated rollback validators/tests. Windows checks include SQLCipher/encryption, dashboard contracts and repository tests.
- Exact-head Windows smoke run [51817829830](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51817829830) completed windows-powershell-smoke — Success. Total exact-head CI: 4/4 Success.
- Implementation commit 50b08442807d27eb8a658cf339727a4447fa382e; follow-up verification/fixture commits ce0484e8dafe44d06b7db73023728c6b0244bf78, 71b1b0966fc2b61cf68d370e55dfbecd2f3168fd, bc23d58951f4b9a4e695610fa43febc32705ab47, and a3c34a0b86f8d8f2c89d77b8b0725f033e9e286f.
- Verification boundary: this section records source and CI evidence only. No Supabase connection/API, project settings, database, Auth, RLS, grants, Vault, secrets, migration execution, Edge Function deployment, scheduler activation, ingestion, wallet signing, trading, merge, or Draft-to-Ready transition occurred.
- Singapore remains production and read-only. EU remains an undesignated staging candidate. Hosted runtime is still NOT VERIFIED / NOT LIVE. Gate 0 remains NOT CLOSED. Scheduler remains NO-GO. Phase 2 remains NOT AUTHORIZED.

## 24. Provider integrity, bounded I/O and legacy GMGN gateway audit — 2026-12-26 WITA

- Started from the re-verified PR #8 HEAD e5604ee5480824526f4b1ee6099c64bc8011f46e. The branch remains chore/runtime-source-reconcile-v13, base feat/supabase-paper-ledgers. Source/test implementation was committed as d09831bed3d451d6988238a6ced4b73006cf8e42 and ac5d4d17a19d47c82658848ae2068544c0fff91a; a regression assertion fixture correction followed as 32ed03603f09dec2a72c3320dc3c4317b3978438.
- Re-read AGENTS.md, the full execution-state checkpoint and provider/pipeline/operator documentation. Revalidated PR #8 changed files, exact branch/head, current CI and the full tracked repository tree. PR #8 remains Open / Draft / Unmerged.
- Audited the active free-ingest path and shared provider helpers for authentication, HTTP/RPC status handling, bounded response parsing, request budgets, abort timeouts, pagination, duplicate/idempotency behaviour, owner scoping, retention order, partial-run status and provider provenance. Existing tests cover safe provider error classification, Helius HTTP 401/402/403/429 blocking, oversized and cancelled bodies, timeout behaviour, malformed/missing transaction metadata, owner/mint filtering, pagination cursor semantics, RLS owner scope, idempotent inserts and retention-before-provider execution. The free pipeline continues to use separate provider snapshots and deterministic source provenance; no score formula was changed.
- Found and fixed a market-data integrity bug in Helius mint metadata parsing: the worker coerced missing/malformed decimals to numeric zero. Added safeTokenDecimals, which preserves valid SPL mint decimals 0–255 (including legitimate zero) and returns null for omitted, malformed, fractional, negative, out-of-range or unsafe values. Added a Deno test covering valid boundaries and malformed inputs; extended the Python ingestion contract and the on-chain ingestion documentation.
- Audited the separate legacy gmgn-readonly Edge Function because it remained an active worker/consumer in this repository. It previously parsed request JSON and read GMGN, key-verification, Vault and PostgREST response bodies without enforcing stream byte bounds, then sometimes forwarded raw provider/database diagnostics. It now caps the request at 32 KiB, GMGN success responses at 2,000,000 bytes, key-verification responses at 256 KiB, Supabase Vault RPC responses at 65,536 bytes and minimal insert responses at 4,096 bytes. Shared readBoundedText/fetchBoundedText helpers keep abort timeouts active through body consumption; non-success response bodies are cancelled without being exposed. Provider/database errors are reduced to safe status/error codes. Successful GMGN data shape, query-only routes, Vault usage, authentication flow and the legacy app's separation from the new IZI dashboard remain intact.
- Added regression contracts to tests/test_deployed_gmgn_runtime_contract.py for bounded incoming and upstream bodies and for non-disclosure of raw provider/database error bodies. The existing bounded-response Deno tests exercise byte counting, cancellation of oversized/non-success streams and timeout during body consumption.
- No provider API, paid service, subscription, VPS, proxy, retry loop or usage expansion was introduced. Helius usage caps, provider call caps, source-level retention (14-day snapshots / 90-day run summaries), record byte limits and scheduler NO-GO remain unchanged. No scoring or ranking formulas were changed.
- Exact implementation-head CI on 32ed03603f09dec2a72c3320dc3c4317b3978438: repository workflow run [51820207007](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51820207007) completed python-tests, deno-edge-function-check and windows-gmgn-encryption — all Success. Windows smoke run [51820207024](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51820207024) completed windows-powershell-smoke — Success. Python complete offline suite reported 164 tests; the GMGN local screener suite reported 59 tests. CI also exercised disposable PostgreSQL 17 migration/RLS/drift checks, scheduler NO-GO assertions, Deno type checks and helper tests, SQLCipher and Windows integration. These are repository CI tests only, not hosted Supabase execution.
- Verification boundary: no Supabase connector/API was used; no project settings, database, Auth, RLS, grants, Vault or secrets were read or changed. No production migration, Edge Function deployment, scheduler, live ingestion, trading, wallet signing, PR Ready-for-review transition or merge was performed.
- Singapore remains production and read-only; EU remains an undesignated staging candidate. Hosted runtime remains NOT VERIFIED / NOT LIVE. Gate 0 remains NOT CLOSED. Scheduler remains NO-GO. Phase 2 remains NOT AUTHORIZED.

## 25. Legacy GMGN authenticated-user identity verification and security-boundary audit — 2026-12-26 WITA

- Revalidated PR #8 and started this session from HEAD 97366a89707aa8ee92fa405dd477d943d686e5dd. Read AGENTS.md, the full execution-state through Section 24, the operator/provider/environment documents, relevant Edge Function workers, the project runtime config, source contracts and CI workflow. The branch remains chore/runtime-source-reconcile-v13; base remains feat/supabase-paper-ledgers.
- Audited authentication and privilege flow across izi-free-ingest, izi-provider-credentials, izi-market-free and the separate legacy gmgn-readonly function. The new IZI ingestion/credentials workers already resolve session identity via the project Auth API, use trusted app_metadata for the IZI owner role, and compare it with the server-side unique owner lookup. The market relay is gateway-JWT protected and does not access owner data.
- Found one material inconsistency in legacy gmgn-readonly: it decoded the bearer JWT payload locally and used payload.sub as the p_owner_id passed to server-side service_role Vault RPC calls. The current function was documented/configured with verify_jwt=true, but the handler's own owner identity still came from an unverified decode. Hardened the path so the handler now resolves the bearer through GET /auth/v1/user on the same SUPABASE_URL, using the publishable key, before any Vault read/write/delete call. Auth responses are limited to 32 KiB and the shared bounded fetch keeps an 8-second abort active through body consumption. Non-success, malformed, oversized and timed-out responses fail closed.
- The old local JWT payload decoder was removed. The exact bearer supplied by the request is still passed to PostgREST for user-scoped persistence/RLS; the service-role key remains server-side and is used only for the explicitly typed Vault RPC calls. No browser-supplied owner ID was introduced. Added explicit [functions.gmgn-readonly] verify_jwt = true in supabase/config.toml as a second, gateway-level verification boundary.
- Added Deno regression tests for successful Auth user resolution and correct project URL/headers; missing/malformed bearer rejection without making a request; HTTP 401/403/429 rejection; malformed and oversized Auth response rejection; and timeout while consuming a stalled Auth response. Added Python source contracts proving Auth-derived identity is resolved before Vault access, user JWT remains on RLS-scoped writes, local JWT payload decoding is absent, and verify_jwt=true remains explicitly configured. Updated docs/GMGN-DEPLOYED-SOURCE-RECONCILIATION.md. The legacy GMGN app remains independent from the new PROJECT IZI free market pipeline.
- Audit of the IZI owner/privilege boundary found no additional source defect: manual ingestion resolves an authenticated owner server-side and compares it with the unique app_metadata-designated project owner; internal cron-token path reads its expected token and owner server-side; Vault RPC execute grants remain service_role-only in source migrations; application roles have no direct ingestion-table writes in the staged RLS contract.
- Audit of ingestion status and race/idempotency behavior found no further material issue: each run has a fresh UUID; snapshot event keys include owner/run/provider/dataset/index/record evidence; database uniqueness covers owner/event and owner/run/dataset/record index; retention deletes are filtered by owner and execute before new provider calls; snapshot retention is 14 days and run retention is 90 days. No overlapping-run overwrite or retention race was proven. Provider discovery, market cross-check, fallback, holder and wallet records keep provider/dataset labels and explicit source evidence; the dashboard consumes provider/dataset-specific snapshots. No formula, ranking or provider call-budget changes were made.
- Handler-level test coverage remains less complete than the shared-helper/source-contract coverage: the new tests exercise the Auth resolver independently and static contracts verify that the handler uses it in the correct order, but the full Deno.serve handler and its Vault/PostgREST interactions are not yet covered end-to-end by a fake-fetch integration harness. This is a remaining source-only coverage opportunity, not a demonstrated runtime defect.
- Implementation commits: c9f514f66019ea632fbfcf804ecc886f8111d660 (initial Auth API identity verification), a1bd76c3a687e70283b925e9a9cea4ba0f02d1a3 (bearer-regex correction after re-reading the saved files), and 10cfe51380117338b6cd88e1a67a46f17a4b9d15 (updated the obsolete source assertion to target the shared resolver). The first Windows regression run on a1bd76c failed only because the previous static test still expected the bearer regex to live in gmgn-readonly; the Auth resolver tests and other new contracts passed. That stale assertion was corrected; the failure is not hidden or represented as a successful run.
- Exact-head CI for implementation commit 10cfe51380117338b6cd88e1a67a46f17a4b9d15: repository workflow [51866729900](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51866729900) completed python-tests, deno-edge-function-check and windows-gmgn-encryption — all Success. Windows smoke [51866729915](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51866729915) completed windows-powershell-smoke — Success. The Python workflow reported 167 complete offline tests and 59 GMGN local screener tests; Windows reported the same 167 repository and 59 GMGN tests. Deno test logs show the new Auth resolver success/failure/timeout cases passing. Disposable PostgreSQL 17 migration/RLS/drift checks, scheduler NO-GO, SQLCipher and Windows integration also passed. These remain CI/source proofs, not hosted Supabase execution.
- Verification boundary: no Supabase connector/API or production environment was accessed. No project settings, database, Auth, RLS, grants, Vault, secrets, migrations, Edge deployment, scheduler, ingestion, trading, wallet signing, PR Draft/Ready status transition or merge occurred. No paid service, VPS or proxy was added.
- Singapore remains production and read-only. EU remains an undesignated staging candidate. Hosted runtime remains NOT VERIFIED / NOT LIVE. Gate 0 remains NOT CLOSED. Scheduler remains NO-GO. Phase 2 remains NOT AUTHORIZED.

## 26. Legacy GMGN request-handler integration harness — 2026-12-26 WITA

- Revalidated PR #8 at implementation HEAD `0b8a6fe6ce0c60911cbb93281ecf441e0048d968`; branch remains `chore/runtime-source-reconcile-v13`, base remains `feat/supabase-paper-ledgers`, PR remains Open / Draft / Unmerged.
- Started from the Section 25 checkpoint at `93be145df30bf0ec0bcb43d7e596d2a7f891a20e`. The only runtime-source refactor was to export the existing GMGN request callback as `handleGmgnReadonlyRequest` and call that same callback through `Deno.serve` when `index.ts` is the Deno entrypoint. Request behavior, Auth resolver, Vault RPCs, provider routes, persistence shape, screening formula and read-only action allowlist were not changed.
- Added `supabase/functions/gmgn-readonly/index_test.ts`, an offline handler-level integration test. It directly invokes the same request handler registered with `Deno.serve` and replaces global fetch with deterministic local mocks. The test has no network permission; CI grants environment access only to `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEYS`, and `SUPABASE_SERVICE_ROLE_KEY`.
- The integration test verifies four complete request scenarios:
  1. Auth API HTTP 401 stops execution before Vault, GMGN or PostgREST.
  2. Vault RPC HTTP 403 stops execution before GMGN or PostgREST.
  3. GMGN HTTP 429 stops execution before PostgREST.
  4. Successful Auth → Vault → GMGN → PostgREST flow persists one owner-scoped row.
- The success assertions verify that the owner ID in the Vault RPC and persisted row comes from the mocked Auth API response; the Vault RPC alone receives the service-role credential; the GMGN provider receives the Vault-returned read-only API key; and PostgREST receives the original user's bearer JWT plus the publishable key for RLS-scoped persistence. The test also verifies the idempotent `Prefer: resolution=ignore-duplicates,return=minimal` write contract.
- The existing Python source-contract suite now anchors authorization-order assertions to the exported handler and checks that `Deno.serve` remains the entrypoint. The Deno integration test is part of `.github/workflows/izi-ci.yml`.
- CI correction is recorded transparently: initial run [51873125357](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51873125357) stopped before the integration test body because the Deno test runner had no parent environment permission to delegate. The job was corrected with an exact three-variable `--allow-env` list and no network permission. This was a test-runner permission setup failure, not a handler assertion or security-test failure.
- Exact implementation-head verification on `0b8a6fe6ce0c60911cbb93281ecf441e0048d968`:
  - Repository workflow [51873202524](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51873202524): `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success.
  - Windows smoke workflow [51873202377](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51873202377): `windows-powershell-smoke` — Success.
  - New GMGN handler integration test: 1 passed, 0 failed. Full Deno job, including type checks and existing shared-helper tests, passed.
  - Complete Python repository suite: 168 tests passed on Linux and 168 on Windows. GMGN local screener suite: 59 tests passed on both platforms.
  - PostgreSQL 17 migration/RLS/drift checks, dashboard contracts, SQLCipher/Windows encryption checks and Solana PAPER journal integration all passed. Windows CI reported SQLCipher 4.20.0 community.
- Implementation commits: `90e5db19c531d60865e597becae997191a57bd2d` (handler harness, test, CI command and source-contract update), `f4b893c8bad94cd3444a5ad1fc99ff9b036479f0` (source-contract assertion correction), and `0b8a6fe6ce0c60911cbb93281ecf441e0048d968` (least-privilege test-runner environment permissions).
- Verification boundary: this is source and GitHub Actions evidence only. The integration test invokes the request handler directly; it does not open an HTTP listener and does not prove a hosted Supabase Edge Runtime. No Supabase connector/API or production project was accessed. No database, Auth, RLS, grants, Vault, secret, migration, Edge deployment, scheduler, ingestion, trading or wallet-signing action was performed.
- Singapore remains production and read-only. EU remains an undesignated staging candidate. Hosted runtime remains NOT VERIFIED / NOT LIVE. Gate 0 remains NOT CLOSED. Scheduler remains NO-GO. Phase 2 remains NOT AUTHORIZED. PR #8 remains Open / Draft / Unmerged.



## 27. GMGN key lifecycle and request failure integration coverage — 2026-12-26 WITA

- Latest implementation/test commit: `c5aceb7042513e753b38ffd0c52ed0259324fae0`; PR #8 remains Open / Draft / Unmerged on `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`.
- Expanded `supabase/functions/gmgn-readonly/index_test.ts` at the exported request-handler boundary. The deterministic offline mock now covers `configure_key` success, invalid key format, Vault storage rejection, provider timeout and malformed verification response; `key_status` configured, empty, and Vault failure cases; `disconnect_key` success and deletion failure; PostgREST persistence rejection; and GMGN upstream timeout and malformed response.
- Assertions verify Auth-derived `owner_id`, server-side service-role use only for Vault RPCs, user JWT for RLS-scoped PostgREST, provider verification before key storage, no key material in handler responses, sanitized upstream/database errors, and that failed provider responses do not proceed to persistence.
- Exact-head CI for `c5aceb7042513e753b38ffd0c52ed0259324fae0`: repository run [51874101453](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51874101453) completed `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success. Windows smoke run [51874101433](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51874101433) completed `windows-powershell-smoke` — Success. The new Deno handler integration test reported 1 passed, 0 failed.
- Verification boundary: this is offline handler-level test and CI evidence, not hosted Supabase Edge Runtime verification. No Supabase Production database, Auth, RLS, Vault, secrets, migrations, Edge deployment, scheduler, ingestion, wallet signing, or trading state was changed. Gate 0 remains NOT CLOSED; Scheduler remains NO-GO; Phase 2 remains NOT AUTHORIZED.


## 27. Legacy GMGN key lifecycle and failure-path handler integration coverage — 2026-12-26 WITA

- Implementation commit: `c5aceb7042513e753b38ffd0c52ed0259324fae0`; branch: `chore/runtime-source-reconcile-v13`.
- Expanded `supabase/functions/gmgn-readonly/index_test.ts` to exercise the exported request handler used by `Deno.serve`, still using deterministic mocked fetch and no network permission.
- Added handler-level coverage for:
  1. `configure_key`: valid key verification followed by owner-scoped Vault set; invalid key format rejected before provider/Vault operations; Vault storage rejection without exposing provider/database details.
  2. `key_status`: configured and not-configured outcomes; Vault read failure; API key value is never included in the response.
  3. `disconnect_key`: owner-scoped Vault delete success and failure.
  4. Persistence failure after provider success: PostgREST rejection returns failure rather than reporting the record saved.
  5. Provider abort/timeout paths for both key verification and normal token requests.
  6. Malformed JSON from key-verification and market-provider responses fails closed without Vault storage or persistence.
  7. Response redaction assertions ensure service-role credentials, GMGN keys and raw provider/database diagnostics are not echoed.
- The existing Auth → Vault → provider → PostgREST successful request contract remains covered, including Auth-derived owner identity, service-role use only for Vault RPCs, and original user bearer for RLS-scoped PostgREST writes. No handler implementation, provider route, scoring logic, Vault schema, or runtime configuration was changed by this test expansion.
- Exact implementation-head CI on `c5aceb7042513e753b38ffd0c52ed0259324fae0`:
  - Repository workflow [51874101453](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51874101453): `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success.
  - Windows smoke workflow [51874101433](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51874101433): `windows-powershell-smoke` — Success.
  - Exact implementation-head CI: **4/4 Success**.
  - Deno handler integration test: **1 passed, 0 failed**; Deno type-check and the shared Deno tests also passed.
  - Python CI: complete offline repository suite **168 passed**; GMGN screener suite **59 passed**; disposable PostgreSQL **17.12** migration/RLS checks passed.
  - Windows encryption CI: complete offline repository suite **168 passed**; GMGN screener suite **59 passed**; Solana PAPER journal restore/full-history idempotency integration **1 passed**; SQLCipher **4.20.0 community** verified.
- Verification boundary: these are source-level tests and GitHub Actions runner evidence. They do not prove the handler is deployed or executing in hosted Supabase Edge Runtime. No Supabase Production API/database/Auth/Vault was accessed or modified; no migration, deployment, secrets/configuration change, scheduler activation, live ingestion, trading, signing, or production data write occurred.
- PR #8 remains Open / Draft / Unmerged; base remains `feat/supabase-paper-ledgers`. Singapore remains production and read-only. Gate 0 remains NOT CLOSED. Scheduler remains NO-GO. Phase 2 remains NOT AUTHORIZED.


## 28. Vault and PostgREST bounded-body failure-path integration coverage — 2026-12-26 WITA

- Test implementation commit: `ef910d2ad95aeabd5cf7cf19f7da6461ea7c8fdf`; branch: `chore/runtime-source-reconcile-v13`; PR remains Open / Draft / Unmerged.
- Expanded `supabase/functions/gmgn-readonly/index_test.ts` with handler-level mock-fetch scenarios:
  1. Vault RPC response exceeds its 65,536-byte limit and must fail closed with `GMGN_VAULT_RESPONSE_TOO_LARGE`.
  2. Vault RPC returns malformed JSON and must fail closed with `GMGN_VAULT_RESPONSE_INVALID`.
  3. Vault response stream errors with `AbortError` while the handler consumes the body; the handler must expose only `UPSTREAM_TIMEOUT`.
  4. PostgREST `return=minimal` response exceeds its 4,096-byte limit and must fail persistence with `SUPABASE_INSERT_RESPONSE_TOO_LARGE`.
  5. PostgREST response stream errors with `AbortError` during body consumption; the handler must fail persistence with `UPSTREAM_TIMEOUT`.
- All five scenarios assert the expected outbound call order and use the same exported request handler that is passed to `Deno.serve`. Response assertions reject disclosure of service-role keys, GMGN keys, raw database/provider diagnostics, and the simulated stream error detail.
- Existing shared-helper test `supabase/functions/_shared/bounded-response_test.ts` already contains a real short-deadline stalled-body test proving `fetchBoundedText` aborts while the response body is being consumed and maps the failure to `UPSTREAM_TIMEOUT`. The new handler-level scenarios verify that the Vault/PostgREST callers propagate that error safely.
- Runtime implementation was not changed: the current bounded-response helper already applies byte limits, cancels non-success response bodies without parsing diagnostics, and keeps one AbortController timeout active through successful body consumption. This commit adds integration regression coverage only.
- Exact-head verification: test implementation commit `ef910d2ad95aeabd5cf7cf19f7da6461ea7c8fdf` was included in documentation checkpoint / PR HEAD `65a35725bd291050ff7e8cfbd4ffb9b1359ee168`; all four CI jobs completed successfully on that exact SHA.
  - Repository workflow [51893659097](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51893659097): `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success.
  - Windows smoke workflow [51893659114](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51893659114): `windows-powershell-smoke` — Success.
  - Deno handler integration test: **1 passed, 0 failed**, including all five newly added Vault/PostgREST body-boundary scenarios; type-check and shared Deno tests also passed.
  - Python CI: complete offline repository suite **168 passed**; GMGN screener suite **59 passed**; disposable PostgreSQL **17.12** migration/RLS checks passed.
  - Windows encryption CI: complete offline repository suite **168 passed**; GMGN screener suite **59 passed**; Solana PAPER journal restore/full-history idempotency integration passed; SQLCipher **4.20.0 community** verified.
  - Exact implementation + checkpoint CI: **4/4 Success**. This remains CI/source evidence, not hosted Supabase Edge Runtime proof.
- No production Supabase/API/Database/Auth/Vault was accessed or modified. No handler runtime logic, migration, deployment, secrets, scheduler, ingestion, trading or signing was changed.
- Gate 0 remains NOT CLOSED; Scheduler remains NO-GO; Phase 2 remains NOT AUTHORIZED. PR #8 remains Open / Draft / Unmerged.


## 29. Free-ingest handler-level integration coverage — 2026-12-26 WITA

- Resumed from PR #8 HEAD `233992fdee2160e22bc0326a7045408c51b64aad`; branch `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`. PR remained Open / Draft / Unmerged. Read `AGENTS.md`, Persistent Super Prompt v2.0, the complete execution-state through Section 28, the free pipeline and on-chain ingestion docs, current workers, helpers, CI workflow and existing handler tests.
- Chose the unclosed source-only coverage gap: the new IZI free-ingest function had extensive helper tests and Python source contracts, but its request handler itself was not invoked by an offline integration test. The legacy GMGN handler harness already existed and was not repeated.
- Exported the existing request callback as `handleIziFreeIngestRequest(req)` and retained the same Deno entrypoint through `if (import.meta.main) Deno.serve(handleIziFreeIngestRequest)`. Handler request flow, provider selection, screening formula, Auth validation, Vault/RPC behavior, persistence format, owner boundary and runtime configuration were not changed.
- Added `supabase/functions/izi-free-ingest/index_test.ts`, a deterministic mock-fetch test for the actual handler. It grants only the required test environment variables and no network permission. It sets a local-only dummy project URL and credentials, mocks Auth/RPC/PostgREST/provider responses, dynamically imports the handler after environment setup, and restores global fetch/environment after execution.
- Integration scenarios verify: disallowed CORS origin; allowed OPTIONS; wrong HTTP method; missing bearer; Auth 401; rejection of user-editable `user_metadata` role spoofing; trusted `app_metadata` plus unique server-side owner-ID match; mismatch rejection before cleanup/providers; retention-delete failure stops the run; run-create failure stops provider requests; and a complete mocked successful ingestion. The success path verifies owner-scoped cleanup and run creation, Auth publishable-key/user-bearer headers, server-only service credential on privileged internal RPC/PostgREST operations, no privileged headers on public providers, DexScreener discovery + pair normalization, keyless DexPaprika cross-check, independent provider provenance, event keys and record indices, owner/run scope, Helius remaining optional when no Vault key exists, no Helius request, and final run status.
- Added the new handler test to `.github/workflows/izi-ci.yml`. The initial implementation commit `9d848804e6733e37c75142fd79211b15c2516498` had a YAML indentation defect on the newly added second Deno command. Exact-head run [51905288747](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51905288747) failed before any job was created (0 jobs); this was a workflow-parse/setup failure, not a handler assertion. The independent Windows smoke on that implementation SHA, run [51905293902](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51905293902), succeeded. Corrected the indentation in `aea1175e32cbc36775eeb1c915e4937cdac5f158`; both Deno test commands are now within the workflow run block.
- Implementation commits: `9d848804e6733e37c75142fd79211b15c2516498` (handler test, injectable entrypoint and workflow test invocation) and `aea1175e32cbc36775eeb1c915e4937cdac5f158` (YAML indentation correction).
- Exact implementation-head CI on `aea1175e32cbc36775eeb1c915e4937cdac5f158`:
  - Repository run [51905440400](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51905440400): `python-tests`, `deno-edge-function-check`, `windows-gmgn-encryption` — all Success.
  - Windows smoke run [51905440398](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51905440398): `windows-powershell-smoke` — Success.
  - New free-ingest handler integration test: **1 passed, 0 failed**; log confirms the actual `supabase/functions/izi-free-ingest/index_test.ts` was executed. Existing GMGN handler integration test: **1 passed, 0 failed**. Deno checks and shared helper tests completed successfully.
  - Python Linux offline repository suite: **168 tests**; GMGN screener suite: **59 tests**; disposable PostgreSQL migration/RLS and drift checks passed.
  - Windows offline repository suite: **168 tests, 1 skipped**; GMGN screener suite: **59 tests**; Solana PAPER full-history idempotency integration: **1 passed**; SQLCipher **4.20.0 community** verified.
  - Exact implementation-head verification: **4/4 CI jobs Success**. Workflow and test evidence are source/CI evidence only.
- Verification boundary: no Supabase connector/API/project or hosted runtime was accessed. No migration/deployment, Auth/RLS/grant/Vault/secret/configuration change, database data write, scheduler, live ingestion, trading, transaction or wallet signing occurred. Provider, Auth, Vault and PostgREST interactions in the new test are all deterministic local mocks; no network permission is granted.
- PR #8 remains Open / Draft / Unmerged; branch/base unchanged. Singapore remains production and read-only; EU remains an undesignated staging candidate. Hosted runtime remains NOT VERIFIED / NOT LIVE. Gate 0 remains NOT CLOSED. Scheduler remains NO-GO. Phase 2 remains NOT AUTHORIZED.


## 30. DexPaprika 429 → GeckoTerminal fallback handler integration — 2026-12-26 WITA

- Resumed from verified PR #8 HEAD `164135627b02c7522dc1691a081f3d086e3b9946`; branch `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`. PR remained Open / Draft / Unmerged. Re-read the current handler, Section 29 integration test, Deno workflow and provider fallback normalizers. The handler already implemented bounded provider reads, non-2xx body cancellation and GeckoTerminal fallback, but the actual request-handler test did not exercise that fallback path.
- Added a second deterministic scenario to `supabase/functions/izi-free-ingest/index_test.ts` (implementation commit `07aca3d9f096c025ee362facc0dbeec67c63ae95`). The test drives the same exported `handleIziFreeIngestRequest` with mocked providers and no network permission. DexPaprika returns HTTP 429 with a deliberately sensitive error body; the test asserts that the body is cancelled, GeckoTerminal is called independently, no privileged headers are sent to public providers, the persisted validation snapshot is attributed to `geckoterminal`, its `fallback_reason` is `UPSTREAM_HTTP_429`, and the independent price is sourced from GeckoTerminal. It also asserts the raw error diagnostic is absent from the HTTP response and stored snapshots, the primary validation dataset records the failure, the fallback dataset records success, and the overall run is `partial`.
- No handler runtime code, market score, discovery policy, schema, migration, Supabase setting, secret, scheduler or deployment was changed. This is regression evidence for the existing free fallback implementation, not a new live feature.
- Exact implementation-head CI on `07aca3d9f096c025ee362facc0dbeec67c63ae95`:
  - Repository run [51907990002](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51907990002): `python-tests`, `deno-edge-function-check`, `windows-gmgn-encryption` — all Success.
  - Windows smoke run [51907990062](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51907990062): `windows-powershell-smoke` — Success.
  - Updated IZI handler integration test: **1 passed, 0 failed**; existing GMGN handler integration test: **1 passed, 0 failed**; Deno type checks and shared Deno tests passed.
  - Python offline repository suite: **168 passed**; disposable PostgreSQL **17.12** migration/RLS checks passed.
  - Windows offline repository suite: **168 tests, 1 skipped**; SQLCipher encryption/migration checks and Solana PAPER full-history idempotency integration passed.
  - Exact implementation-head CI: **4/4 jobs Success**. These are GitHub Actions/source checks, not hosted Supabase runtime verification.
- Safety boundary unchanged: Singapore Supabase Production remains read-only; no database/API/Auth/RLS/Vault/configuration change, migration, deployment, scheduler activation, live ingestion, trading, transaction submission or wallet signing occurred. Gate 0 remains NOT CLOSED; Scheduler remains NO-GO; Phase 2 remains NOT AUTHORIZED. PR #8 remains Open / Draft / Unmerged.

## 31. Optional Helius key + wallet snapshot handler integration — 2026-12-26 WITA

- Resumed from Section 30 / PR #8 HEAD `67dbecd977bcb65098dc679054331137c690929f`. Revalidated repository instructions, current provider docs, free-ingest worker and handler integration harness. PR remained Open / Draft / Unmerged on `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`.
- Closed the next owner-prioritized source-only test gap: the free-ingest handler integration test previously proved the no-key wallet branch but did not execute optional Helius enrichment. Added deterministic mock-fetch scenarios to `supabase/functions/izi-free-ingest/index_test.ts` in implementation commit `485a79d3108a31d640063beebbfbd4367a9ebbcd`. No runtime handler, provider policy, schema, migration, score formula, CI workflow or environment configuration changed.
- With a dummy optional key returned by a mocked Vault RPC, the actual exported request handler exercises `getTokenLargestAccounts`, `getMultipleAccounts`, `getTokenSupply` and `getTransactionsForAddress`. The test verifies provider call order, mint/wallet filters, query-key use only on Helius requests, no privileged Supabase headers sent to Helius, server-only Vault credentials, and no API key/service-role leakage into response or persisted snapshots.
- The handler test verifies owner/run-scoped event-keyed persistence for all three expected datasets: `helius/largest_holders`, `helius/wallet_activity` and `izi/wallet_signals`. Assertions cover holder amount, sampled supply percentage, mint decimals, bounded-sample completeness, pagination end-of-history, evidence signatures, and the existing IZI early-entry / repeated-positive-balance heuristics. Test fixture labels explicitly remain IZI heuristics, not verified buys or GMGN wallet classifications.
- Provider rejection coverage iterates HTTP **401, 402, 403 and 429**. For each case the handler cancels the untrusted error body, performs no retry or further Helius RPC call, emits only a safe provider code, stores no Helius wallet snapshots from the failed attempt, avoids raw diagnostic/key disclosure, and finalizes the otherwise usable market run as `partial`.
- All test calls use deterministic local mocks with no network permission. The optional key is a test-only fixture; no real key was configured or requested. This is handler/source regression evidence only, not proof of Vault contents, hosted Edge Function behavior or live wallet ingestion.
- Exact implementation-head CI on `485a79d3108a31d640063beebbfbd4367a9ebbcd`:
  - Repository checks run [51929330661](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51929330661): `python-tests`, `deno-edge-function-check` and `windows-gmgn-encryption` — all Success.
  - Windows smoke run [51929330659](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51929330659): `windows-powershell-smoke` — Success.
  - New IZI free-ingest handler integration: **1 passed, 0 failed**; Deno type checks and shared Deno tests passed.
  - Python offline repository suite: **168 passed**; GMGN screener suite: **59 passed**; Solana PAPER integration: **1 passed**; disposable PostgreSQL **17.12** migration/RLS/drift checks passed.
  - Windows offline repository suite: **168 tests, 1 skipped**; GMGN screener suite: **59 tests, 1 skipped**; Solana PAPER full-history idempotency integration: **1 passed**; SQLCipher **4.20.0 community** verified. The skip is a POSIX file-permission-only assertion that is not applicable on Windows.
  - Exact implementation-head CI: **4/4 jobs Success**. Evidence is GitHub Actions/source test evidence, not hosted Supabase runtime verification.
- Safety boundary unchanged: no Supabase connector/API/project or hosted runtime was accessed; no database mutation, migration, deployment, Auth/RLS/grant/Vault/secret/configuration change, scheduler activation, live ingestion, trading, transaction submission or wallet signing occurred. Singapore Production remains read-only; EU remains an undesignated staging candidate. Gate 0 remains NOT CLOSED; Scheduler remains NO-GO; Phase 2 remains NOT AUTHORIZED. PR #8 remains Open / Draft / Unmerged.



## 32. Legacy GMGN request-handler auth/provider/owner-isolation matrix — 2026-12-26 WITA

- Resumed from verified PR #8 HEAD `96ff139fc1dc739288a4ea22f22d3ae39df4ae68`; current branch `chore/runtime-source-reconcile-v13`, base `feat/supabase-paper-ledgers`, PR Open / Draft / Unmerged. Re-read `AGENTS.md`, `docs/AI_OPERATOR_PROMPT.md`, the full execution-state through Section 31, current `gmgn-readonly` handler/test, shared Auth/bounded-response helpers, migrations, `supabase/config.toml`, and Deno/Windows/Linux workflows. Verified the 93be145 reference was stale; it is not the active checkpoint.
- The end-to-end handler harness requested by the owner already existed and had been expanded in Sections 25, 27 and 28. Source inspection found specific remaining test coverage gaps at the actual request-handler boundary: Auth 403/429, malformed/oversized/timeout results; GMGN upstream HTTP 401/402/403 in addition to 429; oversized successful upstream body; two-user owner isolation; and explicit assertion of the current duplicate-conflict request contract. Shared Auth helper tests covered some failure modes, but that alone did not prove the full handler stops before Vault/provider/persistence.
- Expanded only `supabase/functions/gmgn-readonly/index_test.ts` in implementation commit `fed12e1a3515613a018def50b008aa7427eac726` and follow-up assertion commit `8a5a4ce9037346a7fbda1ec9da5641f64553ecfe`. No runtime handler code, schema, migration, Vault function, config, provider route, or scoring logic changed. The handler test remains deterministic mock-fetch; it makes no network permission grant and never accesses a real Supabase project.
- Added request-handler-level Auth scenarios for HTTP 401, 403 and 429; malformed JSON; response over the existing 32 KiB Auth limit; and AbortError transport timeout. Every case must fail closed before Vault, GMGN provider or PostgREST calls. Auth test bodies use diagnostic markers to ensure they are not reflected in browser responses.
- Added GMGN upstream response matrix for HTTP 401, 402, 403 and 429. The test asserts the upstream error body is cancelled, sanitized status/code are returned, the service credential is not sent to GMGN, and no persistence call occurs. Existing handler coverage for key verification timeout, normal query timeout, malformed JSON and persistence failure remains intact. Added a successful HTTP response exceeding the existing 2,000,000-byte market-response limit and verified it is rejected before PostgREST persistence.
- Added two mocked authenticated users. The second user's request deliberately includes a forged `owner_id` for the first user. The test verifies the Auth API's second-user ID, not the request body, scopes the Vault RPC and persisted PostgREST row; the second user's bearer remains the PostgREST authorization. This is deterministic owner-isolation handler evidence, not a live RLS/database test.
- Reasserted the privilege boundary on the successful request path: Auth receives the publishable key and user bearer; Vault RPC receives the server-side service-role key; the public GMGN provider receives only its GMGN read-only API key; PostgREST receives the publishable key and original user bearer; the service-role key is absent from browser response content. `[functions.gmgn-readonly] verify_jwt = true` remains unchanged in `supabase/config.toml`.
- Added explicit persistence/idempotency contract assertions based on actual source: PostgREST URL uses `on_conflict=owner_id,event_key`, the request uses `Prefer: resolution=ignore-duplicates,return=minimal`, and the emitted event key is a 64-character lowercase hex digest. This verifies the outbound deduplication contract; it does not claim the mocked handler performed a duplicate write against a real PostgreSQL instance.
- Implementation-head CI on `fed12e1a3515613a018def50b008aa7427eac726`:
  - Repository run [51938781891](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51938781891): `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success.
  - Windows smoke run [51938781807](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51938781807): `windows-powershell-smoke` — Success.
  - GMGN request-handler integration: **1 passed, 0 failed**; IZI free-ingest handler integration: **1 passed, 0 failed**; Deno type-check and shared tests passed.
  - Linux Python offline suite: **168 passed**; GMGN screener suite: **59 passed**; PostgreSQL **17.12** migration/RLS/drift checks and Solana PAPER integration **1 passed**.
  - Windows offline suite: **168 tests, 1 skipped**; GMGN screener suite: **59 tests, 1 skipped**; Solana PAPER idempotency integration **1 passed**; SQLCipher **4.20.0 community** verified.
- Exact final test-assertion-head CI on `8a5a4ce9037346a7fbda1ec9da5641f64553ecfe`:
  - Repository run [51938977082](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51938977082): `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success.
  - Windows smoke run [51938977127](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51938977127): `windows-powershell-smoke` — Success.
  - Final exact implementation/test head: **4/4 CI jobs Success**. Logs confirm the same GMGN and IZI handler integration tests each passed **1/1**.
- Verification boundary: source and GitHub Actions tests only. No Supabase connector/API, project, dashboard, or hosted runtime was accessed. No production migration/deployment/database/Auth/RLS/grant/Vault/secret/configuration change, scheduler activation, live ingestion, trading, transaction submission, or wallet signing occurred. Singapore Production remains read-only; EU remains an undesignated staging candidate. Gate 0 remains NOT CLOSED; Scheduler remains NO-GO; Phase 2 remains NOT AUTHORIZED. PR #8 remains Open / Draft / Unmerged.
## 33. IZI provider-credentials request-handler integration coverage — 2026-12-26 WITA

- Resumed from verified Section 32 checkpoint `1fbe40d2ce97e863426d23178e613a5a58b75388`; confirmed PR #8 remained Open / Draft / Unmerged on `chore/runtime-source-reconcile-v13` targeting `feat/supabase-paper-ledgers`. Re-read `AGENTS.md`, the Persistent Super Prompt, complete execution-state, free pipeline and on-chain ingestion docs, provider-credentials handler, Helius HTTP/error helpers, free-ingest handler/test, and CI workflow.
- Found a distinct high-value gap: `supabase/functions/izi-provider-credentials/index.ts` was type-checked in CI but had no test file invoking its actual HTTP handler. This endpoint verifies the owner session, compares the server-side project owner, validates optional Helius keys, and stores/reads/deletes them through privileged Vault RPCs. Helper tests alone did not prove this endpoint's combined request/auth/Vault/provider boundary.
- Exported the actual callback as `handleIziProviderCredentialsRequest(req)` and retained the deployed entrypoint through `if (import.meta.main) Deno.serve(handleIziProviderCredentialsRequest)`. The handler's request logic, routes, owner checks, provider verification, Vault RPC names, limits, configuration and response contract were not changed.
- Added `supabase/functions/izi-provider-credentials/index_test.ts` and invoked it from `.github/workflows/izi-ci.yml`. The test runs the real handler with deterministic mocked `fetch`, a test-only runtime configuration and a limited `--allow-env` list. It grants no network permission and never accesses a real Supabase project or Helius endpoint.
- Handler scenarios cover allowed/disallowed CORS, OPTIONS and wrong methods, missing bearer, server-managed `app_metadata` role enforcement (user-editable role spoof denied), server-side project-owner mismatch, Auth rejection, malformed/oversized request bodies, invalid API-key format, key-status boolean-only response, successful verify-before-store ordering, provider HTTP 401/402/403/429 with response-body cancellation, verification timeout, Vault status/write/delete failures, disconnect and unknown actions.
- Assertions verify that caller-supplied `owner_id` cannot override the Auth/project owner, Vault RPCs use the server-only service credential and the resolved `p_owner_id`, the user bearer is used only for Auth, Helius receives no Supabase credential headers, a rejected/invalid key is never written, and API keys, service credentials and raw provider/Vault diagnostics do not appear in public responses.
- Implementation commit: [`fbcf47726a6b438356744ca7befd4ab7fc2de424`](https://github.com/Dizzy777-IZI/AI-IZI/commit/fbcf47726a6b438356744ca7befd4ab7fc2de424). The saved handler, test and workflow files were re-fetched from that exact commit and their blob SHAs verified.
- Exact implementation-head CI on `fbcf47726a6b438356744ca7befd4ab7fc2de424`:
  - Repository checks run [51940310153](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51940310153): `python-tests`, `deno-edge-function-check`, and `windows-gmgn-encryption` — all Success.
  - Windows smoke run [51940310137](https://github.com/Dizzy777-IZI/AI-IZI/actions/runs/51940310137): `windows-powershell-smoke` — Success.
  - Exact implementation-head CI: **4/4 jobs Success**. The new provider-credentials handler integration test passed **1/1**; the existing GMGN and free-ingest handler integrations, Deno type checks and shared helper tests also passed.
  - Linux offline suite: **168 tests passed**; GMGN screener: **59 tests passed**; PostgreSQL **17.12** migration/RLS/drift checks and Solana PAPER journal integration passed.
  - Windows offline suite: **168 tests**; GMGN screener: **59 tests**; SQLCipher **4.20.0 community** and Solana PAPER journal integration passed.
- This is source and GitHub Actions test evidence only. No Supabase API, connector, dashboard or hosted runtime was accessed. No Production database/Auth/RLS/Vault/secret/configuration change, migration, deployment, scheduler activation, live ingestion, trading, wallet signing or transaction submission occurred. Singapore Production remains read-only; EU remains an undesignated staging candidate; Gate 0 remains NOT CLOSED; Scheduler remains NO-GO; Phase 2 remains NOT AUTHORIZED. PR #8 remains Open / Draft / Unmerged.
