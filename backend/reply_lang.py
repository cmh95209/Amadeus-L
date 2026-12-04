"""Her translation line in the reader's language on the FIRST cloud call.

Cloud models fill the reply form (AmadeusPack): her Japanese line plus the
translation line, a field still named `assistant_reply_ENG` (historic). For a
reader of another language the rules already ask for that language, but the
form itself said "English", and greetings and touches END on an English line
the app writes (the arrival line, the touch note). Gemini then wrote English
there (tester 2026-12-04, Vertex, Simplified Chinese: every greeting needed a
repair call, every touch failed), while typed replies - ending on the user's
own Chinese message - came back right.

This module, for readers of any language but English and Japanese:
  - pack_schema(base): the same form (same tool name, same field names) whose
    descriptions name the reader's language;
  - tail_line(): one short reminder that callers put INSIDE text already at
    the end of the prompt (the RIGHT NOW note, the greeting's arrival line, a
    rewrite's internal note) - never as an extra message: an extra user turn
    would become "the user's question" in the web search loop.
English and Japanese readers get nothing new: byte-identical prompts, same
prompt cache. Local models never see the form, so they never call this.
The wrong-language repair (chat._ensure_english) stays as the safety net.
"""
from __future__ import annotations

from pydantic import Field, create_model

import display_lang

# --- TUNABLES --------------------------------------------------------------
# The reminder at the end of cloud reply prompts (False = form text only).
TAIL_REMINDER = True
TAIL_TEMPLATE = "(Write assistant_reply_ENG in {name}{hint}, not English.)"
JPS_DESCRIPTION = (
    "PRIMARY response: Amadeus's dialogue written natively in Japanese, as she would actually speak it. "
    "Must be plain spoken Japanese ONLY, for TTS - do NOT append the {name} translation or any "
    "{name} or English line/sentence to it (the {name} translation belongs solely in assistant_reply_ENG). "
    " Allowed: Japanese characters, ASCII letters/digits if needed, and these punctuation marks only: 、。！？"
    " Newlines are allowed. Do NOT include: parentheses/brackets/quotes/asterisks/emojis/markdown/ellipses (…)/colons/semicolons."
    " Avoid long dashes and repeated punctuation."
)
ENG_DESCRIPTION = (
    "The {name} translation of assistant_reply_JPS{hint}, shown in the UI for the user to read. "
    "The user reads {name}: write this field in {name}, not English."
)
# ---------------------------------------------------------------------------

_SCHEMAS: dict = {}


def _needs_help(code: str) -> bool:
    return code not in ("en", "ja")


def script_hint(code: str = None) -> str:
    """", written in Hindi's own script" for a language with its own letters
    (a small model once wrote Hindi in Latin letters); "" otherwise."""
    code = code or display_lang.get()
    if code in display_lang.SCRIPTS:
        return f", written in {display_lang.english_name(code)}'s own script"
    return ""


def pack_schema(base):
    """The reply form for the current reader: `base` itself (AmadeusPack) for
    English and Japanese readers; otherwise a subclass with the same tool name
    and fields whose descriptions name the language (cached per language)."""
    code = display_lang.get()
    if not _needs_help(code):
        return base
    key = (id(base), code)
    if key not in _SCHEMAS:
        name, hint = display_lang.english_name(code), script_hint(code)
        _SCHEMAS[key] = create_model(
            base.__name__, __base__=base,
            assistant_reply_JPS=(str, Field(..., description=JPS_DESCRIPTION.format(name=name))),
            assistant_reply_ENG=(str, Field(..., description=ENG_DESCRIPTION.format(name=name, hint=hint))),
        )
    return _SCHEMAS[key]


def tail_line() -> str:
    """The reminder for the end of a cloud reply prompt ("" = none)."""
    code = display_lang.get()
    if not TAIL_REMINDER or not _needs_help(code):
        return ""
    return TAIL_TEMPLATE.format(name=display_lang.english_name(code), hint=script_hint(code))


def with_tail(text: str) -> str:
    """`text` with the reminder as its last line (unchanged when there is none)."""
    line = tail_line()
    return f"{text}\n\n{line}" if line and isinstance(text, str) else text
