"""dot_lines.py: keep runs of dots out of her own old lines (2026-12-12).

Live run 4 (built-in 12B model, ~30 recent lines back in the prompt): she
copied her own "……"-heavy lines, the dots grew reply after reply and 9 of 55
replies failed or came out as "… … …". Two small guards:

  * prompt_line(text): her OLD line as it goes into the prompt - every run of
    dots (with the spaces and "。、" between them) becomes one "…", a line of
    only dots becomes one "…", and a whole line of only dots stays "…" (never
    empty). The same text always gives the same result, so the prompt start
    stays byte-identical from reply to reply (the server's prompt cache).
    What is stored and shown is not changed.
  * has_words(text): False for a reply with no real letters (only dots,
    punctuation, gasps) - such a reply is never saved. Short real replies
    ("ええ", "はい?") have letters and pass. Any language counts.
"""
import re

# --- TUNABLES ---
# Characters that count as "dots" (ellipsis, two-dot leader, ASCII dots run,
# middle dots run). A run of ASCII "." or "・" needs this many to count, so a
# decimal point or a single middle dot ("ジョン・スミス") is left alone.
ELLIPSIS_CHARS = "…‥⋯"
MIN_ASCII_DOTS = 3
# What a run of dots becomes.
ONE_DOT = "…"
# Characters that are not letters even though str.isalnum() says so: small
# kana and the long-vowel mark ("っ……", "ー……" are gasps, not words).
NOT_LETTERS = set("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮーｰ")
# A reply needs at least this many letters to be saved.
MIN_LETTERS = 1

_DOT = rf"(?:[{ELLIPSIS_CHARS}]+|\.{{{MIN_ASCII_DOTS},}}|・{{{MIN_ASCII_DOTS},}}|．{{{MIN_ASCII_DOTS},}})"
# A run of dots, with the spaces / sentence marks between further dots.
_DOT_RUN = re.compile(rf"{_DOT}(?:[ \t　。、.,]*{_DOT})*")


def letter_count(text: str) -> int:
    """Letters and digits in any script, without small kana / long-vowel marks."""
    return sum(1 for ch in (text or "") if ch.isalnum() and ch not in NOT_LETTERS)


def has_words(text: str) -> bool:
    return letter_count(text) >= MIN_LETTERS


def prompt_line(text: str) -> str:
    """Her old line for the prompt: dot runs collapsed, dot-only lines kept as
    one "…" (consecutive ones merged). Lines with no dots come back unchanged."""
    if not text or not any(ch in text for ch in ELLIPSIS_CHARS + ".・．"):
        return text
    out = []
    for line in text.split("\n"):
        line = _DOT_RUN.sub(ONE_DOT, line)
        if ONE_DOT in line and not has_words(line):
            line = ONE_DOT
            if out and out[-1] == ONE_DOT:
                continue
        out.append(line)
    result = "\n".join(out)
    return result if result.strip() else ONE_DOT
