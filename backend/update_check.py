"""Release discovery and the shared launcher/Settings update state."""
from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from runtime_paths import RUNTIME_DIR

# ---- TUNABLES ----
LATEST_URL = "https://api.github.com/repos/cmh95209/Amadeus-L/releases/latest"
SOURCE_OVERRIDE = "AMADEUS_UPDATE_CHECK_URL"
TIMEOUT_SECONDS = 3
SNOOZE_DAYS = 7
MAX_RELEASE_BYTES = 2 * 1024 * 1024
INTRO_MAX_CHARS = 1300
INTRO_LABEL_MAX_CHARS = 60
STATE_NAME = "update_state.json"
REQUEST_NAME = "update.request"
UPDATE_RESUME_NAME = "update_resume.txt"
UPDATE_DOWNLOAD_FAILED_NAME = "update_download_failed"

_SEMVER = re.compile(
    r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)([a-z])?"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
_INTRO_OVERRIDE = re.compile(r"<!--\s*app-intro\s*-->(.*?)<!--\s*/app-intro\s*-->", re.S)
_INTRO_STOP = re.compile(r"(?:#{1,2}(?:\s|$)|---$|<details(?=[\s>]|$))", re.I)
_HTML_LINE = re.compile(r"(?:<!--|</?[a-z][\w:-]*(?=[\s>]|/>))", re.I)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_BLANK_LINE = re.compile(r"\n[ \t]*\n+")
_BOLD_LINE = re.compile(r"(?P<mark>\*\*|__)(?P<text>(?:(?!(?P=mark)).)+)(?P=mark)[:：]?")
_MARKDOWN_DEST = r"(?:\((?:\\.|[^()\\\r\n]|\((?:\\.|[^()\\\r\n])*\))*\)|\[[^\]\r\n]*\])"
_MARKDOWN_IMAGE = rf"!\[(?:\\.|[^\]\\\r\n])*\]{_MARKDOWN_DEST}?"
_RELEASE_MEDIA = re.compile(rf"\[{_MARKDOWN_IMAGE}\]{_MARKDOWN_DEST}?|{_MARKDOWN_IMAGE}")


def _intro_label(line: str) -> bool:
    bold = _BOLD_LINE.fullmatch(line)
    if not bold:
        return False
    text = bold["text"].strip()
    # A short bold heading can omit the colon. Bold prose can be a paragraph.
    return (line.endswith((":", "：")) or text.endswith((":", "："))
            or (len(text) <= INTRO_LABEL_MAX_CHARS and not text.endswith(tuple(".!?…。！？"))))


def release_intro(body: str) -> str:
    """Extract a short Markdown introduction from a GitHub release body."""
    override = _INTRO_OVERRIDE.search(body)
    text = _HTML_COMMENT.sub("", override[1] if override else body)
    lines = []
    for raw_line in text.splitlines():
        line = _RELEASE_MEDIA.sub("", raw_line).rstrip()
        if not override and _INTRO_STOP.match(raw_line.strip()):
            break
        if not _HTML_LINE.match(line.lstrip()) and (line or not raw_line.strip()):
            lines.append(line)

    paragraphs = _BLANK_LINE.split("\n".join(lines).strip())
    if not override and paragraphs[0]:
        first = paragraphs[0].splitlines()
        if not _intro_label(first[0]) and all(_BOLD_LINE.fullmatch(line) for line in first):
            paragraphs.pop(0)

    blocks = []
    size = 0
    for paragraph in paragraphs:
        lines = paragraph.splitlines()
        if not override:
            stop = next((i for i, line in enumerate(lines) if _intro_label(line.strip())), None)
            if stop is not None:
                paragraph = "\n".join(lines[:stop])
        else:
            stop = None
        if paragraph:
            size += len(paragraph) + (2 if blocks else 0)
            if size > INTRO_MAX_CHARS:
                if not blocks:
                    prefix = paragraph[:INTRO_MAX_CHARS - 1]
                    if prefix and not paragraph[len(prefix)].isspace() and not prefix[-1].isspace():
                        prefix = prefix.rsplit(maxsplit=1)[0]
                    return prefix.rstrip() + "…"
                break
            blocks.append(paragraph)
        if stop is not None:
            break
    return "\n\n".join(blocks)


def version_key(tag: str) -> tuple | None:
    match = _SEMVER.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        return None
    major, minor, patch, letter, pre = match.groups()
    identifiers = pre.split(".") if pre else []
    if any(part.isdigit() and part.startswith("0") and part != "0" for part in identifiers):
        return None
    # A hotfix letter sorts after its plain version (3.5.0 < 3.5.0a < 3.5.0b < 3.5.1).
    # Numeric prerelease identifiers sort before text, and final releases sort last.
    try:
        return (int(major), int(minor), int(patch), letter or "", pre is None,
                tuple((0, int(part)) if part.isdigit() else (1, part) for part in identifiers))
    except ValueError:
        return None


def is_newer(tag: str, installed: str) -> bool:
    candidate, current = version_key(tag), version_key(installed)
    return candidate is not None and current is not None and candidate > current


def _on_main_or_packaged(root: Path) -> bool:
    # Read only HEAD, including linked worktrees. No git subprocess is needed.
    git_dir = root / ".git"
    try:
        if git_dir.is_file():
            pointer = git_dir.read_text(encoding="utf-8").strip()
            if not pointer.startswith("gitdir: "):
                return False
            git_dir = root / pointer.removeprefix("gitdir: ")
        elif not git_dir.exists():
            return True
        return (git_dir / "HEAD").read_text(encoding="utf-8").strip() == "ref: refs/heads/main"
    except (OSError, ValueError):
        return False


def _web_url(value: str) -> str | None:
    try:
        if (not isinstance(value, str) or any(ch.isspace() or not ch.isprintable() for ch in value)
                or "\\" in value):
            return None
        url = urlsplit(value)
        if url.scheme in ("http", "https") and url.hostname and url.username is None:
            return value
    except ValueError:
        pass
    return None


def _release_source_url(value: str) -> str | None:
    if value.startswith("file:///") and value.isprintable():
        try:
            url = urlsplit(value)
            path = unquote(url.path)
            if (path.startswith("/") and not path.startswith("//") and "\\" not in path
                    and not url.query and not url.fragment
                    and path.isprintable()):
                return value
        except ValueError:
            return None
    return _web_url(value)


class _FirstImage(HTMLParser):
    src: str | None = None
    found = False

    def handle_starttag(self, tag, attrs):
        if tag == "img" and not self.found:
            self.src = dict(attrs).get("src")
            self.found = self.src is not None


def parse_release(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Invalid release")
    tag = data.get("tag_name")
    url = _web_url(data.get("html_url"))
    if version_key(tag) is None or url is None:
        raise ValueError("Invalid release tag or URL")
    name, body = data.get("name"), data.get("body")
    assets = data.get("assets")
    banner = next((
        src for asset in (assets if isinstance(assets, list) else ())
        if isinstance(asset, dict) and isinstance(asset.get("name"), str)
        and "Release-Banner" in asset["name"]
        and (src := _web_url(asset.get("browser_download_url")))
    ), None)
    body = body if isinstance(body, str) else ""
    if banner is None:
        image = _FirstImage()
        image.feed(body)
        banner = _web_url(image.src)
    return {"tag": tag, "title": name.strip() if isinstance(name, str) else "",
            "url": url, "intro": release_intro(body), "banner": banner}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_latest() -> dict:
    # urllib's socket timeout does not cover the whole request (including DNS).
    # The launcher can continue at the deadline even if a lookup is still stuck.
    result = Queue(maxsize=1)

    def get():
        try:
            url = _release_source_url(os.environ.get(SOURCE_OVERRIDE) or LATEST_URL)
            if url is None:
                raise ValueError("Invalid update source")
            request = Request(url, headers={"User-Agent": "Amadeus-update-check"})
            with build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read(MAX_RELEASE_BYTES + 1)
            if len(raw) > MAX_RELEASE_BYTES:
                raise ValueError("Release response is too large")
            result.put(parse_release(json.loads(raw)))
        except (OSError, ValueError, HTTPException):
            result.put(None)

    Thread(target=get, daemon=True).start()
    try:
        release = result.get(timeout=TIMEOUT_SECONDS)
    except Empty:
        release = None
    if release is None:
        raise OSError("Could not check for updates")
    return release


@contextmanager
def _state_lock(path: Path):
    # Separate lock file so replacing the state never replaces a held lock.
    with path.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _timestamp(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


class UpdateCheck:
    def __init__(self, runtime_dir: Path = RUNTIME_DIR):
        self.runtime_dir = runtime_dir
        self.path = runtime_dir / STATE_NAME

    def app_version(self) -> str | None:
        try:
            tag = (self.runtime_dir / "version.txt").read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return None
        return tag if version_key(tag) is not None else None

    def _update_version(self, tag: str | None) -> str | None:
        # The test-only source switch also lets a test copy on another branch check.
        if tag and (os.environ.get(SOURCE_OVERRIDE) or _on_main_or_packaged(self.runtime_dir.parent)):
            return tag
        return None

    def installed_version(self) -> str | None:
        return self._update_version(self.app_version())

    def _read(self) -> dict:
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return state if isinstance(state, dict) else {}

    def _change(self, fields: dict, *, seen: str | None = None):
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        with _state_lock(self.path):
            state = self._read()
            checked = _timestamp(state.get("checked_at"))
            attempt = _timestamp(fields.get("checked_at"))
            if checked is not None and attempt is not None and attempt < checked:
                return
            if seen is not None:
                status = self._status(state)
                if not status["unseen"] or status["release"]["tag"] != seen:
                    return
            state.update(fields)
            with tempfile.NamedTemporaryFile(dir=self.runtime_dir, encoding="utf-8",
                                             mode="w", delete=False) as file:
                pending = Path(file.name)
                try:
                    json.dump(state, file)
                    file.close()
                    os.replace(pending, self.path)
                finally:
                    pending.unlink(missing_ok=True)

    def _status(self, state: dict) -> dict:
        app_version = self.app_version()
        installed = self._update_version(app_version)
        release = state.get("release") if installed else None
        if not isinstance(release, dict) or not is_newer(release.get("tag"), installed):
            release = None
        elif "body" in release:
            # Older installs already have the full Markdown in their cache.
            release = release.copy()
            body = release.pop("body")
            if "intro" not in release:
                release["intro"] = release_intro(body) if isinstance(body, str) else ""
        seen = state.get("seen_version")
        unseen = bool(release and (version_key(seen) is None or is_newer(release["tag"], seen)))
        return {"app_version": app_version, "version": installed, "release": release, "unseen": unseen,
                "checked_at": state.get("checked_at") if installed else None,
                "check_error": bool(installed and state.get("check_error")),
                "check_at_start": state.get("check_at_start") is not False}

    def status(self) -> dict:
        return self._status(self._read())

    def check(self) -> dict:
        if self.installed_version() is None:
            return self.status()
        fields = {"checked_at": datetime.now(timezone.utc).isoformat(), "check_error": False}
        try:
            fields["release"] = fetch_latest()
        except OSError:
            fields["check_error"] = True
        self._change(fields)
        return self.status()

    def set_check_at_start(self, enabled: bool) -> dict:
        self._change({"check_at_start": enabled})
        return self.status()

    def mark_seen(self, tag: str) -> dict:
        self._change({"seen_version": tag}, seen=tag)
        return self.status()

    def snoozed(self, now: datetime | None = None) -> bool:
        until = _timestamp(self._read().get("snoozed_until"))
        return until is not None and (now or datetime.now(timezone.utc)) < until

    def snooze(self, now: datetime | None = None) -> None:
        until = (now or datetime.now(timezone.utc)) + timedelta(days=SNOOZE_DAYS)
        self._change({"snoozed_until": until.isoformat()})
