import assert from "node:assert/strict";
import { readTouchStream } from "../src/api";
import type { MemoryMessage } from "../src/api";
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

console.log("touchStream.test.ts: ok");
