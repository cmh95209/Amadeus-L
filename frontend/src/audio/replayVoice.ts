import type { PlayMeta, PlayResult } from "./SpeechPlayer";
import {
  reportVoiceDiag,
  type AudioStateLabel,
  type VoiceDiagOutcome,
  type VoiceStopReason,
} from "./voiceDiagnostics";

export type ReplayPlayer = {
  stopSpeech: (reason?: VoiceStopReason) => void;
  prepareSpeech: () => Promise<boolean>;
  playSpeech: (url: string, meta?: PlayMeta) => Promise<PlayResult>;
  contextState: () => AudioStateLabel;
};

export type ReplayMessageTarget = {
  id?: number;
};

export type ReplayDeps = {
  player: ReplayPlayer | null;
  speak: (messageId: number) => Promise<{ audioUrl?: string; speechUrl?: string }>;
  apiBase: string;
  setStatus: (text: string) => void;
  onAudioUrl: (messageId: number, audioUrl: string) => void;
  onRememberVoiceLine: (messageId: number) => void;
  isCurrent: () => boolean;
};

/**
 * Execute one Replay tap. Always reacts visibly (never silently returns),
 * stops any pending or playing line, wakes audio inside the tap gesture,
 * and logs the outcome via voiceDiagnostics.
 */
export async function runReplayVoice(
  message: ReplayMessageTarget,
  deps: ReplayDeps,
): Promise<VoiceDiagOutcome> {
  if (message.id == null) {
    reportVoiceDiag({ event: "replay_tapped", outcome: "no_id" });
    deps.setStatus("This line isn't ready to replay yet.");
    return "no_id";
  }

  const messageId = message.id;
  const player = deps.player;
  if (!player) {
    reportVoiceDiag({ event: "replay_tapped", reply_id: messageId, outcome: "no_player" });
    deps.setStatus("Voice player isn't ready yet.");
    return "no_player";
  }

  // Stop anything pending or currently trying to play before starting Replay.
  player.stopSpeech("replay");
  deps.setStatus("Loading her voice...");

  const ready = await player.prepareSpeech().catch(() => false);
  if (!deps.isCurrent()) {
    reportVoiceDiag({
      event: "replay_tapped",
      reply_id: messageId,
      state: player.contextState(),
      outcome: "superseded",
    });
    return "superseded";
  }
  if (!ready) {
    reportVoiceDiag({
      event: "replay_tapped",
      reply_id: messageId,
      state: player.contextState(),
      outcome: "audio_blocked",
    });
    deps.setStatus("Audio could not start. Check browser audio permissions.");
    return "audio_blocked";
  }

  try {
    const replay = await deps.speak(messageId);
    if (!deps.isCurrent()) {
      reportVoiceDiag({
        event: "replay_tapped",
        reply_id: messageId,
        state: player.contextState(),
        outcome: "superseded",
      });
      return "superseded";
    }
    if (replay.audioUrl) {
      const audioUrl = replay.audioUrl;
      deps.onAudioUrl(messageId, audioUrl);
      reportVoiceDiag({
        event: "replay_tapped",
        reply_id: messageId,
        state: player.contextState(),
        outcome: "playing_saved",
      });
      const result = await player.playSpeech(deps.apiBase + audioUrl, {
        replyId: messageId,
        source: "replay",
        allowTapFallback: false,
      });
      if (deps.isCurrent()) {
        deps.setStatus(
          result === "blocked"
            ? "Audio could not start. Check browser audio permissions."
            : "Online",
        );
      }
      return result === "blocked" ? "audio_blocked" : "playing_saved";
    }
    if (replay.speechUrl) {
      deps.setStatus("Voicing her line...");
      reportVoiceDiag({
        event: "replay_tapped",
        reply_id: messageId,
        state: player.contextState(),
        outcome: "voicing",
      });
      const result = await player.playSpeech(replay.speechUrl, {
        replyId: messageId,
        source: "replay",
        allowTapFallback: false,
      });
      if (deps.isCurrent()) {
        if (result === "blocked") {
          deps.setStatus("Audio could not start. Check browser audio permissions.");
        } else {
          deps.setStatus("Online");
          deps.onRememberVoiceLine(messageId);
        }
      }
      return result === "blocked" ? "audio_blocked" : "voicing";
    }
    reportVoiceDiag({
      event: "replay_tapped",
      reply_id: messageId,
      state: player.contextState(),
      outcome: "silent",
    });
    deps.setStatus("This line has no spoken audio.");
    return "silent";
  } catch (error) {
    reportVoiceDiag({
      event: "replay_tapped",
      reply_id: messageId,
      state: player.contextState(),
      outcome: "error",
    });
    if (deps.isCurrent()) {
      deps.setStatus(error instanceof Error ? error.message : "Replay failed");
    }
    return "error";
  }
}
