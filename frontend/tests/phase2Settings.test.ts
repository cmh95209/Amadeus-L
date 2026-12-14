import assert from "node:assert/strict";
import {
  getGoogleTier,
  setGoogleTier,
  getHelperSettings,
  setHelperSettings,
  testHelperServer,
} from "../src/api";
import { parsePromptCap, setContextBudget, getContextBudgetInfo } from "../src/api";
import { pickSuggestedHelperModel } from "../src/components/HelperModelSettings";

const originalFetch = globalThis.fetch;

async function run() {
  try {
    assert.equal(parsePromptCap(""), null);
    assert.equal(parsePromptCap("12345"), 12345);
    for (const text of [" ", "-", "12e", "1e4", "12000.5", "499", "1000001"])
      assert.equal(parsePromptCap(text), undefined);
    let writes = 0;
    globalThis.fetch = (async (_input, opts) => {
      if (opts?.method === "POST") writes++;
      return new Response("{}");
    }) as typeof fetch;
    await assert.rejects(getContextBudgetInfo());
    await assert.rejects(setContextBudget(NaN));
    assert.equal(writes, 0);

    // 1. GET /llm/google/tier
    let lastUrl = "";
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      lastUrl = String(input);
      return new Response(
        JSON.stringify({
          replies: "standard",
          background: "flex",
          options: ["standard", "flex", "priority"],
          rejected: [{ provider: "vertex", model: "gemini-4-hydrogen", tier: "flex" }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const tier = await getGoogleTier();
    assert.ok(lastUrl.endsWith("/llm/google/tier"));
    assert.deepEqual(tier, {
      replies: "standard",
      background: "flex",
      options: ["standard", "flex", "priority"],
      rejected: [{ provider: "vertex", model: "gemini-4-hydrogen", tier: "flex" }],
    });

    // 2. POST /llm/google/tier
    let lastBody = "";
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
      lastBody = String(init?.body ?? "");
      return new Response(
        JSON.stringify({
          replies: "priority",
          background: "flex",
          options: ["standard", "flex", "priority"],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const savedTier = await setGoogleTier({ replies: "priority" });
    assert.deepEqual(JSON.parse(lastBody), { replies: "priority" });
    assert.equal(savedTier.replies, "priority");
    assert.equal(savedTier.background, "flex");

    // 3. GET /llm/helper
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      lastUrl = String(input);
      return new Response(
        JSON.stringify({
          mode: "provider_model",
          model: "gemini-3.8-flash",
          server_url: "",
          has_key: false,
          modes: ["same", "provider_model", "builtin", "custom_server"],
          builtin_available: true,
          active_for_main: true,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const helper = await getHelperSettings();
    assert.ok(lastUrl.endsWith("/llm/helper"));
    assert.equal(helper.mode, "provider_model");
    assert.equal(helper.model, "gemini-3.8-flash");
    assert.equal(helper.builtin_available, true);
    assert.equal(helper.has_key, false);

    // 4. POST /llm/helper
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
      lastBody = String(init?.body ?? "");
      return new Response(
        JSON.stringify({
          mode: "custom_server",
          model: "gemma-4",
          server_url: "http://127.0.0.1:8080/v1",
          has_key: true,
          modes: ["same", "provider_model", "builtin", "custom_server"],
          builtin_available: false,
          active_for_main: true,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const savedHelper = await setHelperSettings({
      mode: "custom_server",
      server_url: "http://127.0.0.1:8080/v1",
      model: "gemma-4",
      api_key: "secret",
    });
    assert.deepEqual(JSON.parse(lastBody), {
      mode: "custom_server",
      server_url: "http://127.0.0.1:8080/v1",
      model: "gemma-4",
      api_key: "secret",
    });
    assert.equal(savedHelper.has_key, true);

    // 5. POST /llm/helper/test (ok + error)
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      lastUrl = String(input);
      return new Response(
        JSON.stringify({ ok: true, models: ["gemma-4", "qwen-3"], error: null }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }) as typeof fetch;

    const okTest = await testHelperServer("http://127.0.0.1:8080/v1", "", "gemma-4");
    assert.ok(lastUrl.endsWith("/llm/helper/test"));
    assert.equal(okTest.ok, true);
    assert.deepEqual(okTest.models, ["gemma-4", "qwen-3"]);

    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ ok: false, models: [], error: "Connection refused" }), {
        status: 400,
        headers: { "Content-Type": "application/json" },
      })) as typeof fetch;

    const failTest = await testHelperServer("http://127.0.0.1:9999/v1");
    assert.equal(failTest.ok, false);
    assert.equal(failTest.error, "Connection refused");

    // 6. Smart Helper model pre-pick prefers flash-lite -> 3.8-flash -> mini -> first
    assert.equal(
      pickSuggestedHelperModel([
        { value: "gemini-4-hydrogen" },
        { value: "gemini-3.8-flash" },
        { value: "gemini-3.5-flash-lite" },
      ]),
      "gemini-3.5-flash-lite"
    );
    assert.equal(
      pickSuggestedHelperModel([
        { value: "gemini-4-hydrogen" },
        { value: "gemini-3.8-flash" },
      ]),
      "gemini-3.8-flash"
    );
    assert.equal(
      pickSuggestedHelperModel([
        { value: "gpt-5.4" },
        { value: "gpt-5.4-mini" },
      ]),
      "gpt-5.4-mini"
    );
    assert.equal(pickSuggestedHelperModel([{ value: "custom-a" }]), "custom-a");
    assert.equal(pickSuggestedHelperModel([]), "");

    console.log("phase2Settings.test.ts passed");
  } finally {
    globalThis.fetch = originalFetch;
  }
}

await run();
