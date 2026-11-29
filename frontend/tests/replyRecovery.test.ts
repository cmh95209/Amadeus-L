import assert from "node:assert/strict";
import { getMemory, ReplyConflict, sendMessage } from "../src/api";
import { guessDevice, parseDevice, saveDevicePreference, currentDevice } from "../src/clientContext";
import {
  beginPendingTurn, keepSentDevice, matchingTurn, optimisticUserMessage,
  readPendingTurn, settlePendingTurn, waitForReply,
} from "../src/replyRecovery";

assert.equal(guessDevice("remote.example", "Mobile Safari"), "phone");
assert.equal(guessDevice("remote.example", "Windows NT"), "desktop");
assert.equal(guessDevice("remote.example", ""), null);
assert.equal(guessDevice("localhost", ""), "desktop");
assert.equal(parseDevice("glasses"), "glasses");
assert.equal(parseDevice("speak slowly"), null);

const id = "6efd8c61-3ef0-4dad-8156-0488bd6f55c0";
const draft = { id, text: "同じ", attachments: [12], composer: true };
assert.equal(matchingTurn(draft, "同じ", [12])?.id, id);
assert.equal(matchingTurn(null, "同じ", [12]), null);  // same words after accepting a turn
assert.equal(matchingTurn(draft, "同じ", [13]), null);
assert.equal(matchingTurn(draft, "另一句", [12]), null);

function composerWith(initial: string) {
  let value = initial;
  return {
    text: () => value,
    clear: () => { value = ""; },
    insert: (text: string) => { value += text; },
  };
}

{
  const composer = composerWith(draft.text);
  beginPendingTurn(91, draft, composer);
  assert.equal(composer.text(), "");
  assert.deepEqual(readPendingTurn(91), draft);
  settlePendingTurn(91, draft, "busy", composer);
  assert.equal(composer.text(), "");
  settlePendingTurn(91, draft, "unknown", composer);
  assert.equal(composer.text(), draft.text);
  assert.equal(readPendingTurn(91)?.id, id);
  settlePendingTurn(91, draft, "done", composer);
  assert.equal(composer.text(), draft.text); // A saved reply never clears what is now in the box.
}

{
  const composer = composerWith(draft.text);
  beginPendingTurn(92, draft, composer);
  composer.insert("Next message");
  settlePendingTurn(92, draft, "interrupted", composer);
  assert.equal(composer.text(), "Next message");
  assert.equal(readPendingTurn(92), null);

  const stillEmpty = composerWith(draft.text);
  beginPendingTurn(93, draft, stillEmpty);
  settlePendingTurn(93, draft, "interrupted", stillEmpty);
  assert.equal(stillEmpty.text(), draft.text);
  assert.equal(readPendingTurn(93), null);
}

const previousFetch = globalThis.fetch;
const requests: { path: string; body?: string }[] = [];
let polls = 0;
let busy = false;
try {
  saveDevicePreference("glasses");
  assert.equal(currentDevice(), "glasses");
  const optimistic = optimisticUserMessage(draft, []);
  assert.deepEqual(optimistic, { role: "user", content: draft.text, request_id: id, client: "glasses" });
  const saved = { role: "user", content: draft.text, request_id: id, id: 27 };
  assert.deepEqual(keepSentDevice(saved, optimistic), { ...saved, client: "glasses" });
  assert.equal(keepSentDevice({ ...saved, client: "phone" }, optimistic).client, "phone");
  const composer = composerWith(draft.text);
  beginPendingTurn(4, draft, composer);
  globalThis.fetch = async (input, init) => {
    const path = new URL(String(input)).pathname;
    requests.push({ path, body: typeof init?.body === "string" ? init.body : undefined });
    if (path.endsWith("/reply-status")) {
      assert.equal(new URL(String(input)).searchParams.get("request_id"), id);
      polls += 1;
      return Response.json(polls === 1 ? { busy: true, state: "busy" }
        : { busy: false, state: "done", assistant_id: 28 });
    }
    if (path === "/getMemory") {
      return Response.json({ messages: [{ id: 28, role: "assistant", content: "Saved reply." }] });
    }
    return Response.json({ code: "reply_busy" }, { status: 409 });
  };
  await assert.rejects(sendMessage(draft.text, {}, draft.attachments, false, {
    conversationId: 4, requestId: draft.id,
  }), (error) => error instanceof ReplyConflict && error.code === "reply_busy");
  const report = await waitForReply(4, draft, () => { busy = true; });
  assert.ok(busy);
  const rows = await getMemory(4);
  assert.equal(rows[0].id, report.assistant_id);
  assert.equal(rows[0].content, "Saved reply.");
  settlePendingTurn(4, draft, report.state, composer);
  assert.equal(composer.text(), "");
  assert.equal(readPendingTurn(4), null);
  assert.deepEqual(JSON.parse(requests[0].body!), {
    user_input: draft.text, attachment_ids: [12], conversation_id: 4, request_id: id, client: "glasses",
  });
  assert.deepEqual(requests.slice(1).map(({ path }) => path),
    ["/conversations/4/reply-status", "/conversations/4/reply-status", "/getMemory"]);
  assert.deepEqual(JSON.parse(requests[3].body!), { conversation_id: 4 });
} finally {
  globalThis.fetch = previousFetch;
  saveDevicePreference("auto");
}

console.log("replyRecovery.test.ts: ok");
