"""Private update record for a positively identified Fresh checkout."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

import update_check

# ---- TUNABLES ----
MAX_OUTCOMES = 10000
MAX_FILE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class Record:
    based_on: str | None
    notes: dict[str, dict]


def checkout_head(root: Path):
    directory = root / ".git"
    if directory.is_file():
        pointer = directory.read_text(encoding="utf-8").strip()
        if not pointer.startswith("gitdir: "):
            raise ValueError("invalid worktree pointer")
        directory = root / pointer.removeprefix("gitdir: ")
    return directory, (directory / "HEAD").read_text(encoding="utf-8").strip()


def _parse(data):
    if not isinstance(data, dict) or not isinstance(data.get("notes"), list):
        raise ValueError
    if "based_on" in data and update_check.version_key(data["based_on"]) is None:
        raise ValueError
    notes = {}
    for item in data["notes"]:
        if not isinstance(item, dict) or ("from" in item) != ("message" in item):
            raise ValueError
        fields = ("id", "text", "from", "message") if "message" in item else ("id", "text")
        if not all(isinstance(item.get(k), str) and item[k].strip().encode("utf-8") for k in fields):
            raise ValueError
        ident = item["id"]
        if ident in notes or ident.strip() != ident or not ident.isprintable():
            raise ValueError
        notes[ident] = item
    return Record(data.get("based_on"), notes)


def load(root, warn_once):
    try:
        _, head = checkout_head(root)
    except (OSError, ValueError):
        return None
    if not re.fullmatch(r"ref: refs/heads/fresh/[^\s\\]+", head) or ".." in head or "//" in head:
        return None
    try:
        with (root / ".runtime" / "dev_highlights.json").open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError
        return _parse(json.loads(raw.decode("utf-8-sig")))
    except FileNotFoundError:
        warn_once("Fresh update record missing")
    except OSError:
        warn_once("Fresh update record unreadable")
    except (ValueError, RecursionError):
        warn_once("Fresh update record has invalid JSON, size or fields")
    return None


def render(note):
    if "message" not in note:
        return note["text"]
    return (f'{note["text"]} The developer {note["from"]} left you a message with it: '
            f'"{note["message"]}" Answer it in your own way as you would answer him, '
            'without reading it out.')


def finish(state, ident, result):
    outcomes = state.setdefault("dev_outcomes", {})
    outcomes[ident] = result
    if len(outcomes) > MAX_OUTCOMES:
        del outcomes[next(iter(outcomes))]


def sync(state, record, now, *, silent):
    """Keep absent IDs dormant across rollbacks. Messages stay in the record."""
    pending = state.setdefault("dev_pending", [])
    known = {item["dev_id"] for item in pending} | state.get("dev_outcomes", {}).keys()
    for ident, note in record.notes.items():
        if ident in known:
            continue
        if silent:
            finish(state, ident, "seeded")
            continue
        pending.append({"id": "dev:" + ident, "dev_id": ident, "kind": "upgrade",
                        "text": note["text"], "at": now.isoformat(), "urgent": False,
                        "expires": None, "scope": None,
                        # A note carrying a personal message is delivered once:
                        # her first real reply to it counts, whatever she said
                        # (MH 2026-12-13: a letter must not arrive three times).
                        **({"letter": True} if "message" in note else {})})


def visible(events, record):
    """Resolve private wording only for IDs still present in the active file."""
    for event in events:
        if "dev_id" in event:
            if record and (note := record.notes.get(event["dev_id"])):
                yield {**event, "wording": render(note)}
        elif not record or event["kind"] != "upgrade":
            yield event
