"""What is going through her mind as she says a line ("Show her thoughts").

After a line of hers is final (reply, greeting, natural touch or attachment
reaction), ONE extra model call writes the passing thought behind it: Japanese,
present tense, one or two short sentences, then her choice, then one sentence
on why. The call for the line never sees any of this, so what she says is the
same with the switch on or off. Nothing waits for the thought: the page shows
a folded "Her thought" once it is there. This is not the model's own reasoning
- that is thoughts.py ("Show model reasoning").

No thought: lines the app wrote (fixed first-launch lines, the honesty net,
pre-recorded touches) and her short "let me check" line during a web search.

She decides herself whether the user may see it:
  SHARE    under her message, with why she lets the user read it.
  PRIVATE  the page only learns that a locked thought exists - never its text,
           nor that there is a reason (MH: a reason alone can give it away).
           "Ask to see it" asks her (one call: YES / NO and a short line).
           YES opens it for good, with why she kept it at first; after a NO it can be asked again once the
           conversation has moved on (ASK_AGAIN_AFTER).
An unclear label counts as PRIVATE. An unclear or failed answer to the asking
leaves it locked and is NOT a refusal.

Rules (MH 2026-12-23):
  * A thought never costs a reply: any failure here only means no thought.
  * The reply prompt never contains a thought. Only the thought call itself
    sees her last few (RECENT_THOUGHTS), so she does not repeat herself.
  * What the model reasons while writing a thought or answering the asking is
    neither saved nor shown: it can hold the private text.
  * What she reveals is her own choice in character; no topic is locked here.
  * Log lines carry fixed words, counts and ids only.

A cloud that hangs or is down is tried again quietly for an hour
(RETRY_AFTER_S), from the same saved prompt: the thought is then late instead
of missing. Late ones go one at a time. Not on a local server, not after the
line was rewritten, replaced or deleted, not with the day's quota used up, and
not once the switch is off. A restart of the app ends the waiting.

On Vertex / Gemini these calls go through Google's own API like her replies
(thoughts.NATIVE_JOBS, MH 2026-12-23), never the OpenAI-style endpoint first.

Calls: 1 per line of hers, + 1 translation (thought and reason together) when
she shares it (none when the user reads Japanese); 1 per asking, + up to 2
translations. A translation that comes back in another shape is done apart. Works on plain text on
every brain (REFERENCE 33). The thought call continues the exact prompt her
reply was written from, so a local server only reads the few new lines. On a
cloud the RIGHT NOW note moves behind her line (thought_messages), so each
thought reuses the prompt of the one before it, apart from the replies' own.
"""
from __future__ import annotations

import contextvars
import difflib
import json
import os
import re
import tempfile
import threading
import time
from contextlib import contextmanager

import builtin_llm
import call_log
import chatgpt_llm
import cloud_retry
import context_window
import dot_lines
import memory as store
import reply_errors
import reply_jobs

# =============================================================================
#  TUNABLES - every knob of this feature lives in this one block
# =============================================================================

SETTING_FILE = "inner_thoughts.json"   # stored next to memory.db
SHOW_DEFAULT = True                    # "Show her thoughts" starts on
THOUGHT_TIMEOUT_CLOUD_S = 45.0         # all attempts together; then no thought
THOUGHT_TIMEOUT_LOCAL_S = 120.0
CLOUD_TRY_S = 25.0                     # one cloud request that hangs is cut off here and sent once more
                                       # (6-12 s on a 90k prompt; Vertex hung for 30 s, 2026-12-23)
# The cloud had trouble: quietly tried again this long after the first try
# ended, for an hour. The page waits longer (innerThought.ts GIVE_UP_MS).
RETRY_AFTER_S = (60.0, 180.0, 360.0, 600.0, 1200.0, 1800.0, 2700.0, 3600.0)
WAITING_KEPT = 20                      # thoughts waiting for a later try (each holds its whole prompt)
STARTS_KEPT = 8                        # chats whose last prompt start "Ask to see it" remembers
SHARED_TROUBLE_S = 30.0                # another thought just failed: this one's turn is skipped, not sent
TRANSLATION_TRY_S = 15.0               # the same cut for one translation request (about 2 s)
ASK_TIMEOUT_S = 60.0                   # her YES / NO; then it simply stays locked
TRANSLATION_MAIN_MODEL_S = 10.0        # of those, kept for the main model when a helper hangs
TRANSLATION_TIMEOUT_S = 30.0           # of a thought or her answer; then her Japanese is shown
TRANSLATION_FIRST_S = 120.0            # local model: at most this long behind her text's translation
PAGE_WAIT_S = 20.0                     # one request of the page waits this long for a thought
ATTEMPTS = 2                           # an unusable answer is asked for once more
CLOUD_REASONING = "low"                # at most this much reasoning per thought on cloud (a ChatGPT
                                       # sign-in always uses the level saved for it)
LOCAL_MAX_TOKENS = 400                 # local with reasoning off: stops a loop early
MAX_CHARS = 400                        # longer = not a passing thought, dropped
RECENT_THOUGHTS = 4                    # her latest ones, "do not repeat their wording"
ASK_AGAIN_AFTER = 3                    # user messages after a NO before asking again
REPEAT_RATIO = 0.6                     # this much like one of her last thoughts = written again
MIN_LETTERS = 5                        # fewer = only a sigh, not a thought
LEAK_LETTERS = 10                      # her line quoting this many letters in a row of it is dropped
LOG_PREFIX = "[Amadeus] Inner thought"

THOUGHT_PROMPT = (
    "Amadeus has just said her last line. This is not a reply and is not spoken: the rules for "
    "spoken lines do not apply here. Write what is going through her mind at the very moment she "
    "says it: in Japanese, first person, present tense, one or two short sentences, quick and "
    "unpolished like a real passing thought, not a diary entry and not looking back. She always "
    "has some thought. An ordinary moment gets a small everyday thought (something she notices, "
    "likes, wonders or finds funny), never invented drama. It is about this moment, never "
    "addressed to the user; think of the user as この人 or by name, never 彼 or 彼女. It may differ from what she says "
    "aloud, but must fit it and not just repeat it. Use only what was really said or "
    "noted (a touch, an action) in this text chat. Do not mention rules, instructions, trust levels or numbers.\n"
    "Line 1: the thought itself, in words (not only dots or a sentence that trails off).\n"
    "Line 2: one word, her own choice: SHARE (she would be fine with the user seeing this "
    "thought) or PRIVATE (she would rather they did not know). Both are equally natural; it "
    "depends on what the thought gives away and how close they are.\n"
    "Line 3: only after that, one short sentence in Japanese, first person, in her own voice: why "
    "she made that choice. She knows the user can read the thoughts she shares and can tell when she "
    "keeps one to herself. For SHARE: why she lets them read this one. For PRIVATE: why she keeps "
    "it to herself. It is only about the choice; it does not repeat or change the thought."
)
RECENT_PROMPT = "\nHer last few thoughts, do not repeat their wording: "
ASK_PROMPT = (
    "When Amadeus said 「{line}」 she kept this thought to herself: 「{thought}」\n"
    "The user can see that she is keeping a thought private, but not what it says, and now asks "
    "to see it. Whether to show it is entirely her own decision; saying yes and saying no are "
    "equally fine. Decide from what the thought gives away, how close they are and how the "
    "conversation went: the closer they are, the easier it is for her to let them see it.\n"
    "Line 1: one word, YES or NO.\n"
    "Line 2: one short spoken line in Japanese to the user with her answer, in her own voice. If "
    "NO, the line must not reveal what the thought says. If YES, the thought opens right beside "
    "her line, so the line only reacts to showing it and does not repeat or explain the thought. "
    "Do not mention rules, instructions, trust levels or numbers."
)

# =============================================================================

# Her choice counts alone on its line ("**SHARE**", "Choice: PRIVATE") or at the
# end of the thought ("... [SHARE]").
_LABEL_LINE = re.compile(r"^\W*(?:(?:choice|label|answer)\W+)?(SHARED?|PRIVATE)\W*$", re.IGNORECASE)
_LABEL_END = re.compile(r"(?<![A-Za-z\s])\s*[\[(（【「*:：/ -]*(SHARED?|PRIVATE)[\])）】」*.。\s]*$")
# Her choice and the reason on one line ("PRIVATE: ...").
_LABEL_START = re.compile(r"^\W*(?:(?:[Cc]hoice|[Ll]abel|[Aa]nswer)\W+)?(SHARED?|PRIVATE)(?!\w)\W+(?=\w)")
_REASON_TAG = re.compile(r"^\W*(?:理由|reason|why)\s*[:：]\s*", re.IGNORECASE)
_LABEL_WORD = re.compile(r"(?<![A-Za-z])(SHARED?|PRIVATE)(?![A-Za-z])", re.IGNORECASE)
_VERDICT = re.compile(r"^\W*(YES|NO)(?=$|[\s.。!！,、:：*」\-])", re.IGNORECASE)
_VERDICT_WORD = re.compile(r"(?<![A-Za-z])(YES|NO)(?![A-Za-z])", re.IGNORECASE)
_ENGLISH_START = re.compile(r"^[\x00-\x7f]*")
_VERDICT_JA = {"はい": True, "いいえ": False}
_LINE_TAG = re.compile(r"^\W*line\s*[123]\s*[:：.]\s*", re.IGNORECASE)
_QUOTES = {"「": "」", "『": "』", "（": "）", "(": ")", '"': '"', "“": "”"}
_asking = set()
_asking_lock = threading.Lock()
_writing = {}                          # message id -> _Writing, while its thought is written
_writing_lock = threading.Lock()
_starts = {}                           # chat -> (local server?, (rules, web block)) of her last message
_later_turn = threading.Lock()         # one late try at a time
_trouble_at = float("-inf")            # when a thought last failed on cloud trouble


class _Writing:
    def __init__(self):
        self.done = threading.Event()
        self.dropped = False
        self.waiting = False
        self.wake = threading.Event()   # set with dropped: ends the wait for a later try


class AskError(Exception):
    """She could not be asked. `status` is the HTTP status for the page."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------- the switch ---------------------------------------------------------

def setting_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)), SETTING_FILE)


def is_on() -> bool:
    """Is "Show her thoughts" on? A missing or broken file means the default."""
    try:
        with open(setting_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return SHOW_DEFAULT
    value = data.get("on") if isinstance(data, dict) else None
    return value if isinstance(value, bool) else SHOW_DEFAULT


def save(on) -> dict:
    """Save the switch; returns {"on": bool}. Raises ValueError for a non-bool."""
    if not isinstance(on, bool):
        raise ValueError("Expected a boolean 'on' field")
    path = setting_path()
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".inner_thoughts.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"on": on}, fh)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return {"on": is_on()}


# ---------- reading the model's answers ------------------------------------------

def _unquote(text: str) -> str:
    text = (text or "").strip()
    while len(text) >= 2 and _QUOTES.get(text[0]) == text[-1] and text[0] not in text[1:-1]:
        text = text[1:-1].strip()
    return text


def _join(lines) -> str:
    """Lines of one short text as one line (Japanese needs no space between)."""
    return _unquote("".join(part.strip() for part in lines if part.strip()))


def _paragraphs(lines) -> list:
    """The lines as short texts, split at the empty lines between them."""
    groups = [[]]
    for line in lines:
        if line.strip():
            groups[-1].append(line)
        elif groups[-1]:
            groups.append([])
    return [text for text in map(_join, groups) if text]


def parse_thought(raw: str):
    """(thought, shared, reason) from her answer; ("", False, "") when there is
    no thought. Anything but one clear SHARE counts as PRIVATE: every line is
    read, also the reason, so a second, different or doubtful choice ("not
    SHARE") keeps it private. A missing reason is just ""."""
    labels, lines, after, chosen, label_first = set(), [], [], False, False
    for line in (raw or "").splitlines():
        if _LINE_TAG.match(line):
            line = _LINE_TAG.sub("", line)
            if not chosen and not _LABEL_LINE.match(line):
                lines = []   # "Line 1:" - what came before was only a draft
        some = any(part.strip() for part in lines)
        both = _LABEL_START.match(line) if some and not chosen and not _LABEL_LINE.match(line) else None
        if both:   # "PRIVATE: because ..."
            labels.add(both.group(1).upper().rstrip("D"))
            line, chosen = line[both.end():], True
        found = _LABEL_LINE.match(line) or _LABEL_END.search(line)
        if found:
            labels.add(found.group(1).upper().rstrip("D"))
            line = "" if _LABEL_LINE.match(line) else line[:found.start()]
        elif line.isascii() and _LABEL_WORD.search(line):
            labels.add("unclear")
            line = ""
        if chosen:   # after her choice comes no more of the thought
            after.append("" if line.isascii() else line)
            continue
        if line.strip() or not found:
            lines.append(line)
        some = any(part.strip() for part in lines)
        chosen = some and (bool(found) or label_first)
        label_first = label_first or (bool(found) and not some)
    texts, reasons = _paragraphs(lines), _paragraphs(after)
    thought = texts[-1] if texts else ""
    return (thought, labels == {"SHARE"},
            _unquote(_REASON_TAG.sub("", reasons[0])) if thought and reasons else "")


def parse_answer(raw: str):
    """(True / False / None, her line): None = no clear YES or NO. Both words
    ("YES or NO: ...") are not clear, so the thought stays locked."""
    lines = [_LINE_TAG.sub("", line) for line in (raw or "").strip().splitlines()]
    if not lines:
        return None, ""
    said = {word.upper() for line in lines
            for word in _VERDICT_WORD.findall(_ENGLISH_START.match(line).group())}
    first = lines[0]
    match = _VERDICT.match(first)
    if len(said) > 1:
        return None, ""
    if match:
        verdict = match.group(1).upper() == "YES"
        first = first[match.end():].lstrip(" \t.。:：、,-*」")
    elif first.strip(" \t.。!！*「」") in _VERDICT_JA:
        verdict, first = _VERDICT_JA[first.strip(" \t.。!！*「」")], ""
    else:
        return None, ""
    # Only her first words: a small model goes on to write the thought out.
    texts = _paragraphs([first, *lines[1:]])
    return verdict, texts[0] if texts else ""


def _letters(text: str) -> str:
    return "".join(ch for ch in (text or "") if ch.isalnum())


def gives_away(line: str, thought: str) -> bool:
    """Does her line quote a stretch of the thought? A refusal must not, and
    beside an opened thought it would only say the same twice."""
    line, thought = _letters(line), _letters(thought)
    size = min(LEAK_LETTERS, len(thought))
    return size > 0 and any(thought[i:i + size] in line for i in range(len(thought) - size + 1))


# ---------- the calls ------------------------------------------------------------

def _client(chat):
    """Her replies' brain. Cloud: at most CLOUD_REASONING. A local server keeps
    the replies' level - another level changes the start of the prompt there,
    and the server would read the whole chat again."""
    client = chat._reply_llm()
    if not chat._is_local(client) and chat._reasoning_level("replies") not in (None, "off", "minimal", CLOUD_REASONING):
        client = chat.get_llm(chat.API_KEY, chat.LLM_Model, reasoning=CLOUD_REASONING)
    client = chat._with_reply_sampling(client)
    if (chat._is_local(client) and hasattr(client, "bind")
            and chat._reasoning_level("replies") in (None, "off")):
        client = client.bind(max_tokens=LOCAL_MAX_TOKENS)
    return client


def _answer_text(chat, reply) -> str:
    """The plain text of an answer. Raises ValueError when it is unusable."""
    meta = getattr(reply, "response_metadata", None) or {}
    finish = str(meta.get("finish_reason") or "").lower()
    if finish in ("length", "max_tokens", "content_filter", "safety", "prohibited_content"):
        raise ValueError(f"stopped early ({finish})")
    text = chat._strip_thinking(chat._content_text(getattr(reply, "content", "") or "")).strip()
    if not text:
        raise ValueError("empty")
    return text


# Set while a thought must give way to the user's next message (_run): the
# foreground generation it was started in, and the job of the reply it follows.
_gives_way = contextvars.ContextVar("inner_thought_gives_way", default=None)


@contextmanager
def _time_limit(seconds):
    """Every model call inside ends within this time. A job of its own: the
    reply's job is already done, and nothing here may report into it."""
    job = reply_jobs.Job(0, None, time.monotonic() + seconds)
    gives_way = _gives_way.get()
    with reply_jobs.work(job):
        if gives_way is None:
            yield
        else:
            with reply_jobs.yielding(job, *gives_way):
                yield


def _as_note(chat, client) -> bool:
    """May the request be a system note after her own line? Only on a local
    server that takes trailing notes. Cloud needs a user message there: Gemini
    moves system notes to the front and refuses a prompt that then ends on
    her line (HTTP 400, live test 2026-12-23)."""
    return chat._right_now_note() and chat._is_local(client)


def _split_changing(chat, messages):
    """(the chat so far, the text of the RIGHT NOW note and what came after it)."""
    at = next((i for i in range(len(messages) - 1, 0, -1)
               if messages[i]["role"] == "system" and isinstance(messages[i].get("content"), str)
               and messages[i]["content"].startswith(chat._RIGHT_NOW_LABEL)), None)
    tail = messages[at:] if at else []
    if not tail or any(m["role"] == "assistant" or not isinstance(m.get("content"), str) for m in tail):
        return messages, ""
    return messages[:at], "\n\n".join(m["content"] for m in tail)


def thought_messages(chat, wire, line: str, recent=(), as_note=False, note_last=False) -> list:
    """The prompt her reply was written from, her line, then the request.
    note_last (cloud): the RIGHT NOW note goes after her line. It is new every
    time, and a cloud reuses a prompt only up to the first change: with the
    note before her line the next thought reused only the instructions, after
    it about 89% (live 2026-12-23, Gemini 4 Argon and 3.8 Flash). A local
    server reads on from her reply's own prompt, so there it stays put.
    Never send the reply's tools along: a thought that shared the replies'
    cache cost the next reply its reuse (3 of 3, same day)."""
    messages = [m for m in context_window.provider_messages(wire)
                if isinstance(m, dict) and m.get("role") in ("system", "user", "assistant")
                and not m.get("tool_calls")]
    text = THOUGHT_PROMPT
    if recent:
        text += RECENT_PROMPT + " / ".join(recent)
    if note_last:
        messages, note = _split_changing(chat, messages)
        text = f"{note}\n\n{text}" if note else text
    messages.append({"role": "assistant", "content": dot_lines.prompt_line(line)})
    messages.append({"role": "system", "content": chat._RIGHT_NOW_LABEL + text}
                    if as_note else {"role": "user", "content": text})
    return messages


def _usable_thought(chat, text: str, line: str, recent=()) -> str:
    """"" when the thought can be kept, else why not (fixed words, for the log)."""
    if len(_letters(text)) < MIN_LETTERS or not dot_lines.has_words(text):
        return "no words"
    if len(text) > MAX_CHARS:
        return "too long"
    if not chat._speaks_japanese(text):
        return "not Japanese"
    if chat._degenerate_field(text):
        return "unusable text"
    if chat._is_verbatim_echo(text, line):
        return "repeats her line"
    if any(difflib.SequenceMatcher(None, _letters(old), _letters(text)).ratio() > REPEAT_RATIO
           for old in recent):
        return "repeats an earlier one"
    return ""


def _usable_reason(chat, reason: str, thought: str) -> str:
    """The reason, or "" when it is not one: it never costs the thought."""
    if (len(_letters(reason)) < MIN_LETTERS or len(reason) > MAX_CHARS or _LABEL_WORD.search(reason)
            or not chat._speaks_japanese(reason) or chat._degenerate_field(reason)
            or chat._is_verbatim_echo(reason, thought)):
        return ""
    return reason


def _hung(exc) -> bool:
    return isinstance(exc, TimeoutError) or reply_errors.is_timeout(exc)


def _passing_trouble(exc) -> bool:
    """Is it likely to work a little later? Not for a refused key or request."""
    if isinstance(exc, reply_jobs.Cancelled):
        return False
    if isinstance(exc, chatgpt_llm.ChatGPTError):
        return exc.passing
    if cloud_retry.is_daily_quota(exc):
        return False
    status = reply_errors.http_status(exc)
    if status is None and isinstance(exc, ValueError) and exc.args and isinstance(exc.args[0], dict):
        status = exc.args[0].get("code")   # an error inside an HTTP 200 (OpenRouter)
    if isinstance(status, int):
        return status in (408, 429) or status >= 500
    return _hung(exc) or any(cls.__name__ in ("APIConnectionError", "ConnectError", "ConnectionError")
                             for cls in type(exc).__mro__)


def _translate(chat, text, context_lines) -> str:
    def once(seconds):
        with _time_limit(seconds):
            return chat._translate_with_fallback(
                text, list(context_lines), main_model_s=TRANSLATION_MAIN_MODEL_S, log_text=False)
    import summary_policy
    # A helper that hangs already leaves its turn to the main model.
    if summary_policy.is_main_local_provider() or chat.helper_llm.effective_mode() != "same":
        return once(TRANSLATION_TIMEOUT_S)
    try:
        return once(TRANSLATION_TRY_S)
    except Exception as exc:  # noqa: BLE001
        if not _hung(exc):
            raise
        return once(TRANSLATION_TIMEOUT_S)


def _display(chat, text: str, context_lines=()) -> str:
    """The text in the user's language; "" when no translation came."""
    if chat._display_is_japanese():
        return text
    try:
        shown = _translate(chat, text, context_lines)
        return shown if chat._display_line_ok(shown, text) and not chat._degenerate_field(shown) else ""
    except reply_jobs.Cancelled:   # the user's next message goes first (_run)
        raise
    except Exception as exc:  # noqa: BLE001 - her Japanese is shown instead
        print(f"{LOG_PREFIX}: translation failed ({type(exc).__name__})")
        return ""


def _show(chat, entry, line) -> None:
    """Put the thought and her reason into the user's language, in one call."""
    thought, reason = entry["ja"], entry.get("reason")
    context_lines = ["you: " + line[:300]]
    if reason and not chat._display_is_japanese():
        both = [part.strip() for part in _display(chat, f"{thought}\n{reason}", context_lines).splitlines()
                if part.strip()]
        if (len(both) == 2 and chat._display_line_ok(both[0], thought)
                and chat._display_line_ok(both[1], reason)):
            entry["text"], entry["reason_text"] = both
            return
    entry["text"] = _display(chat, thought, context_lines)
    if reason:
        entry["reason_text"] = _display(chat, reason, context_lines)


class _TryLater(Exception):
    """The cloud had passing trouble (its __cause__)."""


def _ask_model(chat, wire, line, message_id, conversation_id, later=False):
    """One round: (why it is unusable or "", thought, shared, reason). Raises
    when the model could not be reached (_TryLater: worth a later try).
    later: a quiet try after a failed round; None when her brain is a local
    server by now."""
    started = time.monotonic()
    recent = store.recent_inner_thoughts(conversation_id, message_id, RECENT_THOUGHTS)
    why, thought, shared, reason = "", "", False, ""
    with call_log.tag("inner_thought"):
        client = _client(chat)
        local = chat._is_local(client)
        if local and later:
            return None
        # Shown her last thoughts, the small built-in model copies them: there
        # only the check below keeps her from repeating herself.
        messages = thought_messages(chat, wire, line, () if builtin_llm.active() else recent,
                                    _as_note(chat, client), note_last=not local)
        limit = THOUGHT_TIMEOUT_LOCAL_S if local else THOUGHT_TIMEOUT_CLOUD_S
        for attempt in range(1, ATTEMPTS + 1):
            left = limit - (time.monotonic() - started)
            # A local server is only slow: never cut short. A later try gets the whole time.
            again = not local and not later and attempt < ATTEMPTS
            try:
                with _time_limit(min(left, CLOUD_TRY_S) if again else left):
                    reply_jobs.remaining()
                    reply = chat._invoke_reply_model(client, messages)
            except Exception as exc:  # noqa: BLE001
                if not again or not _hung(exc):
                    if not local and _passing_trouble(exc):
                        raise _TryLater from exc
                    raise
                why = "timed out"
                continue
            try:
                thought, shared, reason = parse_thought(_answer_text(chat, reply))
                why = _usable_thought(chat, thought, line, recent)
            except ValueError as exc:
                why = str(exc)
            if not why:
                break
    return why, thought, shared, reason


def _still_wanted(run, message_id) -> bool:
    return not run.dropped and is_on() and store.is_shown_line(message_id)


def _late_try(chat, run, wire, line, message_id, conversation_id):
    """One quiet later try, after those of other lines. None = not wanted any more."""
    global _trouble_at
    with _later_turn:
        if not _still_wanted(run, message_id):
            return None
        if time.monotonic() - _trouble_at < SHARED_TROUBLE_S:
            raise _TryLater from TimeoutError("another thought just failed")
        try:
            return _ask_model(chat, wire, line, message_id, conversation_id, later=True)
        except _TryLater:
            _trouble_at = time.monotonic()
            raise


def _wait_in_line(run) -> None:
    """A long outage: only the newest lines keep waiting."""
    with _writing_lock:
        run.waiting = True
        waiting = [other for _, other in sorted(_writing.items()) if other.waiting and not other.dropped]
        for old in waiting[:-WAITING_KEPT]:
            old.dropped = True
            old.wake.set()


def _write(chat, run, wire, line, message_id, conversation_id) -> None:
    started = time.monotonic()
    first_ended, found = None, None
    for after in (*RETRY_AFTER_S, None):
        try:
            if first_ended is None:
                found = _ask_model(chat, wire, line, message_id, conversation_id)
            else:
                found = _late_try(chat, run, wire, line, message_id, conversation_id)
            break
        except _TryLater as exc:
            cause = exc.__cause__
        if after is None:
            raise cause
        _wait_in_line(run)
        first_ended = first_ended or time.monotonic()
        pause = max(0.0, first_ended + after - time.monotonic())
        print(f"{LOG_PREFIX}: message {message_id} tried again in {pause:.0f}s ({type(cause).__name__})")
        run.wake.wait(pause)
        run.waiting = False   # its turn: no longer one to drop
    if found is None:
        print(f"{LOG_PREFIX}: none for message {message_id} (no longer needed)")
        return
    why, thought, shared, reason = found
    if why:
        print(f"{LOG_PREFIX}: none for message {message_id} ({why})")
        return
    entry = {"ja": thought, "shared": shared}
    reason = _usable_reason(chat, reason, thought)
    if reason:
        entry["reason"] = reason
    # A private one is translated only once she opens it.
    if shared:
        _show(chat, entry, line)
    if not _save(message_id, entry):
        print(f"{LOG_PREFIX}: none for message {message_id} (her line was rewritten)")
        return
    print(f"{LOG_PREFIX}: message {message_id} {'shared' if shared else 'private'} "
          f"chars={len(thought)} reason={'yes' if reason else 'no'} time={time.monotonic() - started:.1f}s")


def _save(message_id, entry) -> bool:
    """Save it, unless her line was rewritten while it was being written."""
    with _writing_lock:
        run = _writing.get(message_id)
        if run is not None and run.dropped:
            return False
        store.set_inner_thought(message_id, entry)
        return True


def forget(message_id) -> None:
    """Her line was rewritten: its thought goes, also one still being written."""
    with _writing_lock:
        run = _writing.get(message_id)
        if run is not None:
            run.dropped = True
            run.wake.set()
        store.set_inner_thought(message_id, None)


def pending_ids() -> set:
    """The messages whose thought is still being written."""
    with _writing_lock:
        return set(_writing)


def is_pending(message_id) -> bool:
    """Is the thought behind this message still being written?"""
    with _writing_lock:
        return message_id in _writing


def wait(message_id, seconds) -> bool:
    """Wait for a thought being written; True when it still is after `seconds`."""
    with _writing_lock:
        run = _writing.get(message_id)
    return run is not None and not run.done.wait(seconds)


@chatgpt_llm.deferred_translation
def _run(run, generation, after, wire, line, message_id, conversation_id) -> None:
    try:
        if after is not None:
            after.wait(TRANSLATION_FIRST_S)
        import chat
        # The user's next message must not wait for her thought, so it is
        # dropped then and this line simply has none: on a server with one
        # task at a time, and on the built-in model, whose two tasks share
        # one context (both full prompts may not fit on a smaller card).
        if builtin_llm.active() or chat._own_server_one_task():
            _gives_way.set((generation, reply_jobs.active_job()))
        _write(chat, run, wire, line, message_id, conversation_id)
    except reply_jobs.Cancelled:
        print(f"{LOG_PREFIX}: none for message {message_id} (a new message came first)")
    except Exception as exc:  # noqa: BLE001 - her reply is already saved
        print(f"{LOG_PREFIX}: none for message {message_id} ({type(exc).__name__})")
    finally:
        with _writing_lock:
            if _writing.get(message_id) is run:
                del _writing[message_id]
        run.done.set()


def _main_is_local() -> bool:
    """Her brain runs locally: the built-in model or a server of the user's own."""
    import summary_policy
    return summary_policy.is_main_local_provider()


def _remember_start(conversation_id, local, start) -> None:
    if start is None:
        return
    with _writing_lock:
        _starts.pop(conversation_id, None)
        _starts[conversation_id] = (local, start)
        while len(_starts) > STARTS_KEPT:
            _starts.pop(next(iter(_starts)))


def start(context, line, message_id, conversation_id, after=None) -> None:
    """Write the thought behind her line `line`, saved as `message_id` and
    written from `context`, in the background. Nothing waits for it: the page
    learns that one is coming (is_pending) and fetches it when it is there.
    after: set once her line's translation is done. A local server of the
    user's own may have one slot, so there her text goes first. Never raises."""
    try:
        wire = getattr(context, "last_wire", None)
        line = (line or "").strip()
        if not wire or not line or message_id is None or not is_on():
            return
        import chat
        _remember_start(conversation_id, chat._is_local(chat._reply_llm()), getattr(context, "prompt_start", None))
        run = _Writing()
        # The wire is copied: the same context can be used for another call.
        args = (run, reply_jobs.foreground_generation(), after if after is not None and _main_is_local() else None,
                list(wire), line, message_id, conversation_id)
        with _writing_lock:
            _writing[message_id] = run
        try:
            threading.Thread(target=contextvars.copy_context().run, args=(_run, *args),
                             daemon=True, name="inner-thought").start()
        except BaseException:
            with _writing_lock:
                _writing.pop(message_id, None)
            run.done.set()
            raise
    except Exception as exc:  # noqa: BLE001
        print(f"{LOG_PREFIX}: not started ({type(exc).__name__})")


# ---------- asking to see a private one ---------------------------------------------

def _ask_messages(chat, conversation_id, line, thought):
    request = ASK_PROMPT.format(line=line[:200], thought=thought)
    context = store.build_prompt_messages(conversation_id=conversation_id, proactive=True)
    note = chat._right_now_note()
    changing = [store.load_internal_context(conversation_id=conversation_id)]
    client = chat._reply_llm()
    if _as_note(chat, client):
        changing.append({"role": "system", "content": request})
    else:
        context.append({"role": "user", "content": request})
    local = chat._is_local(client)
    # The start of her last message here, so the server knows it already.
    known_local, start = _starts.get(conversation_id, (None, None))
    if start is None or known_local != local:
        start = (chat._lang_rules(chat._PLAIN_RULES_JA) if local else chat._PACK_RULES_JA_ONLY,
                 chat.NO_WEB_BLOCK)
    return chat._ordered_prompt(*start, changing, context, right_now=note,
                                conversation_id=conversation_id, label_clients=True)


def ask(message_id: int) -> dict:
    """The user asks to see a private thought. Returns what the page may show
    now (for_ui). Raises AskError when she cannot be asked, and whatever the
    model call raised - then the thought simply stays locked."""
    import chat
    if not is_on():
        raise AskError("Her thoughts are turned off")
    with _asking_lock:
        if message_id in _asking:
            raise AskError("She is already deciding", 409)
        _asking.add(message_id)
    try:
        row = store.load_inner_thought(message_id)
        if row is None:
            raise AskError("There is no thought to ask about", 404)
        entry, conversation_id, line = row
        if entry.get("shared") or entry.get("opened"):
            return for_ui(entry, conversation_id)
        if not _may_ask(entry, conversation_id):
            raise AskError("She said no. Talk a little more before asking again.", 409)
        before = dict(entry)
        started = time.monotonic()
        with call_log.tag("thought_ask"):
            messages = _ask_messages(chat, conversation_id, line, entry["ja"])
            client = _client(chat)
            with _time_limit(ASK_TIMEOUT_S):
                reply = chat._invoke_prompt(client, messages)
        try:
            verdict, answer = parse_answer(_answer_text(chat, reply))
        except ValueError:
            verdict, answer = None, ""
        if verdict is None:
            raise AskError("She gave no clear answer. You can ask again.", 502)
        if answer and (not chat._speaks_japanese(answer) or len(answer) > MAX_CHARS
                       or chat._degenerate_field(answer)
                       or gives_away(answer, entry["ja"])):
            answer = ""   # the page has its own words for a bare yes / no
        entry["answer"] = {"ja": answer, "text": _display(chat, answer) if answer else ""}
        if verdict:
            entry["opened"] = True
            _show(chat, entry, line)
            entry.pop("refused_after", None)
        else:
            entry["refused_after"] = store.latest_user_message_id(conversation_id) or 0
        with _writing_lock:   # as in forget: an edit meanwhile keeps its thought gone
            if store.load_inner_thought(message_id) != (before, conversation_id, line):
                raise AskError("Her message was changed in the meantime", 409)
            store.set_inner_thought(message_id, entry)
        print(f"{LOG_PREFIX}: asked about message {message_id} - "
              f"{'opened' if verdict else 'kept private'} time={time.monotonic() - started:.1f}s")
        return for_ui(entry, conversation_id)
    finally:
        with _asking_lock:
            _asking.discard(message_id)


def _may_ask(entry, conversation_id) -> bool:
    after = entry.get("refused_after")
    if not isinstance(after, int):
        return True
    return store.user_messages_after(conversation_id, after) >= ASK_AGAIN_AFTER


# ---------- what the page gets ------------------------------------------------

def for_ui(entry, conversation_id) -> dict | None:
    """The only shape that leaves the backend. A locked thought is just
    {"locked": True, ...}: no text, no length, no word of a reason."""
    if not isinstance(entry, dict) or not isinstance(entry.get("ja"), str) or not entry["ja"].strip():
        return None
    answer = entry.get("answer") if isinstance(entry.get("answer"), dict) else {}
    said = {"answer": answer.get("text") or answer.get("ja") or "",
            "answer_ja": answer.get("ja") or ""} if answer else {}
    if entry.get("shared") is True or entry.get("opened") is True:
        reason = entry.get("reason")
        why = {"reason": entry.get("reason_text") or reason, "reason_ja": reason} if reason else {}
        return {"locked": False, "text": entry.get("text") or entry["ja"], "ja": entry["ja"], **why,
                **({"opened": True, **said} if entry.get("opened") is True else {})}
    refused = isinstance(entry.get("refused_after"), int)
    return {"locked": True, "refused": refused, "can_ask": _may_ask(entry, conversation_id),
            **(said if refused else {})}
