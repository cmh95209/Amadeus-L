import assert from "node:assert/strict";
import { askAgain, getMemory, ReplyConflict, sendMessage } from "../src/api";
import { guessDevice, parseDevice, saveDevicePreference, currentDevice } from "../src/clientContext";
import {
  beginPendingTurn, editPendingTurn, keepSentDevice, markNotSent, optimisticUserMessage, pendingResend,
  readPendingTurns, reconcilePendingTurns, removePendingTurn, unansweredUserMessageId,
  waitForReply, withNotSentMessages,
} from "../src/replyRecovery";

assert.equal(guessDevice("remote.example", "Mobile Safari"), "phone");
assert.equal(guessDevice("remote.example", "Windows NT"), "desktop");
assert.equal(guessDevice("remote.example", ""), null);
assert.equal(guessDevice("localhost", ""), "desktop");
assert.equal(parseDevice("glasses"), "glasses");
assert.equal(parseDevice("speak slowly"), null);

const id = "6efd8c61-3ef0-4dad-8156-0488bd6f55c0";
const draft = { id, text: "同じ", attachments: [12] };

function composerWith(initial: string) {
  let value = initial;
  return {
    text: () => value,
    clear: () => { value = ""; },
    insert: (text: string) => { value += text; },
  };
}

const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
const originalLocal = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
const useStorage = (entries: Map<string, string>) => {
  const value = {
    getItem: (key: string) => entries.get(key) ?? null,
    setItem: (key: string, text: string) => entries.set(key, text),
    removeItem: (key: string) => entries.delete(key),
  };
  Object.defineProperty(globalThis, "sessionStorage", { configurable: true, value });
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value });
};
try {
  const storage = new Map<string, string>();
  useStorage(storage);
  const composer = composerWith(draft.text);
  beginPendingTurn(91, draft, composer);
  assert.equal(composer.text(), "");
  assert.deepEqual(readPendingTurns(91), [draft]);
  markNotSent(91, draft);
  const history = [{ id: 44, role: "assistant", content: "An earlier reply." }];
  assert.deepEqual(withNotSentMessages(history, readPendingTurns(91)), [
    ...history, { role: "user", content: draft.text, request_id: id, not_sent: true },
  ]);
  assert.equal(composer.text(), "");
  composer.insert("Next message");
  reconcilePendingTurns(91, history);
  assert.equal(composer.text(), "Next message");
  assert.equal(pendingResend(readPendingTurns(91)[0]).id, id);

  editPendingTurn(91, id, "另一句");
  const onReload = new Map(storage);
  storage.clear();
  useStorage(onReload);
  assert.deepEqual(readPendingTurns(92), []);
  const pending = readPendingTurns(91)[0];
  assert.equal(pending.notSent, true);
  assert.equal(pending.text, "另一句");
  const retry = pendingResend(pending, () => "edited-id");
  assert.deepEqual(retry, { id: "edited-id", text: "另一句", attachments: [12], notSent: false });
  editPendingTurn(91, id, draft.text);
  assert.equal(pendingResend(readPendingTurns(91)[0]).id, id);
  beginPendingTurn(91, retry, null, id);
  assert.deepEqual(readPendingTurns(91), [retry]);
  markNotSent(91, retry);
  markNotSent(91, { ...draft, id: "another-id" });
  removePendingTurn(91, "edited-id");
  assert.deepEqual(withNotSentMessages(history, readPendingTurns(91)).map((m) => m.request_id),
    [undefined, "another-id"]);
  removePendingTurn(91, "another-id");
  assert.deepEqual(withNotSentMessages(history, readPendingTurns(91)), history);
} finally {
  if (originalStorage) Object.defineProperty(globalThis, "sessionStorage", originalStorage);
  else Reflect.deleteProperty(globalThis, "sessionStorage");
  if (originalLocal) Object.defineProperty(globalThis, "localStorage", originalLocal);
  else Reflect.deleteProperty(globalThis, "localStorage");
}

const savedQuestion = { id: 27, role: "user", content: "Saved question." };
const greeting = { id: 28, role: "assistant", content: "Hello", is_greeting: true };
const aside = { id: 29, role: "assistant", content: "Wait…", is_aside: true };
const answered = { id: 30, role: "assistant", content: "Saved answer." };
const touch = { id: 31, role: "assistant", content: "Oh!", is_touch: true };
assert.equal(unansweredUserMessageId([savedQuestion, greeting, aside]), 27);
assert.equal(unansweredUserMessageId([savedQuestion, touch]), 27);
assert.equal(unansweredUserMessageId([savedQuestion, answered, touch]), undefined);
assert.equal(unansweredUserMessageId([savedQuestion, greeting, aside, answered]), undefined);
assert.equal(unansweredUserMessageId([savedQuestion, answered, { ...savedQuestion, id: 31 }]), 31);
assert.equal(unansweredUserMessageId([savedQuestion, answered, { ...savedQuestion, id: undefined }]), undefined);

const previousFetch = globalThis.fetch;
const requests: { path: string; body?: string }[] = [];
let polls = 0;
let busy = false;
try {
  saveDevicePreference("glasses");
  assert.equal(currentDevice(), "glasses");
  const optimistic = optimisticUserMessage(draft);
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
      return Response.json({ messages: [saved, { id: 28, role: "assistant", content: "Saved reply." }] });
    }
    if (path.endsWith("/ask-again")) {
      return new Response('data: {"phase":"reply","response":"Now answered.","user_id":27,"assistant_id":28}\n\n',
        { headers: { "content-type": "text/event-stream" } });
    }
    return Response.json({ code: "reply_busy" }, { status: 409 });
  };
  await assert.rejects(sendMessage(draft.text, {}, draft.attachments, false, {
    conversationId: 4, requestId: draft.id,
  }), (error) => error instanceof ReplyConflict && error.code === "reply_busy");
  const report = await waitForReply(4, draft, () => { busy = true; });
  assert.ok(busy);
  const rows = await getMemory(4);
  assert.equal(rows[1].id, report.assistant_id);
  assert.equal(rows[1].content, "Saved reply.");
  reconcilePendingTurns(4, rows);
  assert.equal(composer.text(), "");
  assert.deepEqual(readPendingTurns(4), []);
  assert.deepEqual(JSON.parse(requests[0].body!), {
    user_input: draft.text, attachment_ids: [12], conversation_id: 4, request_id: id, client: "glasses",
  });
  assert.deepEqual(requests.slice(1).map(({ path }) => path),
    ["/conversations/4/reply-status", "/conversations/4/reply-status", "/getMemory"]);
  assert.deepEqual(JSON.parse(requests[3].body!), { conversation_id: 4 });
  const retried = await askAgain(4, 27, {}, true);
  assert.equal(retried.reply.userId, 27);
  assert.equal(await retried.text, "Now answered.");
  assert.deepEqual(requests[4], {
    path: "/conversations/4/messages/27/ask-again", body: JSON.stringify({ voice_early: true }),
  });
} finally {
  globalThis.fetch = previousFetch;
  saveDevicePreference("auto");
}

console.log("replyRecovery.test.ts: ok");
