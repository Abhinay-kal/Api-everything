const MAX_PER_TAB = 50;

function keyFor(tabId) {
  return `tab_${tabId}`;
}

chrome.webRequest.onCompleted.addListener(
  async (details) => {
    if (details.tabId < 0 || details.type !== "xmlhttprequest") return;
    if (details.statusCode < 200 || details.statusCode >= 300) return;
    if (details.url.startsWith("http://127.0.0.1:8750/") || details.url.startsWith("http://localhost:8750/")) {
      return;
    }

    const key = keyFor(details.tabId);
    const data = await chrome.storage.session.get(key);
    const list = Array.isArray(data[key]) ? data[key] : [];
    // Store URL, method, and status metadata only — never bodies, cookies, or headers.
    if (!list.some((item) => item.url === details.url && item.method === details.method)) {
      list.unshift({
        url: details.url,
        method: details.method,
        status: details.statusCode,
        ts: Date.now(),
      });
      await chrome.storage.session.set({ [key]: list.slice(0, MAX_PER_TAB) });
    }
  },
  { urls: ["<all_urls>"] },
);

chrome.tabs.onRemoved.addListener((tabId) => {
  chrome.storage.session.remove(keyFor(tabId));
});
