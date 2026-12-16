const $ = (id) => document.getElementById(id);

const fmtUsd = (value) => {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  const abs = Math.abs(n);
  const digits = abs >= 1000 ? 0 : abs >= 1 ? 2 : 4;
  return (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: digits });
};

const fmtPct = (value) => {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const n = Number(value) * 100;
  return n.toFixed(1) + "%";
};

const fmtRatio = (value) => {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return (Number(value) * 100).toFixed(1) + "%";
};

const shortAddress = (address) => {
  if (!address) return "Unknown wallet";
  return address.length > 15 ? address.slice(0, 6) + "…" + address.slice(-5) : address;
};

const ago = (timestamp) => {
  if (!timestamp) return "—";
  const diff = Math.max(0, Math.floor(Date.now() / 1000 - Number(timestamp)));
  if (diff < 60) return diff + "s ago";
  if (diff < 3600) return Math.floor(diff / 60) + "m ago";
  if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
  return Math.floor(diff / 86400) + "d ago";
};

const dateTime = (timestamp) => {
  if (!timestamp) return "—";
  return new Date(Number(timestamp) * 1000).toLocaleString("id-ID", {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"
  });
};

const addCell = (row, value, className = "") => {
  const td = document.createElement("td");
  td.textContent = value === null || value === undefined ? "—" : String(value);
  if (className) td.className = className;
  row.appendChild(td);
  return td;
};

const makeWalletLink = (chain, address) => {
  const td = document.createElement("td");
  td.className = "align-left";
  const wrap = document.createElement("div");
  wrap.className = "wallet-cell";
  const avatar = document.createElement("span");
  avatar.className = "token-avatar";
  avatar.textContent = "W";
  const meta = document.createElement("span");
  meta.className = "wallet-meta";
  const name = document.createElement("strong");
  const link = document.createElement("a");
  link.textContent = shortAddress(address);
  link.href = explorerUrl(chain, address);
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.className = "address-link";
  name.appendChild(link);
  const small = document.createElement("small");
  small.textContent = "GMGN tagged wallet";
  meta.append(name, small);
  wrap.append(avatar, meta);
  td.appendChild(wrap);
  return td;
};

const explorerUrl = (chain, address) => {
  const bases = {
    sol: "https://solscan.io/account/",
    bsc: "https://bscscan.com/address/",
    base: "https://basescan.org/address/",
    eth: "https://etherscan.io/address/"
  };
  return (bases[chain] || bases.sol) + encodeURIComponent(address || "");
};

const setError = (message) => {
  const notice = $("error-notice");
  if (!message) {
    notice.textContent = "";
    notice.classList.add("hidden");
    return;
  }
  notice.textContent = message;
  notice.classList.remove("hidden");
};

const setSource = (ok, title, detail) => {
  $("source-dot").className = "status-dot " + (ok ? "good" : "bad");
  $("source-status").textContent = title;
  $("source-detail").textContent = detail;
};

const showEmpty = (tbody, cols, message) => {
  tbody.replaceChildren();
  const tr = document.createElement("tr");
  const td = document.createElement("td");
  td.colSpan = cols;
  td.className = "empty-cell";
  td.textContent = message;
  tr.appendChild(td);
  tbody.appendChild(tr);
};

async function checkHealth() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    const health = await response.json();
    if (!health.cli_available) {
      setSource(false, "CLI not installed", "Install gmgn-cli on this machine");
      return false;
    }
    if (!health.gmgn_configured) {
      setSource(false, "GMGN not configured", "Set API Key via local gmgn-cli config");
      return false;
    }
    setSource(true, "GMGN connected", "Official read-only query access");
    return true;
  } catch (error) {
    setSource(false, "Local server unavailable", "Start server.py and reload this page");
    return false;
  }
}

function renderSummary(data) {
  $("metric-wallets").textContent = Number(data.summary?.wallets_observed || 0).toLocaleString("en-US");
  $("metric-trades").textContent = Number(data.summary?.trades_observed || 0).toLocaleString("en-US");
  const rawNet = data.summary?.net_flow_usd;
  const net = rawNet === null || rawNet === undefined ? null : Number(rawNet);
  $("metric-flow").textContent = fmtUsd(net);
  $("metric-flow").className = "metric-value " +
    (net === null ? "" : (net >= 0 ? "positive" : "negative"));
  $("metric-clusters").textContent = Number(data.summary?.strong_clusters || 0).toLocaleString("en-US");
  $("token-count").textContent = data.tokens?.length ?? "0";
  $("wallet-count").textContent = data.wallets?.length ?? "0";
  $("cluster-count").textContent = data.clusters?.length ?? "0";
  $("activity-count").textContent = (data.activity?.length || 0) + " events";
  $("last-update").textContent = dateTime(data.updated_at);
  $("cache-status").textContent = data.cached ? "Cached result" : "Fresh API response";
  $("chain-label").textContent = ({ sol: "Solana", bsc: "BNB Chain", base: "Base", eth: "Ethereum" })[data.chain] || data.chain;
  const coverage = data.coverage || {};
  const budget = data.local_quota_guard;
  const budgetNote = budget
    ? " Local safety budget: " + budget.used_units + "/" + budget.limit_units +
      " units used today (UTC); " + budget.remaining_units + " remain."
    : "";
  $("coverage-note").textContent =
    "GMGN returned " + (coverage.trade_records_returned ?? 0) +
    " trade records; wallet stats enriched for " + (coverage.wallet_profiles_enriched ?? 0) +
    " of up to " + (coverage.wallet_profile_cap ?? 40) +
    " wallets. Net flow and clusters are derived from this returned sample, not a full on-chain ledger." +
    budgetNote;
}

function renderTokens(tokens) {
  const tbody = $("token-rows");
  tbody.replaceChildren();
  if (!tokens?.length) return showEmpty(tbody, 10, "Tidak ada token flow pada jendela waktu ini.");
  for (const token of tokens) {
    const tr = document.createElement("tr");
    const first = document.createElement("td");
    first.className = "align-left";
    const wrap = document.createElement("div");
    wrap.className = "token-cell";
    const avatar = document.createElement("span");
    avatar.className = "token-avatar";
    avatar.textContent = (token.symbol || "?").slice(0, 2).toUpperCase();
    const meta = document.createElement("span");
    meta.className = "token-meta";
    const strong = document.createElement("strong");
    strong.textContent = token.symbol || "UNKNOWN";
    const small = document.createElement("small");
    small.textContent = "Age " + ago(token.token_created_at) + " · " +
      (token.address ? token.address.slice(0, 5) + "…" + token.address.slice(-4) : "address unavailable");
    meta.append(strong, small);
    wrap.append(avatar, meta);
    first.appendChild(wrap);
    tr.appendChild(first);
    addCell(tr, fmtUsd(token.buy_usd));
    addCell(tr, fmtUsd(token.sell_usd));
    const netCell = addCell(tr, fmtUsd(token.net_flow_usd), Number(token.net_flow_usd) >= 0 ? "positive" : "negative");
    addCell(tr, token.wallet_count);
    addCell(tr, (token.buyer_count ?? "—") + " / " + (token.seller_count ?? "—"));
    addCell(tr, token.buy_pressure_pct === null || token.buy_pressure_pct === undefined
      ? "—" : token.buy_pressure_pct.toFixed(1) + "%");
    addCell(tr, token.flow_accumulation_candidate ? "FLOW ACCUMULATION" : "—",
      token.flow_accumulation_candidate ? "positive" : "");
    addCell(tr, (token.buy_count ?? "—") + " / " + (token.sell_count ?? "—"));
    addCell(tr, ago(token.last_trade_at));
    tbody.appendChild(tr);
  }
}

function renderWallets(wallets, chain) {
  const tbody = $("wallet-rows");
  tbody.replaceChildren();
  if (!wallets?.length) return showEmpty(tbody, 9, "Belum ada wallet GMGN yang dikembalikan untuk filter ini.");
  for (const wallet of wallets) {
    const tr = document.createElement("tr");
    tr.appendChild(makeWalletLink(chain, wallet.address));
    const scoreText = wallet.quality_score === null || wallet.quality_score === undefined
      ? "INSUFFICIENT · " + (wallet.quality_coverage_pct ?? 0) + "% data"
      : wallet.quality_score.toFixed(1) + " / 100 · " + wallet.quality_grade +
        " · " + wallet.quality_coverage_pct + "% data";
    addCell(tr, scoreText, wallet.quality_grade === "INSUFFICIENT" ? "muted" :
      (wallet.quality_grade === "A" || wallet.quality_grade === "B" ? "positive" : ""));
    const observedTx = Number(wallet.observed_buys || 0) + Number(wallet.observed_sells || 0);
    addCell(tr, ago(wallet.wallet_first_funded_at) + " / " + observedTx);
    const pnl = addCell(tr, fmtUsd(wallet.realized_profit_usd),
      wallet.realized_profit_usd === null ? "" : (wallet.realized_profit_usd >= 0 ? "positive" : "negative"));
    addCell(tr, fmtPct(wallet.winrate));
    addCell(tr, fmtPct(wallet.pnl_ratio));
    addCell(tr, wallet.buy_count_7d_or_period === null || wallet.sell_count_7d_or_period === null
      ? "—" : wallet.buy_count_7d_or_period + " / " + wallet.sell_count_7d_or_period);
    addCell(tr, fmtUsd(wallet.observed_volume_usd));
    addCell(tr, ago(wallet.last_active_at));
    tbody.appendChild(tr);
  }
}

function renderActivity(activity) {
  const list = $("activity-list");
  list.replaceChildren();
  if (!activity?.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Tidak ada trade pada window yang dipilih.";
    list.appendChild(empty);
    return;
  }
  for (const item of activity) {
    const row = document.createElement("div");
    row.className = "activity-row";
    const side = document.createElement("span");
    side.className = "trade-side " + (item.side === "buy" ? "buy" : "sell");
    side.textContent = item.side.toUpperCase();
    const token = document.createElement("span");
    token.className = "activity-token";
    const tokenName = document.createElement("strong");
    tokenName.textContent = item.symbol || "UNKNOWN";
    const tokenSub = document.createElement("small");
    tokenSub.textContent = item.token_address ? item.token_address.slice(0, 6) + "…" + item.token_address.slice(-4) : "";
    token.append(tokenName, tokenSub);
    const wallet = document.createElement("span");
    wallet.className = "activity-wallet";
    const walletName = document.createElement("strong");
    walletName.textContent = item.wallet_name || shortAddress(item.wallet);
    const walletSub = document.createElement("small");
    walletSub.textContent = (item.tags || []).join(", ") || "GMGN smart money";
    wallet.append(walletName, walletSub);
    const amount = document.createElement("span");
    amount.className = "activity-amount";
    amount.textContent = fmtUsd(item.amount_usd);
    const time = document.createElement("span");
    time.className = "activity-time";
    time.textContent = ago(item.timestamp);
    row.append(side, token, wallet, amount, time);
    list.appendChild(row);
  }
}

function renderSharedFunderClusters(clusters) {
  const grid = $("shared-funder-grid");
  grid.replaceChildren();
  if (!clusters?.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Belum ditemukan minimal tiga wallet dengan sumber pendanaan yang sama.";
    grid.appendChild(empty);
    return;
  }
  for (const cluster of clusters) {
    const card = document.createElement("article");
    card.className = "cluster-card";
    const title = document.createElement("strong");
    title.textContent = cluster.wallet_count + " wallets · shared funding source";
    const address = document.createElement("small");
    address.textContent = shortAddress(cluster.funding_source_address);
    const note = document.createElement("small");
    note.textContent = "Correlation only; not proof of common ownership.";
    const wallets = document.createElement("p");
    wallets.className = "table-footnote";
    wallets.textContent = (cluster.wallets || []).map(shortAddress).join(" · ");
    card.append(title, address, note, wallets);
    grid.appendChild(card);
  }
}

function renderClusters(clusters) {
  const grid = $("cluster-grid");
  grid.replaceChildren();
  if (!clusters?.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Belum ada cluster kuat: perlu ≥3 wallet berbeda pada token dan arah yang sama dalam 30 menit.";
    grid.appendChild(empty);
    return;
  }
  for (const cluster of clusters) {
    const card = document.createElement("article");
    card.className = "cluster-card";
    const top = document.createElement("div");
    top.className = "cluster-top";
    const name = document.createElement("strong");
    name.textContent = cluster.symbol + " · " + cluster.side.toUpperCase();
    const pill = document.createElement("span");
    pill.className = "cluster-pill";
    pill.textContent = cluster.strength;
    top.append(name, pill);
    const stats = document.createElement("div");
    stats.className = "cluster-stats";
    const fields = [
      ["WALLETS", cluster.wallet_count],
      ["VOLUME", fmtUsd(cluster.volume_usd)],
      ["TRADES", cluster.trade_count]
    ];
    for (const [label, value] of fields) {
      const item = document.createElement("span");
      const key = document.createElement("small");
      key.textContent = label;
      const val = document.createElement("b");
      val.textContent = value;
      item.append(key, val);
      stats.appendChild(item);
    }
    card.append(top, stats);
    grid.appendChild(card);
  }
}


function renderHistorySummary(data) {
  $("history-trades").textContent = Number(data.trade_observations || 0).toLocaleString("en-US");
  $("history-wallets").textContent = Number(data.wallets_observed || 0).toLocaleString("en-US");
  $("history-tokens").textContent = Number(data.tokens_observed || 0).toLocaleString("en-US");
  $("history-runs").textContent = Number(data.refresh_runs || 0).toLocaleString("en-US");
  $("history-updated").textContent = data.last_observed_at
    ? "Last seen " + dateTime(data.last_observed_at) : "No local snapshots yet";
}

function renderHistoryRows(records, kind) {
  const target = $("history-results");
  target.replaceChildren();
  if (!records || !records.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Belum ada histori tersimpan untuk alamat ini.";
    target.appendChild(empty);
    return;
  }
  for (const item of records) {
    const row = document.createElement("div");
    row.className = "history-record";
    const title = document.createElement("strong");
    const meta = document.createElement("small");
    const detail = document.createElement("span");
    if (kind === "wallet") {
      title.textContent = dateTime(item.observed_at) + " · " + item.period;
      meta.textContent = item.stats_available
        ? "IZI score " + (item.quality_score ?? "—") + " / 100 · " +
          (item.quality_grade || "INSUFFICIENT") + " · coverage " + (item.coverage_pct ?? 0) + "%"
        : "GMGN wallet stats unavailable in this snapshot";
      detail.textContent = "Realized " + fmtUsd(item.realized_profit_usd) +
        " · Unrealized " + fmtUsd(item.unrealized_profit_usd) +
        " · Win rate " + fmtPct(item.winrate) +
        " · PnL/cost " + fmtRatio(item.pnl_ratio) +
        " · Buys/Sells " + (item.buy_count ?? "—") + "/" + (item.sell_count ?? "—");
    } else {
      title.textContent = dateTime(item.observed_at) + " · " + item.flow_window;
      meta.textContent = (item.symbol || "UNKNOWN") + " · " + (item.buyer_count ?? 0) +
        " buyers / " + (item.seller_count ?? 0) + " sellers";
      detail.textContent = "Net " + fmtUsd(item.net_flow_usd) +
        " · Buy pressure " + (item.buy_pressure_pct == null ? "—" :
          Number(item.buy_pressure_pct).toFixed(1) + "%") +
        " · IZI candidate " + (item.flow_candidate ? "YES" : "NO");
    }
    row.append(title, meta, detail);
    target.appendChild(row);
  }
}

async function loadHistoryDashboard() {
  const chain = $("chain-select").value;
  const category = $("category-select").value;
  try {
    const qs = "chain=" + encodeURIComponent(chain);
    const [summaryResponse, candidatesResponse] = await Promise.all([
      fetch("/api/history/summary?" + qs, { cache: "no-store" }),
      fetch("/api/history/accumulation?" + qs + "&category=" + encodeURIComponent(category), { cache: "no-store" })
    ]);
    if (!summaryResponse.ok || !candidatesResponse.ok) throw new Error("Local history unavailable");
    renderHistorySummary(await summaryResponse.json());
    const payload = await candidatesResponse.json();
    const list = $("history-accumulation");
    list.replaceChildren();
    if (!payload.candidates || !payload.candidates.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "Belum ada kandidat historis. Diperlukan tiga wallet berbeda yang membuka/menambah posisi.";
      list.appendChild(empty);
    } else {
      for (const candidate of payload.candidates) {
        const row = document.createElement("div");
        row.className = "history-record";
        const title = document.createElement("strong");
        title.textContent = candidate.symbol + " · " + candidate.token_address;
        const meta = document.createElement("small");
        meta.textContent = candidate.opening_buyer_count + " opening wallets · " +
          candidate.buy_count + " buys / " + candidate.sell_count + " sells · " +
          candidate.observed_events + " stored events";
        const detail = document.createElement("span");
        detail.textContent = "Net " + fmtUsd(candidate.net_flow_usd) +
          " · Buy pressure " + Number(candidate.buy_pressure_pct).toFixed(1) +
          "% · Sample " + candidate.lookback_days + "d · Research signal only";
        row.append(title, meta, detail);
        list.appendChild(row);
      }
    }
  } catch (error) {
    $("history-updated").textContent = "Local database could not be read";
  }
}

async function loadAddressHistory(kind) {
  const addressInput = $(kind === "wallet" ? "history-wallet-address" : "history-token-address");
  const address = addressInput.value.trim();
  if (!address) {
    $("history-results").textContent = "Masukkan address terlebih dahulu.";
    return;
  }
  const chain = $("chain-select").value;
  const endpoint = kind === "wallet" ? "/api/history/wallet?wallet=" : "/api/history/token?address=";
  const response = await fetch(endpoint + encodeURIComponent(address) +
    "&chain=" + encodeURIComponent(chain) + "&limit=30", { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "History query failed");
  renderHistoryRows(payload.observations, kind);
}


function renderWalletActivity(data) {
  const container = $("history-wallet-pnl");
  container.replaceChildren();
  const coverage = data.coverage || {};
  const sync = data.sync || {};
  const status = document.createElement("div");
  status.className = "history-record";
  const title = document.createElement("strong");
  title.textContent = "Activity sync · " + (sync.status || "NOT_STARTED");
  const meta = document.createElement("small");
  const pagesRead = coverage.pages_read_current_sample ?? coverage.pages_read ?? 0;
  const pageCap = coverage.max_pages_per_sample ?? coverage.max_pages_per_scan ?? 3;
  const rowsReturned = coverage.rows_returned_current_sample ?? coverage.rows_returned ?? 0;
  const rowsRejected = coverage.rows_rejected_current_sample ?? coverage.rows_rejected ?? 0;
  const hasMore = coverage.has_more_current_sample ?? coverage.has_more ?? false;
  meta.textContent = pagesRead + " / " + pageCap +
    " pages · " + rowsReturned + " rows returned · " +
    rowsRejected + " rows rejected · " +
    (hasMore ? "more pages available" : "no next page reported");
  const detail = document.createElement("span");
  detail.textContent = coverage.note || "Bounded sample; not a full wallet ledger.";
  status.append(title, meta, detail);
  container.appendChild(status);

  const pnl = data.daily_pnl || {};
  const pnlCoverage = data.pnl_history_coverage || {};
  const pnlCoverageNote = document.createElement("p");
  pnlCoverageNote.className = "table-footnote";
  const storedEvents = pnlCoverage.stored_event_count ?? 0;
  const usedEvents = pnlCoverage.events_used_for_pnl ?? 0;
  pnlCoverageNote.textContent = usedEvents + " / " + storedEvents +
    " stored activity events included in P&L" +
    (pnlCoverage.truncated_at_100k
      ? " · TRUNCATED at 100,000 rows; newer stored events are outside this calculation."
      : "") +
    ". " + (pnlCoverage.note || "Activity history is a bounded provider sample.");
  container.appendChild(pnlCoverageNote);
  if (!pnl.days?.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Belum ada transaksi bertanggal untuk membangun realized P&L harian.";
    container.appendChild(empty);
    return;
  }
  const table = document.createElement("div");
  table.className = "history-pnl-table";
  const heading = document.createElement("div");
  heading.className = "history-pnl-row history-pnl-head";
  for (const label of ["DATE (UTC)", "SELLS", "GROSS REALIZED", "CUMULATIVE GROSS", "COVERAGE"]) {
    const cell = document.createElement("span");
    cell.textContent = label;
    heading.appendChild(cell);
  }
  table.appendChild(heading);
  for (const day of pnl.days) {
    const row = document.createElement("div");
    row.className = "history-pnl-row";
    const values = [
      day.date_utc,
      String(day.sell_events),
      day.gross_realized_pnl_usd == null ? "INCOMPLETE" : fmtUsd(day.gross_realized_pnl_usd),
      day.cumulative_gross_realized_pnl_usd == null ? "—" : fmtUsd(day.cumulative_gross_realized_pnl_usd),
      day.coverage
    ];
    values.forEach((value, index) => {
      const cell = document.createElement("span");
      cell.textContent = value;
      if (index === 2 && day.gross_realized_pnl_usd != null) {
        cell.className = Number(day.gross_realized_pnl_usd) >= 0 ? "positive" : "negative";
      }
      row.appendChild(cell);
    });
    table.appendChild(row);
  }
  container.appendChild(table);
  const note = document.createElement("p");
  note.className = "table-footnote";
  note.textContent = "Gross realized sell P&L = cost_usd − buy_cost_usd. Gas is reported separately by source; this display is not net account P&L or a complete equity curve. " +
    "Stored-sample gross realized P&L: " + (pnl.gross_realized_pnl_total_usd == null
      ? "unavailable because one or more sell rows lack cost basis/proceeds."
      : fmtUsd(pnl.gross_realized_pnl_total_usd)) +
    (pnlCoverage.truncated_at_100k
      ? " · Partial calculation: newer stored rows were excluded by the 100,000-row safety cap."
      : " · Only fetched GMGN pages are covered.");
  container.appendChild(note);
}

async function loadWalletActivity() {
  const wallet = $("history-wallet-address").value.trim();
  if (!wallet) throw new Error("Masukkan wallet address terlebih dahulu.");
  const chain = $("chain-select").value;
  const response = await fetch("/api/history/wallet/activity?chain=" + encodeURIComponent(chain) +
    "&wallet=" + encodeURIComponent(wallet) + "&limit=300", { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Activity history unavailable.");
  renderWalletActivity(payload);
}

async function syncWalletActivity() {
  const wallet = $("history-wallet-address").value.trim();
  if (!wallet) throw new Error("Masukkan wallet address terlebih dahulu.");
  const response = await fetch("/api/history/wallet/activity/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chain: $("chain-select").value, wallet })
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Activity sync failed.");
  renderWalletActivity(payload);
  setError("Satu halaman activity tersimpan. Quota lokal: " +
    payload.page.local_quota_guard.used_units + "/" +
    payload.page.local_quota_guard.limit_units + " unit UTC hari ini.");
}

function renderTokenDossier(data) {
  const container = $("history-token-intelligence");
  container.replaceChildren();
  if (!data || !data.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Belum ada token intelligence yang tersimpan.";
    container.appendChild(empty);
    return;
  }
  const latest = data[0];
  const item = latest.dossier || {};
  const fields = [
    ["TOKEN", (item.symbol || "UNKNOWN") + " · " + (item.address || "")],
    ["MARKET CAP", item.market_cap_usd == null ? "Unavailable" : fmtUsd(item.market_cap_usd)],
    ["MIGRATION MARKET CAP", item.migration_market_cap_usd == null ? "Unavailable" : fmtUsd(item.migration_market_cap_usd)],
    ["LIQUIDITY", item.liquidity_usd == null ? "Unavailable" : fmtUsd(item.liquidity_usd)],
    ["HOLDER COUNT", item.holder_count == null ? "Unavailable" : item.holder_count],
    ["TOP-10 SECURITY RATE", item.top_10_holder_rate_security == null ? "Unavailable" : fmtPct(item.top_10_holder_rate_security)],
    ["TOP-10 OBSERVED WALLET SHARE", item.top_10_wallet_concentration_pct == null ? "Unavailable / fewer than 10 classified wallets" : Number(item.top_10_wallet_concentration_pct).toFixed(2) + "%"],
    ["OBSERVED HOLDER SUPPLY SAMPLE", item.top_holder_sample_supply_pct == null ? "Unavailable / no holder sample" : Number(item.top_holder_sample_supply_pct).toFixed(2) + "%"],
    ["CREATOR", item.creator_address || "Unavailable"],
    ["CREATOR LAUNCH COUNT", item.creator_open_count == null ? "Unavailable" : item.creator_open_count],
    ["CREATOR FUNDING SOURCE", item.creator_funder_address || "Unavailable"],
    ["LOCKED SUPPLY RATIO", item.locked_supply_ratio == null ? "Unavailable" : fmtPct(item.locked_supply_ratio)],
    ["LP BURN STATUS", item.lp_burn_status || "Unavailable"],
    ["LP LOCK STATUS", item.lp_lock_status || "Not confirmed"],
    ["RUG RATIO", item.rug_ratio == null ? "Unavailable" : fmtPct(item.rug_ratio)],
    ["SUSPICIOUS WALLETS (SAMPLE)", item.sampled_suspicious_wallets == null ? "Unavailable / no holder sample" : item.sampled_suspicious_wallets]
  ];
  for (const [label, value] of fields) {
    const row = document.createElement("div");
    row.className = "history-record";
    const title = document.createElement("strong");
    title.textContent = label;
    const detail = document.createElement("span");
    detail.textContent = String(value);
    row.append(title, detail);
    container.appendChild(row);
  }
  const launchHistory = item.creator_history;
  if (launchHistory && typeof launchHistory === "object") {
    const creatorFields = [
      ["DECLARED CREATOR LAUNCHES", launchHistory.declared_total_created ?? "Unavailable"],
      ["MIGRATED / GRADUATED", launchHistory.open_count ?? "Unavailable"],
      ["NOT YET MIGRATED", launchHistory.inner_count ?? "Unavailable"],
      ["GRADUATION RATIO", launchHistory.open_ratio == null ? "Unavailable" : fmtPct(launchHistory.open_ratio)],
      ["TOKENS RETURNED", (launchHistory.tokens_returned ?? 0) +
        (launchHistory.token_rows_may_be_truncated ? " · sample may be truncated" : "")]
    ];
    for (const [label, value] of creatorFields) {
      const row = document.createElement("div");
      row.className = "history-record";
      const title = document.createElement("strong");
      title.textContent = label;
      const detail = document.createElement("span");
      detail.textContent = String(value);
      row.append(title, detail);
      container.appendChild(row);
    }
    const ath = launchHistory.creator_ath_info || {};
    const athRow = document.createElement("div");
    athRow.className = "history-record";
    const athTitle = document.createElement("strong");
    athTitle.textContent = "CREATOR BEST ATH";
    const athDetail = document.createElement("span");
    athDetail.textContent = (ath.token_symbol || "UNKNOWN") + " · " +
      (ath.ath_mc == null ? "Unavailable" : fmtUsd(ath.ath_mc)) +
      " · " + (ath.ath_token || "");
    athRow.append(athTitle, athDetail);
    container.appendChild(athRow);
    const sample = document.createElement("div");
    sample.className = "history-record";
    const sampleTitle = document.createElement("strong");
    sampleTitle.textContent = "LAUNCH HISTORY SAMPLE";
    sample.appendChild(sampleTitle);
    for (const token of (launchHistory.tokens || []).slice(0, 5)) {
      const detail = document.createElement("span");
      detail.textContent = (token.symbol || "UNKNOWN") + " · " +
        (token.token_address || "") + " · ATH " +
        (token.ath_market_cap_usd == null ? "Unavailable" : fmtUsd(token.ath_market_cap_usd)) +
        " · migrated " + (token.is_open == null ? "unknown" : token.is_open ? "yes" : "no");
      sample.appendChild(detail);
    }
    container.appendChild(sample);
  }
  const footer = document.createElement("p");
  footer.className = "table-footnote";
  footer.textContent = "Observed at " + dateTime(latest.observed_at) +
    " · holder sample " + (item.top_holder_rows_returned || 0) + " rows · " +
    (item.holder_distribution_status || "NO_DATA") +
    ". Holder percentages are shares of total supply, not tradeable float. Shared funding sources do not prove common ownership.";
  container.appendChild(footer);
}

async function loadTokenDossier() {
  const address = $("history-token-address").value.trim();
  if (!address) throw new Error("Masukkan token contract terlebih dahulu.");
  const response = await fetch("/api/history/token/intelligence?chain=" +
    encodeURIComponent($("chain-select").value) + "&address=" + encodeURIComponent(address), { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Token intelligence unavailable.");
  renderTokenDossier(payload.observations);
}

async function inspectTokenBase() {
  const address = $("history-token-address").value.trim();
  if (!address) throw new Error("Masukkan token contract terlebih dahulu.");
  const response = await fetch("/api/history/token/inspect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chain: $("chain-select").value, address })
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Token inspection failed.");
  await loadTokenDossier();
  setError("Token info/security/pool tersimpan. Budget lokal digunakan: " +
    payload.local_quota_guard.used_units + "/" + payload.local_quota_guard.limit_units + " unit UTC.");
}

async function inspectCreatorHistory() {
  const address = $("history-token-address").value.trim();
  if (!address) throw new Error("Masukkan token contract terlebih dahulu.");
  const response = await fetch("/api/history/token/creator-history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chain: $("chain-select").value, address })
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Creator launch history unavailable.");
  await loadTokenDossier();
  const guard = payload.creator_history_quota_guard || {};
  setError("Creator launch history tersimpan. Budget lokal: " +
    (guard.used_units ?? "—") + "/" + (guard.limit_units ?? "—") + " unit UTC.");
}

async function inspectTokenHolders() {
  const address = $("history-token-address").value.trim();
  if (!address) throw new Error("Masukkan token contract terlebih dahulu.");
  const response = await fetch("/api/history/token/holders", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chain: $("chain-select").value, address })
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Holder inspection failed.");
  await loadTokenDossier();
  setError("Holder sample tersimpan: " + (payload.top_holder_rows_returned || 0) + " top holder rows.");
}

function setTab(tab) {
  document.querySelectorAll("[data-tab]").forEach((button) => {
    const active = button.dataset.tab === tab;
    button.classList.toggle("active", active);
    if (button.getAttribute("role") === "tab") button.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".view-panel").forEach((panel) => panel.classList.toggle("active", panel.id === "panel-" + tab));
  if (tab === "history") loadHistoryDashboard();
}

async function loadMonitor() {
  setError("");
  $("apply-button").disabled = true;
  $("apply-button").textContent = "Loading…";
  const params = new URLSearchParams({
    chain: $("chain-select").value,
    category: $("category-select").value,
    period: $("period-select").value,
    window: $("window-select").value
  });
  try {
    const response = await fetch("/api/monitor?" + params.toString(), { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "GMGN query failed");
    renderSummary(data);
    renderTokens(data.tokens);
    renderWallets(data.wallets, data.chain);
    renderActivity(data.activity);
    renderClusters(data.clusters);
    renderSharedFunderClusters(data.shared_funder_clusters || []);
    if (data.stats_error) {
      setError("Trade feed berhasil dibaca, tetapi pengayaan wallet stats gagal: " + data.stats_error.message);
    }
  } catch (error) {
    setError(error.message || "Tidak dapat mengambil data GMGN.");
    showEmpty($("token-rows"), 10, "Data belum tersedia.");
    showEmpty($("wallet-rows"), 9, "Data wallet belum tersedia.");
    $("activity-list").textContent = "Data aktivitas belum tersedia.";
    $("cluster-grid").textContent = "Data cluster belum tersedia.";
  } finally {
    $("apply-button").disabled = false;
    $("apply-button").innerHTML = "<span>⌕</span> Apply filters";
  }
}

document.querySelectorAll("[data-tab]").forEach((button) => {
  button.addEventListener("click", () => setTab(button.dataset.tab));
});
$("apply-button").addEventListener("click", loadMonitor);
$("refresh-button").addEventListener("click", loadMonitor);
$("chain-select").addEventListener("change", () => {
  $("chain-label").textContent = ({ sol: "Solana", bsc: "BNB Chain", base: "Base", eth: "Ethereum" })[$("chain-select").value];
  if ($("panel-history").classList.contains("active")) loadHistoryDashboard();
});
// Only explicit Apply filters / Refresh controls start a GMGN provider refresh.
$("history-wallet-search").addEventListener("click", () => loadAddressHistory("wallet").catch((error) => {
  $("history-results").textContent = error.message || "Wallet history unavailable.";
}));
$("history-token-search").addEventListener("click", () => loadAddressHistory("token").catch((error) => {
  $("history-results").textContent = error.message || "Token history unavailable.";
}));

$("history-wallet-activity-sync").addEventListener("click", () => syncWalletActivity().catch((error) => {
  setError(error.message || "Activity sync unavailable.");
}));
$("history-wallet-activity-show").addEventListener("click", () => loadWalletActivity().catch((error) => {
  setError(error.message || "Activity history unavailable.");
}));
$("history-token-inspect").addEventListener("click", () => inspectTokenBase().catch((error) => {
  setError(error.message || "Token inspection unavailable.");
}));
$("history-token-creator").addEventListener("click", () => inspectCreatorHistory().catch((error) => {
  setError(error.message || "Creator launch history unavailable.");
}));
$("history-token-holders").addEventListener("click", () => inspectTokenHolders().catch((error) => {
  setError(error.message || "Holder inspection unavailable.");
}));


(async function boot() {
  await loadHistoryDashboard();
  const configured = await checkHealth();
  if (configured) {
    setError("GMGN siap. Data belum diminta; tekan Apply filters saat ingin memakai satu siklus kuota harian.");
    showEmpty($("token-rows"), 10, "Tekan Apply filters untuk mengambil sampel GMGN.");
    showEmpty($("wallet-rows"), 9, "Tekan Apply filters untuk mengambil sampel GMGN.");
  } else {
    setError("Untuk memuat data live, pasang gmgn-cli dan konfigurasikan API Key secara lokal. Website ini tidak menyediakan kolom untuk memasukkan secret.");
    showEmpty($("token-rows"), 10, "Belum terhubung ke GMGN.");
    showEmpty($("wallet-rows"), 9, "Belum terhubung ke GMGN.");
  }
})();
