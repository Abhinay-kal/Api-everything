"""Self-contained local Web Playground UI (opt-in via `api-everything serve --ui`)."""

from __future__ import annotations

PLAYGROUND_HTML = """<!doctype html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Api-everything Playground</title>
  <style>
    :root {
      --bg: #0f1117;
      --surface: #161922;
      --surface-2: #1d2130;
      --border: #262b3d;
      --text: #e6eaf5;
      --muted: #8b93ab;
      --accent: #7aa2f7;
      --accent-hover: #89b4fa;
      --green: #9ece6a;
      --amber: #e0af68;
      --red: #f7768e;
      --cyan: #7dcfff;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    }
    [data-theme="light"] {
      --bg: #f6f8fb;
      --surface: #ffffff;
      --surface-2: #f0f3f9;
      --border: #dce2ee;
      --text: #1a1e2e;
      --muted: #5c647d;
      --accent: #2f5af0;
      --accent-hover: #1e46d6;
      --green: #22863a;
      --amber: #b08800;
      --red: #cb2431;
      --cyan: #0366d6;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--sans);
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    header {
      height: 52px;
      padding: 0 18px;
      border-bottom: 1px solid var(--border);
      background: var(--surface);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-shrink: 0;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 600;
      font-size: 15px;
      letter-spacing: -0.01em;
    }
    .brand-dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--green);
      box-shadow: 0 0 0 3px rgba(158, 206, 106, 0.18);
    }
    .tabs {
      display: flex;
      gap: 6px;
      background: var(--surface-2);
      padding: 4px;
      border-radius: 8px;
      border: 1px solid var(--border);
    }
    .tab {
      border: 0;
      background: transparent;
      color: var(--muted);
      padding: 6px 12px;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
    }
    .tab.active {
      background: var(--surface);
      color: var(--text);
      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.15);
    }
    .header-actions {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .btn {
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 12.5px;
      font-weight: 500;
      cursor: pointer;
    }
    .btn:hover { border-color: var(--accent); }
    .btn-primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #fff;
      font-weight: 600;
      padding: 8px 16px;
      font-size: 13px;
    }
    .btn-primary:hover { background: var(--accent-hover); }
    .btn-primary:disabled { opacity: 0.6; cursor: wait; }
    .workspace {
      display: flex;
      flex: 1;
      min-height: 0;
    }
    aside {
      width: 300px;
      border-right: 1px solid var(--border);
      background: var(--surface);
      display: flex;
      flex-direction: column;
      min-height: 0;
      flex-shrink: 0;
    }
    .sidebar-top {
      padding: 12px;
      border-bottom: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    input[type="text"], input[type="number"], input[type="password"] {
      width: 100%;
      padding: 8px 10px;
      border-radius: 7px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      font-size: 13px;
      font-family: inherit;
      outline: none;
    }
    input:focus { border-color: var(--accent); }
    .filters {
      display: flex;
      gap: 6px;
      align-items: center;
    }
    .pill {
      border: 1px solid var(--border);
      background: transparent;
      color: var(--muted);
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 11.5px;
      cursor: pointer;
    }
    .pill.active {
      border-color: var(--accent);
      color: var(--accent);
      background: rgba(122, 162, 247, 0.1);
    }
    .count-label {
      margin-left: auto;
      font-size: 11.5px;
      color: var(--muted);
    }
    .recipe-list {
      overflow-y: auto;
      padding: 6px;
      flex: 1;
    }
    .recipe-item {
      width: 100%;
      text-align: left;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text);
      padding: 9px 10px;
      border-radius: 8px;
      cursor: pointer;
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .recipe-item:hover { background: var(--surface-2); }
    .recipe-item.active {
      background: var(--surface-2);
      border-color: var(--accent);
    }
    .recipe-item-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      font-family: var(--mono);
      font-size: 12.5px;
      font-weight: 600;
    }
    .recipe-item-desc {
      font-size: 12px;
      color: var(--muted);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .badge {
      font-family: var(--sans);
      font-size: 10.5px;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 999px;
      border: 1px solid var(--border);
      color: var(--muted);
      flex-shrink: 0;
    }
    .badge-stable { color: var(--green); border-color: rgba(158, 206, 106, 0.35); }
    .badge-exp { color: var(--amber); border-color: rgba(224, 175, 104, 0.35); }
    .badge-err { color: var(--red); border-color: rgba(247, 118, 142, 0.35); }
    main {
      flex: 1;
      overflow-y: auto;
      padding: 22px 26px;
      min-width: 0;
    }
    .panel { display: none; max-width: 980px; margin: 0 auto; }
    .panel.active { display: block; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 18px;
      margin-bottom: 16px;
    }
    .recipe-header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
      margin-bottom: 10px;
    }
    .recipe-title {
      margin: 0;
      font-family: var(--mono);
      font-size: 20px;
      font-weight: 700;
    }
    .recipe-desc { margin: 6px 0 14px; color: var(--muted); font-size: 14px; line-height: 1.45; }
    .curl-box {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 12px;
      font-family: var(--mono);
      font-size: 12px;
      color: var(--cyan);
      overflow-x: auto;
    }
    .param-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 14px;
      margin-bottom: 16px;
    }
    .field label {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 12.5px;
      font-weight: 600;
      margin-bottom: 6px;
      font-family: var(--mono);
    }
    .field-hint { font-size: 11.5px; color: var(--muted); margin-top: 4px; }
    .run-bar {
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }
    .response-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
    }
    .response-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    pre.json-out {
      margin: 0;
      padding: 14px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      font-family: var(--mono);
      font-size: 12.5px;
      line-height: 1.5;
      overflow: auto;
      max-height: 460px;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .kpi-label { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
    .kpi-val { font-size: 24px; font-weight: 700; font-family: var(--mono); }
    .bar-row {
      display: grid;
      grid-template-columns: 78px 1fr 48px;
      align-items: center;
      gap: 10px;
      margin: 7px 0;
      font-family: var(--mono);
      font-size: 12px;
    }
    .bar-track {
      height: 10px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 999px;
      overflow: hidden;
    }
    .bar-fill { height: 100%; background: var(--accent); border-radius: 999px; }
    .token-banner {
      display: none;
      padding: 12px 16px;
      margin-bottom: 14px;
      border-radius: 8px;
      border: 1px solid rgba(224, 175, 104, 0.45);
      background: rgba(224, 175, 104, 0.08);
      gap: 10px;
      align-items: center;
      flex-wrap: wrap;
    }
    .token-banner.visible { display: flex; }
    @media (max-width: 800px) {
      .workspace { flex-direction: column; }
      aside { width: 100%; height: 220px; border-right: 0; border-bottom: 1px solid var(--border); }
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span class="brand-dot"></span>
      <span>api-everything</span>
      <span class="badge" id="recipeCountBadge">...</span>
    </div>
    <div class="tabs">
      <button class="tab active" data-tab="playground">Playground</button>
      <button class="tab" data-tab="probe">Probe URL</button>
      <button class="tab" data-tab="metrics">Health &amp; /metrics</button>
    </div>
    <div class="header-actions">
      <button class="btn" id="themeBtn" title="Toggle theme">Theme</button>
    </div>
  </header>

  <div class="workspace">
    <aside>
      <div class="sidebar-top">
        <input
          id="searchInput"
          type="text"
          placeholder="Filter recipes (e.g. hackernews, github)..."
        />
        <div class="filters">
          <button class="pill active" data-filter="all">All</button>
          <button class="pill" data-filter="stable">stable</button>
          <button class="pill" data-filter="experimental">experimental</button>
          <span class="count-label" id="visibleCount">0</span>
        </div>
      </div>
      <div class="recipe-list" id="recipeList"></div>
    </aside>

    <main>
      <div class="token-banner" id="tokenBanner">
        <span style="font-size:13px;">API token required:</span>
        <input
          id="tokenInput"
          type="password"
          placeholder="Paste API_EVERYTHING_TOKEN"
          style="max-width:280px;"
        />
        <button class="btn btn-primary" id="saveTokenBtn">Save Token</button>
      </div>

      <section class="panel active" id="panel-playground">
        <div class="card" id="recipeDetail">
          <div class="recipe-header">
            <h1 class="recipe-title" id="recipeName">Select a recipe</h1>
            <div style="display:flex;gap:6px;" id="recipeBadges"></div>
          </div>
          <p class="recipe-desc" id="recipeDesc">
            Pick any recipe from the sidebar to inspect parameters and run it live.
          </p>
          <div class="curl-box">
            <code id="curlPreview">curl -s 'http://127.0.0.1:8750/v1/recipes'</code>
            <button class="btn" id="copyCurlBtn">Copy curl</button>
          </div>
        </div>

        <div class="card">
          <form id="runForm">
            <div class="param-grid" id="paramGrid"></div>
            <div class="run-bar">
              <button type="submit" class="btn btn-primary" id="runBtn">Run Recipe</button>
              <span style="font-size:12px;color:var(--muted);" id="runHint">
                Executes in a warm browser and returns captured JSON.
              </span>
            </div>
          </form>
        </div>

        <div class="card">
          <div class="response-header">
            <div class="response-meta" id="responseMeta">
              <span class="badge">Ready</span>
            </div>
            <button class="btn" id="copyJsonBtn">Copy JSON</button>
          </div>
          <pre class="json-out" id="jsonOut">// Response JSON will appear here</pre>
        </div>
      </section>

      <section class="panel" id="panel-probe">
        <div class="card">
          <h2 style="margin:0 0 8px;font-size:18px;">Probe a Live URL (Structure Only)</h2>
          <p class="recipe-desc" style="margin-top:0;">
            Paste any public URL to inspect its XHR/fetch JSON calls and scaffold a recipe
            without leaving the browser.
          </p>
          <form id="probeForm" style="display:flex;gap:10px;flex-wrap:wrap;">
            <input
              id="probeUrlInput"
              type="text"
              placeholder="https://hn.algolia.com/?q=playwright"
              style="flex:1;min-width:260px;"
            />
            <button type="submit" class="btn btn-primary" id="probeBtn">Probe URL</button>
          </form>
        </div>
        <div id="probeResults"></div>
      </section>

      <section class="panel" id="panel-metrics">
        <div class="run-bar" style="justify-content:space-between;margin-bottom:14px;">
          <h2 style="margin:0;font-size:18px;">Daemon Health &amp; Prometheus Metrics</h2>
          <div style="display:flex;gap:8px;align-items:center;">
            <label
              style="font-size:12.5px;color:var(--muted);display:flex;align-items:center;gap:5px;"
            >
              <input type="checkbox" id="autoRefresh" /> Auto-refresh (5s)
            </label>
            <button class="btn" id="refreshMetricsBtn">Refresh</button>
          </div>
        </div>
        <div class="kpi-grid" id="kpiGrid"></div>
        <div class="card">
          <div style="font-size:13px;font-weight:600;margin-bottom:10px;">
            Lease Latency Histogram (cumulative)
          </div>
          <div id="latencyBars"></div>
        </div>
        <div class="card">
          <div style="font-size:13px;font-weight:600;margin-bottom:10px;">Raw /metrics</div>
          <pre class="json-out" id="rawMetrics" style="max-height:260px;">Loading...</pre>
        </div>
      </section>
    </main>
  </div>

  <script>
    const state = {
      recipes: [],
      filter: "all",
      query: "",
      selected: null,
      lastJson: null,
      token: sessionStorage.getItem("api_everything_token") || "",
      timer: null,
    };

    const $ = (id) => document.getElementById(id);

    function authHeaders() {
      return state.token ? { Authorization: "Bearer " + state.token } : {};
    }

    async function apiFetch(url, opts = {}) {
      const res = await fetch(url, {
        ...opts,
        headers: { ...(opts.headers || {}), ...authHeaders() },
      });
      if (res.status === 401) $("tokenBanner").classList.add("visible");
      return res;
    }

    function buildRunUrl(name, params) {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(params)) {
        if (v !== "" && v !== null && v !== undefined) qs.set(k, String(v));
      }
      const q = qs.toString();
      return `/v1/run/${encodeURIComponent(name)}${q ? "?" + q : ""}`;
    }

    function updateCurl() {
      if (!state.selected) return;
      const params = collectFormParams();
      const path = buildRunUrl(state.selected.name, params);
      $("curlPreview").textContent = `curl -s '${window.location.origin}${path}' | jq .`;
    }

    function collectFormParams() {
      const out = {};
      if (!state.selected) return out;
      for (const key of Object.keys(state.selected.params || {})) {
        const el = document.getElementById("param-" + key);
        if (el) out[key] = el.value;
      }
      return out;
    }

    function renderSidebar() {
      const q = state.query.trim().toLowerCase();
      const filtered = state.recipes.filter((r) => {
        if (state.filter !== "all" && r.status !== state.filter) return false;
        if (!q) return true;
        return r.name.toLowerCase().includes(q) || (r.description || "").toLowerCase().includes(q);
      });
      $("visibleCount").textContent = `${filtered.length} shown`;
      const list = $("recipeList");
      list.textContent = "";
      for (const r of filtered) {
        const btn = document.createElement("button");
        const isActive = state.selected && state.selected.name === r.name;
        btn.className = "recipe-item" + (isActive ? " active" : "");
        btn.type = "button";
        const top = document.createElement("div");
        top.className = "recipe-item-top";
        const nameSpan = document.createElement("span");
        nameSpan.textContent = r.name;
        const badge = document.createElement("span");
        badge.className = "badge " + (r.status === "stable" ? "badge-stable" : "badge-exp");
        badge.textContent = r.status;
        top.append(nameSpan, badge);
        const desc = document.createElement("div");
        desc.className = "recipe-item-desc";
        desc.textContent = r.description || "No description";
        btn.append(top, desc);
        btn.addEventListener("click", () => selectRecipe(r));
        list.appendChild(btn);
      }
    }

    function selectRecipe(r) {
      state.selected = r;
      $("recipeName").textContent = r.name;
      $("recipeDesc").textContent = r.description || "No description provided.";
      const badges = $("recipeBadges");
      badges.textContent = "";
      for (const [label, cls] of [
        [r.status, r.status === "stable" ? "badge-stable" : "badge-exp"],
        [r.session, ""],
        ["collect: " + r.collect, ""],
      ]) {
        const b = document.createElement("span");
        b.className = "badge " + cls;
        b.textContent = label;
        badges.appendChild(b);
      }

      const grid = $("paramGrid");
      grid.textContent = "";
      const entries = Object.entries(r.params || {});
      if (entries.length === 0) {
        const p = document.createElement("div");
        p.style.color = "var(--muted)";
        p.style.fontSize = "13px";
        p.textContent = "This recipe takes no parameters.";
        grid.appendChild(p);
      } else {
        for (const [key, spec] of entries) {
          const wrap = document.createElement("div");
          wrap.className = "field";
          const lbl = document.createElement("label");
          lbl.setAttribute("for", "param-" + key);
          lbl.textContent = key + " ";
          const typeTag = document.createElement("span");
          typeTag.className = "badge";
          typeTag.textContent = spec.required ? `${spec.type} · required` : spec.type;
          lbl.appendChild(typeTag);
          const input = document.createElement("input");
          input.id = "param-" + key;
          input.type = spec.type === "int" || spec.type === "float" ? "number" : "text";
          const hasDefault = spec.default !== null && spec.default !== undefined;
          input.value = hasDefault ? String(spec.default) : "";
          input.placeholder = spec.description || key;
          input.addEventListener("input", updateCurl);
          wrap.append(lbl, input);
          if (spec.description) {
            const hint = document.createElement("div");
            hint.className = "field-hint";
            hint.textContent = spec.description;
            wrap.appendChild(hint);
          }
          grid.appendChild(wrap);
        }
      }
      updateCurl();
      renderSidebar();
    }

    async function runSelected(evt) {
      evt.preventDefault();
      if (!state.selected) return;
      const btn = $("runBtn");
      btn.disabled = true;
      btn.textContent = "Running...";
      const started = performance.now();
      try {
        const url = buildRunUrl(state.selected.name, collectFormParams());
        const res = await apiFetch(url);
        const ms = Math.round(performance.now() - started);
        const payload = await res.json();
        state.lastJson = JSON.stringify(payload, null, 2);
        $("jsonOut").textContent = state.lastJson;
        const meta = $("responseMeta");
        meta.textContent = "";
        const statusBadge = document.createElement("span");
        statusBadge.className = "badge " + (res.ok ? "badge-stable" : "badge-err");
        statusBadge.textContent = `HTTP ${res.status}`;
        const timeBadge = document.createElement("span");
        timeBadge.className = "badge";
        timeBadge.textContent = `${ms} ms`;
        meta.append(statusBadge, timeBadge);
        if (payload.meta && payload.meta.count !== undefined) {
          const countBadge = document.createElement("span");
          countBadge.className = "badge";
          countBadge.textContent = `count: ${payload.meta.count}`;
          meta.appendChild(countBadge);
        }
      } catch (err) {
        $("jsonOut").textContent = String(err);
      } finally {
        btn.disabled = false;
        btn.textContent = "Run Recipe";
      }
    }

    async function loadMetrics() {
      const res = await apiFetch("/metrics");
      if (!res.ok) {
        $("rawMetrics").textContent = `HTTP ${res.status}`;
        return;
      }
      const text = await res.text();
      $("rawMetrics").textContent = text;

      let queueDepth = 0, restarts = 0, successRate = "1.000", totalRuns = 0;
      const buckets = [];
      for (const line of text.split("\\n")) {
        if (!line || line.startsWith("#")) continue;
        const val = Number(line.split(" ").pop());
        if (line.startsWith("browser_pool_queue_depth")) queueDepth += val;
        else if (line.startsWith("browser_crash_restarts_total")) restarts += val;
        else if (line.startsWith("recipe_success_rate ")) {
          successRate = (val * 100).toFixed(1) + "%";
        } else if (line.startsWith("browser_lease_latency_seconds_count ")) {
          totalRuns = val;
        } else if (line.startsWith("browser_lease_latency_seconds_bucket{")) {
          const m = line.match(/le="([^"]+)"\\}\\s+(\\d+)/);
          if (m) buckets.push({ le: m[1], count: Number(m[2]) });
        }
      }
      const kpis = [
        ["Success Rate", successRate],
        ["Total Runs", String(totalRuns)],
        ["Queue Depth", String(queueDepth)],
        ["Browser Restarts", String(restarts)],
      ];
      const grid = $("kpiGrid");
      grid.textContent = "";
      for (const [label, val] of kpis) {
        const card = document.createElement("div");
        card.className = "card";
        card.style.marginBottom = "0";
        const l = document.createElement("div");
        l.className = "kpi-label";
        l.textContent = label;
        const v = document.createElement("div");
        v.className = "kpi-val";
        v.textContent = val;
        card.append(l, v);
        grid.appendChild(card);
      }
      const bars = $("latencyBars");
      bars.textContent = "";
      const maxCount = Math.max(1, ...buckets.map((b) => b.count));
      for (const b of buckets) {
        const row = document.createElement("div");
        row.className = "bar-row";
        const lbl = document.createElement("span");
        lbl.textContent = `<= ${b.le}s`;
        const track = document.createElement("div");
        track.className = "bar-track";
        const fill = document.createElement("div");
        fill.className = "bar-fill";
        fill.style.width = `${Math.round((b.count / maxCount) * 100)}%`;
        track.appendChild(fill);
        const cnt = document.createElement("span");
        cnt.style.textAlign = "right";
        cnt.textContent = String(b.count);
        row.append(lbl, track, cnt);
        bars.appendChild(row);
      }
    }

    async function runProbe(evt) {
      evt.preventDefault();
      const url = $("probeUrlInput").value.trim();
      if (!url) return;
      const btn = $("probeBtn");
      const out = $("probeResults");
      btn.disabled = true;
      btn.textContent = "Probing...";
      out.textContent = "";
      try {
        const res = await apiFetch("/v1/ui/probe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url, wait_ms: 2500 }),
        });
        const data = await res.json();
        if (!res.ok) {
          const card = document.createElement("div");
          card.className = "card";
          card.textContent = data.error ? data.error.message : "Probe failed";
          out.appendChild(card);
          return;
        }
        const candidates = data.candidates || [];
        if (candidates.length === 0) {
          const card = document.createElement("div");
          card.className = "card";
          card.textContent = `No JSON responses captured (status=${data.document_status}).`;
          out.appendChild(card);
          return;
        }
        let hostSlug = "site";
        try {
          hostSlug = new URL(url).hostname.replace(/^www\\./, "").split(".")[0] || "site";
        } catch {}
        for (const [idx, hit] of candidates.entries()) {
          const card = document.createElement("div");
          card.className = "card";
          const top = document.createElement("div");
          top.className = "response-header";
          const title = document.createElement("div");
          title.style.fontFamily = "var(--mono)";
          title.style.fontSize = "12.5px";
          title.textContent = `[${hit.status} ${hit.resource_type}] ${hit.url}`;
          const keys = (hit.keys || []).slice(0, 6).join(", ");
          const meta = document.createElement("div");
          meta.className = "field-hint";
          meta.textContent = `shape=${hit.shape} | keys=[${keys}] | regex=${hit.suggested_regex}`;
          const row = document.createElement("div");
          row.style.display = "flex";
          row.style.gap = "8px";
          row.style.marginTop = "10px";
          const nameInput = document.createElement("input");
          nameInput.type = "text";
          nameInput.value = `${hostSlug}.endpoint${idx + 1}`;
          nameInput.style.maxWidth = "220px";
          const saveBtn = document.createElement("button");
          saveBtn.className = "btn btn-primary";
          saveBtn.type = "button";
          saveBtn.textContent = "Save to Playground";
          saveBtn.addEventListener("click", async () => {
            saveBtn.disabled = true;
            const r = await apiFetch("/v1/ui/scaffold", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                name: nameInput.value.trim(),
                url,
                matcher: hit.suggested_regex,
                overwrite: true,
              }),
            });
            const saved = await r.json();
            saveBtn.disabled = false;
            if (!r.ok) {
              meta.textContent = saved.error ? saved.error.message : "Save failed";
              return;
            }
            await init();
            const created = state.recipes.find((x) => x.name === saved.recipe);
            if (created) selectRecipe(created);
            document.querySelector('.tab[data-tab="playground"]').click();
          });
          row.append(nameInput, saveBtn);
          top.append(title);
          card.append(top, meta, row);
          out.appendChild(card);
        }
      } finally {
        btn.disabled = false;
        btn.textContent = "Probe URL";
      }
    }

    async function init() {
      const res = await apiFetch("/v1/recipes");
      if (res.ok) {
        const data = await res.json();
        state.recipes = data.recipes || [];
        $("recipeCountBadge").textContent = `${state.recipes.length} recipes`;
        const preferred =
          state.recipes.find((r) => r.name === "hackernews.search") || state.recipes[0];
        if (preferred) selectRecipe(preferred);
        else renderSidebar();
      }
    }

    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
        document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        $("panel-" + btn.dataset.tab).classList.add("active");
        if (btn.dataset.tab === "metrics") loadMetrics();
      });
    });

    document.querySelectorAll(".pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".pill").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        state.filter = btn.dataset.filter;
        renderSidebar();
      });
    });

    $("searchInput").addEventListener("input", (e) => {
      state.query = e.target.value;
      renderSidebar();
    });
    $("runForm").addEventListener("submit", runSelected);
    $("probeForm").addEventListener("submit", runProbe);
    $("copyCurlBtn").addEventListener("click", () => {
      navigator.clipboard.writeText($("curlPreview").textContent);
    });
    $("copyJsonBtn").addEventListener("click", () => {
      if (state.lastJson) navigator.clipboard.writeText(state.lastJson);
    });
    $("refreshMetricsBtn").addEventListener("click", loadMetrics);
    $("autoRefresh").addEventListener("change", (e) => {
      clearInterval(state.timer);
      if (e.target.checked) state.timer = setInterval(loadMetrics, 5000);
    });
    $("themeBtn").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
    });
    $("saveTokenBtn").addEventListener("click", () => {
      state.token = $("tokenInput").value.trim();
      sessionStorage.setItem("api_everything_token", state.token);
      $("tokenBanner").classList.remove("visible");
      init();
    });

    init();
  </script>
</body>
</html>
"""
