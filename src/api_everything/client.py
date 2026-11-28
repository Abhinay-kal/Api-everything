"""Thin synchronous and asynchronous Python clients for a running Api-everything daemon."""

from __future__ import annotations

from typing import Any

import httpx


class ClientError(Exception):
    """Raised when the daemon returns an error envelope or unexpected HTTP status."""

    def __init__(self, code: str, message: str, http_status: int) -> None:
        super().__init__(f"{code} ({http_status}): {message}")
        self.code = code
        self.message = message
        self.http_status = http_status


def _headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def _unwrap(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise ClientError(
            "invalid_response", response.text or str(exc), response.status_code
        ) from exc
    if response.is_success and isinstance(payload, dict):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        err = payload["error"]
        raise ClientError(
            str(err.get("code", "error")),
            str(err.get("message", "request failed")),
            response.status_code,
        )
    raise ClientError("http_error", f"HTTP {response.status_code}", response.status_code)


class Client:
    """Synchronous Python client for `api-everything serve`."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8750",
        *,
        token: str | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._owns = client is None
        self._client = client or httpx.Client(
            base_url=base_url.rstrip("/"),
            headers=_headers(token),
            timeout=timeout,
        )

    def close(self) -> None:
        if self._owns:
            self._client.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def health(self) -> dict[str, Any]:
        return _unwrap(self._client.get("/healthz"))

    def recipes(self) -> list[dict[str, Any]]:
        return list(_unwrap(self._client.get("/v1/recipes")).get("recipes", []))

    def recipe(self, name: str) -> dict[str, Any]:
        return _unwrap(self._client.get(f"/v1/recipes/{name}"))

    def stats(self) -> dict[str, Any]:
        return _unwrap(self._client.get("/v1/stats"))

    def run_raw(self, recipe: str, **params: Any) -> dict[str, Any]:
        """Run `recipe` and return the full `{"data": ..., "meta": ...}` envelope."""
        res = self._client.post(f"/v1/run/{recipe}", json=params)
        return _unwrap(res)

    def run(self, recipe: str, **params: Any) -> Any:
        """Run `recipe` with keyword parameters and return its captured JSON `data`."""
        return self.run_raw(recipe, **params).get("data")


class AsyncClient:
    """Asynchronous Python client for `api-everything serve`."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8750",
        *,
        token: str | None = None,
        timeout: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._owns = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=_headers(token),
            timeout=timeout,
        )

    async def aclose(self) -> None:
        if self._owns:
            await self._client.aclose()

    async def __aenter__(self) -> AsyncClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def health(self) -> dict[str, Any]:
        return _unwrap(await self._client.get("/healthz"))

    async def recipes(self) -> list[dict[str, Any]]:
        return list(_unwrap(await self._client.get("/v1/recipes")).get("recipes", []))

    async def recipe(self, name: str) -> dict[str, Any]:
        return _unwrap(await self._client.get(f"/v1/recipes/{name}"))

    async def stats(self) -> dict[str, Any]:
        return _unwrap(await self._client.get("/v1/stats"))

    async def run_raw(self, recipe: str, **params: Any) -> dict[str, Any]:
        """Run `recipe` and return the full `{"data": ..., "meta": ...}` envelope."""
        res = await self._client.post(f"/v1/run/{recipe}", json=params)
        return _unwrap(res)

    async def run(self, recipe: str, **params: Any) -> Any:
        """Run `recipe` with keyword parameters and return its captured JSON `data`."""
        return (await self.run_raw(recipe, **params)).get("data")
