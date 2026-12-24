import { getReplyFeeling } from "../api";
import type { Cue, CueId } from "./contract";
import type { AvatarDirector, AvatarSource } from "./director";

// TUNABLES
const TUNABLES = {
  feelingTtlMs: 12_000,       // how long a reply's feeling stays on her face
  feelingStrength: 0.8,
  feelingTimeoutMs: 6_000,    // later than this, the moment has passed
  waitForClipMs: 8_000,       // a reaction waits this long for the running clip to end
  retryMs: 250,
  sameLineMs: 30_000,         // the same line again (a recovered reply) is not news
  typingTtlMs: 5_000,         // she keeps listening this long after the last key
  listenAgainMs: 90_000,      // the listening movement, not the face
  awayMs: 10 * 60_000,        // away this long and she greets your return
  quietMs: 4 * 60_000,        // nothing happened this long: she does something of her own
  quietMaxMs: 30 * 60_000,    // each time she waits twice as long, up to this
  checkMs: 10_000,
};

const feel = (id: CueId<"emotion">): Cue => ({ group: "emotion", id });
const act = (id: CueId<"activity">): Cue => ({ group: "activity", id });
// Ids from backend/reply_feeling.py. The first cue moves her, and an emotion also shows on her face.
export const FEELING_CUES: Record<string, readonly Cue[]> = {
  amused: [feel("amused")],
  happy: [feel("happy")],
  affectionate: [feel("affectionate")],
  touched: [feel("touched")],
  bashful: [feel("bashful")],
  mischievous: [feel("mischievous")],
  smug: [feel("smug")],
  skeptical: [feel("skeptical")],
  exasperated: [feel("exasperated")],
  surprised: [feel("surprised")],
  sad: [feel("sad")],
  worried: [feel("worried")],
  relieved: [feel("relieved")],
  curious: [feel("curious")],
  determined: [feel("determined")],
  disagreeing: [{ group: "gesture", id: "shake" }, feel("serious")],
  goodbye: [act("saying goodbye"), feel("warm")],
};
// What she does by herself in a long quiet stretch, in turn.
export const QUIET_CUES: readonly Cue[] = [act("reaching out"), act("fidgeting"), act("presenting")];

type Options = {
  /** Off for the Classic model, which keeps its own movement. */
  enabled: () => boolean;
  speaking: () => boolean;
  /** She is writing a reply. */
  replying: () => boolean;
  feeling?: typeof getReplyFeeling;
  now?: () => number;
};

/** Turns what happens in the chat into cues for her: replies, typing, pictures, pauses. */
export class LiveCues {
  private request?: AbortController;
  private waiting?: ReturnType<typeof setTimeout>;
  private waitingForLine = false;   // the waiting clip belongs to a line of hers
  private lastLine = { text: "", at: -Infinity };
  private face?: AvatarSource;
  private listening?: AvatarSource;
  private listenSequence = 0;
  private listenedAt = -Infinity;
  private hiddenAt?: number;
  private quietCount = 0;
  private quietTurn = 0;
  private ownActiveAt = -Infinity;
  private readonly timer: ReturnType<typeof setInterval>;
  private readonly now: () => number;
  private readonly feeling: typeof getReplyFeeling;

  constructor(private readonly director: AvatarDirector, private readonly options: Options) {
    this.now = options.now ?? (() => performance.now());
    this.feeling = options.feeling ?? getReplyFeeling;
    this.timer = setInterval(() => this.checkQuiet(), TUNABLES.checkMs);
    if (typeof document !== "undefined") document.addEventListener("visibilitychange", this.onVisibility);
  }

  private get on() { return this.options.enabled() && this.director.liveliness !== "off"; }

  private pulse(cue: Cue) {
    const source = this.director.openSource("chat", this.director.scene);
    const result = source.pulse(0, cue);
    source.close();
    return result;
  }

  /** Moves her now, or when the running clip ends. The newest event wins. */
  private react(cue: Cue, line = false, until = this.now() + TUNABLES.waitForClipMs): void {
    this.dropWaiting();
    if (!this.on || this.pulse(cue) !== "busy" || this.now() >= until) return;
    this.waitingForLine = line;
    this.waiting = setTimeout(() => this.react(cue, line, until), TUNABLES.retryMs);
  }

  private dropWaiting(): void {
    clearTimeout(this.waiting);
    this.waiting = undefined;
  }

  /** You sent something: what she felt about her last line is over. */
  newTurn(): void {
    this.request?.abort();
    this.face?.close();
    this.face = undefined;
    if (this.waitingForLine) this.dropWaiting();   // a look at your new picture stays
    this.stopListening();
  }

  /** A new line of hers arrived. Her reaction follows as soon as its feeling is known. */
  async reply(text?: string | null): Promise<void> {
    if (!text?.trim() || !this.on) return;
    const now = this.now();
    if (text === this.lastLine.text && now - this.lastLine.at < TUNABLES.sameLineMs) return;
    this.lastLine = { text, at: now };
    this.request?.abort();
    this.face?.close();
    this.face = undefined;
    this.stopListening();
    const request = this.request = new AbortController();
    const scene = this.director.scene;
    const timeout = setTimeout(() => request.abort(), TUNABLES.feelingTimeoutMs);
    try {
      const id = await this.feeling(text, request.signal);
      if (request.signal.aborted || !id || !this.on || this.director.scene !== scene) return;
      const cues = Object.hasOwn(FEELING_CUES, id) ? FEELING_CUES[id] : [];
      if (!cues.length) return;
      this.react(cues[0], true);
      const faces = cues.filter((cue) => cue.group === "emotion")
        .map((cue) => ({ ...cue, strength: TUNABLES.feelingStrength }));
      this.face = this.director.openSource("chat", scene);
      this.face.replace(0, faces, TUNABLES.feelingTtlMs);
    } catch {
      // Only a reaction is missed. The reply itself is already on screen.
    } finally {
      clearTimeout(timeout);
      if (this.request === request) this.request = undefined;
    }
  }

  typing(): void {
    if (!this.on || this.options.replying()) return;
    // A new scene drops its old sources. Then a fresh one is needed.
    if (this.listening?.replace(++this.listenSequence, [act("listening")], TUNABLES.typingTtlMs) !== "accepted") {
      this.listening = this.director.openSource("chat", this.director.scene);
      this.listening.replace(++this.listenSequence, [act("listening")], TUNABLES.typingTtlMs);
    }
    const now = this.now();
    if (now - this.listenedAt < TUNABLES.listenAgainMs || this.options.speaking()) return;
    if (this.pulse(act("listening")) === "started") this.listenedAt = now;
  }

  private stopListening() {
    this.listening?.close();
    this.listening = undefined;
  }

  looking(): void { if (this.on) this.react(act("looking at your picture")); }

  interrupted(): void { if (this.on) this.pulse(act("interrupted")); }

  setScene(): void {
    this.newTurn();
    this.dropWaiting();
  }

  visible(shown: boolean): void {
    const now = this.now();
    if (!shown) { this.hiddenAt ??= now; return; }
    const away = this.hiddenAt === undefined ? 0 : now - this.hiddenAt;
    this.hiddenAt = undefined;
    if (away >= TUNABLES.awayMs && this.on && !this.options.speaking()) this.react(act("greeting"));
  }

  private readonly onVisibility = () => this.visible(document.visibilityState === "visible");

  checkQuiet(): void {
    if (this.hiddenAt !== undefined || !this.on || this.options.speaking() || this.options.replying()) return;
    const activeAt = this.director.activeAt;
    if (activeAt > this.ownActiveAt) this.quietCount = 0;
    const wait = Math.min(TUNABLES.quietMs * 2 ** this.quietCount, TUNABLES.quietMaxMs);
    if (this.now() - activeAt < wait) return;
    if (this.pulse(QUIET_CUES[this.quietTurn % QUIET_CUES.length]) !== "started") return;
    this.quietTurn++;
    this.quietCount++;
    this.ownActiveAt = this.director.activeAt;
  }

  close(): void {
    clearInterval(this.timer);
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", this.onVisibility);
    this.setScene();
  }
}
