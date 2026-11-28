/**
 * TypeScript / JavaScript quickstart for `api-everything serve`.
 *
 * 1) Zero-dependency fetch helper (Node 18+, Bun, Deno, Next.js):
 */

export async function runRecipe<T = unknown>(
  recipe: string,
  params: Record<string, string | number | boolean> = {},
  baseUrl = "http://127.0.0.1:8750",
  token?: string,
): Promise<T> {
  const res = await fetch(`${baseUrl}/v1/run/${encodeURIComponent(recipe)}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(params),
  });
  const payload = (await res.json()) as { data?: T; error?: { code: string; message: string } };
  if (!res.ok || payload.error) {
    throw new Error(`${payload.error?.code ?? res.status}: ${payload.error?.message ?? "failed"}`);
  }
  return payload.data as T;
}

// Usage:
// const hn = await runRecipe<{ hits: Array<{ title: string }> }>("hackernews.search", { q: "playwright" });
// console.log(hn.hits[0]?.title);

/**
 * 2) Typed client from `--docs` (`/openapi.json`):
 *    npx openapi-typescript http://127.0.0.1:8750/openapi.json -o api.d.ts
 *    npm i openapi-fetch
 *
 * import createClient from "openapi-fetch";
 * import type { paths } from "./api";
 * const api = createClient<paths>({ baseUrl: "http://127.0.0.1:8750" });
 * const { data } = await api.GET("/v1/run/hackernews.search", { params: { query: { q: "playwright" } } });
 */
