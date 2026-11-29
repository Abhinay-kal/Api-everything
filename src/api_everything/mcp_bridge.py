"""`api-everything mcp`: a stdio MCP server that exposes recipes as tools to an agent.

It is a thin bridge to a running daemon, not a second pool: every tool call becomes
`POST /v1/run/{recipe}`, so the warm Chrome pool, rate limits, API token and logged-in profiles
are shared and nothing is duplicated. The bridge never starts a daemon or a browser. If no
daemon answers, it still starts, and says so in the tool list and in every tool call.

By default only recipes that are `stable` and need no login are offered. Experimental recipes
and logged-in (`profile:`) recipes, which would act as you on an account, are opt-in. `--sites`
narrows that further to the named sites; it never widens it.

Nothing here writes to stdout: on stdio, stdout belongs to the protocol.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from dataclasses import dataclass
from typing import Any

import httpx
import mcp_types as types
from mcp.server import NotificationOptions, Server
from mcp.server.stdio import stdio_server
from mcp.server.subscriptions import InMemorySubscriptionBus, ListenHandler, ToolsListChanged

from api_everything import __version__

# Offered instead of the recipe tools while the daemon cannot be reached, so an agent sees why.
NOT_RUNNING_TOOL = "api_everything_not_running"
# Offered when `--sites` leaves nothing, so a typo does not look like an empty server.
NO_MATCH_TOOL = "api_everything_no_matching_sites"
RUN_TIMEOUT_SECONDS = 120.0  # longer than the daemon's own deadline cap, which stays in charge


class BridgeProblem(Exception):
    """The daemon cannot serve this request. The message says what to do."""


def tool_name(recipe_name: str) -> str:
    """Tool names allow letters, digits, `_` and `-`; recipe names are `site.endpoint`."""
    return recipe_name.replace(".", "_")


def site_of(recipe_name: str) -> str:
    return recipe_name.partition(".")[0]


@dataclass(frozen=True)
class Exposure:
    include_experimental: bool = False
    include_profiles: bool = False
    sites: frozenset[str] | None = None  # None means every site

    def allows(self, summary: dict[str, Any]) -> bool:
        if self.sites is not None and site_of(str(summary.get("name", ""))) not in self.sites:
            return False
        if summary.get("status") != "stable" and not self.include_experimental:
            return False
        return summary.get("session") == "none" or self.include_profiles


def input_schema(summary: dict[str, Any]) -> dict[str, Any]:
    """JSON Schema for a recipe's parameters, from the daemon's recipe summary.

    The daemon stays the authority: it re-checks every value (patterns, lengths) and answers
    `invalid_params`, which the agent receives as the tool's error.
    """
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, spec in summary.get("params", {}).items():
        prop: dict[str, Any] = {"type": spec["type"]}
        if spec.get("description"):
            prop["description"] = spec["description"]
        if spec.get("default") is not None:
            prop["default"] = spec["default"]
        properties[name] = prop
        if spec.get("required"):
            required.append(name)
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


def to_tool(summary: dict[str, Any]) -> types.Tool:
    notes = []
    if summary.get("status") != "stable":
        notes.append("EXPERIMENTAL: may be blocked by the site or return nothing.")
    if summary.get("session") != "none":
        notes.append("Runs as your logged-in account.")
    notes.append("Reads the site's own JSON through a real browser; can take several seconds.")
    description = " ".join([summary.get("description") or summary["name"], *notes])
    read_only = summary.get("session") == "none" and not summary.get("uses_eval")
    return types.Tool(
        name=tool_name(summary["name"]),
        title=summary["name"],
        description=description,
        input_schema=input_schema(summary),
        annotations=types.ToolAnnotations(
            # Only a recipe with no login and no custom JavaScript is certainly read-only. A
            # logged-in or `eval` recipe can click and type as the user, so it makes no claim.
            read_only_hint=True if read_only else None,
            open_world_hint=True,
        ),
    )


def _error(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=text)], is_error=True)


class Bridge:
    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        exposure: Exposure | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._exposure = exposure or Exposure()
        self._client = client or httpx.AsyncClient()
        # True after a call showed the agent's tool list is out of date (see `call_tool`).
        self.tools_stale = False
        # What is wrong with `--sites`, if anything; said once on stderr.
        self.sites_problem = ""
        # Newer clients ask to be told about changes through `subscriptions/listen`.
        self._bus = InMemorySubscriptionBus()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _daemon(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self._client.request(
                method, f"{self._base}{path}", headers=self._headers, **kwargs
            )
        except httpx.HTTPError as exc:
            raise BridgeProblem(
                f"no api-everything daemon is answering at {self._base} "
                f"({type(exc).__name__}). Start it with `api-everything serve`, then try again."
            ) from exc

    async def recipes(self) -> list[dict[str, Any]]:
        """The recipes the daemon serves that this bridge is allowed to offer."""
        response = await self._daemon("GET", "/v1/recipes", timeout=10.0)
        if response.status_code in (401, 403):
            raise BridgeProblem(
                f"the daemon at {self._base} refused the request ({response.status_code}). "
                "Set API_EVERYTHING_TOKEN to the daemon's token for this bridge."
            )
        if response.status_code != 200:
            raise BridgeProblem(f"the daemon at {self._base} answered {response.status_code}.")
        listed = response.json().get("recipes", [])
        offered = [summary for summary in listed if self._exposure.allows(summary)]
        self._check_sites(listed, offered)
        return offered

    def _check_sites(
        self, listed: list[dict[str, Any]], offered: list[dict[str, Any]]
    ) -> None:
        """Say which requested sites give no tools, and why. The daemon may have been down
        when the bridge started, so this can only be known once it answers."""
        wanted = self._exposure.sites
        if wanted is None:
            return
        served = {site_of(str(s.get("name", ""))) for s in listed}
        shown = {site_of(str(s.get("name", ""))) for s in offered}
        problems = []
        if unknown := sorted(wanted - served):
            problems.append(f"the daemon has no site named {', '.join(unknown)}")
        if hidden := sorted((wanted & served) - shown):
            problems.append(
                f"{', '.join(hidden)}: only experimental or logged-in recipes, which also need "
                "--include-experimental or --include-profiles"
            )
        problem = "; ".join(problems)
        if problem and problem != self.sites_problem:
            print(f"api-everything mcp: --sites: {problem}", file=sys.stderr, flush=True)
        self.sites_problem = problem

    async def list_tools(self) -> list[types.Tool]:
        try:
            tools = [to_tool(summary) for summary in await self.recipes()]
            if not tools and self._exposure.sites is not None:
                return [
                    types.Tool(
                        name=NO_MATCH_TOOL,
                        description=self._no_match_text(),
                        input_schema={"type": "object", "properties": {}},
                    )
                ]
            return tools
        except BridgeProblem as problem:
            return [
                types.Tool(
                    name=NOT_RUNNING_TOOL,
                    description=f"api-everything is not available: {problem}",
                    input_schema={"type": "object", "properties": {}},
                )
            ]

    def _no_match_text(self) -> str:
        reason = self.sites_problem or "no recipe matches"
        return f"api-everything offers no tools for the chosen --sites: {reason}."

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None
    ) -> types.CallToolResult:
        self.tools_stale = False
        try:
            offered = {tool_name(s["name"]): s for s in await self.recipes()}
        except BridgeProblem as problem:
            return _error(str(problem))
        summary = offered.get(name)
        if summary is None:
            if name == NO_MATCH_TOOL and not offered:
                return _error(self._no_match_text())
            # The daemon answers, so the agent's list is stale: it was built while the daemon
            # was down, or recipes changed. Tell the client to list again.
            self.tools_stale = True
            if name == NOT_RUNNING_TOOL:
                return _error(
                    "the api-everything daemon is running now; the tool list has changed, "
                    "refresh it (or reconnect this MCP server) to see the recipe tools"
                )
            return _error(f"unknown tool {name!r}: the recipes may have changed; list tools again")

        params = {key: value for key, value in (arguments or {}).items() if value is not None}
        try:
            response = await self._daemon(
                "POST", f"/v1/run/{summary['name']}", json=params, timeout=RUN_TIMEOUT_SECONDS
            )
        except BridgeProblem as problem:
            return _error(str(problem))
        try:
            body = response.json()
        except ValueError:
            return _error(f"the daemon answered {response.status_code} without JSON")
        if response.status_code != 200:
            error = body.get("error", {})
            text = f"{error.get('code', 'daemon_error')}: {error.get('message', 'run failed')}"
            retry = (body.get("meta") or {}).get("retry_after")
            if retry:
                text += f" (retry after {retry}s)"
            return _error(text)
        meta = json.dumps(body.get("meta", {}), separators=(",", ":"))
        return types.CallToolResult(
            content=[
                types.TextContent(text=json.dumps(body["data"], indent=2, ensure_ascii=False)),
                types.TextContent(text=f"meta: {meta}"),
            ]
        )

    @staticmethod
    def options(server: Server):
        """Tell clients the tool list can change (it follows the daemon's recipes)."""
        return server.create_initialization_options(NotificationOptions(tools_changed=True))

    def server(self) -> Server:
        async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
            return types.ListToolsResult(tools=await self.list_tools())

        async def on_call_tool(ctx: Any, params: types.CallToolRequestParams):
            result = await self.call_tool(params.name, params.arguments)
            if self.tools_stale:  # best effort: a client that ignores it can still re-list
                with contextlib.suppress(Exception):
                    await self._bus.publish(ToolsListChanged())  # newer protocol era
                with contextlib.suppress(Exception):
                    await ctx.session.send_tool_list_changed()  # handshake-era clients
            return result

        return Server(
            "api-everything",
            version=__version__,
            instructions=(
                "Each tool reads one website's own JSON through a real browser and returns "
                "it. Calls can take several seconds and are rate limited per site; an error "
                "such as rate_limited or queue_full says how long to wait."
            ),
            on_list_tools=on_list_tools,
            on_call_tool=on_call_tool,
            on_subscriptions_listen=ListenHandler(self._bus),
        )


async def _watch_tools(
    bridge: Bridge, *, poll_interval_seconds: float
) -> None:
    last_sig: tuple[tuple[str, str], ...] | None = None
    while True:
        await asyncio.sleep(poll_interval_seconds)
        try:
            current = await bridge.recipes()
        except BridgeProblem:
            continue
        sig = tuple(
            (str(r.get("name")), json.dumps(r.get("params", {}), sort_keys=True))
            for r in current
        )
        if last_sig is not None and sig != last_sig:
            with contextlib.suppress(Exception):
                await bridge._bus.publish(ToolsListChanged())
        last_sig = sig


async def serve_stdio(bridge: Bridge, *, poll_interval_seconds: float = 2.0) -> None:
    server = bridge.server()
    watcher = (
        asyncio.create_task(_watch_tools(bridge, poll_interval_seconds=poll_interval_seconds))
        if poll_interval_seconds > 0
        else None
    )
    try:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, bridge.options(server))
    finally:
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        await bridge.aclose()
