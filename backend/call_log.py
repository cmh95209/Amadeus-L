"""Privacy-safe per-call LLM telemetry (one compact log line per model call).

Records ONLY fixed job tags, provider family names, numeric token counts,
thinking effort, duration, and whether a cloud request was re-sent. Never
prints or stores prompts, replies, user text, or API keys.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Optional
from urllib.parse import urlsplit

# ============================== TUNABLES =====================================
ENABLED = True
PREFIX = "[Amadeus] LLM call"
# =============================================================================

_CURRENT_JOB: ContextVar[str] = ContextVar("amadeus_llm_job", default="other")

_SAFE_JOBS = frozenset({
    "reply",
    "inner_thought",
    "thought_ask",
    "translation",
    "caption",
    "caption_now",
    "doc_summary",
    "video_watch_memory",
    "trust_feelings",
    "summary",
    "attach_reaction",
    "greeting",
    "touch_reaction",
    "voice_backfill",
    "edit_rewrite",
    "name_reading",
    "concerns_seed",
    "web_triage",
    "web_reader",
    "settings_test",
    "sidecar_extract",
    "sidecar_profile_refresh",
    "other",
})


def current_job() -> str:
    return _CURRENT_JOB.get()


@contextmanager
def tag(job: str):
    """Tag all LLM calls made inside this block (propagates across copy_context)."""
    clean = str(job or "other").strip().lower()
    if clean not in _SAFE_JOBS:
        clean = "other"
    token = _CURRENT_JOB.set(clean)
    try:
        yield
    finally:
        _CURRENT_JOB.reset(token)


def provider_name(base_url: Optional[str], *, builtin: bool = False,
                  chatgpt: bool = False, model: Optional[str] = None) -> str:
    """Short provider label from server address (never logs keys or query strings)."""
    if chatgpt:
        return "chatgpt"
    if builtin:
        return "builtin"
    url = str(base_url or "").strip()
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return "unknown"
    if "aiplatform.googleapis.com" in host:
        return "vertex"
    if "generativelanguage.googleapis.com" in host:
        return "gemini"
    if "openrouter.ai" in host:
        return "openrouter"
    if host == "api.openai.com":
        return "openai"
    if host in ("127.0.0.1", "localhost", "::1") or host.startswith("192.168.") or host.startswith("10."):
        try:
            import context_window
            props = context_window.local_server_properties(url, model or "", wait=False)
            build = (props or {}).get("build_info")
            if isinstance(build, str) and build.lower().startswith("ninfer "):
                return "ninfer"
        except Exception:
            pass
        return "local"
    return "custom"


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def extract_counts(report: Optional[dict]) -> tuple[Optional[int], Optional[int], Optional[int]]:
    """Return ``(in_tokens, reused_tokens, out_tokens)`` from a timing report."""
    if not isinstance(report, dict):
        return None, None, None
    kind = report.get("kind")
    if kind == "local":
        new = _int_or_none(report.get("new"))
        reused = _int_or_none(report.get("reused"))
        wrote = _int_or_none(report.get("wrote"))
        total_in = (new + reused) if (new is not None and reused is not None) else new
        return total_in, reused, wrote
    if kind == "cloud":
        return (
            _int_or_none(report.get("prompt")),
            _int_or_none(report.get("cached")),
            _int_or_none(report.get("wrote")),
        )
    return None, None, None


def format_line(
    *,
    job: Optional[str] = None,
    provider: str = "unknown",
    in_tokens: Optional[int] = None,
    reused_tokens: Optional[int] = None,
    out_tokens: Optional[int] = None,
    thinking: str = "off",
    elapsed_s: float = 0.0,
    resent: bool = False,
    sends: int = 1,
    error_kind: Optional[str] = None,
) -> str:
    """Format one privacy-safe, single-line LLM call summary."""
    job_clean = str(job or current_job() or "other").strip().lower()
    if job_clean not in _SAFE_JOBS:
        job_clean = "other"
    prov_clean = "".join(ch for ch in str(provider or "unknown").lower() if ch.isalnum() or ch in "-_") or "unknown"
    think_clean = "".join(ch for ch in str(thinking or "off").lower() if ch.isalnum() or ch in "-_") or "off"
    in_s = str(in_tokens) if in_tokens is not None else "-"
    reused_s = str(reused_tokens) if reused_tokens is not None else "-"
    out_s = str(out_tokens) if out_tokens is not None else "-"
    secs = max(0.0, float(elapsed_s or 0.0))
    line = (
        f"{PREFIX}: job={job_clean} provider={prov_clean} "
        f"in={in_s} reused={reused_s} out={out_s} "
        f"think={think_clean} time={secs:.2f}s resent={1 if resent else 0}"
    )
    try:
        send_n = int(sends)
    except (TypeError, ValueError):
        send_n = 1
    if send_n > 1:
        line += f" sends={send_n}"
    if error_kind:
        err_clean = "".join(ch for ch in str(error_kind) if ch.isalnum() or ch in "_-")[:40] or "Error"
        line += f" err={err_clean}"
    return line


def emit(
    *,
    job: Optional[str] = None,
    provider: str = "unknown",
    report: Optional[dict] = None,
    in_tokens: Optional[int] = None,
    reused_tokens: Optional[int] = None,
    out_tokens: Optional[int] = None,
    thinking: str = "off",
    elapsed_s: float = 0.0,
    resent: bool = False,
    sends: int = 1,
    error_kind: Optional[str] = None,
) -> Optional[str]:
    """Print one compact per-call telemetry line; never raises."""
    if not ENABLED:
        return None
    try:
        if report is not None and in_tokens is None and out_tokens is None:
            in_tokens, reused_tokens, out_tokens = extract_counts(report)
        line = format_line(
            job=job,
            provider=provider,
            in_tokens=in_tokens,
            reused_tokens=reused_tokens,
            out_tokens=out_tokens,
            thinking=thinking,
            elapsed_s=elapsed_s,
            resent=resent,
            sends=sends,
            error_kind=error_kind,
        )
        print(line, flush=True)
        return line
    except Exception:
        return None
