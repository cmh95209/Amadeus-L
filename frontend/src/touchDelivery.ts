import type { VoiceStopReason } from "./audio/voiceDiagnostics";
import type { TouchMode } from "./touchBursts";

type Speaker = {
  isSpeechBusy: () => boolean;
  stopSpeech: (reason?: VoiceStopReason) => void;
  speechRevision: () => number;
};

export function interruptTouchSpeech(mode: TouchMode, thinking: boolean, speaker: Speaker | null) {
  if (mode !== "natural" || thinking || !speaker?.isSpeechBusy()) return false;
  speaker.stopSpeech("touch");
  return true;
}

/** The typed turn's saved anchor is available before its voice takes over. */
export function createTouchReplyGate() {
  let arrive!: (userId?: number) => void;
  let voiceStarted!: (revision?: number) => void;
  const reply = new Promise<number | undefined>((resolve) => { arrive = resolve; });
  const voice = new Promise<number | undefined>((resolve) => { voiceStarted = resolve; });
  return {
    reply, voice, arrive,
    finish(revision?: number) {
      arrive();
      voiceStarted(revision);
    },
  };
}

export type TouchReplyGate = ReturnType<typeof createTouchReplyGate>;

export async function deliverNaturalTouch<T>(
  getReplyGate: () => TouchReplyGate | null,
  gestureGate: TouchReplyGate | null,
  getSpeaker: () => Speaker | null,
  isCurrent: () => boolean,
  interrupted: boolean,
  send: (afterUserId: number | undefined, interrupted: boolean) => Promise<T>,
) {
  const gate = getReplyGate() ?? gestureGate;
  const afterUserId = gate ? await gate.reply : undefined;
  if (!isCurrent()) return;
  const activeReply = getReplyGate();
  const speaker = getSpeaker();
  const cutSpeech = interruptTouchSpeech("natural", activeReply !== null, speaker);
  const playbackBefore = speaker?.speechRevision();
  const result = await send(afterUserId, interrupted || cutSpeech);
  return { result, playbackBefore, voiceAfter: activeReply?.voice };
}
