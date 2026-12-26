(() => {
  "use strict";

  const config = window.IZI_CONFIG || {};
  const supabaseUrl = typeof config.supabaseUrl === "string" ? config.supabaseUrl.replace(/\/+$/, "") : "";
  const publishableKey = typeof config.publishableKey === "string" ? config.publishableKey : "";
  const $ = (id) => document.getElementById(id);
  const state = { session: null, runs: [], selectedRunId: null, busy: false, runtimeReady: false };

  function setMessage(message, kind = "info") {
    const target = $("app-message");
    target.textContent = message;
    target.dataset.kind = kind;
  }

  function setBusy(busy) {
    state.busy = busy;
    $("login-button").disabled = busy;
    $("ingest-button").disabled = busy || !state.session || !state.runtimeReady;
    $("refresh-button").disabled = busy || !state.session;
    $("logout-button").disabled = busy || !state.session;
  }

  function safeError(payload, status) {
    const data = payload && typeof payload === "object" ? payload : {};
    const code = [data.code, data.error_code, data.error, data.msg]
      .find((value) => typeof value === "string" && value.length > 0 && value.length <= 120);
    return code || ("HTTP_" + status);
  }

  async function requestJson(url, options = {}) {
    const response = await fetch(url, { cache: "no-store", ...options });
    const text = await response.text();
    let payload = null;
    try { payload = text ? JSON.parse(text) : null; } catch { payload = null; }
    return { response, payload };
  }

  function authHeaders(accessToken = null) {
    const headers = { apikey: publishableKey, "Content-Type": "application/json" };
    if (accessToken) headers.Authorization = "Bearer " + accessToken;
    return headers;
  }

  function isIziOwner(user) {
    return !!user && typeof user.id === "string" &&
      user.app_metadata && user.app_metadata.project_role === "izi_owner_console";
  }

  async function signIn(email, password) {
    const { response, payload } = await requestJson(
      supabaseUrl + "/auth/v1/token?grant_type=password",
      { method: "POST", headers: authHeaders(), body: JSON.stringify({ email, password }) },
    );
    if (!response.ok || !payload || typeof payload.access_token !== "string") {
      throw new Error(safeError(payload, response.status));
    }
    if (!isIziOwner(payload.user)) {
      try {
        await requestJson(supabaseUrl + "/auth/v1/logout?scope=local", {
          method: "POST",
          headers: authHeaders(payload.access_token),
        });
      } catch { /* discard the non-owner session even if best-effort revocation fails */ }
      throw new Error("PROJECT_IZI_OWNER_REQUIRED");
    }
    state.session = {
      accessToken: payload.access_token,
      refreshToken: typeof payload.refresh_token === "string" ? payload.refresh_token : null,
      expiresAt: Date.now() + Math.max(0, Number(payload.expires_in) || 3600) * 1000,
      user: payload.user,
    };
  }

  async function ensureAccessToken() {
    if (!state.session) throw new Error("LOGIN_REQUIRED");
    if (state.session.expiresAt > Date.now() + 60_000) return state.session.accessToken;
    if (!state.session.refreshToken) {
      state.session = null;
      throw new Error("SESSION_EXPIRED_LOGIN_AGAIN");
    }
    const { response, payload } = await requestJson(
      supabaseUrl + "/auth/v1/token?grant_type=refresh_token",
      {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ refresh_token: state.session.refreshToken }),
      },
    );
    if (!response.ok || !payload || typeof payload.access_token !== "string" || !isIziOwner(payload.user)) {
      state.session = null;
      throw new Error("SESSION_REFRESH_FAILED_LOGIN_AGAIN");
    }
    state.session = {
      accessToken: payload.access_token,
      refreshToken: typeof payload.refresh_token === "string" ? payload.refresh_token : state.session.refreshToken,
      expiresAt: Date.now() + Math.max(0, Number(payload.expires_in) || 3600) * 1000,
      user: payload.user,
    };
    return state.session.accessToken;
  }

  async function apiRequest(path, options = {}) {
    const token = await ensureAccessToken();
    const headers = { ...authHeaders(token), ...(options.headers || {}) };
    return requestJson(supabaseUrl + path, { ...options, headers });
  }

  function safeCount(value) {
    return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? String(value) : "—";
  }

  function addText(parent, tag, className, value) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = value == null ? "—" : String(value);
    parent.appendChild(element);
    return element;
  }

  function renderSummary(summary, rows) {
    const counts = IZIContract.summarizeRows(rows);
    const container = $("screening-summary");
    container.replaceChildren();
    const values = [
      ["TOTAL", counts.total_candidates],
      ["WATCH ELIGIBLE", counts.eligible_watch_candidates],
      ["INCOMPLETE", counts.incomplete_candidates],
      ["UNRANKED", counts.unranked_candidates],
    ];
    for (const [label, value] of values) {
      const card = document.createElement("article");
      card.className = "metric-card";
      addText(card, "span", "metric-label", label);
      addText(card, "strong", "metric-value", value);
      container.appendChild(card);
    }
    const backend = summary && summary.formula_version === IZIContract.FORMULA_VERSION
      ? "Ingestion summary: " + safeCount(summary.total_candidates) + " candidates · formula " + summary.formula_version
      : "Ringkasan dihitung ulang dari snapshot yang dibaca oleh owner session.";
    $("summary-note").textContent = backend;
  }

  function renderCandidates(rows) {
    const container = $("candidate-list");
    container.replaceChildren();
    const ranked = IZIContract.rankSnapshotRows(rows);
    if (!ranked.length) {
      addText(container, "p", "empty-state", "Belum ada market candidate snapshot untuk run ini.");
      return;
    }
    for (const item of ranked) {
      const record = item.record;
      const screening = record.screening && typeof record.screening === "object" ? record.screening : {};
      const card = document.createElement("article");
      card.className = "candidate-card status-" + item.classification.toLowerCase();
      const heading = document.createElement("div");
      heading.className = "candidate-heading";
      const title = (record.token_symbol || "UNKNOWN") + " · " + (record.token_name || "Unnamed token");
      addText(heading, "strong", "candidate-title", title);
      addText(heading, "span", "status-pill", item.classification);
      card.appendChild(heading);
      addText(card, "code", "address", record.token_address || "Mint unavailable");
      const score = item.classification === "WATCH" ? String(screening.score) : "Not ranked";
      addText(card, "p", "candidate-score", "IZI score: " + score);
      if (screening.status && screening.status !== item.classification) {
        addText(card, "p", "muted", "Producer status: " + screening.status + " · eligibility contract not satisfied");
      }
      if (Array.isArray(screening.reasons) && screening.reasons.length) {
        addText(card, "p", "muted", "Evidence: " + screening.reasons.join(", "));
      }
      const sources = Array.isArray(record.discovery_sources) ? record.discovery_sources.filter((x) => typeof x === "string") : [];
      if (sources.length) addText(card, "p", "muted", "Discovery: " + sources.join(", "));
      addText(card, "p", "snapshot-meta", "Provider " + (item.snapshot.provider || "—") + " · record " + (item.snapshot.record_index ?? "—"));
      container.appendChild(card);
    }
  }

  function renderWallets(rows) {
    const container = $("wallet-list");
    container.replaceChildren();
    if (!rows.length) {
      addText(container, "p", "empty-state", "Belum ada wallet snapshot. Helius bersifat opsional.");
      return;
    }
    for (const row of rows) {
      const record = IZIContract.recordFromSnapshot(row);
      const card = document.createElement("article");
      card.className = "wallet-card";
      addText(card, "strong", "candidate-title", record.wallet || "Wallet address unavailable");
      const tags = Array.isArray(record.candidate_tags) ? record.candidate_tags.filter((x) => typeof x === "string") : [];
      addText(card, "p", "muted", "IZI heuristic candidates: " + (tags.length ? tags.join(", ") : "none"));
      addText(card, "p", "muted", "Historical sample: " + (record.historical_analysis_completeness || "unknown") +
        " · more pages: " + String(record.historical_window_has_more ?? "unknown"));
      addText(card, "p", "muted", "Recent sample: " + (record.recent_analysis_completeness || "unknown") +
        " · more pages: " + String(record.recent_window_has_more ?? "unknown"));
      addText(card, "p", "snapshot-meta", record.analysis_completeness_scope || "Bounded sample coverage not supplied");
      container.appendChild(card);
    }
  }

  function renderRuns() {
    const select = $("run-select");
    select.replaceChildren();
    if (!state.runs.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "No ingestion runs";
      select.appendChild(option);
      select.disabled = true;
      return;
    }
    select.disabled = false;
    for (const run of state.runs) {
      const option = document.createElement("option");
      option.value = run.run_id;
      option.textContent = new Date(run.started_at).toLocaleString() + " · " + run.status;
      select.appendChild(option);
    }
    if (!state.selectedRunId || !state.runs.some((run) => run.run_id === state.selectedRunId)) {
      state.selectedRunId = state.runs[0].run_id;
    }
    select.value = state.selectedRunId;
  }

  async function loadSelectedRun() {
    const run = state.runs.find((item) => item.run_id === state.selectedRunId);
    if (!run) {
      renderSummary(null, []);
      renderCandidates([]);
      renderWallets([]);
      return;
    }
    const params = new URLSearchParams({
      select: "provider,dataset,record_index,observed_at_epoch_s,record_json,captured_at",
      run_id: "eq." + run.run_id,
      dataset: "eq.market_candidates",
      provider: "eq.dexscreener",
      order: "record_index.asc",
    });
    const walletParams = new URLSearchParams({
      select: "provider,dataset,record_index,observed_at_epoch_s,record_json,captured_at",
      run_id: "eq." + run.run_id,
      dataset: "eq.wallet_activity",
      provider: "eq.helius",
      order: "record_index.asc",
    });
    const [market, wallets] = await Promise.all([
      apiRequest("/rest/v1/izi_onchain_snapshots?" + params.toString()),
      apiRequest("/rest/v1/izi_onchain_snapshots?" + walletParams.toString()),
    ]);
    for (const result of [market, wallets]) {
      if (!result.response.ok) throw new Error(safeError(result.payload, result.response.status));
    }
    const marketRows = Array.isArray(market.payload) ? market.payload : [];
    const walletRows = Array.isArray(wallets.payload) ? wallets.payload : [];
    renderSummary(IZIContract.runSummary(run), marketRows.map((row) => ({
      record_json: { record: IZIContract.recordFromSnapshot(row) },
    })));
    renderCandidates(marketRows);
    renderWallets(walletRows);
    $("run-detail").textContent = "Run " + run.run_id + " · " + run.status + " · started " + run.started_at;
  }

  async function refreshRuns() {
    state.runtimeReady = false;
    const params = new URLSearchParams({
      select: "run_id,started_at,finished_at,status,result_json",
      order: "started_at.desc",
      limit: "20",
    });
    const snapshotProbe = new URLSearchParams({ select: "id", limit: "1" });
    const [runsResult, snapshotsResult] = await Promise.all([
      apiRequest("/rest/v1/izi_ingestion_runs?" + params.toString()),
      apiRequest("/rest/v1/izi_onchain_snapshots?" + snapshotProbe.toString()),
    ]);
    for (const result of [runsResult, snapshotsResult]) {
      if (!result.response.ok) throw new Error(safeError(result.payload, result.response.status));
    }
    state.runs = Array.isArray(runsResult.payload) ? runsResult.payload : [];
    renderRuns();
    await loadSelectedRun();
    state.runtimeReady = true;
  }

  async function runIngestion() {
    setBusy(true);
    setMessage("Menjalankan satu siklus ingestion manual…", "info");
    try {
      const { response, payload } = await apiRequest("/functions/v1/izi-free-ingest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      if (!response.ok) throw new Error(safeError(payload, response.status));
      await refreshRuns();
      const runStatus = payload && typeof payload.status === "string" ? payload.status : "unknown";
      setMessage("Ingestion selesai dengan status " + runStatus + ".", "success");
    } catch (error) {
      setMessage(error.message || "INGESTION_FAILED", "error");
    } finally {
      setBusy(false);
    }
  }

  function showDashboard() {
    $("login-panel").hidden = true;
    $("dashboard-panel").hidden = false;
    setBusy(false);
  }

  function showLogin() {
    state.session = null;
    state.runs = [];
    state.selectedRunId = null;
    state.runtimeReady = false;
    $("dashboard-panel").hidden = true;
    $("login-panel").hidden = false;
    setBusy(false);
  }

  $("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!supabaseUrl || !publishableKey) {
      setMessage("Environment config belum tersedia atau tidak valid. Buat runtime-config.js melalui build-config.cjs.", "error");
      return;
    }
    setBusy(true);
    const email = $("email").value.trim();
    const password = $("password").value;
    try {
      await signIn(email, password);
      $("password").value = "";
      showDashboard();
      try {
        await refreshRuns();
        setMessage("Owner session aktif. Data dibaca melalui RLS; tidak ada provider refresh otomatis.", "success");
      } catch (error) {
        setMessage("Owner session aktif, tetapi IZI snapshot schema belum siap: " + (error.message || "SNAPSHOT_READ_FAILED"), "error");
      }
      setBusy(false);
    } catch (error) {
      $("password").value = "";
      state.session = null;
      setMessage(error.message || "LOGIN_FAILED", "error");
      setBusy(false);
    }
  });

  $("ingest-button").addEventListener("click", runIngestion);
  $("refresh-button").addEventListener("click", async () => {
    setBusy(true);
    try {
      await refreshRuns();
      setMessage("Snapshot berhasil dibaca ulang.", "success");
    } catch (error) {
      setMessage(error.message || "SNAPSHOT_READ_FAILED", "error");
    } finally { setBusy(false); }
  });
  $("logout-button").addEventListener("click", async () => {
    const current = state.session;
    showLogin();
    setMessage("Session lokal dihapus.", "info");
    if (current && current.accessToken) {
      try {
        const { response } = await requestJson(supabaseUrl + "/auth/v1/logout?scope=local", {
          method: "POST",
          headers: authHeaders(current.accessToken),
        });
        if (!response.ok) throw new Error("SESSION_REVOCATION_FAILED");
        setMessage("Session lokal dihapus dan sesi Supabase ini sudah dicabut.", "success");
      } catch {
        setMessage("Session dihapus dari tab ini; pencabutan sesi server tidak dapat diverifikasi.", "info");
      }
    }
  });
  $("run-select").addEventListener("change", async (event) => {
    state.selectedRunId = event.target.value;
    try { await loadSelectedRun(); }
    catch (error) { setMessage(error.message || "SNAPSHOT_READ_FAILED", "error"); }
  });

  if (!supabaseUrl || !publishableKey) setMessage("Environment config belum tersedia atau tidak valid. Buat runtime-config.js melalui build-config.cjs.", "error");
})();
