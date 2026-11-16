"""A tiny demo site whose JSON endpoints reject replayed requests.

This exists to prove the project's core claim locally, with no third-party site:

* Every page load mints a fresh, single-use token and embeds it in the page.
* The page's own JavaScript sends that token with its API call.
* The API accepts a token once. Replaying the same request later (as a HAR-replay tool
  would) is rejected with 403, but a real browser loading the page gets a new token, so
  capturing what the page receives works every time.
* Each successful API answer carries a fresh token in `X-Next-Token`, which the interactive
  page uses for its next call, like a real single-page app that rotates tokens.

The same endpoints also feed the benchmark. They are not meant to model any real site.
"""

from __future__ import annotations

import secrets
import threading

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

ITEMS = [{"id": i, "title": f"Item {i}"} for i in range(1, 6)]
TOKEN_HEADER = "X-Mock-Token"
NEXT_TOKEN_HEADER = "X-Next-Token"

# The page calls whatever API path is in the URL fragment, for example `/page#/api/items?q=x`.
# A fragment never reaches the server, so the page's own URL does not contain the API path
# and a recipe's matcher only ever matches the real API call.
_PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Mock site</title>
<meta name="mock-token" content="__TOKEN__">
<pre id="out">loading</pre>
<script>
  const target = location.hash.slice(1) || "/api/items";
  const token = document.querySelector('meta[name="mock-token"]').content;
  fetch(target, { headers: { "X-Mock-Token": token } })
    .then((r) => r.text())
    .then((text) => { document.getElementById("out").textContent = text.slice(0, 200); });
</script>
"""

# A page that does nothing on load. It has a search box, a "more" button and an infinite
# scroll, so recipes can exercise the type, click and scroll actions. Calls are queued one
# at a time because each answer hands back the token for the next call.
# A page that calls ONE api path twice with different answers (like a GraphQL endpoint), so a
# matcher made from the path alone cannot tell the calls apart.
_DUAL = """<!doctype html>
<title>Dual</title>
<script>
  (async () => {
    await fetch("/api/dual?n=1");
    await fetch("/api/dual?n=2");
  })();
</script>
"""

def _calling(*paths: str) -> str:
    """A page that fetches each path on load, for the repair demos below."""
    calls = "\n".join(f'    await fetch("{path}");' for path in paths)
    return f"<!doctype html><title>Site</title><script>(async () => {{\n{calls}\n}})();</script>"


_INTERACTIVE = """<!doctype html>
<meta charset="utf-8">
<title>Interactive mock</title>
<meta name="mock-token" content="__TOKEN__">
<input id="q"> <button id="search">Search</button> <button id="more">More</button>
<pre id="out"></pre>
<div id="feed"></div>
<div style="height: 2000px"></div>
<script>
  let token = document.querySelector('meta[name="mock-token"]').content;
  let nextPage = 1;
  let chain = Promise.resolve();
  const enqueue = (fn) => { chain = chain.then(fn, fn); return chain; };

  async function call(url) {
    const r = await fetch(url, { headers: { "X-Mock-Token": token } });
    const next = r.headers.get("X-Next-Token");
    if (next) token = next;
    return r.json();
  }

  document.getElementById("search").onclick = () => enqueue(async () => {
    const q = document.getElementById("q").value;
    const data = await call("/api/items?q=" + encodeURIComponent(q));
    document.getElementById("out").textContent = JSON.stringify(data);
  });

  const more = () => enqueue(async () => {
    if (nextPage > 3) return;
    const data = await call("/api/feed?page=" + nextPage++);
    const block = document.createElement("div");
    block.style.height = "1500px";
    block.textContent = "page " + data.page;
    document.getElementById("feed").appendChild(block);
  });
  document.getElementById("more").onclick = more;
  window.addEventListener("scroll", () => {
    if (window.innerHeight + window.scrollY >= document.body.scrollHeight - 5) more();
  });
</script>
"""


def create_app() -> FastAPI:
    app = FastAPI(title="Api-everything mock site")
    live_tokens: set[str] = set()
    lock = threading.Lock()

    def mint_token() -> str:
        token = secrets.token_urlsafe(16)
        with lock:
            live_tokens.add(token)
        return token

    def spend_token(token: str | None) -> bool:
        """Accept a token exactly once."""
        if not token:
            return False
        with lock:
            if token in live_tokens:
                live_tokens.remove(token)
                return True
        return False

    def rejected() -> JSONResponse:
        return JSONResponse({"error": "token_missing_or_used"}, status_code=403)

    def answer(content, status_code: int = 200) -> JSONResponse:
        """A JSON answer that also hands back the next token."""
        return JSONResponse(
            content, status_code=status_code, headers={NEXT_TOKEN_HEADER: mint_token()}
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/page", response_class=HTMLResponse)
    async def page() -> HTMLResponse:
        return HTMLResponse(_PAGE.replace("__TOKEN__", mint_token()))

    @app.get("/page-interactive", response_class=HTMLResponse)
    async def page_interactive() -> HTMLResponse:
        return HTMLResponse(_INTERACTIVE.replace("__TOKEN__", mint_token()))

    @app.get("/page-dual", response_class=HTMLResponse)
    async def page_dual() -> HTMLResponse:
        return HTMLResponse(_DUAL)

    @app.get("/api/dual")
    async def api_dual(n: int = 1) -> dict:
        """Two different shapes behind one path: n=1 and n=2."""
        if n == 1:
            return {"data": {"first": {"id": 1}}, "extensions": {}}
        return {"data": {"second": [{"id": 2}]}, "extensions": {}}

    # --- a site that changes, for the repair tests ------------------------------------------

    @app.get("/page-moved", response_class=HTMLResponse)
    async def page_moved() -> HTMLResponse:
        """The same data as `/api/items`, now served from `/api/v2/items`."""
        return HTMLResponse(_calling("/api/v2/items"))

    @app.get("/api/v2/items")
    async def api_v2_items() -> dict:
        return {"items": ITEMS}

    @app.get("/page-shaped", response_class=HTMLResponse)
    async def page_shaped(v: int = 1) -> HTMLResponse:
        """One path reshaped when `v` is 2: `items[].title` becomes `results[].name`."""
        return HTMLResponse(_calling(f"/api/shaped/items?v={v}"))

    @app.get("/api/shaped/items")
    async def api_shaped_items(v: int = 1) -> dict:
        if v == 1:
            return {"items": ITEMS}
        results = [{"id": i["id"], "name": i["title"]} for i in ITEMS]
        return {"results": results, "total": len(ITEMS)}

    @app.get("/page-blocked", response_class=HTMLResponse)
    async def page_blocked() -> HTMLResponse:
        return HTMLResponse(_calling("/api/blocked"))

    @app.get("/api/blocked")
    async def api_blocked() -> JSONResponse:
        return JSONResponse({"error": "forbidden"}, status_code=403)

    @app.get("/page-two", response_class=HTMLResponse)
    async def page_two() -> HTMLResponse:
        """Two responses that both look like `{"items": [...]}`: ambiguous for a draft."""
        return HTMLResponse(_calling("/api/two/a", "/api/two/b"))

    @app.get("/api/two/a")
    async def api_two_a() -> dict:
        return {"items": ITEMS[:2]}

    @app.get("/api/two/b")
    async def api_two_b() -> dict:
        return {"items": ITEMS}

    @app.get("/page-empty", response_class=HTMLResponse)
    async def page_empty() -> HTMLResponse:
        """A page that makes no API call, so nothing ever matches."""
        return HTMLResponse("<!doctype html><title>Empty</title><p>nothing here</p>")

    @app.get("/page-gated", response_class=HTMLResponse)
    async def page_gated() -> HTMLResponse:
        """What a logged-out visitor sees: the page sends them to a login page."""
        return HTMLResponse('<!doctype html><script>location.replace("/login")</script>')

    @app.get("/login", response_class=HTMLResponse)
    async def login() -> HTMLResponse:
        return HTMLResponse("<!doctype html><title>Log in</title><p>please sign in</p>")

    @app.get("/api/items")
    async def items(request: Request, q: str = ""):
        if not spend_token(request.headers.get(TOKEN_HEADER)):
            return rejected()
        found = [item for item in ITEMS if q.lower() in item["title"].lower()]
        return answer({"items": found})

    @app.get("/api/feed")
    async def feed(request: Request, page: int = 1):
        """Page `page` of a feed: five items whose ids encode the page number."""
        if not spend_token(request.headers.get(TOKEN_HEADER)):
            return rejected()
        items = [{"id": page * 10 + i, "title": f"Feed {page}.{i}"} for i in range(1, 6)]
        return answer({"page": page, "items": items})

    @app.get("/api/text")
    async def text(request: Request):
        """200 with a body that is not JSON."""
        if not spend_token(request.headers.get(TOKEN_HEADER)):
            return rejected()
        return Response("hello, this is not json", media_type="text/plain")

    @app.get("/api/nan")
    async def nan(request: Request):
        """A body some JSON parsers accept (NaN) but the JSON standard does not."""
        if not spend_token(request.headers.get(TOKEN_HEADER)):
            return rejected()
        return Response('{"x": NaN}', media_type="application/json")

    @app.get("/api/big")
    async def big(request: Request, bytes: int = 1000):
        """JSON whose body is roughly `bytes` long."""
        if not spend_token(request.headers.get(TOKEN_HEADER)):
            return rejected()
        return answer({"blob": "x" * max(bytes, 0)})

    @app.get("/api/error")
    async def error(request: Request):
        if not spend_token(request.headers.get(TOKEN_HEADER)):
            return rejected()
        return answer({"error": "boom"}, status_code=500)

    return app
