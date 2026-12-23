import contextvars
import asyncio
import functools
import hashlib
import ipaddress
import os
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from typing import ClassVar

import openai
import requests
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI
from openai import AsyncOpenAI
from pydantic import PrivateAttr

import builtin_llm
import call_log
import resend_policy
import summary_policy
import chatgpt_llm
import cloud_retry
import context_window
import local_server_caps
import local_reasoning
import gemini_cache
import thoughts
import google_tier
import memory
import reply_jobs
import timing
import vertex_priority

# =============================================================================
#  Amadeus -> YOUR local model (Unsloth Desktop)
#
#  This file is what makes Amadeus talk to your local model instead of
#  OpenRouter. You do NOT need to understand it - just keep it in place.
#
#  The address of your model server is read from the small text file
#  "llm_server.txt" that sits right next to this file (in the backend/ folder).
#  Auto mode and legacy Unsloth setups follow moving ports. Explicit
#  connections stay on their selected server even while it is unavailable.
#
# =============================================================================

_HERE = Path(__file__).resolve().parent
_SERVER_FILE = _HERE / "llm_server.txt"

# Used only if llm_server.txt does not exist and no live port is found:
DEFAULT_SERVER_URL = "http://localhost:8000/v1"

# Ports Unsloth commonly boots on.
CANDIDATE_PORTS = (8888, 8000)


def _port_alive(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _configured_server_url() -> str:
    """The server the user set (or her built-in one), WITHOUT probing ports -
    enough to tell a cloud service from a local one, and instant."""
    if chatgpt_llm.active():
        return chatgpt_llm.chatgpt_auth.RESOURCE
    if builtin_llm.active():
        return builtin_llm.server_url()
    try:
        if _SERVER_FILE.exists():
            return _SERVER_FILE.read_text(encoding="utf-8").strip().rstrip("/") or DEFAULT_SERVER_URL
    except Exception:
        pass
    return DEFAULT_SERVER_URL


_last_found = ("", "")   # (what the user set, the address it led to)


def server_in_use() -> str:
    """_configured_server_url(), but the address the last request went to when
    that one was found on a local port. "" = auto-detect has not looked yet.
    Never probes a port itself."""
    configured = _configured_server_url()
    asked, found = _last_found
    if asked == configured:
        return found
    if configured == DEFAULT_SERVER_URL and not memory.load_llm_server():
        return ""
    return configured


def _server_url() -> str:
    global _last_found
    asked = _configured_server_url()
    found = _find_server_url()
    _last_found = (asked, found)
    return found


def _find_server_url() -> str:
    # 0) Built-in mode: only the launcher's own llama-server - never another
    #    local server found on the usual ports (see builtin_llm).
    if builtin_llm.active():
        return builtin_llm.server_url()

    # 1) What the user's file says (remember it, but check if it answers).
    configured = ""
    try:
        if _SERVER_FILE.exists():
            configured = _SERVER_FILE.read_text(encoding="utf-8").strip().rstrip("/")
    except Exception:
        pass

    # A cloud service (https, not a private/LAN address) is used as saved:
    # no raw port test (it went to port 80, past any proxy, up to 1.5 s per
    # call) and never a silent switch to a local program on 8888/8000.
    if configured.lower().startswith("https://") and not _is_local_host(configured):
        return configured

    if not configured:
        return autodetect_url()
    # Legacy Unsloth installations followed a moving port before provider
    # selection existed. An explicit custom address stays pinned.
    candidates = [configured]
    if configured in {f"http://localhost:{port}/v1" for port in CANDIDATE_PORTS}:
        import providers
        if providers._read_provider_file() != "custom":
            candidates.extend(f"http://localhost:{p}/v1" for p in CANDIDATE_PORTS
                              if configured != f"http://localhost:{p}/v1")

    # 2) Pick the first candidate whose port is open. If none is open, fall
    #    back to the configured/known URL so the usual error still surfaces.
    for url in candidates:
        host_port = url.split("//", 1)[-1].split("/")[0]
        host, _, port_s = host_port.partition(":")
        try:
            if _port_alive(host or "localhost", int(port_s or 80)):
                return url
        except ValueError:
            continue
    return configured or DEFAULT_SERVER_URL


_engine_on_8080 = False   # it named itself, and the port has stayed open since
_engine_checked = 0.0
AUTO_PORT_TIMEOUT = 0.3   # this PC answers in milliseconds, a closed port uses all of it
AUTO_RECHECK_S = 5.0      # one reply asks for the address several times


def _engine_answers_on_8080() -> bool:
    """8080 is also used by unrelated web applications. Check identity before
    offering it to auto mode, without sending any saved key or prompt."""
    global _engine_on_8080, _engine_checked
    if not _port_alive("127.0.0.1", 8080, timeout=AUTO_PORT_TIMEOUT):
        _engine_on_8080 = False
        return False
    if _engine_on_8080 and time.monotonic() - _engine_checked < AUTO_RECHECK_S:
        return True
    try:
        response = requests.get("http://127.0.0.1:8080/v1/models", timeout=1, allow_redirects=False)
        if response.status_code != 429 and response.status_code < 500:
            _engine_on_8080 = response.status_code == 200 and bool(
                local_server_caps.catalog(response.json().get("data")))
    except (requests.Timeout, requests.ConnectionError):
        pass   # busy or loading: still the server it was
    except (requests.RequestException, ValueError, AttributeError):
        _engine_on_8080 = False
    _engine_checked = time.monotonic()
    return _engine_on_8080


def autodetect_url() -> str:
    """The first usual local port that answers (Settings -> provider "Local
    (auto-detect)"), ignoring the saved address; the default when none does.
    An engine already found on 8080 is kept while it is there."""
    remembered = _engine_on_8080
    if remembered and _engine_answers_on_8080():
        return "http://127.0.0.1:8080/v1"
    for port in CANDIDATE_PORTS:
        if _port_alive("localhost", port, timeout=AUTO_PORT_TIMEOUT):
            return f"http://localhost:{port}/v1"
    if not remembered and _engine_answers_on_8080():
        return "http://127.0.0.1:8080/v1"
    return DEFAULT_SERVER_URL


# One cached client per (model, thinking) pair, so a thinking-enabled client
# can coexist with the normal fast one. The address (port) each client was
# built against is tracked separately, because Unsloth picks a NEW port
# whenever it restarts. If the port moves, we must rebuild the client instead
# of keeping the old one - otherwise every request goes to a dead address and
# hangs until its timeout (the "first message stalls, restart fixes it" bug).
# Output cap for her built-in model's normal client. Her longest measured
# reply was ~950 pieces (both lines); a Gemma loop that hits the cap now costs
# ~12 s on a fast card instead of over a minute (Run 1, 2026-10-19: 2 x 4,096
# pieces, 66 s). Cloud / custom models keep 4096.
BUILTIN_MAX_TOKENS = 1536
REPLY_TIMEOUT = 600.0
THINKING_REPLY_TIMEOUT = 240.0
TEST_CLOUD_TIMEOUT_S = 30.0

_LLM_CACHE = {}
_LLM_CACHE_URL = {}
_LLM_CACHE_PARAMS = {}   # cache key -> list of user sampling params that client sends
# Bumped by reset_llm. get_llm stores a client only when no reset happened
# while it was being built: a client finished after a key change (e.g. the
# Vertex pass renewed at startup) would otherwise survive the clear.
_LLM_CACHE_GEN = 0
_LLM_CACHE_LOCK = threading.Lock()


def _key_fingerprint(api_key) -> str:
    """A short one-way fingerprint of the key/pass for the client identity,
    so a client built with an older key is never handed out for a newer one.
    Never the key itself, and never logged."""
    return hashlib.sha256((api_key or "").strip().encode("utf-8")).hexdigest()[:16]

# (base_url, param) -> True: this server proved it rejects that sampling
# parameter with HTTP 400. In-memory only (session-scoped), so switching to a
# different server later starts with a clean slate.
_REJECTED = {}


# Reasoning levels (Settings -> Connection -> Reasoning, MH 2026-10-20).
# "off" = no thinking, or the lowest level a model accepts (some cloud models,
# e.g. Gemini 3.8 Flash on OpenRouter, refuse to switch it off completely).
REASONING_LEVELS = ("off", "low", "medium", "high")
# Local servers (llama.cpp): a per-request thinking budget in pieces. Without
# one Gemma 4 thought up to ~2,300 pieces (18 s) in the 2026-10-20 test.
THINKING_BUDGETS = {"low": 512, "medium": 1024, "high": 2048}


def _reasoning_fallback(extra_body, exc):
    """A softer reasoning setting after the server refused ours (HTTP 400/422
    mentioning reasoning/thinking), or None when this error is something else.
    OpenRouter, Gemini 3.8 Flash: "Reasoning is mandatory for this endpoint and
    cannot be disabled." (2026-10-20) - "minimal" works there."""
    if getattr(exc, "status_code", None) not in (400, 422):
        return None
    text = str(exc).lower()
    if "reasoning" not in text and "thinking" not in text:
        return None
    extra = dict(extra_body or {})
    if isinstance(extra.get("reasoning"), dict):
        current = extra["reasoning"]
        if current.get("enabled") is False:
            extra["reasoning"] = {"effort": "minimal"}
        elif current.get("effort") == "minimal":
            extra["reasoning"] = {"effort": "low"}
        else:
            extra.pop("reasoning")
        return extra
    if "reasoning_effort" in extra:
        if extra["reasoning_effort"] == "minimal":
            extra["reasoning_effort"] = "low"
        else:
            extra.pop("reasoning_effort")
        return extra
    return None


# ---------------------------------------------------------------------------
#  Cloud servers stall: "stalled? send it again" (owner's rule, 2026-11-12)
#
#  Measured on the Google Vertex address (aiplatform.googleapis.com, the
#  "global" region): identical tiny requests answered in ~2.5 s, or only
#  after 16 / 26 / 45 / 71 s, sometimes not within 200 s - always as a normal
#  HTTP 200, no 429, no error. A second identical request sent while the
#  first one hangs usually answers in 2-3 s. The rule is applied to EVERY
#  cloud server - any address that is NOT localhost / private LAN /
#  link-local / .local (the _is_local_host check; her built-in model is
#  127.0.0.1, so the same check excludes it) - and to none of those local
#  servers: one graphics card, a second copy of the request only makes both
#  slower, and slow answers are normal there. _ThoughtFreeChatOpenAI._generate
#  therefore re-sends a stalled cloud request once, after the patience
#  below; AMADEUS_CLOUD_PATIENCE (seconds) overrides it for tests and
#  support - 0 or less switches the re-send off.
# ---------------------------------------------------------------------------

def _prompt_chars(messages) -> int:
    """Total characters of all message contents (the small/large prompt
    split for the patience): plain strings and dicts, langchain message
    objects, and multimodal content lists (their text parts count)."""
    total = 0
    for message in messages or []:
        content = message
        if not isinstance(message, (str, dict, list)):
            content = getattr(message, "content", message)
        if isinstance(content, list):
            text = []
            for part in content:
                text.append(part.get("text", "") if isinstance(part, dict) else str(part))
            content = "".join(text)
        elif isinstance(content, dict):
            # A dict message ("content" key) or a content dict ("text" key).
            content = content.get("content", content.get("text", ""))
        total += len(str(content or ""))
    return total


def _effort_level(extra_body) -> str:
    """The reasoning level this client sends, in whatever shape _build_client
    wrote it for the host (Settings -> Reasoning): most cloud hosts put it
    in extra_body["reasoning_effort"] (OpenAI, Gemini API, Vertex: "low",
    "medium", "high" - the Gemini API also "minimal"); OpenRouter puts it in
    extra_body["reasoning"] = {"effort": ...} (or {"enabled": False} when
    thinking is off). Absent or in an unknown shape -> "" (the patience
    table then waits like "off")."""
    if not isinstance(extra_body, dict):
        return ""
    reasoning = extra_body.get("reasoning")
    if isinstance(reasoning, dict):
        if reasoning.get("enabled") is False:
            return "off"
        effort = reasoning.get("effort")
        return str(effort).lower() if isinstance(effort, str) else ""
    effort = extra_body.get("reasoning_effort")
    return str(effort).lower() if isinstance(effort, str) else ""


def _thinking_label(extra_body) -> str:
    """Short thinking label ('off', 'low', 'medium', 'high', 'on') for call_log."""
    effort = _effort_level(extra_body)
    if effort:
        return effort
    if isinstance(extra_body, dict):
        ctk = extra_body.get("chat_template_kwargs")
        if isinstance(ctk, dict) and "enable_thinking" in ctk:
            return "on" if ctk.get("enable_thinking") else "off"
    return "off"


def _peek_last_report(before_len: int):
    reports = getattr(timing._local, "reports", None)
    if isinstance(reports, list) and len(reports) > before_len:
        return reports[-1]
    return None


def _cloud_patience(messages, effort, *, job=None, provider="", model="", tier="standard") -> float:
    """Seconds to wait for a CLOUD model server before the request is sent
    again (local / LAN servers never wait - see the note above). 0 = the
    re-send is off (the call behaves exactly as before).
    Background jobs (summary, trust_feelings, caption, etc.) and Flex tier
    NEVER resend.
    Interactive jobs: small prompt (<8,000 chars) 20 s; large prompt (full
    reply) 45 s; medium x2, high x3; adaptive floor 1.5x recent p90.
    AMADEUS_CLOUD_PATIENCE (seconds) overrides the table; 0 or less = off."""
    override = os.environ.get("AMADEUS_CLOUD_PATIENCE")
    if job is None:
        # Direct pure-table lookup (e.g. unit tests calling _cloud_patience(msgs, effort))
        if override is not None:
            try:
                seconds = float(override)
            except ValueError:
                seconds = 0.0
            return seconds if seconds > 0 else 0.0
        return resend_policy.base_patience(_prompt_chars(messages), effort)
    return resend_policy.patience_for(
        job=job,
        prompt_chars=_prompt_chars(messages),
        effort=effort,
        provider=provider,
        model=model,
        tier=tier,
        env_override=override,
    )


# The label of her "right now" note (chat.py prompt order B: the blocks that
# change every reply - time, closeness, memories - sent AFTER the newest user
# message, so everything before it stays identical between replies).
# Must equal chat._RIGHT_NOW_LABEL (test_prompt_order checks it); the wording
# was measured, see there (SELF_CARD declares the note in the instructions).
RIGHT_NOW_LABEL = ("RIGHT NOW (what you know at this moment - use it freely):\n\n")


def _right_now_note_as_user(messages):
    """Cloud servers only: the "right now" note goes out as a USER message.

    Prompt caching (2026-11-12, measured on OpenRouter / Gemini 3.8 Flash):
    a cloud provider reuses the earlier part of a prompt at a discount, but
    Gemini folds EVERY system message - also one at the end - into its single
    instruction block, so a note that changes each reply made the whole
    prompt new every time (0% reused). Sent as a user message at the end, the
    instruction block and the chat before it stay identical: 55-68% reused,
    about half the price per reply. Inside the app the note stays a system
    message, so the code that looks for the user's newest message (pictures,
    search intent, links) never mistakes the note for it. Only a system
    message AFTER the first non-system one that starts with the label is
    changed; everything else is passed through untouched."""
    from langchain_core.messages import HumanMessage
    out, leading = [], True
    for m in messages:
        if getattr(m, "type", "") != "system":
            leading = False
        elif (not leading and isinstance(m.content, str)
              and m.content.startswith(RIGHT_NOW_LABEL)):
            m = HumanMessage(content=m.content)
        out.append(m)
    return out


class LocalModelMismatch(ValueError):
    """The server does not have the chosen model, or answered as another one."""


LOCAL_MODEL_MISSING = "This server does not list the chosen model. Refresh the model list in Settings."
# How servers say "I have no such model" (with HTTP 400 or 404).
_MODEL_UNKNOWN_WORDS = ("not found", "not a valid model", "invalid model", "model_not_found",
                        "does not exist", "no such model", "unknown model")


def says_model_missing(exc) -> bool:
    """The server answered that it does not have the model it was asked for."""
    if isinstance(exc, LocalModelMismatch):
        return True
    if getattr(exc, "status_code", None) not in (400, 404):
        return False
    text = str(exc).lower()
    # OpenRouter's answer for a withdrawn model. Its other "no endpoints found"
    # answers are about one request (pictures, tools), not the model.
    return ("no endpoints found for " in text
            or "model" in text and any(word in text for word in _MODEL_UNKNOWN_WORDS))


def _notes_missing_helper(call):
    """A helper model the server does not have hands its work to the main one."""
    @functools.wraps(call)
    def wrapped(self, *args, **kwargs):
        try:
            return call(self, *args, **kwargs)
        except Exception as exc:
            if says_model_missing(exc) and not self._amadeus_connection_test:
                import helper_llm
                helper_llm.note_failure(str(self.openai_api_base or ""), self.model_name, exc)
            raise
    return wrapped


class _ThoughtFreeChatOpenAI(ChatOpenAI):
    """ChatOpenAI whose replies never carry an inline Gemma 4 thought block
    (builtin_llm.strip_thoughts). Most calls go through _generate. Local touch
    calls and cloud triage can use one cancellable HTTP request. Local plain
    replies stream so a bad line can be stopped as it is written.

    Cloud servers stall random requests for tens of seconds (measured 2026-11-12
    on the Google Vertex global endpoint: identical tiny requests answered in
    ~2.5 s or only after 16 / 26 / 45 / 71 s, always a normal HTTP 200; a
    second identical request sent during the stall usually answers in 2-3 s).
    So for every client whose server is NOT local (not localhost / private
    LAN / link-local / .local - the same _is_local_host check the client
    building uses, which also covers her built-in model at 127.0.0.1),
    _generate re-sends a stalled request once (see _cloud_patience): the
    call runs in a worker thread, is waited on for a patience limit, and when
    it is still silent the SAME request goes out a second time; whichever of
    the two answers first wins, and a third attempt is never started.

    The same cloud rule also covers the provider saying "busy" (HTTP 429 -
    Google's shared-capacity "Resource exhausted" - or 503): the whole
    attempt (the stall re-send included) is wrapped in cloud_retry with the
    FOREGROUND profile - exponential backoff + jitter, the server's
    Retry-After honoured, a total wait budget, the screen told through the
    turn's progress hook ("The AI service is busy - trying again in N s...").
    While a cloud call has just been refused (cloud_retry.recently_busy,
    cloud_retry.NO_RESEND_AFTER_429_S), the stalled re-send is skipped
    (patience treated as 0 for that call) so two copies are not in flight
    while Google is already refusing both. A local or LAN server keeps
    today's exact behaviour: no retry, one attempt, the calling thread, no
    waiting (a second copy would only slow both copies down)."""

    # False = never wait out a "busy" answer (the Settings Test client).
    _busy_retry: ClassVar[bool] = True
    _amadeus_builtin: bool = PrivateAttr(default=False)
    _amadeus_tier: str = PrivateAttr(default="standard")
    _amadeus_reasoning: str = PrivateAttr(default="off")
    _amadeus_managed: bool = PrivateAttr(default=False)
    _amadeus_connection_test: bool = PrivateAttr(default=False)

    def _verify_test_model(self, served):
        if (self._amadeus_connection_test and isinstance(served, str) and served
                and served != self.model_name and _is_local_host(str(self.openai_api_base or ""))):
            _, profile = self._local_profile()
            if profile["engine"] in local_server_caps.ENGINES:
                raise LocalModelMismatch(
                    f"The server answered as {served[:150]}. Choose the loaded model in Settings.")

    def _local_profile(self, wait=False):
        """(server properties, capabilities) for a local address. Built-in never
        probes another service."""
        base_url = str(self.openai_api_base or "")
        props = listed = None
        if self._amadeus_builtin:
            import builtin_server
            props = builtin_server.template_props()   # read once, when it loaded
        else:
            props = context_window.local_server_properties(
                base_url, self.model_name, wait=wait, api_key=_client_key(self))
            listed = context_window.local_listing(base_url, self.model_name, props)
        return props, local_server_caps.profile(
            self.model_name, props, builtin=self._amadeus_builtin, listed=listed)

    def _get_request_payload(self, input_, *, stop=None, **kwargs):
        preserve_video_meta = bool(kwargs.pop("_preserve_video_meta", False))
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        if not preserve_video_meta and isinstance(payload.get("messages"), list):
            clean_msgs = []
            mutated = False
            for msg in payload["messages"]:
                content = msg.get("content") if isinstance(msg, dict) else None
                if isinstance(content, list) and any(
                    isinstance(p, dict) and p.get("type") == "video_url"
                    and any(k in p for k in ("video_metadata", "media_resolution", "processing_mode"))
                    for p in content
                ):
                    new_content = [
                        {
                            k: v for k, v in part.items()
                            if k not in ("video_metadata", "media_resolution", "processing_mode")
                        }
                        if (isinstance(part, dict) and part.get("type") == "video_url")
                        else part
                        for part in content
                    ]
                    clean_msgs.append({**msg, "content": new_content})
                    mutated = True
                else:
                    clean_msgs.append(msg)
            if mutated:
                payload = {**payload, "messages": clean_msgs}
        extra = payload.get("extra_body")
        base_url = str(self.openai_api_base or "")
        if not _is_local_host(base_url):
            import prompt_cache
            return prompt_cache.prepare(payload, base_url, str(self.model_name or ""))
        if not isinstance(extra, dict):
            return payload
        # Resolve after binding: retries, helpers and cached clients must all use
        # their own effective switch.
        props, profile = self._local_profile(wait=True)
        if profile["engine"] == "basalt" and (props or {}).get("model_missing"):
            raise LocalModelMismatch(LOCAL_MODEL_MISSING)
        _request_frames.set((base_url, self.model_name, profile["frames"]))
        payload["extra_body"] = local_reasoning.adapt(extra, self._amadeus_reasoning, profile)
        switch = extra.get("chat_template_kwargs")
        if profile["minimum"] and isinstance(switch, dict) and switch.get("enable_thinking") is False:
            # Short calls (hold-on line, page notes, summaries, Settings test)
            # keep their own room when the model has to think a little.
            key = "max_completion_tokens" if "max_completion_tokens" in payload else "max_tokens"
            cap = payload.get(key)
            if isinstance(cap, int) and cap < local_reasoning.SMALL_OUTPUT:
                payload[key] = cap + local_reasoning.MINIMUM_BUDGET
        return payload

    async def ainvoke_single(self, messages, *, timeout, **kwargs):
        # The cached model config is shared. The socket pool belongs to this
        # request's event loop and is closed before the calling job continues.
        async with self.root_async_client.with_options(
            http_client=openai.DefaultAsyncHttpxClient(), max_retries=0, timeout=timeout,
        ) as sdk:
            client = self.model_copy(update={
                "root_async_client": sdk, "async_client": sdk.chat.completions,
            })
            return await client.ainvoke(messages, timeout=timeout, **kwargs)

    async def astream_single(self, messages, *, timeout, abort_check, **kwargs):
        """Read a local plain reply on this loop, closing the stream on error."""
        started = time.monotonic()
        provider = call_log.provider_name(
            self.openai_api_base, builtin=self._amadeus_builtin, model=self.model_name,
        )
        before_reports = len(getattr(timing._local, "reports", None) or ())
        error = None
        timings = usage = finish_reason = None
        text = ""
        thought_bits = []
        has_tool_call = False
        try:
            payload = self._get_request_payload(messages, **{**kwargs, "stream": True})
            # llama-server and other OpenAI-style servers send token counts in a
            # stream only when asked (the [Timing] and call-log lines need them).
            payload["stream_options"] = {**(payload.get("stream_options") or {}), "include_usage": True}
            visible_text = _output_filter(self)
            async with self.root_async_client.with_options(
                http_client=openai.DefaultAsyncHttpxClient(), max_retries=0, timeout=timeout,
            ) as sdk:
                async with await sdk.chat.completions.create(**payload) as stream:
                    async for event in stream:
                        self._verify_test_model(getattr(event, "model", None))
                        timings = getattr(event, "timings", None) or timings
                        usage = event.usage or usage
                        if not event.choices:
                            continue
                        choice = event.choices[0]
                        finish_reason = choice.finish_reason or finish_reason
                        delta = choice.delta
                        if delta is None:
                            continue
                        reasoning = (getattr(delta, "reasoning_content", None)
                                     or getattr(delta, "reasoning", None))
                        if isinstance(reasoning, str) and reasoning:
                            thought_bits.append(reasoning)
                        if getattr(delta, "tool_calls", None) or getattr(delta, "function_call", None):
                            # A plain line never takes a tool call: stop now, not after the cap.
                            has_tool_call = True
                            finish_reason = finish_reason or "tool_calls"
                            break
                        if delta.content:
                            text += delta.content
                            abort_check(visible_text(builtin_llm.strip_thoughts(text)))
            if finish_reason is None:
                raise ValueError("plain reply stream ended before completion")
            # Sanitize the visible channel independently of any reasoning metadata.
            text = visible_text(text)
            metadata = {"finish_reason": finish_reason}
            if has_tool_call:
                metadata["unexpected_tool_call"] = True
            extra = {}
            thought_text = "".join(thought_bits).strip()
            if thought_text:
                # Kept for "Her thoughts" (thoughts.py), like _keep_reasoning_text.
                extra["reasoning"] = thought_text
                extra["reasoning_kind"] = "full"
            return AIMessage(content=builtin_llm.strip_thoughts(text), response_metadata=metadata,
                             additional_kwargs=extra)
        except (reply_jobs.Cancelled, asyncio.CancelledError) as exc:
            error = type(exc).__name__
            raise
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            if timings or usage:
                timing.note_server_report({
                    "timings": timings,
                    "usage": usage.model_dump() if hasattr(usage, "model_dump") else usage,
                    "choices": [{"message": {"reasoning_content": "".join(thought_bits)}}],
                })
            call_log.emit(
                job=call_log.current_job(), provider=provider,
                report=_peek_last_report(before_reports), thinking=_thinking_label(self.extra_body),
                elapsed_s=time.monotonic() - started, resent=False, error_kind=error,
            )

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        # Cloud servers: her "right now" note goes out as a user message, so
        # the prompt start stays the same between replies (prompt cache -
        # _right_now_note_as_user). Done once, before any re-send or retry,
        # so every attempt sends the same request.
        cloud = not _is_local_host(str(getattr(self, "openai_api_base", None) or ""))
        if cloud:
            messages = _right_now_note_as_user(messages)
        # `run_manager` is passed through to the worker thread as today. The
        # app never attaches callbacks to these clients (it does not rely on
        # streaming callbacks anywhere), so LangChain's empty run manager is
        # harmless to call from another thread.
        # The re-send rule covers every CLOUD server - the address is NOT
        # localhost / private LAN / link-local / .local (it covers all cloud
        # providers and a custom internet address, and her built-in model's
        # 127.0.0.1 stays local by the same check). The client's own
        # reasoning level (Settings -> Reasoning) is read from whatever shape
        # the host uses: thinking legitimately takes longer, so it waits
        # longer.
        # While a cloud call has just been refused with a 429/503, a stalled
        # request is NOT re-sent (patience treated as 0 for this call): the
        # provider is already refusing, and two in-flight copies of the same
        # request just get both refused.
        base_url = str(getattr(self, "openai_api_base", None) or "")
        model_id = str(getattr(self, "model_name", "") or "")
        job_now = call_log.current_job()
        if job_now == "other" and not self._busy_retry:
            job_now = "settings_test"
        effective_tier = google_tier.tier_for(base_url, model_id, job_now) if cloud else "standard"
        if (cloud and self._busy_retry and self._amadeus_managed
                and effective_tier != self._amadeus_tier):
            raw_key = ""
            try:
                raw_key = self.openai_api_key.get_secret_value()
            except Exception:
                raw_key = str(getattr(self, "openai_api_key", "") or "")
            alt = get_llm_for(
                base_url, raw_key, model_id,
                reasoning=self._amadeus_reasoning,
                builtin=bool(self._amadeus_builtin),
                tier=effective_tier,
            )
            return alt._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

        def patience_now() -> float:
            # Read again before EVERY attempt, so a retry that follows a 429
            # never re-sends a stalled copy while the provider is refusing.
            if cloud_retry.recently_busy(cloud_retry.NO_RESEND_AFTER_429_S):
                return 0.0
            job_name = call_log.current_job()
            if job_name == "other" and not self._busy_retry:
                job_name = "settings_test"
            prov = call_log.provider_name(
                getattr(self, "openai_api_base", None),
                builtin=bool(getattr(self, "_amadeus_builtin", False)),
                model=getattr(self, "model_name", None),
            )
            return _cloud_patience(
                messages,
                _effort_level(self.extra_body),
                job=job_name,
                provider=prov,
                model=model_id,
                tier=self._amadeus_tier,
            )
        if cloud and not self._busy_retry:
            # The Settings "Test" / single-call client: a quick, honest answer, no 429 waiting,
            # while still falling back cleanly if Google rejects a requested Flex/Priority tier.
            try:
                return self._generate_body(messages, patience_now(), stop,
                                           run_manager, **kwargs)
            except Exception as exc:
                if (self._amadeus_tier != "standard"
                        and google_tier.is_tier_rejection(exc)):
                    google_tier.note_rejected(self.openai_api_base, self.model_name, self._amadeus_tier)
                    fallback = get_llm_for(
                        self.openai_api_base,
                        self.openai_api_key.get_secret_value() if hasattr(self.openai_api_key, "get_secret_value") else str(self.openai_api_key or ""),
                        self.model_name,
                        reasoning=self._amadeus_reasoning,
                        builtin=self._amadeus_builtin,
                        single_call_timeout=self.request_timeout,
                        tier="standard",
                    )
                    return fallback._generate_body(messages, 0.0, stop, run_manager, **kwargs)
                raise
        if cloud:
            # A "busy" answer (429 / 503) from the cloud provider: wait with
            # backoff and try the whole attempt again (cloud_retry, the
            # FOREGROUND profile). The on_wait hook tells the screen through
            # the turn's progress line when one is attached (the web stream;
            # otherwise cloud_retry's log line alone is enough). The label
            # is the host, so the log line says which server is busy.
            host = str(self.openai_api_base or "").split("//", 1)[-1].split("/")[0]
            try:
                return cloud_retry.call_with_retry(
                    lambda: self._generate_body(messages, patience_now(), stop,
                                                run_manager, **kwargs),
                    profile="foreground",
                    on_wait=_busy_on_wait,
                    label=host)
            except Exception as exc:
                if (self._amadeus_tier != "standard"
                        and google_tier.is_tier_rejection(exc)):
                    google_tier.note_rejected(base_url, model_id, self._amadeus_tier)
                    raw_key = ""
                    try:
                        raw_key = self.openai_api_key.get_secret_value()
                    except Exception:
                        raw_key = str(getattr(self, "openai_api_key", "") or "")
                    std = get_llm_for(
                        base_url, raw_key, model_id,
                        reasoning=self._amadeus_reasoning,
                        builtin=bool(self._amadeus_builtin),
                        tier="standard",
                    )
                    return std._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
                raise
        return self._generate_body(messages, 0.0, stop, run_manager, **kwargs)

    def _generate_body(self, messages, patience, stop, run_manager, **kwargs):
        # One attempt at the request: the call itself, the stalled re-send
        # (cloud servers only, `patience` > 0) and the reasoning fallbacks.
        # Called once directly (local / LAN / built-in servers - patience
        # stays 0: exactly today's one attempt in the calling thread) or
        # once per retry by cloud_retry.call_with_retry (cloud servers).
        t0 = time.monotonic()
        prov = call_log.provider_name(
            getattr(self, "openai_api_base", None),
            builtin=bool(getattr(self, "_amadeus_builtin", False)),
            model=getattr(self, "model_name", None),
        )
        job_name = call_log.current_job()
        if job_name == "other" and not self._busy_retry:
            job_name = "settings_test"
        think_lbl = _thinking_label(getattr(self, "extra_body", None))

        if patience <= 0:
            # A local / LAN server - or AMADEUS_CLOUD_PATIENCE is 0/negative
            # and the re-send is switched off for support. Exactly today's
            # behaviour: one attempt in this thread, no waiting (the client
            # is not shared, so the fallback may mutate it as it always has).
            committed = {}
            before_reports = len(getattr(timing._local, "reports", None) or ())
            err_kind = None
            try:
                result = self._generate_once(messages, stop, run_manager, committed,
                                             share_client=True, **kwargs)
            except reply_jobs.Cancelled as exc:
                err_kind = type(exc).__name__
                raise
            except Exception as exc:
                err_kind = type(exc).__name__
                self._apply_extra_body(committed)   # a refused setting sticks, as before
                raise
            finally:
                call_log.emit(
                    job=job_name,
                    provider=prov,
                    report=_peek_last_report(before_reports),
                    thinking=think_lbl,
                    elapsed_s=time.monotonic() - t0,
                    resent=False,
                    error_kind=err_kind,
                )
            self._apply_extra_body(committed)
            thoughts.note_raw(result, time.monotonic() - t0)   # her main reply's answer
            return result

        def _spawn(number):
            box = {}
            committed = {}

            def worker():
                started = time.monotonic()
                try:
                    box["result"] = self._generate_once(messages, stop, run_manager,
                                                        committed, **kwargs)
                except Exception as exc:
                    box["error"] = exc
                finally:
                    box["seconds"] = time.monotonic() - started
                    box["committed"] = committed
                    box["reports"] = timing.take_reports()
                    box["done"] = True

            thread = threading.Thread(target=copy_context().run, args=(worker,), daemon=True,
                                      name=f"amadeus-cloud-try-{number}")
            thread.start()
            return thread, box

        wait = reply_jobs.remaining(patience)
        first_thread, first_box = _spawn(1)
        first_thread.join(timeout=wait)
        if not first_box.get("done"):
            try:
                can_retry = reply_jobs.remaining(patience) >= patience
            except reply_jobs.Deadline:
                can_retry = False
            if can_retry and not resend_policy.consume_resend_budget(prov):
                can_retry = False
            if not can_retry:
                first_thread.join()
        reply_jobs.check_cancelled()
        if first_box.get("done"):
            # The first attempt finished inside the patience: exactly
            # today's outcome (its answer, or its error) - no re-send.
            self._apply_extra_body(first_box.get("committed"))
            reps = first_box.get("reports") or []
            timing.add_reports(reps)
            err = first_box.get("error")
            elapsed = time.monotonic() - t0
            if err is None:
                resend_policy.record_success(
                    prov, str(getattr(self, "model_name", "") or ""), job_name, elapsed,
                    tier=self._amadeus_tier)
            call_log.emit(
                job=job_name,
                provider=prov,
                report=reps[-1] if reps else None,
                thinking=think_lbl,
                elapsed_s=elapsed,
                resent=False,
                sends=1,
                error_kind=type(err).__name__ if err is not None else None,
            )
            if err is not None:
                raise err
            thoughts.note_raw(first_box["result"], first_box.get("seconds"))
            return first_box["result"]

        # It has not answered in time: send the same request again.
        print(f"[Amadeus] The model server has not answered after {patience:g} s - "
              "sending the request again.")
        reply_jobs.report("asking_again")
        second_thread, second_box = _spawn(2)

        # Whichever of the two finishes first with an answer wins; a finished
        # FAILURE only wins once the other attempt is also done (it might
        # still answer). Both attempts keep their normal request timeout, so
        # the total wait stays bounded like today's single call.
        while not (first_box.get("done") or second_box.get("done")):
            reply_jobs.remaining()
            first_thread.join(timeout=0.05)
            second_thread.join(timeout=0.05)
        if first_box.get("done") and "error" not in first_box:
            winner = first_box
        elif second_box.get("done") and "error" not in second_box:
            winner = second_box
        else:
            # Every finished attempt failed; a still-running one might still
            # answer, so wait for it before giving up.
            if not first_box.get("done"):
                first_thread.join()
            if not second_box.get("done"):
                second_thread.join()
            reply_jobs.check_cancelled()
            if "error" not in first_box:
                winner = first_box
            elif "error" not in second_box:
                winner = second_box
            else:
                # Both attempts failed: the first attempt's error is what the
                # caller sees, and its fallback (if any) sticks - exactly
                # what one failed call does to the client today.
                self._apply_extra_body(first_box.get("committed"))
                reps = first_box.get("reports") or []
                timing.add_reports(reps)
                call_log.emit(
                    job=job_name,
                    provider=prov,
                    report=reps[-1] if reps else None,
                    thinking=think_lbl,
                    elapsed_s=time.monotonic() - t0,
                    resent=True,
                    sends=2,
                    error_kind=type(first_box["error"]).__name__,
                )
                raise first_box["error"]
        self._apply_extra_body(winner.get("committed"))
        reps = winner.get("reports") or []
        timing.add_reports(reps)
        elapsed = time.monotonic() - t0
        resend_policy.record_success(
            prov, str(getattr(self, "model_name", "") or ""), job_name, elapsed,
            tier=self._amadeus_tier)
        call_log.emit(
            job=job_name,
            provider=prov,
            report=reps[-1] if reps else None,
            thinking=think_lbl,
            elapsed_s=elapsed,
            resent=True,
            sends=2,
        )
        # Her thoughts come from the attempt that won, with its own time.
        thoughts.note_raw(winner["result"], winner.get("seconds"))
        return winner["result"]

    def _with_time_left(self, kwargs):
        """The request timeout, capped to what is left of the reply's time."""
        left = reply_jobs.remaining()
        if left is not None:
            timeout = kwargs.get("timeout", self.request_timeout)
            # The SDK honors a per-request timeout. Allow for its configured retry.
            budget = left / (1 + (self.max_retries or 0))
            kwargs["timeout"] = min(timeout, budget) if isinstance(timeout, (int, float)) else budget
        return kwargs

    def _timed_generate(self, messages, stop, run_manager, **kwargs):
        kwargs = self._with_time_left(kwargs)
        try:
            if self._busy_retry and gemini_cache.should_handle(self):
                cached_result = gemini_cache.try_generate(self, messages, stop=stop, **kwargs)
                if cached_result is not None:
                    return cached_result
                kwargs = self._with_time_left(kwargs)   # a hung try used some of it
            if gemini_cache.has_video_url(messages) and gemini_cache.is_google_client(self):
                video_result = gemini_cache.try_generate_native_video(
                    self, messages, stop=stop, **kwargs
                )
                if video_result is not None:
                    return video_result
            if (self._amadeus_tier == "flex"
                    and google_tier.is_vertex_url(self.openai_api_base)):
                flex_result = gemini_cache.try_generate_native_flex(
                    self, messages, stop=stop, **kwargs
                )
                if flex_result is not None:
                    return flex_result
                kwargs = self._with_time_left(kwargs)
            if self._busy_retry and thoughts.wants_native_reply():
                # Her main reply on Vertex / Gemini goes through Google's own
                # API (MH 2026-12-17): the thought summary can come back, and
                # Google's own stop reason. None = today's OpenAI-style route.
                native_result = gemini_cache.try_generate_native_reply(
                    self, messages, stop=stop, **kwargs
                )
                if native_result is not None:
                    if gemini_cache.should_handle(self):
                        gemini_cache.maybe_warm(self, messages, stop=stop, **kwargs)
                    return native_result
                # The native try may have used time: the fallback gets what is left.
                kwargs = self._with_time_left(kwargs)
            import prompt_cache
            result = prompt_cache.send(
                lambda: ChatOpenAI._generate(self, messages, stop=stop, run_manager=run_manager,
                                             **self._with_time_left(kwargs)),
                str(self.openai_api_base or ""), str(self.model_name or ""))
            if self._busy_retry and gemini_cache.should_handle(self):
                gemini_cache.maybe_warm(self, messages, stop=stop, **kwargs)
            return result
        finally:
            reply_jobs.check_cancelled()

    @_notes_missing_helper
    def _generate_once(self, messages, stop, run_manager, committed=None,
                       share_client=False, **kwargs):
        """One attempt at the request: the call itself plus the two
        reasoning fallbacks (a server that refuses our reasoning setting gets
        one retry with a softer one; an unexplained 400/422 gets one try
        without the effort field). Raises like the original _generate did.

        `share_client` says whether self.extra_body may be mutated mid-call:
        - the single-attempt paths (not Vertex, re-send off) run in the
          calling thread and own the client: exactly today's behaviour, the
          fallback mutates the client and the retry reads it from there;
        - the Vertex re-send runs two attempts on the SAME client at once:
          an attempt must never mutate the shared client (a late loser would
          corrupt it after the winner settled) - it sends its adjusted body
          as a per-request extra_body (langchain merges it over the
          client's own, so the request on the wire is exactly today's) and
          REPORTS the session-level value through `committed`, which
          _generate applies, on the calling thread, for the winning attempt
          only."""
        try:
            return self._timed_generate(messages, stop, run_manager, **kwargs)
        except reply_jobs.Cancelled:
            raise
        except Exception as exc:
            if self._amadeus_tier != "standard" and google_tier.is_tier_rejection(exc):
                raise
            softer = _reasoning_fallback(self.extra_body, exc)
            if softer is not None:
                # A server that refuses our reasoning setting gets one
                # retry with a softer one (the client keeps it, like before).
                print(f"[Amadeus] Server refused the reasoning setting {self.extra_body!r} - "
                      f"retrying with {softer!r}.")
                if share_client:
                    self.extra_body = softer or None
                elif committed is not None:
                    committed["value"] = softer or None
                if share_client:
                    return self._timed_generate(messages, stop, run_manager, **kwargs)
                retry_kwargs = dict(kwargs)
                if "extra_body" not in retry_kwargs:
                    retry_kwargs["extra_body"] = softer or None
                return self._timed_generate(messages, stop, run_manager, **retry_kwargs)
            return self._retry_without_effort(exc, messages, stop, run_manager, kwargs,
                                              committed, share_client)

    def _retry_without_effort(self, exc, messages, stop, run_manager, kwargs,
                              committed=None, share_client=False):
        """Safety net for cloud providers nobody has tried yet: a 400/422 that
        does not say why, while we sent the common reasoning_effort field,
        gets ONE try without the field. A single (non-shared) attempt mutates
        the client like before - if that works the client keeps the plain
        request for the session; if not, the setting is put back and the
        first error surfaces, so every other fallback sees what it saw
        before. A shared attempt (the Vertex re-send) sends the plain body
        per-request and reports it through `committed` instead (see
        _generate_once)."""
        before = self.extra_body
        if (getattr(exc, "status_code", None) not in (400, 422)
                or not isinstance(before, dict) or "reasoning_effort" not in before):
            raise exc
        plain = {k: v for k, v in before.items() if k != "reasoning_effort"}
        if share_client:
            self.extra_body = plain or None
            try:
                result = self._timed_generate(messages, stop, run_manager, **kwargs)
            except reply_jobs.Cancelled:
                self.extra_body = before
                raise
            except Exception as retry_exc:
                self.extra_body = before
                if getattr(retry_exc, "amadeus_retried", False) or cloud_retry.is_daily_quota(retry_exc):
                    raise retry_exc
                raise exc
        else:
            retry_kwargs = dict(kwargs)
            if "extra_body" not in retry_kwargs:
                retry_kwargs["extra_body"] = plain or None
            try:
                result = self._timed_generate(messages, stop, run_manager, **retry_kwargs)
            except reply_jobs.Cancelled:
                raise
            except Exception as retry_exc:
                if getattr(retry_exc, "amadeus_retried", False) or cloud_retry.is_daily_quota(retry_exc):
                    raise retry_exc
                # The retry failed: the shared client was never touched,
                # so there is nothing to put back; the first error surfaces
                # as before.
                raise exc
        if committed is not None:
            committed["value"] = plain or None
        print("[Amadeus] Server refused the request with a reasoning setting - "
              "it works without one; keeping it off for this session.")
        return result

    def _apply_extra_body(self, committed):
        """The session-level part of a reasoning fallback: what
        _generate_once reported through `committed` becomes the client's
        extra_body (the next calls keep the setting the server accepted).
        Nothing to do when no fallback applied (no "value" key)."""
        if committed is not None and "value" in committed:
            self.extra_body = committed["value"]

    def _create_chat_result(self, response, generation_info=None):
        # Speed log: hand the server's own report (llama-server "timings" /
        # cloud "usage") to the stopwatch. Never lets a failure through.
        self._verify_test_model(response.get("model") if isinstance(response, dict)
                                else getattr(response, "model", None))
        timing.note_server_report(response)
        result = super()._create_chat_result(response, generation_info)
        _keep_reasoning_text(response, result, base_url=str(self.openai_api_base or ""),
                             model=str(getattr(self, "model_name", "") or ""))
        _log_vertex_tier(self, response, generation_info, result)
        visible_text = _output_filter(self)
        for gen in result.generations:
            message = getattr(gen, "message", None)
            if message is not None and isinstance(message.content, str):
                cleaned = visible_text(builtin_llm.strip_thoughts(message.content))
                if cleaned != message.content:
                    message.content = cleaned
                    if hasattr(gen, "text"):
                        gen.text = cleaned
        return result


class _QuickTestChatOpenAI(_ThoughtFreeChatOpenAI):
    """The Settings "Test" client: everything like her real client, but a
    "busy" 429 is reported at once (no cloud_retry waits)."""
    _busy_retry: ClassVar[bool] = False


class TouchBlocked(ValueError):
    """The provider returned no reply for a touch (a safety filter, usually).

    `reasons` are the provider's finish reasons; `details` any extra fields it
    sent (e.g. a block reason), kept only for the log line."""

    def __init__(self, reasons, details=None):
        self.reasons = list(reasons)
        self.details = dict(details or {})
        super().__init__("Touch reaction returned no message")


class _SingleCallChatOpenAI(_ThoughtFreeChatOpenAI):
    """A strict one-call client for generated touch reactions.

    Reuses an active explicit prompt cache (without warming a new one), routes
    Vertex Flex through native `:generateContent`, falls back cleanly on 400
    tier rejection, and retries transient cloud 429/503 within the remaining
    touch deadline.
    """

    @_notes_missing_helper
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        t0 = time.monotonic()
        base_url = str(getattr(self, "openai_api_base", "") or "")
        prov = call_log.provider_name(
            base_url,
            builtin=bool(getattr(self, "_amadeus_builtin", False)),
            model=getattr(self, "model_name", None),
        )
        job_name = call_log.current_job()
        if job_name == "other":
            job_name = "touch_reaction"
        before_reports = len(getattr(timing._local, "reports", None) or ())
        err_kind = None
        cloud = not _is_local_host(base_url)
        if cloud:
            messages = _right_now_note_as_user(messages)

        def time_left():
            left = reply_jobs.remaining()
            call_kwargs = dict(kwargs)
            if left is not None:
                cur_to = call_kwargs.get("timeout", self.request_timeout)
                call_kwargs["timeout"] = min(cur_to, left) if isinstance(cur_to, (int, float)) else left
            return call_kwargs

        def run_once():
            call_kwargs = time_left()
            if cloud and gemini_cache.should_handle(self):
                cached = gemini_cache.try_generate(self, messages, stop=stop, **call_kwargs)
                if cached is not None:
                    return cached
            if (cloud and self._amadeus_tier == "flex"
                    and google_tier.is_vertex_url(base_url)):
                flex_res = gemini_cache.try_generate_native_flex(
                    self, messages, stop=stop, **call_kwargs
                )
                if flex_res is not None:
                    return flex_res
            if cloud and thoughts.wants_native_reply():
                # Her touch reaction on Vertex / Gemini through Google's own
                # API, as her reply (MH 2026-12-17): its thought summary comes
                # back. None = today's route with the time that is left.
                native_res = gemini_cache.try_generate_native_reply(
                    self, messages, stop=stop, **call_kwargs
                )
                if native_res is not None:
                    return native_res
                call_kwargs = time_left()
            import prompt_cache
            return prompt_cache.send(
                lambda: ChatOpenAI._generate(self, messages, stop=stop, run_manager=run_manager, **time_left()),
                base_url, str(self.model_name or ""))

        def noted(result):
            # Her thinking (thoughts.py): the answer that is used, kept even
            # when the reply form turns it into fields (cloud touch reactions).
            thoughts.note_raw(result, time.monotonic() - t0)
            return result

        try:
            if not cloud:
                return noted(run_once())
            host = base_url.split("//", 1)[-1].split("/")[0]
            try:
                return noted(cloud_retry.call_with_retry(
                    run_once,
                    profile="foreground",
                    on_wait=_busy_on_wait,
                    label=host,
                ))
            except Exception as exc:
                if (self._amadeus_tier != "standard"
                        and google_tier.is_tier_rejection(exc)):
                    google_tier.note_rejected(base_url, self.model_name, self._amadeus_tier)
                    raw_key = (self.openai_api_key.get_secret_value()
                               if hasattr(self.openai_api_key, "get_secret_value")
                               else str(self.openai_api_key or ""))
                    fallback = get_llm_for(
                        base_url, raw_key, self.model_name,
                        reasoning=self._amadeus_reasoning,
                        builtin=self._amadeus_builtin,
                        single_call_timeout=self.request_timeout,
                        tier="standard",
                    )
                    return noted(ChatOpenAI._generate(
                        fallback, messages, stop=stop, run_manager=run_manager, **kwargs
                    ))
                raise
        except Exception as exc:
            err_kind = type(exc).__name__
            raise
        finally:
            call_log.emit(
                job=job_name,
                provider=prov,
                report=_peek_last_report(before_reports),
                thinking=_thinking_label(getattr(self, "extra_body", None)),
                elapsed_s=time.monotonic() - t0,
                resent=False,
                error_kind=err_kind,
            )

    def _create_chat_result(self, response, generation_info=None):
        # Vertex can return HTTP 200 with a null message in a filtered
        # choice. LangChain assumes each choice has a message to convert.
        data = response if isinstance(response, dict) else response.model_dump()
        choices = data.get("choices")
        if not data.get("error") and (not choices or any(choice.get("message") is None for choice in choices)):
            reasons = [str(choice.get("finish_reason")) for choice in choices or []]
            extra = {k: v for k, v in data.items()
                     if k not in ("choices", "id", "object", "created", "model", "usage")}
            raise TouchBlocked(reasons or ["no choices"], extra)
        return super()._create_chat_result(response, generation_info)


def _busy_on_wait(seconds: float) -> None:
    """The cloud_retry on_wait hook: while a turn is being streamed to the
    page, the stream's runner attaches a progress hook to the turn
    (chat._turn.progress, thread-local) and the page shows the line under
    her bubble. The chat module is looked up through sys.modules instead of
    imported here (chat imports llm - a top-level import would be circular);
    with no hook attached (the app's own calls, the tests) cloud_retry's log
    line alone is enough."""
    try:
        reply_jobs.report("busy", f"The AI service is busy - trying again in {seconds:.0f} s...")
        module = sys.modules.get("chat")
        if module is None:
            return
        hook = getattr(getattr(module, "_turn", None), "progress", None)
        if not callable(hook):
            return
        hook("busy", f"The AI service is busy - trying again in {seconds:.0f} s...")
    except Exception:  # noqa: BLE001 - the screen is best-effort, always
        pass


def _log_vertex_tier(client, response, generation_info, result) -> None:
    """Which tier served this Google Vertex answer, when the "Priority"
    switch (vertex_priority) is on:
    ``[Amadeus] Vertex tier: priority`` = Google served the call from its
    on-demand-priority capacity (the two priority headers did their job);
    ``[Amadeus] Vertex tier: normal (Google was full)`` = the priority
    request was served from normal capacity anyway (the shared pool was
    full at that moment - the answer is still a normal, full answer).
    Google puts the tier in the raw JSON answer's usage block
    (``extra_properties.google.traffic_type``); the openai SDK and
    langchain may hide or reshape it, so look in the usage object,
    generation_info, the llm_output dict and the message's response
    metadata. Best effort: when nothing is found - or the switch is off,
    or the server is not Vertex - it logs nothing, and it never fails
    the call for this."""
    try:
        if not vertex_priority.is_on():
            return
        if vertex_priority.VERTEX_HOST not in \
                str(getattr(client, "openai_api_base", None) or ""):
            return
        tier = vertex_priority.traffic_type(getattr(response, "usage", None))
        if tier is None and generation_info is not None:
            tier = vertex_priority.traffic_type(generation_info)
        if tier is None:
            tier = vertex_priority.traffic_type(getattr(result, "llm_output", None))
        if tier is None:
            for gen in result.generations or ():
                message = getattr(gen, "message", None)
                tier = vertex_priority.traffic_type(
                    getattr(message, "response_metadata", None))
                if tier is None:
                    tier = vertex_priority.traffic_type(
                        getattr(message, "usage_metadata", None))
                if tier is not None:
                    break
        if tier is None:
            return
        if tier == "ON_DEMAND_PRIORITY":
            print("[Amadeus] Vertex tier: priority")
        else:
            print("[Amadeus] Vertex tier: normal (Google was full)")
            reply_jobs.report("standard_lane")
    except Exception:  # noqa: BLE001 - never fail the call for this
        pass


# Closed model families whose makers only ever hand out a SUMMARY of the
# hidden thinking: through OpenRouter their reasoning text is a summary even
# when not marked "reasoning.summary", so it shows as "Reasoning summary", not
# as her thoughts. Only on OpenRouter (a local server may use the same names
# for open models), and never for the open-weight families below.
SUMMARY_REASONING_MODEL_PREFIXES = ("openai/", "google/", "anthropic/")
FULL_REASONING_MODEL_MARKERS = ("gpt-oss", "gemma")


def _summary_only_model(base_url: str, model: str) -> bool:
    model = (model or "").lower()
    return ("openrouter.ai" in (base_url or "").lower()
            and model.startswith(SUMMARY_REASONING_MODEL_PREFIXES)
            and not any(marker in model for marker in FULL_REASONING_MODEL_MARKERS))


def _keep_reasoning_text(response, result, base_url: str = "", model: str = "") -> None:
    """langchain-openai drops the reasoning text some servers send next to
    the reply (OpenRouter "reasoning" / "reasoning_details", llama.cpp and
    DeepSeek "reasoning_content"). Keep it on the message
    (additional_kwargs["reasoning"]) so the log can show WHY she chose to
    look something up or not (chat._log_lookup_choice, 2026-11-16). Never
    sent back to the server; never raises."""
    try:
        data = response if isinstance(response, dict) else response.model_dump(warnings=False)
        choices = data.get("choices") or []
        for gen, choice in zip(result.generations, choices):
            msg = (choice or {}).get("message") or {}
            text = msg.get("reasoning") or msg.get("reasoning_content")
            details = [item for item in msg.get("reasoning_details") or [] if isinstance(item, dict)]
            if not (isinstance(text, str) and text.strip()):
                parts = []
                for item in details:
                    piece = item.get("summary") or item.get("text")
                    if isinstance(piece, str) and piece.strip():
                        parts.append(piece.strip())
                text = "\n".join(parts)
            message = getattr(gen, "message", None)
            if message is not None and isinstance(text, str) and text.strip():
                message.additional_kwargs["reasoning"] = text.strip()
                # "Her thoughts" (thoughts.py) labels a summary as one:
                # OpenRouter marks it in reasoning_details ("reasoning.summary"),
                # and some model families only ever send one; everything else
                # here is the model's own raw thinking.
                summary = (any(item.get("type") == "reasoning.summary" for item in details)
                           or _summary_only_model(base_url, str(data.get("model") or model or "")))
                message.additional_kwargs["reasoning_kind"] = "summary" if summary else "full"
    except Exception:
        pass


_RESET_HOOKS = []


def register_reset_hook(fn) -> None:
    if fn not in _RESET_HOOKS:
        _RESET_HOOKS.append(fn)


register_reset_hook(gemini_cache.reset_native_reply_refusals)


def reset_llm():
    """Force Amadeus to rebuild its connections (e.g. after a model/key change)."""
    global _LLM_CACHE_GEN
    with _LLM_CACHE_LOCK:
        _LLM_CACHE_GEN += 1
        _LLM_CACHE.clear()
        _LLM_CACHE_URL.clear()
        _LLM_CACHE_PARAMS.clear()
    summary_policy.clear_pause()
    resend_policy.reset_state()
    for fn in list(_RESET_HOOKS):
        try:
            fn()
        except Exception:
            pass


def _is_local_host(base_url: str) -> bool:
    """True for localhost / private-LAN addresses (vs. a public cloud host)."""
    netloc = base_url.split("//", 1)[-1].split("/")[0].lower()
    host = netloc[1:].split("]")[0] if netloc.startswith("[") else netloc.split(":")[0]
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        # Every private range: 10/8, 172.16/12 (172.16-172.31: Docker, WSL,
        # some routers), 192.168/16, loopback, link-local, IPv6 private.
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return addr.is_private or addr.is_loopback or addr.is_link_local


def reasoning_levels() -> dict:
    """The three Reasoning choices with defaults applied (Settings shows these):
    replies_builtin "off", replies_custom "low" on a cloud host / "off" on a
    local or LAN server, translations "off" (MH 2026-10-20)."""
    saved = memory.load_reasoning()
    custom_default = "off" if _is_local_host(_configured_server_url()) else "low"
    return {
        "replies_builtin": saved.get("replies_builtin", "off"),
        "replies_custom": saved.get("replies_custom", custom_default),
        "translations": saved.get("translations", "off"),
    }


def reasoning_for(kind: str) -> str:
    """The level for one kind of call right now: "replies" (her replies, the
    web-search decision, greetings) follows the active brain; "translations"
    (display line, repair passes) is one setting. Anything else: "off"."""
    if kind in ("replies", "translations") and chatgpt_llm.active():
        return chatgpt_llm.selection()["level"]
    try:
        levels = reasoning_levels()
    except Exception:
        return "off"
    if kind == "translations":
        return levels["translations"]
    if kind == "replies":
        return levels["replies_builtin"] if builtin_llm.active() else levels["replies_custom"]
    return "off"


def is_local_server(client) -> bool:
    """True when this client talks to a server on this PC / the LAN (her
    built-in model, the user's own llama-server, ...)."""
    return _is_local_host(str(getattr(client, "openai_api_base", None) or ""))


def context_limits(client, options=None, *, wait=False):
    base_url = str(getattr(client, "openai_api_base", None) or "")
    builtin = bool(getattr(client, "_amadeus_builtin", False))
    return context_window.resolve_limits(
        base_url, str(getattr(client, "model_name", "") or ""),
        local=_is_local_host(base_url),
        builtin_window=builtin_llm.context_window() if builtin else None,
        options=options, wait=wait,
        api_key=_client_key(client) if _is_local_host(base_url) and not builtin else None,
    )


MIN_USABLE_INPUT = 500  # after reply reservation and the planner's safety margin


def usable_prompt_cap(configured, default, limits, reply_allowance):
    """Keep an unusable saved cap for the old model, use Automatic on this one."""
    if configured is not None and context_window.input_ceiling(
            limits, configured, reply_allowance) >= MIN_USABLE_INPUT:
        return configured
    return default


def context_budget_info(client, *, wait=False):
    core, options = context_window.client_options(client)
    builtin = bool(getattr(core, "_amadeus_builtin", False))
    limits = context_limits(core, options, wait=wait)
    if builtin:
        configured, default = builtin_llm.total_budget_info()
    else:
        configured = memory.load_context_budget()
        default = context_window.automatic_cap(limits, local=is_local_server(core))
    return configured, default, limits


def _is_openrouter_host(base_url: str) -> bool:
    return "openrouter.ai" in base_url


def _is_gemini_host(base_url: str) -> bool:
    """True for Google's Gemini API (the OpenAI-compat layer) and for Google
    Vertex AI (the same models, signed in with a JSON key - vertex_auth)."""
    return ("generativelanguage.googleapis.com" in base_url
            or "aiplatform.googleapis.com" in base_url)


def _learn_minimum(base_url, facts, headers):
    """Let each model's own template say whether it always thinks. One that
    can't be read keeps what an earlier check found, else the guess."""
    names = [name for name, fact in facts.items() if fact["state"] not in ("starting", "failed")]
    if not names:
        return
    with ThreadPoolExecutor(max_workers=min(4, len(names))) as pool:
        answers = pool.map(lambda name: context_window.read_template_props(base_url, name, headers), names)
        for name, props in zip(names, answers):
            fact = facts[name]
            before = context_window.listed_local_model(base_url, name)
            if before and before["engine"] != fact["engine"]:
                before = None
            fact["minimum"] = local_server_caps.always_thinks(
                name, props, engine=fact["engine"], listed=before)


def test_server(base_url: str, api_key: str = "", timeout: float = 5.0) -> dict:
    """Probe an OpenAI-compatible server's standard /models endpoint.

    Works for any local server (Unsloth, Ollama, llama.cpp, LM Studio, vLLM)
    or cloud provider (OpenRouter, OpenAI). Returns:
    {"reachable": bool, "models": [model ids], "error": str or None,
     "loading": bool}
    "loading" is True when the server is up but says it is still loading the
    model: HTTP 503 (llama.cpp-style servers answer that while loading) or an
    error reply whose text mentions loading. Servers that load on the first
    request (Ollama, LM Studio) or are unreachable until ready (vLLM) never
    report it - the WebUI covers those with timing.
    """
    url = base_url.rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {(api_key or '').strip() or 'unsloth'}"}
    if "aiplatform.googleapis.com" in base_url:
        # Google Vertex AI has no model list. Ask a free question instead
        # (does the sign-in pass work for this project?) and report
        # "any_model": the callers then accept the model name as typed.
        return _test_vertex(base_url, headers, timeout)
    try:
        response = requests.get(url, headers=headers, timeout=timeout)
    except Exception as exc:
        return {"reachable": False, "models": [], "loading": False,
                "error": f"{type(exc).__name__}: {exc}"}
    if response.status_code == 401 or response.status_code == 403:
        return {"reachable": True, "models": [], "loading": False,
                "error": f"Server is running but rejected the API key (HTTP {response.status_code})"}
    if response.status_code >= 400:
        try:
            body_text = (response.text or "")[:500].lower()
        except Exception:
            body_text = ""
        # Some providers (Google Gemini, xAI) answer a wrong key with HTTP 400.
        if response.status_code == 400 and ("api key" in body_text or "api_key" in body_text
                                            or "api-key" in body_text):
            return {"reachable": True, "models": [], "loading": False,
                    "error": "Server is running but rejected the API key (HTTP 400)"}
        if response.status_code == 503 or "loading" in body_text:
            return {"reachable": True, "models": [], "loading": True,
                    "error": "Server is still loading the model"}
        return {"reachable": True, "models": [], "loading": False,
                "error": f"Server responded with HTTP {response.status_code}"}
    try:
        data = response.json()
    except ValueError:
        return {"reachable": True, "models": [], "loading": False,
                "error": "Server reply was not JSON"}
    models = []
    rows = data.get("data") if isinstance(data, dict) else None
    if _is_local_host(base_url) and isinstance(rows, list) and rows and all(
            isinstance(row, dict) and row.get("owned_by") in local_server_caps.ENGINES for row in rows):
        facts = local_server_caps.catalog(rows)
        _learn_minimum(base_url, facts, headers)
        context_window.remember_local_models(base_url, facts)
        return {"reachable": True, "models": list(facts), "local_models": facts,
                "loading": bool(facts) and all(f["state"] == "starting" for f in facts.values()),
                "error": None}
    if _is_local_host(base_url):
        context_window.remember_local_models(base_url, {})
    for item in rows or []:
        mid = item.get("id") if isinstance(item, dict) else None
        if isinstance(mid, str):
            models.append(mid)
    result = {"reachable": True, "models": models, "loading": False, "error": None}
    if _is_local_host(base_url) and len(models) == 1 and rows[0].get("owned_by") == "llamacpp":
        # llama.cpp with one model: its template answers for it.
        props = context_window.read_template_props(base_url, models[0], headers)
        if local_server_caps.always_thinks(models[0], props):
            result["always_think"] = models
    return result


def _test_vertex(base_url: str, headers: dict, timeout: float) -> dict:
    url = base_url.rstrip("/").rsplit("/endpoints/openapi", 1)[0] + "/endpoints"
    try:
        response = requests.get(url, headers=headers, timeout=timeout)
    except Exception as exc:
        return {"reachable": False, "models": [], "loading": False,
                "error": f"{type(exc).__name__}: {exc}"}
    if response.status_code == 200:
        return {"reachable": True, "models": [], "loading": False, "error": None,
                "any_model": True}
    if response.status_code in (401, 403):
        return {"reachable": True, "models": [], "loading": False,
                "error": f"Google Vertex refused the sign-in (HTTP {response.status_code}) - "
                         "open Settings and save the JSON key again"}
    return {"reachable": True, "models": [], "loading": False,
            "error": f"Server responded with HTTP {response.status_code}"}


def _effective_sampling(base_url: str):
    """(standard_kwargs, extra_body_kwargs, sent_param_names) for this server,
    from the user's Model Sampling settings.

    - Disabled parameters (the default) are NOT sent: the server's own default
      applies, which is exactly what Amadeus did before this feature existed.
    - top_k / min_p / repetition_penalty are local-server-only: strict cloud
      compat layers (notably Gemini's) answer HTTP 400 to unknown fields.
    - Parameters this host has proven it rejects (see
      maybe_strip_rejected_params) are skipped for the rest of the app session.
    - The thinking floor is applied in _build_client once the model and
      reasoning level are known. A saved max_tokens includes reasoning.
    """
    local = _is_local_host(base_url)
    standard, extra = {}, {}
    for name, entry in memory.load_sampling().items():
        if not entry.get("enabled") or entry.get("value") is None:
            continue
        if name in memory.SAMPLING_LOCAL_ONLY and not local:
            continue
        if _REJECTED.get((base_url, name)):
            continue
        value = entry["value"]
        if name == "max_tokens":
            standard["max_tokens"] = int(value)
        elif name in memory.SAMPLING_LOCAL_ONLY:
            extra[name] = value
        else:
            standard[name] = value
    return standard, extra, list(standard) + list(extra)


def rejected_sampling_params(base_url: str) -> list:
    """Sampling params this host rejected during this app session (the
    Settings UI notes them so the user is never flying blind)."""
    return sorted(name for (url, name) in _REJECTED if url == base_url)


_PARAM_REJECT_WORDS = ("unrecognized", "unexpected", "unknown", "invalid",
                       "unsupported", "not supported")
_PARAM_FIELD_WORDS = ("field", "parameter", "property", "argument")


def maybe_strip_rejected_params(exc, model: str) -> bool:
    """Called from chat.py when an LLM call fails.

    If the server rejected one of the sampling parameters we sent (HTTP 400/422
    naming the field, or a generic "unknown field" complaint), remember the
    rejection for this host, force a client rebuild without it, and return
    True so the caller can retry cleanly once. Any other error returns False
    and the caller continues its normal fallback ladder.
    """
    base_url, sent = None, set()
    for key, params in _LLM_CACHE_PARAMS.items():
        if key[0] == model:
            base_url = _LLM_CACHE_URL.get(key) or base_url
            sent.update(params)
    if not base_url or not sent:
        return False
    status = getattr(exc, "status_code", None)
    if status not in (400, 422):
        return False
    text = str(exc).lower()
    if not any(w in text for w in _PARAM_REJECT_WORDS):
        return False
    named = {n for n in sent if n in text}
    if not named and not any(w in text for w in _PARAM_FIELD_WORDS):
        return False  # a 400 about something else; the normal ladder handles it
    victims = named if named else set(sent)
    for name in victims:
        _REJECTED[(base_url, name)] = True
    print(f"[Amadeus] {base_url} rejected sampling parameter(s) {sorted(victims)}; "
          f"disabling them for this app session.")
    reset_llm()
    return True


def reply_timeout(reasoning=None):
    if chatgpt_llm.active():
        return chatgpt_llm.REPLY_TIMEOUT
    return THINKING_REPLY_TIMEOUT if reasoning in THINKING_BUDGETS else REPLY_TIMEOUT


def _client_key(client):
    key = getattr(client, "openai_api_key", None)
    return key.get_secret_value() if hasattr(key, "get_secret_value") else None


# (address, model, framed) of the request this thread or task sent last.
_request_frames = contextvars.ContextVar("request_frames", default=None)


def _output_filter(client):
    """Removes Muse Glimmer's message frames, and nothing for other models."""
    base_url = str(getattr(client, "openai_api_base", None) or "")
    if (not isinstance(client, _ThoughtFreeChatOpenAI) or client._amadeus_builtin
            or not _is_local_host(base_url)):
        return lambda text: text
    # The server's details can be forgotten while it writes the reply.
    sent = _request_frames.get() == (base_url, client.model_name, True)
    if sent or client._local_profile()[1]["frames"]:
        return local_server_caps.visible_text
    return lambda text: text


def summary_output_allowance(client, visible_tokens):
    """Vertex charges its reasoning tokens against the same output limit."""
    if "aiplatform.googleapis.com" in str(getattr(client, "openai_api_base", "") or ""):
        body = getattr(client, "extra_body", None) or {}
        return visible_tokens + THINKING_BUDGETS.get(body.get("reasoning_effort"), 0)
    return visible_tokens


async def _stream_local_summary(client, payload):
    # Own the HTTP client on this event loop. SDK stream cancellation closes
    # the request both while awaiting headers and while reading llama-server SSE.
    with_key = client.openai_api_key.get_secret_value()
    async with AsyncOpenAI(base_url=client.openai_api_base, api_key=with_key,
                           timeout=client.request_timeout, max_retries=0,
                           default_headers=client.default_headers) as http:
        async with await http.chat.completions.create(**payload) as stream:
            text = []
            finish_reason = None
            async for event in stream:
                if event.choices:
                    choice = event.choices[0]
                    if choice.delta.content:
                        text.append(choice.delta.content)
                    finish_reason = choice.finish_reason or finish_reason
            if finish_reason is None:
                raise ValueError("summary stream ended before completion")
            return "".join(text), finish_reason


def invoke_local_summary(client, messages, max_tokens):
    cancellation = reply_jobs.background_cancellation() or reply_jobs.BackgroundCancellation()
    payload = client._get_request_payload(messages, stream=True, max_tokens=max_tokens)
    visible_text = _output_filter(client)

    async def run():
        loop, task = asyncio.get_running_loop(), asyncio.current_task()
        with cancellation.watch(lambda: loop.call_soon_threadsafe(task.cancel)):
            return await _stream_local_summary(client, payload)

    started = time.monotonic()
    error = None
    try:
        text, finish_reason = asyncio.run(run())
        return visible_text(builtin_llm.strip_thoughts(text)), finish_reason
    except (reply_jobs.Cancelled, asyncio.CancelledError):
        error = "Cancelled"
        raise reply_jobs.Cancelled() from None
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        call_log.emit(provider=call_log.provider_name(client.openai_api_base,
                                                     builtin=client._amadeus_builtin),
                      elapsed_s=time.monotonic() - started, error_kind=error)


def get_llm_for(base_url: str, api_key: str, model: str, *, reasoning: str = "off",
                builtin: bool = False, tier: str = None, single_call_timeout=None):
    """Build (cached per server + model + thinking + sampling + tier) a client
    for an explicit server URL and model. Shared by get_llm (main brain) and
    helper_llm (dedicated helper server / built-in helper)."""
    if reasoning not in REASONING_LEVELS:
        reasoning = "off"
    generation = _LLM_CACHE_GEN
    reply_cap = BUILTIN_MAX_TOKENS if builtin else 4096
    resolved_tier = tier if tier in google_tier.TIERS else google_tier.tier_for(
        base_url, model, call_log.current_job())
    if single_call_timeout is not None:
        client, _ = _build_client(
            base_url, api_key, model, reasoning, builtin, reply_cap,
            timeout=single_call_timeout, single_call=True, tier=resolved_tier,
        )
        return client

    sampling_standard, sampling_extra, _ = _effective_sampling(base_url)
    key = (model, base_url, reasoning,
           tuple(sorted(sampling_standard.items())),
           tuple(sorted(sampling_extra.items())),
           resolved_tier, builtin,
           _key_fingerprint(api_key))

    cached = _LLM_CACHE.get(key)
    if cached is not None and _LLM_CACHE_URL.get(key) == base_url:
        return cached

    client, sent_params = _build_client(base_url, api_key, model, reasoning,
                                        builtin=builtin,
                                        reply_cap=reply_cap,
                                        tier=resolved_tier)
    if not builtin:
        context_limits(client, context_window.client_options(client)[1])
    context_window.encoding_for(client)
    with _LLM_CACHE_LOCK:
        if _LLM_CACHE_GEN == generation:
            _LLM_CACHE[key] = client
            _LLM_CACHE_URL[key] = base_url
            _LLM_CACHE_PARAMS[key] = sent_params
    return client


def get_llm(api_key: str, model: str, enable_thinking: bool = False, reasoning: str = None,
            *, single_call_timeout=None, tier: str = None, preview=False):
    """Build (once per model + thinking + sampling settings) and return a
    client that talks
    to your local Unsloth model.

    reasoning = one of REASONING_LEVELS (Settings -> Reasoning: her replies /
    translations; helper calls use "off"). enable_thinking=True is the old
    shape and means "medium".
    """
    if chatgpt_llm.active():
        use_saved = reasoning in chatgpt_llm.chatgpt_auth.REASONING_LEVELS or enable_thinking and reasoning != "off"
        if single_call_timeout is not None:
            return chatgpt_llm.client(use_saved_reasoning=use_saved, timeout=single_call_timeout, single_call=True)
        return chatgpt_llm.client(use_saved_reasoning=use_saved)
    if reasoning not in REASONING_LEVELS:
        reasoning = "medium" if enable_thinking else "off"

    # Re-probe the local server on every call. When the saved port is alive
    # this is a single fast localhost check; it only matters when the port
    # has changed. If the address moved since we built the client, rebuild it
    # so we never keep talking to a dead port.
    # A tray preview can happen many times per file. Use the configured
    # endpoint there. Real calls still rediscover a moved local server.
    base_url = _configured_server_url() if preview else _server_url()
    builtin = builtin_llm.active()
    if builtin:
        model = builtin_llm.model_name()
    return get_llm_for(
        base_url, api_key, model,
        reasoning=reasoning,
        builtin=builtin,
        tier=tier,
        single_call_timeout=single_call_timeout,
    )


def _build_client(base_url, api_key, model, reasoning, builtin, reply_cap,
                  timeout=None, max_tokens=None, single_call=False, tier="standard"):
    """Assemble one client for `base_url` + `model` - the one place every
    Amadeus client is built: get_llm's cached app clients and client_for's
    one-off Settings test clients share these per-host reasoning fields,
    the user's sampling settings and the thought-stripping wrapper, so a
    model that works in chat works in the Settings test, and vice versa.

    `timeout` / `max_tokens` override the built-in ceilings (the test client
    passes 30 s and a small output cap); None keeps them. With thinking on,
    a set cap grows by the thinking budget, exactly like the real clients.
    Returns (client, sent sampling params).
    """
    thinking = reasoning != "off"
    sampling_standard, sampling_extra, sent_params = _effective_sampling(base_url)

    thinking_budget = THINKING_BUDGETS[reasoning] if thinking else 0
    output_cap = reply_cap + thinking_budget
    if thinking and not builtin:
        output_cap = max(4096, output_cap)

    # Local servers still expect *some* key. If Amadeus has none stored yet,
    # send a placeholder - you paste the real one into Amadeus Settings.
    resolved_key = (api_key or "").strip() or "unsloth"

    # The enable_thinking flag is a Qwen3/llama.cpp "chat template" feature.
    # Local servers (Unsloth, vLLM, ...) understand it; public cloud providers
    # may reject unknown body fields, so it is only sent for local/LAN hosts.
    local = _is_local_host(base_url)

    if thinking:
        # The thinking client is BOUNDED on purpose: a hard cap on tokens stops
        # runaway reasoning, and a shorter timeout means a slow or hung
        # reasoning call fails over quickly instead of stalling the whole
        # reply for many minutes. Thinking counts against the output cap
        # (local AND cloud), so the cap is her normal room PLUS the budget.
        kwargs = {
            "model": model,
            "api_key": resolved_key,
            "base_url": base_url,
            "timeout": THINKING_REPLY_TIMEOUT,
            "max_retries": 0,
        }
    else:
        kwargs = {
            "model": model,
            "api_key": resolved_key,
            "base_url": base_url,
            # Local 27B-class models can be SLOW on a cold start: the first real
            # message after a restart prefills her full persona + tool
            # definitions, which can take several minutes before the first token.
            # So this timeout is a GENERATION ceiling, not a "server is dead"
            # probe - a truly dead server is caught in ~1.5s by the port-alive
            # check above, while a slow-but-working reply is allowed to finish
            # instead of being clipped at 120s. If it genuinely never completes,
            # chat.py surfaces a clean error. Tune this single number if you want
            # a shorter/longer ceiling (e.g. 300 = 5 minutes).
            "timeout": REPLY_TIMEOUT,
            "max_retries": 0,
        }
    kwargs["max_tokens"] = output_cap
    extra_body = dict(sampling_extra)
    if builtin and "repetition_penalty" in extra_body:
        # Her llama-server reads "repeat_penalty"; "repetition_penalty" (the
        # Settings name, vLLM's field) was silently ignored (b11400, 2026-12-12).
        extra_body["repeat_penalty"] = extra_body.pop("repetition_penalty")
    if local:
        # llama.cpp / Qwen3-style chat-template flag + a per-request thinking
        # budget (llama-server b11400 honours thinking_budget_tokens; the
        # thoughts come back apart from the reply - --reasoning-format).
        # Ninfer's field is selected from /props when the request is sent.
        extra_body["chat_template_kwargs"] = {"enable_thinking": thinking}
        if thinking:
            extra_body["thinking_budget_tokens"] = thinking_budget
    elif _is_openrouter_host(base_url):
        # OpenRouter's unified field. "minimal" = the lowest level; Gemini 3.8
        # Flash refuses to switch reasoning off completely (2026-10-20).
        extra_body["reasoning"] = {"effort": reasoning if thinking else "minimal"}
    elif "aiplatform.googleapis.com" in base_url:
        # Google Vertex AI: the same field as the Gemini API, but Gemini 3.8
        # Flash there refuses "minimal" ("Thinking level is unsupported",
        # checked live 2026-11-12) - "low" is its lowest level.
        extra_body["reasoning_effort"] = reasoning if thinking else "low"
    elif _is_gemini_host(base_url):
        # Gemini 3 models take thinking level via the compat layer's
        # reasoning_effort field (verified live 2026-09-14: "high" runs ~1000
        # internal reasoning tokens, "low" ~270; the google-scoped
        # thinking_config shape now 400s). The reasoning happens server-side
        # and stays INTERNAL - content (and therefore her UI/voice output)
        # comes back clean. A refusal falls back (_reasoning_fallback).
        extra_body["reasoning_effort"] = reasoning if thinking else "minimal"
    elif thinking:
        # Other cloud services: the common OpenAI-style field; a server that
        # rejects it is handled by maybe_strip_rejected_params / fallback.
        extra_body["reasoning_effort"] = reasoning
    # Google Vertex AI / Gemini API service tier (Standard / Flex / Priority):
    # Vertex receives shared-request-type headers; Gemini Developer API receives
    # service_tier in extra_body. Flex gets a generous timeout ceiling so queued
    # requests are not cut off by the shorter thinking timeout.
    resolved_tier = tier if tier in google_tier.TIERS else "standard"
    gemini_tier_extra = google_tier.gemini_extra_body_for_tier(base_url, resolved_tier)
    if gemini_tier_extra:
        extra_body.update(gemini_tier_extra)
    if extra_body:
        kwargs["extra_body"] = extra_body

    headers = google_tier.vertex_headers_for_tier(base_url, resolved_tier)
    if headers:
        kwargs["default_headers"] = headers

    if resolved_tier == "flex" and timeout is None:
        kwargs["timeout"] = max(float(kwargs["timeout"]), google_tier.FLEX_TIMEOUT_S)

    # User sampling settings (temperature / top_p / presence_penalty, and the
    # user's own output cap when set) override the built-in defaults above.
    if thinking and sampling_standard.get("max_tokens", output_cap) < output_cap:
        # Don't report an ignored override as a user parameter on rejection.
        sampling_standard.pop("max_tokens")
        sent_params.remove("max_tokens")
    kwargs.update(sampling_standard)

    # The Settings test client's short ceilings (timeout, output cap) override
    # the defaults - and any user cap - it just inherited. It must also
    # NEVER retry: with the ~5 s connect ceiling that timeout carries, a dead
    # server answers in ~5 s instead of after the SDK's retry-with-backoff.
    if timeout is not None:
        kwargs["timeout"] = timeout
        kwargs["max_retries"] = 0
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens + (thinking_budget if thinking else 0)

    # The Settings Test client (a timeout is passed) answers at once, no
    # busy-retry waits; the real chat clients wait out a 429 (cloud_retry).
    cls = _QuickTestChatOpenAI if timeout is not None else _ThoughtFreeChatOpenAI
    if single_call:
        cls = _SingleCallChatOpenAI
    client = cls(**kwargs)
    client._amadeus_builtin = builtin
    client._amadeus_tier = resolved_tier
    client._amadeus_reasoning = reasoning
    client._amadeus_managed = timeout is None and not single_call
    return client, sent_params


def _test_client_timeout(total):
    """The Settings test client's timeout with a short CONNECT ceiling (~5 s,
    the openai SDK's own default): a refused or dropped connection must not
    hold the test for the whole `total`, while a slow-but-working model still
    gets it. Uses the installed openai SDK's own httpx Timeout type when
    importable (httpx2 on openai 3.x, then plain httpx); a stack without
    either keeps the plain float (the old behaviour)."""
    if not isinstance(total, (int, float)):
        return total
    import importlib
    for module in ("httpx2", "httpx"):
        try:
            Timeout = getattr(importlib.import_module(module), "Timeout", None)
        except ImportError:
            continue
        if Timeout is not None:
            return Timeout(total, connect=5.0)
    return total


def client_for(base_url: str, api_key: str, model: str, reasoning: str = None,
               timeout: float | None = None, max_tokens: int = 200):
    """A one-off client for a chosen address (Settings -> Custom Model ->
    Test): built the same way as the real chat clients - per-host reasoning
    fields, the user's sampling settings, the thought-stripping wrapper - so
    the test feels like a real reply. It never enters _LLM_CACHE and asks for
    a short answer with a ~5 s connect ceiling, no retries, and a small output
    cap. Local generation has the normal reply timeout.
    reasoning=None = the user's "her replies" level.
    """
    if reasoning is None:
        reasoning = reasoning_for("replies")
    if timeout is None:
        timeout = reply_timeout(reasoning) if _is_local_host(base_url) else TEST_CLOUD_TIMEOUT_S
    if chatgpt_llm.active():
        return chatgpt_llm.client(use_saved_reasoning=reasoning != "off", timeout=timeout)
    if reasoning not in REASONING_LEVELS:
        reasoning = "off"
    client, _ = _build_client(base_url, api_key, model, reasoning,
                              builtin=False, reply_cap=max_tokens,
                              timeout=_test_client_timeout(timeout),
                              max_tokens=max_tokens,
                              tier=google_tier.tier_for(base_url, model, "settings_test"))
    client._amadeus_connection_test = True
    return client
