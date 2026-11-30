"""Interpret typed actions for context, and extract dialogue for speech and memory."""

import re

from speech_text import link_spans

# --- TUNABLES ---------------------------------------------------------------
ACTION_RULE = "line"  # line | any_span | off
APPLY_TO_HISTORY = False
BRACKET_ACTION_MAX_CHARS = 24
# ---------------------------------------------------------------------------

_MARKDOWN_LINK = re.compile(r"\[[^\]\n]+\]\(\s*(?:https?://|www\.)[^\s)]+\s*\)", re.I)
_STAR_TOKEN = re.compile(r"\\[^\n]|\*+")
_BRACKETS = re.compile(r"\(([^()\n]*)\)|（([^（）\n]*)）|\[([^\[\]\n]*)\]|【([^【】\n]*)】")
_SENTENCE_END = ".!?。！？"
_LEGACY_TOUCH = re.compile(
    r"(?im)^the user (.+?)(?: \((\d+) taps over \d+ ms\))?\."
    r"(?=\s+Time since previous touch|\s*(?:\]|$))"
)
_NOTE_BRACKETS = str.maketrans("[]", "［］")
_CONTEXT_NOTES = re.compile(r"\[(?:User-described action|Touch event) - [^\]]*\]")
CONTEXT_RULE = (
    "Treat [User-described action - …] and [Touch event - …] as situational facts. "
    "Respond in spoken dialogue and keep the conversation grounded in the user's words. "
    "Do not continue or invent a scene from an action note."
)


def _links(text):
    markdown = [(m.start(), m.end()) for m in _MARKDOWN_LINK.finditer(text)]
    return sorted(markdown + [(start, end) for start, end in link_spans(text)
                              if not any(a <= start < b for a, b in markdown)])


def _spans(line):
    """Yield non-overlapping single-star spans, leaving links and bold opaque."""
    start = None
    links = iter([*_links(line), (len(line), len(line))])
    link_start, link_end = next(links)
    for token in _STAR_TOKEN.finditer(line):
        pos = token.start()
        while link_end <= pos:
            start = None
            link_start, link_end = next(links)
        if link_start <= pos or token[0].startswith("\\"):
            continue
        if token[0] != "*" or (pos and line[pos - 1] == "*"):
            start = None
        elif start is None:
            if pos + 1 < len(line) and not line[pos + 1].isspace():
                start = pos
        elif not line[pos - 1].isspace():
            yield start, token.end(), line[start + 1:pos]
            start = None
        else:
            start = pos if pos + 1 < len(line) and not line[pos + 1].isspace() else None


def _read(text, *, notes):
    if ACTION_RULE == "off" or "*" not in text:
        return text
    lines = []
    for line in text.splitlines(keepends=True):
        parts = []
        at = 0
        for start, end, words in _spans(line):
            action = ACTION_RULE == "any_span" or (
                ACTION_RULE == "line" and not line[:start].strip() and not line[end:].strip()
            )
            parts.append(line[at:start])
            if not action:
                parts.append(words)
            elif notes:
                parts.append(f"[User-described action - {words.translate(_NOTE_BRACKETS)}]")
            at = end
        parts.append(line[at:])
        # Drop the entire action-only line from a dialogue projection.
        if notes or not at or "".join(parts).strip():
            lines.append("".join(parts))
    return "".join(lines)


def applies(message_id=None, cutoff=None):
    """Unstored/current text applies immediately. Stored text uses its DB cutoff."""
    return APPLY_TO_HISTORY or message_id is None or (
        cutoff is not None and message_id > cutoff
    )


def prompt(text, message_id=None, cutoff=None):
    return _read(text, notes=True) if applies(message_id, cutoff) else text


def dialogue(text, message_id=None, cutoff=None):
    return _read(text, notes=False) if applies(message_id, cutoff) else text


def has_action(text, message_id=None, cutoff=None):
    return prompt(text, message_id, cutoff) != dialogue(text, message_id, cutoff)


def without_notes(text):
    """Use only the dialogue when interpreting search or attachment requests."""
    return _CONTEXT_NOTES.sub("", text).strip() if _CONTEXT_NOTES.search(text) else text


def touch_note(fact):
    return f"[Touch event - {fact}]"


def touch_history(text):
    """Compact the pre-migration format without retaining timing or interruptions."""
    if text.startswith("[Touch event - "):
        return text
    legacy = text.removeprefix("[Interaction event: ")
    facts = [
        f"the user {verb}" + (f" ({count} times)" if count else "") + "."
        for verb, count in _LEGACY_TOUCH.findall(legacy)
    ]
    return touch_note(" ".join(facts) or "the user touched you.")


def _bracket_action(words, *, standalone=False):
    words = words.strip()
    if standalone:
        words = words.rstrip(_SENTENCE_END)
    return ((standalone or len(words) <= BRACKET_ACTION_MAX_CHARS)
            and not any(ch.isdigit() or ch in _SENTENCE_END for ch in words))


def _bracket_words(match):
    return next(group for group in match.groups() if group is not None)


def _speech_line(line):
    links = _links(line)
    only = _BRACKETS.fullmatch(line.strip().rstrip(_SENTENCE_END).rstrip())
    if only and not links and _bracket_action(_bracket_words(only), standalone=True):
        return ""
    parts = []
    at = 0
    for start, end in [*links, (len(line), len(line))]:
        parts.append(_BRACKETS.sub(
            lambda m: " " if _bracket_action(_bracket_words(m)) else m[0], line[at:start]))
        parts.append(line[start:end])
        at = end
    return "".join(parts)


def speech_only(text):
    """Remove explicit directions before link and pronunciation rendering."""
    spoken = "".join(_speech_line(line) for line in dialogue(text).splitlines(keepends=True))
    if spoken != text and not any(ch.isalnum() for ch in spoken):
        return ""
    return spoken


def ambiguous_for_voice(text):
    """Markup in a display translation can be emphasis or invented narration."""
    return bool(text and speech_only(text) != text)
