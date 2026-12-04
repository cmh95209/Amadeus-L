import assert from "node:assert/strict";
import { readTouchStream, ReplyCancelled, sendTouchReaction, TouchRetryRequiresNatural, untranslatedState } from "../src/api";
import type { MemoryMessage } from "../src/api";
import type { TouchBurst } from "../src/touchBursts";
import { createTouchReplyGate, deliverNaturalTouch, interruptTouchSpeech } from "../src/touchDelivery";
import { mergeTouchRows, pendingTouchReducer, savedTouchRows } from "../src/touchMessages";

const conversation = 3;
const chest = { spot: "chest", count: 2, hold_ms: null };
const neck = { spot: "neck", count: 1, hold_ms: 420 };
const saved = {
  phase: "reply", status: "ok", response: "Hey, careful.", japanese: "ちょっと、気をつけて。",
  event_id: 7, response_id: 8, conversation_id: conversation, touch_detail: [chest, neck],
};

function openStream() {
  const encoder = new TextEncoder();
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (stream) => { controller = stream; } });
  const response = new Response(body, { headers: { "content-type": "text/event-stream" } });
  const push = (text: string) => controller.enqueue(encoder.encode(text));
  return {
    response, push,
    emit: (event: object) => push(`data: ${JSON.stringify(event)}\n\n`),
    close: () => controller.close(),
  };
}

{
  const stream = openStream();
  const result = readTouchStream(stream.response, conversation);
  stream.emit({ ...saved, response: saved.japanese, speech_id: "touch-voice", translation_failed: true });
  stream.close();
  const touch = await result;
  assert.ok("reply" in touch);
  assert.match(touch.reply.speechUrl ?? "", /\/speech\/touch-voice$/);
  const [, assistant] = savedTouchRows(conversation, touch);
  assert.equal(assistant.japanese, saved.japanese);
  assert.equal(assistant.content, "");
  assert.equal(untranslatedState(assistant), "failed");
  assert.equal(untranslatedState({ ...assistant, content: saved.response, translation_failed: undefined }), null);
  assert.equal(untranslatedState({ ...assistant, content: saved.japanese, translation_failed: undefined }), null);
}

{
  const stream = openStream();
  const result = readTouchStream(stream.response, conversation);
  stream.emit({ phase: "error", status_code: 400, message_key: "error.touch_retry_requires_natural",
    message: "Switch to Natural to retry this touch." });
  stream.close();
  await assert.rejects(result, (error) => error instanceof TouchRetryRequiresNatural &&
    /Switch to Natural to retry this touch/.test(error.message));
}

function chatView() {
  let pending: Parameters<typeof pendingTouchReducer>[0] = [];
  let messages: MemoryMessage[] = [];
  const deleted = new Set<number>();
  return {
    get pending() { return pending; },
    get messages() { return messages; },
    get dots() { return pending.length > 0; },
    clear: () => { pending = pendingTouchReducer(pending, { type: "clear" }); },
    start(response: Response, requestId: number) {
      let onAccepted!: (joined: boolean) => void;
      const accepted = new Promise<boolean>((resolve) => { onAccepted = resolve; });
      const result = readTouchStream(response, conversation, ({ detail, joined }) => {
        pending = pendingTouchReducer(pending, { type: "accepted", requestId, detail });
        onAccepted(joined);
      }).then((touch) => {
        if (!("superseded" in touch)) {
          messages = mergeTouchRows(messages, savedTouchRows(conversation, touch), deleted);
        }
        return touch;
      }).finally(() => {
        pending = pendingTouchReducer(pending, { type: "settled", requestId });
      });
      return { accepted, result };
    },
  };
}

{
  const view = chatView();
  const first = openStream();
  const firstTurn = view.start(first.response, 1);
  assert.equal(view.dots, false);
  first.push(': keep-alive\n\ndata: {"phase":"accepted",');
  first.push(`"touch_detail":${JSON.stringify([chest])},"joined":false}\n\n`);
  assert.equal(await firstTurn.accepted, false);
  assert.deepEqual(view.pending, [{ requestId: 1, detail: [chest] }]);
  assert.deepEqual(view.messages, []);
  assert.equal(view.dots, true);

  const second = openStream();
  const secondTurn = view.start(second.response, 2);
  second.emit({ phase: "accepted", touch_detail: [neck], joined: true });
  assert.equal(await secondTurn.accepted, true);
  assert.equal(view.pending.length, 2);

  first.emit({ ...saved, speech_id: "touch-voice" });
  first.close();
  const reply = await firstTurn.result;
  assert.ok("reply" in reply);
  assert.match(reply.reply.speechUrl ?? "", /\/speech\/touch-voice$/);
  assert.deepEqual(view.messages.map((row) => row.id), [7, 8]);
  assert.deepEqual(view.messages[0].touch_detail, [chest, neck]);
  assert.deepEqual(view.pending, [{ requestId: 2, detail: [neck] }]);
  assert.equal(view.dots, true);

  second.emit(saved);
  second.close();
  await secondTurn.result;
  assert.deepEqual(view.messages.map((row) => row.id), [7, 8]);
  assert.deepEqual(view.pending, []);
  assert.equal(view.dots, false);
}

{
  const view = chatView();
  const stream = openStream();
  const turn = view.start(stream.response, 1);
  stream.emit({ phase: "accepted", touch_detail: [chest], joined: false });
  await turn.accepted;
  assert.equal(view.dots, true);
  stream.emit({ phase: "error", status_code: 504, message: "Touch reaction timed out" });
  stream.close();
  await assert.rejects(turn.result, /Touch reaction timed out/);
  assert.deepEqual(view.pending, []);
  assert.deepEqual(view.messages, []);
  assert.equal(view.dots, false);
}

{
  const view = chatView();
  const stream = openStream();
  const turn = view.start(stream.response, 1);
  stream.emit({ phase: "accepted", touch_detail: [neck], joined: false });
  await turn.accepted;
  stream.emit({ phase: "superseded", superseded: true, status_code: 409 });
  stream.close();
  assert.deepEqual(await turn.result, { superseded: true, mode: undefined });
  assert.equal(view.dots, false);
  assert.deepEqual(view.messages, []);
}

{
  const view = chatView();
  const stream = openStream();
  const turn = view.start(stream.response, 1);
  stream.emit({ phase: "accepted", touch_detail: [neck], joined: false });
  await turn.accepted;
  view.clear();
  assert.equal(view.dots, false);
  stream.close();
  await assert.rejects(turn.result, /ended before the touch reply/);
  assert.deepEqual(view.pending, []);
}

{
  const stream = openStream();
  let pending: Parameters<typeof pendingTouchReducer>[0] = [];
  const response = readTouchStream(stream.response, conversation, ({ detail, jobId }) => {
    pending = pendingTouchReducer(pending, { type: "accepted", requestId: 1, detail, jobId });
  }, (text, step) => {
    pending = pendingTouchReducer(pending, { type: "status", requestId: 1, text, step });
  });
  stream.emit({ phase: "accepted", touch_detail: [chest], joined: false, job_id: "queue-job" });
  stream.emit({ phase: "status", step: "queued", text: "" });
  stream.emit({ phase: "status", step: "slow", text: "" });
  stream.emit({ phase: "cancelled", status_code: 409 });
  stream.close();
  await assert.rejects(response, ReplyCancelled);
  assert.deepEqual(pending[0].progress, { jobId: "queue-job", step: "queued", text: "", slow: true });
}

const batch: TouchBurst[] = [{ spot: "neck", count: 1, elapsed_ms: 0, since_ms: null, hold_ms: 420 }];
const requests: Record<string, unknown>[] = [];
const originalFetch = globalThis.fetch;
let fetchReply: Response;
globalThis.fetch = async (_input, options) => {
  requests.push(JSON.parse(String(options?.body)));
  return fetchReply;
};
try {
  let busy = true;
  let stops = 0;
  let revision = 0;
  const speaker = {
    isSpeechBusy: () => busy,
    stopSpeech: () => { stops += 1; busy = false; revision += 1; },
    speechRevision: () => revision,
  };
  const stillCurrent = () => true;

  {
    const stream = openStream();
    fetchReply = stream.response;
    let pending: Parameters<typeof pendingTouchReducer>[0] = [];
    let accepted!: () => void;
    const confirmed = new Promise<void>((resolve) => { accepted = resolve; });
    const interrupted = interruptTouchSpeech("natural", false, speaker);
    assert.equal(stops, 1, "the gesture cuts speech before dispatch");
    assert.equal(requests.length, 0);
    const result = deliverNaturalTouch(() => null, null, () => speaker, stillCurrent, interrupted, (_id, cut) =>
      sendTouchReaction(conversation, "natural", batch, 5, cut, undefined, ({ detail }) => {
        pending = pendingTouchReducer(pending, { type: "accepted", requestId: 1, detail });
        accepted();
      }));
    assert.equal(requests.at(-1)?.interrupted, true);
    assert.equal(requests.at(-1)?.stream, true);
    assert.equal(requests.at(-1)?.busy_taps, undefined);
    stream.emit({ phase: "accepted", touch_detail: [neck], joined: false });
    await confirmed;
    assert.deepEqual(pending, [{ requestId: 1, detail: [neck] }]);
    stream.emit(saved);
    stream.close();
    assert.equal((await result)?.playbackBefore, revision);
    assert.equal(stops, 1);
  }

  {
    const stream = openStream();
    fetchReply = stream.response;
    let gate: ReturnType<typeof createTouchReplyGate> | null = createTouchReplyGate();
    const thinking = gate;
    busy = true; // A web reply can speak an aside while the main reply is pending.
    const interrupted = interruptTouchSpeech("natural", true, speaker);
    assert.equal(interrupted, false);
    assert.equal(stops, 1);
    let pending = pendingTouchReducer([], { type: "queued", requestId: 2 });
    assert.deepEqual(pending, [{ requestId: 2 }], "the bubble is visible before the request");
    const result = deliverNaturalTouch(() => gate, thinking, () => speaker, stillCurrent, interrupted, (id, cut) =>
      sendTouchReaction(conversation, "natural", batch, id ?? 5, cut, undefined, ({ detail }) => {
        pending = pendingTouchReducer(pending, { type: "accepted", requestId: 2, detail });
      }));
    await Promise.resolve();
    assert.equal(requests.length, 1, "the touch waits for the typed reply and its saved user ID");
    thinking.arrive(6);
    await Promise.resolve();
    assert.equal(requests.length, 2, "the touch sends before the typed voice starts");
    assert.equal(requests.at(-1)?.after_user_id, 6);
    assert.equal(requests.at(-1)?.interrupted, undefined);
    assert.equal(stops, 1);
    revision += 1; // The typed reply starts speaking after dispatch.
    thinking.finish(revision);
    gate = null;
    stream.emit({ phase: "accepted", touch_detail: [neck], joined: false });
    stream.emit(saved);
    stream.close();
    assert.deepEqual(pending, [{ requestId: 2 }]);
    assert.equal(await (await result)?.voiceAfter, revision);
    assert.deepEqual(pending, [{ requestId: 2, detail: [neck] }]);

    // A separate group whose window ends later interrupts the now-playing reply.
    const late = await deliverNaturalTouch(() => gate, thinking, () => speaker, stillCurrent, false,
      async (id, cut) => ({ id, cut }));
    assert.deepEqual(late?.result, { id: 6, cut: true });
    assert.equal(stops, 2);
  }

  {
    const gate = createTouchReplyGate();
    const result = deliverNaturalTouch(() => gate, gate, () => speaker, () => false, false,
      async () => assert.fail("A superseded touch was sent"));
    gate.finish(revision);
    assert.equal(await result, undefined);
  }

  {
    busy = true;
    assert.equal(interruptTouchSpeech("pre-recorded", false, speaker), false);
    assert.equal(stops, 2);
    const { phase, ...recording } = saved;
    fetchReply = Response.json({ ...recording, audio_url: "/reaction_audio/neck.wav" });
    const response = await sendTouchReaction(conversation, "pre-recorded", batch, 6, false, undefined,
      () => assert.fail("Pre-recorded playback showed a pending bubble"));
    assert.deepEqual(requests.at(-1), { ...batch[0], busy_taps: 0, mode: "pre-recorded", after_user_id: 6 });
    assert.ok("reply" in response);
    assert.equal(response.reply.audioRelUrl, "/reaction_audio/neck.wav");
  }
} finally {
  globalThis.fetch = originalFetch;
}

console.log("touchStream.test.ts: ok");
