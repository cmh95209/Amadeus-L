import assert from "node:assert/strict";
import { getGeminiCache, setGeminiCache } from "../src/api";

const originalFetch = globalThis.fetch;

async function run() {
  try {
    // 1. GET returns normalized settings
    let lastUrl = "";
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      lastUrl = String(input);
      return new Response(
        JSON.stringify({ on: false, ttl_minutes: 30, ttl_options: [15, 30, 60] }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const initial = await getGeminiCache();
    assert.ok(lastUrl.endsWith("/llm/gemini/cache"));
    assert.deepEqual(initial, { on: false, ttl_minutes: 30, ttl_options: [15, 30, 60] });

    // 2. POST sends patch and returns confirmed settings
    let lastBody = "";
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
      lastBody = String(init?.body ?? "");
      return new Response(
        JSON.stringify({ on: true, ttl_minutes: 60, ttl_options: [15, 30, 60] }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const updated = await setGeminiCache({ on: true, ttl_minutes: 60 });
    assert.deepEqual(JSON.parse(lastBody), { on: true, ttl_minutes: 60 });
    assert.deepEqual(updated, { on: true, ttl_minutes: 60, ttl_options: [15, 30, 60] });

    // 3. Rejects malformed payloads cleanly
    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ on: "nope" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })) as typeof fetch;

    await assert.rejects(() => getGeminiCache(), /Prompt cache/);
    console.log("geminiCache.test.ts passed");
  } finally {
    globalThis.fetch = originalFetch;
  }
}

await run();
