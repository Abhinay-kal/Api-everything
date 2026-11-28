let activeTab = null;
let selectedHit = null;

function escapeRegex(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function suggestName(pageUrl) {
  try {
    const host = new URL(pageUrl).hostname.replace(/^www\./, "").split(".")[0] || "site";
    return `${host.toLowerCase().replace(/[^a-z0-9_-]/g, "")}.endpoint`;
  } catch {
    return "site.endpoint";
  }
}

function suggestRegex(apiUrl) {
  try {
    const u = new URL(apiUrl);
    return `${escapeRegex(u.hostname + u.pathname)}(\\?|$)`;
  } catch {
    return escapeRegex(apiUrl);
  }
}

function buildYaml(name, pageUrl, apiUrl) {
  return [
    "schema_version: 1",
    `name: ${name}`,
    `description: Captured from ${pageUrl}`,
    "status: experimental",
    "session: none",
    `url: "${pageUrl}"`,
    "matcher:",
    `  url_regex: '${suggestRegex(apiUrl)}'`,
    "collect: first",
    "check:",
    "  expect:",
    '    - path: "$"',
    "      non_empty: true",
    "",
  ].join("\n");
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  activeTab = tab;
  if (!tab || tab.id === undefined) return;
  document.getElementById("recipeName").value = suggestName(tab.url || "");

  const key = `tab_${tab.id}`;
  const data = await chrome.storage.session.get(key);
  const hits = Array.isArray(data[key]) ? data[key] : [];
  document.getElementById("count").textContent = `${hits.length} XHRs`;

  const list = document.getElementById("hits");
  if (hits.length === 0) {
    list.innerHTML = '<div class="muted">Reload or interact with the page to capture XHR/fetch calls.</div>';
    return;
  }
  hits.forEach((hit, idx) => {
    const el = document.createElement("div");
    el.className = "hit" + (idx === 0 ? " active" : "");
    el.textContent = `[${hit.status} ${hit.method}] ${hit.url}`;
    el.addEventListener("click", () => {
      document.querySelectorAll(".hit").forEach((n) => n.classList.remove("active"));
      el.classList.add("active");
      selectedHit = hit;
    });
    list.appendChild(el);
    if (idx === 0) selectedHit = hit;
  });
}

document.getElementById("sendBtn").addEventListener("click", async () => {
  const statusEl = document.getElementById("status");
  if (!selectedHit || !activeTab?.url) {
    statusEl.textContent = "Select an XHR endpoint first.";
    return;
  }
  const base = document.getElementById("daemonUrl").value.replace(/\/$/, "");
  const name = document.getElementById("recipeName").value.trim();
  try {
    const res = await fetch(`${base}/v1/ui/scaffold`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        url: activeTab.url,
        matcher: suggestRegex(selectedHit.url),
        overwrite: true,
      }),
    });
    const out = await res.json();
    statusEl.textContent = res.ok
      ? `Saved ${out.recipe} to local daemon!`
      : `Error: ${out.error?.message || res.status} (is \`serve --ui\` running?)`;
  } catch (err) {
    statusEl.textContent = `Cannot reach ${base} (start \`api-everything serve --ui\`).`;
  }
});

document.getElementById("copyBtn").addEventListener("click", async () => {
  const statusEl = document.getElementById("status");
  if (!selectedHit || !activeTab?.url) return;
  const name = document.getElementById("recipeName").value.trim() || "site.endpoint";
  await navigator.clipboard.writeText(buildYaml(name, activeTab.url, selectedHit.url));
  statusEl.textContent = "Copied recipe YAML to clipboard.";
});

init();
