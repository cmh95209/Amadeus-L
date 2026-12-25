import { getReplyFeeling } from "../api";
import type { Cue, CueId } from "./contract";
import { splitLine, type LinePart } from "./lineParts";
import type { AvatarDirector, AvatarSource, SceneScope } from "./director";

// TUNABLES
const TUNABLES = {
  feelingTtlMs: 12_000,       // how long a feeling stays on her face after she said it
  plainFadeMs: 2_000,         // it leaves this soon when she goes on with something plain
  renewFaceMs: 4_000,         // while she says it, the face is kept alive this often
  followMs: 250,              // how often her voice is compared with the parts of the line
  partGapMs: 2_500,           // the least time between two reactions in a line
  partWaitMs: 2_500,          // a reaction inside a line waits this long for the running clip
  feelingStrength: 0.8,
  feelingTimeoutMs: 6_000,    // later than this, the moment has passed
  voiceWaitMs: 12_000,        // her voice is later than this: she reacts without it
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
// A line without a clear feeling still moves her. In turn, and her face stays calm.
export const PLAIN_CUES: readonly Cue[] = [
  { group: "gesture", id: "nod" }, act("perking up"), { group: "gesture", id: "tilt" },
];
// What she does by herself in a long quiet stretch, in turn.
export const QUIET_CUES: readonly Cue[] = [act("reaching out"), act("fidgeting"), act("presenting")];

type Options = {
  /** Off for the Classic model, which keeps its own movement. */
  enabled: () => boolean;
  speaking: () => boolean;
  /** She is writing a reply. */
  replying: () => boolean;
  /** How much of the line with this sound she has said, 0..1. Null when it is not playing. */
  progress?: (voice: string) => number | null;
  feeling?: typeof getReplyFeeling;
  now?: () => number;
};

/** Her newest line, until she has said it. Without sound: until she has reacted to it. */
type Line = {
  /** The address of its sound. */
  voice?: string;
  /** She may react: its sound plays, is far too late, or will never come. */
  open: boolean;
  silent: boolean;
  scene: SceneScope;
  opening?: Cue;
  waved?: boolean;
  parts: LinePart[];
  /** One per part. undefined = not known yet, null = no clear feeling. */
  feelings: (string | null | undefined)[];
  /** The part she says now, and the last one she reacted to. */
  part: number;
  shown: number;
  reactedAt: number;
  face: Cue[];
  faceAt: number;
  late?: ReturnType<typeof setTimeout>;
  follow?: ReturnType<typeof setInterval>;
};

/** Turns what happens in the chat into cues for her: replies, typing, pictures, pauses. */
export class LiveCues {
  private request?: AbortController;
  private waiting?: ReturnType<typeof setTimeout>;
  private waitingForLine = false;   // the waiting clip belongs to a line of hers
  private lastLine = { text: "", at: -Infinity };
  private line?: Line;
  private plainTurn = 0;
  private face?: AvatarSource;
  private faceSequence = 0;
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
    this.dropLine();
    this.face?.close();
    this.face = undefined;
    this.stopListening();
  }

  /** Her line was cut off: a reaction that has not started yet never will. */
  dropLine(): void {
    this.request?.abort();
    this.endLine();
    if (this.waitingForLine) this.dropWaiting();   // a look at your new picture stays
  }

  private endLine(): void {
    clearTimeout(this.line?.late);
    clearInterval(this.line?.follow);
    this.line = undefined;
  }

  /** This line can be heard now. Her reactions follow her voice from here on. */
  soundStarted(voice: string): void {
    const line = this.line;
    if (!line || line.voice !== voice || line.silent) return;
    line.follow ??= setInterval(() => this.follow(line), TUNABLES.followMs);
    this.open(line);
  }

  /** The browser holds this line until you tap: she reacts now, and follows her voice after the tap. */
  waitsForTap(voice: string): void {
    const line = this.line;
    if (line && line.voice === voice && !line.silent) this.open(line);
  }

  /** This line stays silent: muted or failed. */
  staysSilent(voice: string): void {
    const line = this.line;
    if (!line || line.voice !== voice) return;
    line.silent = true;
    this.open(line);
  }

  private open(line: Line): void {
    clearTimeout(line.late);
    line.open = true;
    this.show(line);
  }

  private waitForVoice(line: Line): void {
    line.late = setTimeout(() => {
      // She may still be saying the line before this one.
      if (this.options.speaking()) this.waitForVoice(line);
      else this.open(line);
    }, TUNABLES.voiceWaitMs);
  }

  private follow(line: Line): void {
    const said = this.options.progress?.(line.voice!) ?? null;
    if (said === null) {
      // Her voice is over. A feeling that is still unknown may come for a first reaction.
      clearInterval(line.follow);
      line.silent = true;
    } else {
      while (line.part + 1 < line.parts.length && line.parts[line.part + 1].at <= said) line.part++;
    }
    this.show(line);
  }

  /** Plays what is known of a line's reactions, each part once. */
  private show(line: Line): void {
    if (this.line !== line || !line.open) return;
    if (!this.on || this.director.scene !== line.scene) { this.endLine(); return; }
    const { opening } = line, now = this.now();
    line.opening = undefined;
    if (opening) line.waved = this.pulse(opening) === "started";
    // The newest part she has reached and whose feeling is known.
    let part = line.part;
    while (part > line.shown && line.feelings[part] === undefined) part--;
    if (part > line.shown && now - line.reactedAt >= TUNABLES.partGapMs) {
      line.shown = part;
      this.showFeeling(line, line.feelings[part]!);
    } else if (line.face.length && now - line.faceAt >= TUNABLES.renewFaceMs) {
      line.faceAt = now;
      this.face?.replace(++this.faceSequence, line.face, TUNABLES.feelingTtlMs);
    }
    if (line.silent && line.shown >= 0) this.endLine();
  }

  private showFeeling(line: Line, feeling: string | null): void {
    const cues = feeling && Object.hasOwn(FEELING_CUES, feeling) ? FEELING_CUES[feeling] : [];
    const first = line.reactedAt === -Infinity, now = this.now();
    if (!cues.length) {
      if (line.face.length) this.face?.replace(++this.faceSequence, line.face, TUNABLES.plainFadeMs);
      line.face = [];
      // The greeting wave is a movement of its own, and so are the gestures later in the line.
      if (!first) return;
      line.reactedAt = now;
      if (!line.waved) this.react(PLAIN_CUES[this.plainTurn++ % PLAIN_CUES.length], true);
      return;
    }
    line.reactedAt = line.faceAt = now;
    this.react(cues[0], true, now + (first ? TUNABLES.waitForClipMs : TUNABLES.partWaitMs));
    line.face = cues.filter((cue) => cue.group === "emotion")
      .map((cue) => ({ ...cue, strength: TUNABLES.feelingStrength }));
    this.face?.close();
    this.face = this.director.openSource("chat", line.scene);
    this.face.replace(++this.faceSequence, line.face, TUNABLES.feelingTtlMs);
  }

  /**
   * A new line of hers arrived. She reacts to its feeling when its sound starts, and
   * again every few sentences while she says it. Without a `voice` she reacts once, at
   * once. `opening` comes first (her greeting wave).
   */
  async reply(text?: string | null, voice?: string | null, opening?: Cue): Promise<void> {
    const { liveliness } = this.director;
    if (!this.on || liveliness === "off") {
      if (opening) this.pulse(opening);
      return;
    }
    if (!text?.trim()) return;
    const now = this.now();
    if (text === this.lastLine.text && now - this.lastLine.at < TUNABLES.sameLineMs) return;
    this.newTurn();
    this.lastLine = { text, at: now };
    const line: Line = this.line = {
      voice: voice || undefined, open: !voice, silent: !voice, scene: this.director.scene, opening,
      parts: splitLine(text, liveliness), feelings: [], part: 0, shown: -1, reactedAt: -Infinity, face: [], faceAt: 0,
    };
    if (voice) this.waitForVoice(line);
    this.show(line);
    const request = this.request = new AbortController();
    // One after the other: the first is needed first, and the small models stay free for others.
    for (const [i, part] of line.parts.entries()) {
      if (this.line !== line) break;   // said, cut off or replaced
      if (i > 0 && i < line.part) continue;   // she is past it
      line.feelings[i] = await this.ask(part.text, request);
      this.show(line);
    }
    if (this.request === request) this.request = undefined;
  }

  private async ask(text: string, line: AbortController): Promise<string | null> {
    const request = new AbortController(), stop = () => request.abort();
    line.signal.addEventListener("abort", stop);
    const timeout = setTimeout(stop, TUNABLES.feelingTimeoutMs);
    try {
      const id = await this.feeling(text, request.signal);
      return request.signal.aborted ? null : id;
    } catch {
      return null;   // unknown: she still moves
    } finally {
      clearTimeout(timeout);
      line.signal.removeEventListener("abort", stop);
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
