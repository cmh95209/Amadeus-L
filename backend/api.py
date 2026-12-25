from flask import Flask, abort, request, jsonify, Response, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import outfit_reaction
import origin_guard

from chat import (
    getOutputPacked,
    generate_greeting,
    regenerateReply,
    regenerate_greeting,
    setKey,
    has_api_key,
    resetMemory,
    setLLMModel,
    getLLMModel,
    setPersonality,
    getPersonality,
    reset_llm,
    AmadeusPack,
    _store_greeting_line,
    GreetingSuperseded,
)

import action_lines
import attachments
import chat_search
import gallery
import gifs
import picker
import picker_store
import stickers
import transcribe
import video
import builtin_llm
import builtin_server
import decision_server
import service_control
import decision_install
import ceremony
import client_context
import chatgpt_auth
import chatgpt_llm
import concerns
import context_window
import cross_tab
import display_lang
import greeting_cooldown
import voice_engine
import voice_lang
import defaults_refresh
import feelings
import llm
import memory
import memory_plan_bridge
import remote_access
import restart_control
from update_routes import routes as update_routes
import speech_text
import stats
import summary_policy
import timing
import touch_menu
import touch_reactions
import voice_diag
import voice_gate
import providers
import reply_errors
import reply_feeling
import reply_jobs
import self_awareness
import gemini_cache
import inner_thoughts
import thoughts
import google_tier
import connection_memory
import helper_llm
import vertex_auth
import vertex_priority

from tts import streamVoiceChunks, renderVoiceToPath
import tts as tts_module
import requests

import chat
import json
import logging
import os
import queue
import threading
import uuid
import time
from concurrent.futures import Future
from html import escape
from urllib.parse import unquote
from itertools import chain
from pathlib import Path

# ---- TUNABLES ----
MESSAGE_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg"}  # Formats allowed for replay.

_CALLBACK_PATH = "/auth/callback"

application = Flask(__name__)
application.config["BACKEND_PORT"] = 5050
# Only her own page (this PC, or the user's own Tailscale name) may call the
# backend from a browser; see origin_guard.py (was an open CORS(application)).
origin_guard.install(application)
application.register_blueprint(update_routes)


class _QuietChatGPTCallback(logging.Filter):
    def filter(self, record):
        message = unquote(record.getMessage())
        return _CALLBACK_PATH not in message and memory_plan_bridge.PATH not in message


logging.getLogger("werkzeug").addFilter(_QuietChatGPTCallback())


# LLM provider picker (feature/provider-picker): the provider table and the
# per-provider keys live in providers.py. Its key hooks hand the chosen key
# to the running app - api_key.txt (the memory sidecar reads it) plus the
# in-memory key and a rebuilt client; the clear hook empties it (a provider
# without a key may still work, e.g. local servers).
def _clear_llm_key():
    memory.save_api_key("")
    chat.API_KEY = ""
    reset_llm()


providers.set_key_hook = setKey
providers.clear_key_hook = _clear_llm_key


# "Last seen" presence (2026-10-15, memory.record_presence): every greeting
# request means the user is in the app. It is recorded AFTER the request has
# run, so the greeting itself measured the user's PREVIOUS visit, not the
# one it is starting. Never breaks a response.
import re as _re
_PRESENCE_PATHS = _re.compile(
    r"^/(greet|conversations/\d+/(?:greet|poke)|greetings/\d+/regenerate)$")


@application.after_request
def _record_presence_after_greeting(response):
    if request.method == "POST" and _PRESENCE_PATHS.match(request.path or ""):
        try:
            # Not during the first-launch ceremony: nothing may touch the
            # store before she is online (her wake-up is a first meeting
            # anyway), and the ceremony guards promise exactly that.
            if memory.load_ceremony_state() == memory.CEREMONY_DONE:
                memory.record_presence()
        except Exception as exc:
            print("[Flask] Presence not recorded:", repr(exc))
    return response


# pre: the WebUI window is visible (it pings on an interval and when the
#      window comes back into view)
# post: the current visit is extended, or a new one started; 200 {"ok": true}
@application.route("/presence", methods=["POST"])
def presence():
    body = request.get_json(silent=True)
    conv = body.get("conversation_id") if isinstance(body, dict) else None
    if not (isinstance(conv, int) and not isinstance(conv, bool)):
        conv = None
    if memory.load_ceremony_state() != memory.CEREMONY_DONE:
        return jsonify({"ok": True, "recorded": False})  # first launch: no store
    try:
        memory.record_presence(conv)
    except Exception as exc:
        print("[Flask] Presence not recorded:", repr(exc))
        return jsonify({"ok": False}), 500
    return jsonify({"ok": True})


# Settings -> System (2026-11-01): the live state of her parts and the
# latest restart (restart_control.py).
@application.route("/system/status", methods=["GET"])
def system_status_route():
    report = restart_control.system_status()
    report["services"] = service_control.status(report)
    return jsonify(report)


@application.route("/system/service", methods=["POST"])
def system_service_route():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"message": "Expected a service and action."}), 400
    try:
        if service_control.request(data.get("part"), data.get("action")):
            return jsonify({"ok": True})
    except ValueError:
        return jsonify({"message": "Invalid service request."}), 400
    except (OSError, LookupError):
        return jsonify({"message": "Service unavailable."}), 409
    return jsonify({"message": "Service busy or unavailable."}), 409


# pre: Amadeus was started by its launcher (AMADEUS_LAUNCHER_DIR is set)
# post: a restart request is left for the launcher, which restarts her brain
#       (this process), voice and memory within a second; 200 with the
#       starting status. No launcher -> 409; one already running -> 409.
@application.route("/system/restart", methods=["POST"])
def system_restart_route():
    try:
        result = service_control.restart()
    except OSError as exc:
        print("[Flask] Restart request failed:", repr(exc))
        return jsonify({"message": "Could not ask for a restart."}), 500
    if not result["ok"]:
        message = ("Restart works only when Amadeus was started with its launcher."
                   if result["reason"] == "no-launcher"
                   else "She is already restarting.")
        return jsonify({"message": message, "reason": result["reason"]}), 409
    print("[Flask] Restart requested from Settings.")
    return jsonify({"ok": True, "restart": result["status"]})


# pre: Amadeus was started by a launcher that can shut down (2026-11-06)
# post: a shutdown request is left for the launcher, which stops her brain,
#       voice, memory and web page within a second and closes its window;
#       200. No such launcher -> 409.
@application.route("/system/shutdown", methods=["POST"])
def system_shutdown_route():
    try:
        result = restart_control.request_shutdown()
    except OSError as exc:
        print("[Flask] Shutdown request failed:", repr(exc))
        return jsonify({"message": "Could not ask for a shutdown."}), 500
    if not result["ok"]:
        return jsonify({"message": "Shut down works only when Amadeus was started "
                                   "with its launcher (start it once more after this update).",
                        "reason": result["reason"]}), 409
    print("[Flask] Shutdown requested from Settings.")
    return jsonify({"ok": True})


# Remote access (remote_access.py, settings tab "Mobile and remote access"):
#   GET  /remote/access   this PC's Tailscale address and whether Funnel is on
#   POST /remote/setup    {"action": "on" | "off"} runs the two fixed `tailscale
#                         serve` commands - only from this PC itself: through
#                         `tailscale serve` a phone's request also arrives from
#                         127.0.0.1, but with the forwarding headers added.
_FORWARDED_HEADERS = ("X-Forwarded-For", "Tailscale-User-Login", "Forwarded")


def _from_this_pc() -> bool:
    return (request.remote_addr in ("127.0.0.1", "::1")
            and not any(request.headers.get(h) for h in _FORWARDED_HEADERS))


@application.route("/self-awareness/status", methods=["GET"])
def self_awareness_status():
    if not _from_this_pc():
        abort(403)
    response = jsonify(self_awareness.safe_call(self_awareness.status, fallback=self_awareness.empty_status))
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/remote/access", methods=["GET"])
def get_remote_access():
    response = jsonify(remote_access.access())
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/remote/setup", methods=["POST"])
def remote_setup_route():
    if not _from_this_pc():
        return jsonify({"message": "Remote access can only be changed on the PC itself."}), 403
    action = (request.get_json(silent=True) or {}).get("action")
    if action not in ("on", "off"):
        return jsonify({"message": 'action must be "on" or "off"'}), 400
    result = remote_access.turn_on() if action == "on" else remote_access.turn_off()
    print(f"[Flask] Remote access {action}: {'ok' if result['ok'] else result['reason']}")
    return jsonify(result)

_speech_requests: dict[str, tuple[float, str, int | None]] = {}
_speech_requests_lock = threading.Lock()
# One wake-up at a time (see _serve_wake_up): generation takes seconds, and
# a settings-save re-fire landing mid-generation would otherwise start a
# second wake-up and double her first line.
_wake_gate = threading.Lock()


def _unlink_voice(assistant_id) -> None:
    """Best-effort removal of a message's saved voice files (the Japanese
    clip and any voice-language variants, voice_lang.clip_name)."""
    try:
        generated = Path(__file__).resolve().parent / "generated"
        mid = int(assistant_id)
        for path in [generated / f"voice_{mid}.wav",
                     *generated.glob(f"voice_{mid}_*.wav")]:
            if path.exists():
                path.unlink()
    except (OSError, ValueError, TypeError):
        pass


def _model_not_found_message() -> str:
    """Plain-English 'the model name is wrong' message for a 404 from the
    model endpoint. The raw exception names (NotFound / OpenAIModelNotFound)
    are jargon to a user; the actionable fact is the model name in Settings -
    retrying never fixes it. A batch-only model id ("...:batch") gets a
    dedicated hint: OpenRouter lists those names and a test-connection can
    even find them, yet chat can't use them (results arrive up to 24 h
    later). This is the 2026-10-07 fresh-VM incident: an evening chasing a
    cryptic 404 that was just a ":batch" suffix in the model name."""
    try:
        current = getLLMModel().strip()
    except Exception:
        current = ""
    if current.endswith(":batch"):
        return (
            f'The server has no usable chat model named "{current}": names ending '
            'in ":batch" are batch-only (OpenRouter serves them only through its '
            'batch service, with results up to 24 h later). Pick the same model '
            'WITHOUT the ":batch" suffix in Settings.'
        )
    return (
        "The server says it has no model by the name configured in Settings"
        + (f' ("{current}")' if current else "")
        + " - check or correct the model name there. Retrying will not fix it."
    )


def _model_server_address() -> str:
    """The model server Amadeus is using: the built-in one when that mode is
    on, else the saved address (or the auto-detected local port)."""
    if chatgpt_llm.active():
        return chatgpt_auth.RESOURCE
    if builtin_llm.active():
        return builtin_llm.server_url()
    return memory.load_llm_server() or llm._server_url()


def _provider_name() -> str:
    """The active connection's display name for error messages ("Google
    Vertex AI", "OpenRouter"...); '' for a local auto-detected or custom
    server (the message then says "the model server")."""
    try:
        pid = providers.active_id()
        if pid in ("auto", "custom"):
            return ""
        row = providers.get(pid)
        label = (row or {}).get("label", "")
        return _re.sub(r"\s*\([^)]*\)\s*$", "", label).strip()
    except Exception:
        return ""


def _model_size_in_the_way() -> int:
    """Her local model's context size when a higher prompt cap would not help,
    else 0. A cloud model's size is not the user's to change."""
    try:
        client = chat._reply_llm()
        if not chat._is_local(client):
            return 0
        configured, default, limits = llm.context_budget_info(client)
        reserve = context_window.reply_allowance(*context_window.client_options(client))
        cap = llm.usable_prompt_cap(configured, default, limits, reserve)
        return limits.total if limits.total and limits.total <= cap else 0
    except Exception:
        return 0


def _llm_error_message(exc: Exception) -> str:
    """Translate a model-server failure into a plain-English message: what
    happened, the HTTP code and the provider's own reason (reply_errors)."""
    if isinstance(exc, context_window.PromptTooLarge):
        size = exc.size or _model_size_in_the_way()
        least = context_window.suggested_size(size) if size else 0
        if least:
            return reply_errors.Coded(
                f"Her model can only hold {size:,} tokens, and this request needs more. Shorten the "
                "message or its attachments, or give the model a larger context size. She needs at "
                f"least {least:,}.",
                "error.modelContextTooSmall", {"size": f"{size:,}", "least": f"{least:,}"})
        if size or exc.size is not None:
            return reply_errors.Coded(
                "This request is too large for her model's context size. Shorten the message or its "
                "attachments, or give the model a larger context size.",
                "error.modelContextFull")
        return reply_errors.Coded(
            "This request exceeds the available context. Shorten the message or its "
            "attachments, or increase the prompt cap in Settings.",
            "error.contextTooLarge",
        )
    cause = exc.cause if isinstance(exc, reply_errors.ReplyFailed) else exc
    if isinstance(cause, chatgpt_llm.ChatGPTError):
        return str(cause)
    if isinstance(exc, reply_errors.ReplyFailed):
        try:
            model = getLLMModel().strip()
        except Exception:
            model = ""
        return reply_errors.describe_failure(
            exc, _provider_name(), model, fallback=_llm_error_message_plain)
    return _llm_error_message_plain(exc)


def _with_code(status: int, label: str, text: str, kind: str = "") -> str:
    who = _provider_name() or reply_errors.GENERIC_SERVER
    out = f"Error {status} ({label}) from {who}: {text}"
    if not kind:
        return out
    return reply_errors.Coded(out, "error.status", {"status": status, "kind": kind,
                                                    "who": who, "model": "", "reason": ""})


def _error_json(exc: Exception) -> dict:
    """The JSON body of a failed reply: the English message plus its code for
    the page's translation (reply_errors.Coded)."""
    return reply_errors.coded_fields(_llm_error_message(exc))


def _llm_error_response(exc: Exception):
    status = 413 if isinstance(exc, context_window.PromptTooLarge) else 502
    return jsonify(_error_json(exc)), status


def _llm_error_message_plain(exc: Exception) -> str:
    if reply_errors.is_timeout(exc):
        return reply_errors.Coded(
            "The model server took too long to respond. Is it busy or overloaded?", "error.timeout")
    if isinstance(exc, getattr(llm, "LocalModelMismatch", ())):
        return reply_errors.Coded(str(exc), "error.local_model_missing")
    try:
        import openai
        if isinstance(exc, openai.NotFoundError):
            return _with_code(404, "model not found", _model_not_found_message())
        if isinstance(exc, openai.APIConnectionError):
            if builtin_llm.active():
                if builtin_llm.model_missing():
                    return reply_errors.Coded(
                        "Her built-in model is not installed yet. Run the installer "
                        "again - it continues the download where it stopped.", "error.builtin_missing")
                state = builtin_server.status()["state"]
                if state == "unloaded":
                    return reply_errors.Coded(
                        "Her built-in model is not loaded. Load it in Settings -> "
                        "Connection.", "error.builtin_unloaded")
                if state == "failed":
                    return reply_errors.Coded(
                        "Her built-in model could not load - see Settings -> "
                        "Connection for why.", "error.builtin_failed")
                return reply_errors.Coded(
                    "Can't reach her built-in model. It may still be loading - "
                    "Settings -> Connection shows how it is doing.", "error.builtin_loading")
            return reply_errors.Coded(
                f"Can't reach the model server at {llm._server_url()}. Is it running?",
                "error.unreachable", {"url": llm._server_url()})
        if isinstance(exc, openai.AuthenticationError):
            return _with_code(401, "key rejected",
                              "the API key was rejected. Check it in Settings.", kind="401")
    except Exception:
        pass
    try:
        model = getLLMModel().strip()
    except Exception:
        model = ""
    coded = reply_errors.describe(exc, _provider_name(), model)
    if coded and reply_errors.http_status(exc) != 404:
        return coded
    try:
        # langchain re-raises an OpenAI 404 as its own exception type (it is
        # a subclass of openai.NotFoundError, so the check above usually
        # already caught it; this covers versions where it is not).
        try:
            from langchain_openai import OpenAIModelNotFoundError
        except ImportError:  # older/newer versions nest it
            from langchain_openai.chat_models.base import OpenAIModelNotFoundError
        if isinstance(exc, OpenAIModelNotFoundError):
            return _with_code(404, "model not found", _model_not_found_message())
    except Exception:
        pass
    if coded:  # a 404 that is not a model-endpoint NotFound (rare)
        return coded
    return f"The model did not return a usable reply ({type(exc).__name__}). Please try again."

# pre:
# - JSON body contains an "key" field
#
# post:
# - updates the active API key if provided
# - returns status indicating success or error
from typing import Dict

@application.route("/set_key", methods=["POST"])
def set_api_key():
    print("[Flask] /set_key route triggered")  # ← add this
    data = request.get_json(silent=True)
    key = data.get("key") if isinstance(data, dict) else None
    if isinstance(key, str) and key.strip():
        try:
            setKey(key.strip())
        except OSError:
            return jsonify({"message": "Could not save API key"}), 500
        return jsonify({"status": "ok", "message": "API key received"})
    else:
        return jsonify({"status": "error", "message": "No key received"}), 400


@application.route("/api_key_status", methods=["GET"])
def api_key_status():
    response = jsonify({"configured": has_api_key()})
    response.headers["Cache-Control"] = "no-store"
    return response

def _register_speech(speech_id, jps_text, assistant_id, fixed_english="", expect_voice=True) -> None:
    """Give the browser a single-use speech id. The browser then opens the
    streaming WAV endpoint, so the same sound that reaches the speakers also
    drives the Live2D analyser/lip sync. Entries expire after 5 minutes and
    the table never grows past 20 pending speeches. `fixed_english` is the
    English key of one of her pre-written lines (ceremony), so /speech can
    speak its translation in the voice language; "" for a generated reply
    (its display line is looked up in the store at /speech time)."""
    with _speech_requests_lock:
        now = time.monotonic()
        for expired in [key for key, item in _speech_requests.items() if now - item[0] > 300]:
            _speech_requests.pop(expired, None)
        _speech_requests[speech_id] = (now, jps_text, assistant_id, fixed_english)
        while len(_speech_requests) > 20:
            _speech_requests.pop(next(iter(_speech_requests)))
    if expect_voice and voice_engine.is_enabled():
        voice_gate.expect(speech_id)


def _speech_display_line(assistant_id):
    try:
        return memory.get_message_content(assistant_id) or ""
    except Exception:
        return ""


def _voice_for_speech(jps_text, assistant_id, fixed_english=""):
    """(the text her voice speaks, the engine language), decided AT REQUEST
    TIME through voice_lang: the voice language may have changed since the
    speech id was minted. Another language
    uses the reply's saved display line when it exists yet, else translates
    the Japanese line itself (the "start voice early" mode). A translation
    failure falls back to the cleaned Japanese dialogue."""
    display_line = (_speech_display_line(assistant_id)
                    if assistant_id and not fixed_english and voice_lang.get() != "ja" else "")
    try:
        return voice_lang.voice_text(jps_text, display_line,
                                     message_id=assistant_id,
                                     fixed_english=fixed_english)
    except Exception as exc:
        print(f"[Flask] Voice language failed, speaking Japanese: {exc!r}")
        return voice_lang.clean(jps_text), "ja"


def _speech_clip_name(assistant_id, lang, japanese):
    marked = action_lines.ambiguous_for_voice(japanese)
    if not marked and lang != "ja":
        marked = action_lines.ambiguous_for_voice(_speech_display_line(assistant_id))
    return voice_lang.clip_name(assistant_id, lang, speech_only=marked)


_SILENT_SAMPLE_RATE = 24000
_SILENT_DURATION_S = 0.1


def _silent_speech():
    from io import BytesIO
    import wave

    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, _SILENT_SAMPLE_RATE, 0, "NONE", ""))
        wav.writeframes(bytes(int(_SILENT_SAMPLE_RATE * _SILENT_DURATION_S) * wav.getsampwidth()))
    return Response(output.getvalue(), mimetype="audio/wav", headers={"Cache-Control": "no-store"})


# POST / streams events. Live clients also receive progress and can cancel.
# Packed replies send both lines in "reply" (web on, or cloud with web off,
# no early voice and a non-Japanese display language). Voice-first replies
# send "voice" after saving the Japanese line, then "text" for display.
# The legacy English field names also carry other display languages.
# Web searches can emit status and an aside before the final reply.
# A web-ON reply can take several seconds (search, reading the pages), so it
# streams what is really happening: status steps (searching / found / reading
# / picking out what matters / thinking - only when the step happens), her
# "hold on, let me check" line the moment it is ready, then the reply (the
# same fields the old single JSON had), or an error. text/event-stream:
#     data: {"phase": "status", "step", "text"}
#     data: {"phase": "aside", "assistant_id", "response", "japanese", "speech_id"}
#     data: {"phase": "reply", ...}            (last)
#     data: {"phase": "error", "message"}      (last)
SSE_KEEPALIVE = 15.0   # seconds between keep-alive comments


def _sse(payload: dict) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"


def _sse_response(events):
    response = Response(events, mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-store"
    return response


_LIVE_TERMINAL = {"reply", "text", "error", "cancelled", "superseded"}


def _live_events(events, *, on_disconnect=None, show_slow=True):
    slow_at = time.monotonic() + reply_jobs.SLOW_REPLY_S if show_slow else None
    finished = False
    try:
        while True:
            if slow_at is not None and time.monotonic() >= slow_at:
                yield _sse({"phase": "status", "step": "slow", "text": ""})
                slow_at = None
            timeout = SSE_KEEPALIVE if slow_at is None else min(
                SSE_KEEPALIVE, max(0.0, slow_at - time.monotonic()))
            try:
                event = events.get(timeout=timeout)
            except queue.Empty:
                if slow_at is None or time.monotonic() < slow_at:
                    yield ": keep-alive\n\n"
                continue
            finished = event["phase"] in _LIVE_TERMINAL
            yield _sse(event)
            if finished:
                return
    except GeneratorExit:
        if on_disconnect is not None and not finished:
            on_disconnect()
        raise


def _status_event(step, text):
    return {"phase": "status", "step": step, "text": text}


def _live_reply_stream(job, run):
    events = queue.Queue()
    job.on_cancel = lambda: events.put({"phase": "cancelled"})
    job.listen(lambda step, text: events.put(
        {"phase": "ready", "job_id": job.id, "user_id": job.anchor_id}
        if step == "ready" else _status_event(step, text)))

    def runner():
        terminal = None
        timing.start_reports()
        try:
            with reply_jobs.work(job):
                for event in run(events.put):
                    if event["phase"] in _LIVE_TERMINAL:
                        terminal = event
                    else:
                        events.put(event)
        except reply_jobs.Cancelled:
            if job.state != "cancelled":
                terminal = {"phase": "cancelled"}
        except Exception as exc:
            try:
                state = reply_jobs.fail(job)
            except Exception as outcome_error:
                state, exc = "failed", outcome_error
            if state != "cancelled":
                print("[Flask] LLM failure during live reply:", type(exc).__name__)
                terminal = {"phase": "error", **_error_json(exc)}
        finally:
            if terminal is None or not terminal.get("incomplete"):
                reply_jobs.finish(job)
        if terminal is not None:
            events.put(terminal)

    threading.Thread(target=runner, daemon=True).start()
    return _sse_response(_live_events(events))


def _emit_aside(emit, assistant_id, pack):
    speech_id = uuid.uuid4().hex

    def register():
        _register_speech(speech_id, pack.assistant_reply_JPS, assistant_id)
        return speech_id

    def revoke(key):
        with _speech_requests_lock:
            _speech_requests.pop(key, None)

    reply_jobs.effect(register, revoke)
    emit({"phase": "aside", "assistant_id": assistant_id, "response": pack.assistant_reply_ENG,
          "japanese": pack.assistant_reply_JPS, "speech_id": speech_id,
          **_thoughts_field(assistant_id)})


def _web_stream(work, finish, with_aside: bool, job=None):
    """Run `work()` (one reply, in a worker thread) and stream its progress;
    `finish(result)` builds the final "reply" event."""
    events = queue.Queue()

    def on_aside(assistant_id, pack):
        _emit_aside(lambda event: events.put(("aside", event)), assistant_id, pack)

    def runner():
        chat._turn.progress = lambda step, text: events.put(
            ("status", {"phase": "status", "step": step, "text": text}))
        chat._turn.aside_emit = on_aside if with_aside else None
        try:
            if job is None:
                result = work()
            else:
                with reply_jobs.work(job):
                    result = work()
        except Exception as exc:          # noqa: BLE001 - reported to the screen
            events.put(("error", exc))
        else:
            events.put(("done", result))
        finally:
            chat._turn.progress = None
            chat._turn.aside_emit = None
            if job is not None:
                reply_jobs.finish(job)

    threading.Thread(target=runner, daemon=True).start()

    def generate():
        while True:
            try:
                kind, payload = events.get(timeout=SSE_KEEPALIVE)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if kind in ("status", "aside"):
                yield _sse(payload)
            elif kind == "error":
                print("[Flask] LLM failure (web stream):", repr(payload))
                yield _sse({"phase": "error", **_error_json(payload)})
                return
            else:
                yield _sse(finish(payload))
                return

    return _sse_response(generate())


# --- Pictures the user attaches (attachments Phase 1, 2026-10-26) --------------
# POST /attachments uploads on attach (one "card" per file, not sent yet);
# the send carries their ids ("attachment_ids") on POST /. See attachments.py.
def _check_attachments_for_send(ids, user_input, conversation_id=None):
    """A reason this send can't go (plain words), or None."""
    if not isinstance(ids, list) or not all(type(i) is int for i in ids):
        return "Bad attachment list."
    waiting = attachments.pending(ids)
    if ids and not waiting:
        return "Those pictures are no longer available - attach them again."
    for r in waiting:
        if r["kind"] != "video":
            continue
        # The screen sends only ready videos; another tab may be quicker.
        state = video.load_meta(r).get("state")
        if state == video.FAILED:
            return "This video could not be prepared - take it off and send the rest."
        if state != video.READY:
            return "This video is still being prepared - send it once its card says it is ready."
    if not waiting and not (user_input or "").strip():
        return "Nothing to send."
    ok, limit = attachments.fits(ids, conversation_id)
    if not ok:
        if any(r["kind"] == "video" for r in waiting):
            return ("There is no room for this video with what is on her desk. Take something "
                    "off her desk first, or send it on its own.")
        if any(r["kind"] == "document" for r in waiting):
            return ("There is no room for this with what is on her desk. Take something off "
                    "her desk first, or send fewer files.")
        return (f"That is more pictures than her current model can hold at once (about "
                f"{limit}, counting the ones on her desk). Take some off her desk or send fewer.")
    return None


@application.route("/attachments", methods=["POST"])
def upload_attachments():
    files = request.files.getlist("file") or request.files.getlist("files")
    if not files:
        return jsonify({"message": "No file received"}), 400
    conv = request.form.get("conversation_id", type=int)
    items = []
    for f in files:
        name = f.filename or "picture"
        data = f.read(attachments.MAX_FILE_BYTES + 1)
        try:
            row = attachments.save_upload(name, data, conv)
            # A document too long to read in full: her reading notes start now
            # (Phase 4b), the card shows the progress.
            if attachments.maybe_start_notes(row, conv):
                row = attachments.get(row["id"])
            items.append({"ok": True, **attachments.card(row, conv)})
        except attachments.AttachmentError as exc:
            items.append({"ok": False, "name": attachments._clean_name(name),
                          "error": exc.code, "message": str(exc)})
        except Exception as exc:
            print("[Flask] Attachment upload failed:", repr(exc))
            items.append({"ok": False, "name": attachments._clean_name(name),
                          "error": "failed", "message": "This file could not be saved."})
    return jsonify({"status": "ok", "items": items,
                    "room": attachments.room_left(conv)})


# --- Videos (video plan Phase 1, 2026-11-03) -----------------------------------
# Uploaded in pieces so a big phone video survives a dropped connection:
# POST /attachments/video {"name", "size", "conversation_id"} -> upload id;
# PUT /attachments/video/<id>?offset=N (raw bytes, at most "piece");
# GET /attachments/video/<id> -> how much arrived (to go on after a drop);
# POST /attachments/video/<id>/done -> the card (preparing starts);
# DELETE /attachments/video/<id> -> cancel. See video.py.
def _video_error(exc, name=""):
    return jsonify({"ok": False, "name": name, "error": exc.code, "message": str(exc)}), 400


@application.route("/attachments/video", methods=["POST"])
def video_upload_start():
    data = request.get_json(silent=True) or {}
    name = data.get("name") or "video.mp4"
    conv = data.get("conversation_id")
    try:
        return jsonify({"ok": True, **video.start_upload(
            name, data.get("size"), int(conv) if isinstance(conv, int) else None)})
    except attachments.AttachmentError as exc:
        return _video_error(exc, attachments._clean_name(name))


@application.route("/attachments/video/<upload_id>", methods=["GET"])
def video_upload_status(upload_id):
    try:
        return jsonify({"ok": True, **video.upload_status(upload_id)})
    except attachments.AttachmentError as exc:
        return _video_error(exc)


@application.route("/attachments/video/<upload_id>", methods=["PUT"])
def video_upload_piece(upload_id):
    offset = request.args.get("offset", type=int)
    if request.content_length is not None and request.content_length > video.PIECE_MAX:
        return jsonify({"ok": False, "error": "piece_too_big",
                        "message": "This piece is too big."}), 413
    data = request.stream.read(video.PIECE_MAX + 1)
    if len(data) > video.PIECE_MAX:
        return jsonify({"ok": False, "error": "piece_too_big",
                        "message": "This piece is too big."}), 413
    try:
        out = video.add_piece(upload_id, offset, data)
    except attachments.AttachmentError as exc:
        return _video_error(exc)
    return jsonify(out), (200 if out["ok"] else 409)


@application.route("/attachments/video/<upload_id>/done", methods=["POST"])
def video_upload_done(upload_id):
    try:
        row = video.finish_upload(upload_id)
    except attachments.AttachmentError as exc:
        return _video_error(exc)
    except Exception as exc:
        print("[Flask] Video upload failed:", repr(exc))
        video.cancel_upload(upload_id)
        return jsonify({"ok": False, "error": "failed",
                        "message": "This video could not be saved."}), 500
    conv = row.get("conversation_id")
    return jsonify({"ok": True, **attachments.card(row, conv), "room": attachments.room_left(conv)})


@application.route("/attachments/video/<upload_id>", methods=["DELETE"])
def video_upload_cancel(upload_id):
    try:
        video.cancel_upload(upload_id)
    except attachments.AttachmentError as exc:
        return _video_error(exc)
    return jsonify({"ok": True})


# The speech model for videos (V2 a: a one-time download the user agrees to).
@application.route("/attachments/speech-model", methods=["GET"])
def speech_model_status():
    return jsonify({"status": "ok", **transcribe.status()})


@application.route("/attachments/speech-model", methods=["POST"])
def speech_model_download():
    return jsonify({"status": "ok", **transcribe.start_download()})


@application.route("/attachments/<int:attachment_id>", methods=["DELETE"])
@chatgpt_llm.background_task
def remove_attachment(attachment_id):
    row = attachments.get(attachment_id)
    result = attachments.remove(attachment_id)
    if not result:
        return jsonify({"message": "Attachment not found"}), 404
    out = {"status": "ok", "result": result}
    # ?react=1: a card taken back after her reaction to it - she notices it
    # in her own words (MH 2026-10-27). Never blocks the removal itself.
    if (result == "deleted" and row is not None and row.get("message_id") is None and not row.get("detached")
            and request.args.get("react") == "1"
            and chatgpt_llm.background_allowed() and has_api_key()):
        conv = row.get("conversation_id")
        try:
            line = None if reply_jobs.current(conv) else chat.generate_withdraw_reaction(
                row, conv, client=client_context.request_device(request.args.get("client"), request.headers))
        except GreetingSuperseded:
            line = None
        except Exception as exc:
            print("[Flask] Withdraw reaction failed:", repr(exc))
            line = None
        if line:
            pack, assistant_id, conv_id = line
            speech_id = uuid.uuid4().hex
            _register_speech(speech_id, pack.assistant_reply_JPS, assistant_id)
            out["reaction"] = {"response": pack.assistant_reply_ENG,
                               "japanese": pack.assistant_reply_JPS, "speech_id": speech_id,
                               "assistant_id": assistant_id, "conversation_id": conv_id,
                               **_thoughts_field(assistant_id)}
    return jsonify(out)


def _send_attachment_file(attachment_id, thumb, original=False):
    full = attachments.file_path(attachment_id, thumb=thumb, original=original)
    if not full:
        return jsonify({"message": "Attachment not found"}), 404
    row = attachments.get(attachment_id)
    if row and row["kind"] == "document":
        # A document's own file never runs in the browser (an .html one could):
        # a PDF opens in its viewer, the text as plain text, anything else is
        # downloaded under its own name.
        if not original:
            response = send_from_directory(str(Path(full).parent), Path(full).name,
                                           mimetype="text/plain; charset=utf-8")
        elif row.get("mime") == "application/pdf":
            response = send_from_directory(str(Path(full).parent), Path(full).name,
                                           mimetype="application/pdf",
                                           download_name=row.get("name") or "document.pdf")
        else:
            response = send_from_directory(str(Path(full).parent), Path(full).name,
                                           as_attachment=True,
                                           download_name=row.get("name") or Path(full).name)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, max-age=3600"
        return response
    animation_mime = None
    if original and row and row.get("kind") == "video" and row.get("media_type"):
        animation_mime = {".gif": "image/gif", ".webp": "image/webp"}.get(Path(full).suffix)
    response = send_from_directory(str(Path(full).parent), Path(full).name,
                                   conditional=True, mimetype=animation_mime)
    response.headers["Cache-Control"] = "private, max-age=3600"
    return response


# The global origin and ChatGPT device checks also cover the picker routes.
def _picker_json():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise picker_store.PickerError("picker_invalid_request")
    return data


@application.errorhandler(picker_store.PickerError)
def _picker_error(exc):
    return jsonify({"status": "error", "error": exc.code}), exc.status


@application.route("/picker/online/<operation>", methods=["GET"])
def picker_online(operation):
    kind = request.args.get("kind", "gif")
    lang = request.args.get("lang")
    if operation == "categories":
        return jsonify(gifs.categories(kind, lang))
    page = request.args.get("page", "1")
    if not page.isascii() or not page.isdecimal() or len(page) > len(str(gifs.MAX_PAGE)):
        raise picker_store.PickerError("picker_invalid_page")
    if operation == "search":
        return jsonify(gifs.search(request.args.get("q"), kind, lang, int(page)))
    if operation == "trending":
        return jsonify(gifs.trending(kind, lang, int(page)))
    raise picker_store.PickerError("picker_invalid_operation", 404)


@application.route("/picker/state", methods=["GET"])
def picker_state():
    return jsonify(picker.state())


@application.route("/picker/recent", methods=["POST"])
def picker_add_recent():
    return jsonify(picker.add_recent(_picker_json()))


@application.route("/picker/favourite", methods=["POST"])
def picker_favourite():
    return jsonify(picker.toggle_favourite(_picker_json()))


@application.route("/picker/setting", methods=["GET", "POST"])
def picker_setting():
    enabled = gifs.enabled() if request.method == "GET" else gifs.set_enabled(_picker_json().get("enabled"))
    return jsonify({"status": "ok", "enabled": enabled})


@application.route("/picker/packs", methods=["GET"])
def picker_packs():
    return jsonify({"status": "ok", "packs": stickers.list_packs(request.args.get("q", ""))})


@application.route("/picker/packs", methods=["POST"])
@application.route("/picker/packs/import", methods=["POST"], defaults={"require_files": True})
def picker_create_pack(require_files=False):
    request.max_content_length = stickers.MAX_IMPORT_REQUEST_BYTES
    try:
        if request.is_json:
            data = _picker_json()
            files, name, folder = [], data.get("name"), None
        else:
            files = request.files.getlist("files") or request.files.getlist("file")
            name, folder = request.form.get("name"), request.form.get("folder")
    except RequestEntityTooLarge:
        raise picker_store.PickerError("picker_pack_limit", 413) from None
    return jsonify({"status": "ok", "pack": stickers.create_pack(files, name, folder, require_files)}), 201


@application.route("/picker/packs/reorder", methods=["POST"])
def picker_reorder_packs():
    return jsonify({"status": "ok", "packs": stickers.reorder_packs(_picker_json().get("ids"))})


@application.route("/picker/packs/<pack_id>", methods=["PATCH", "DELETE"])
def picker_edit_pack(pack_id):
    if request.method == "DELETE":
        stickers.remove_pack(pack_id)
        return jsonify({"status": "ok"})
    return jsonify({"status": "ok", "pack": stickers.update_pack(pack_id, _picker_json())})


@application.route("/picker/packs/<pack_id>/stickers/<file>", methods=["PATCH", "DELETE"])
def picker_edit_sticker(pack_id, file):
    if request.method == "DELETE":
        return jsonify({"status": "ok", "pack": stickers.remove_sticker(pack_id, file)})
    return jsonify({"status": "ok", "sticker": stickers.update_sticker(pack_id, file, _picker_json())})


def _picker_file(path):
    response = send_from_directory(str(path.parent), path.name, conditional=True)
    response.headers["Cache-Control"] = "private, max-age=3600"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@application.route("/picker/packs/<pack_id>/stickers/<file>/<size>", methods=["GET"])
def picker_sticker_file(pack_id, file, size):
    if size not in ("thumb", "full"):
        raise picker_store.PickerError("picker_sticker_not_found", 404)
    return _picker_file(stickers.file_path(pack_id, file, thumb=size == "thumb"))


@application.route("/picker/recent/media/<key>", methods=["GET"])
def picker_recent_media(key):
    return _picker_file(picker_store.local_media(key))


@application.route("/picker/send", methods=["POST"])
def picker_send():
    try:
        return jsonify(picker.send(_picker_json()))
    except attachments.AttachmentError as exc:
        return jsonify({"status": "error", "ok": False, "error": exc.code}), 400


# A document as she read it (E4 a: the screen's text view + its original).
@application.route("/attachments/<int:attachment_id>/text", methods=["GET"])
def attachment_text(attachment_id):
    row = attachments.get(attachment_id)
    if not row or row["kind"] != "document":
        return jsonify({"message": "Document not found"}), 404
    item = memory.attachments_for_ui([row])[0]
    notes = attachments.load_notes(row) if row.get("notes") else {}
    # With her notes done she can look up any page: the whole text is shown.
    text = (attachments.document_text(row) if row.get("notes") == memory.NOTES_DONE
            else attachments.read_part(row))
    return jsonify({"status": "ok", **item, "text": text,
                    "notes": attachments.notes_progress(row),
                    "notes_text": attachments._notes_lines(notes.get("sections") or [])})


# A video for the player (video plan Phase 2): its state and what was said.
@application.route("/attachments/<int:attachment_id>/watch", methods=["GET"])
def attachment_watch(attachment_id):
    row = attachments.get(attachment_id)
    if not row or row["kind"] != "video":
        return jsonify({"message": "Video not found"}), 404
    meta = video.load_meta(row)
    speech = meta.get("speech") or {}
    return jsonify({"status": "ok", **attachments.card(row), "speech_state": speech.get("state") or "none",
                    "speech_text": video.speech_text(speech.get("segments") or []),
                    "language": speech.get("language") or "",
                    "notes": video.notes_progress(row),
                    "notes_text": video.notes_lines(video.load_watch_notes(row))})


@application.route("/attachments/<int:attachment_id>/file", methods=["GET"])
def attachment_file(attachment_id):
    return _send_attachment_file(attachment_id, thumb=False)


@application.route("/attachments/<int:attachment_id>/thumb", methods=["GET"])
def attachment_thumb(attachment_id):
    return _send_attachment_file(attachment_id, thumb=True)


# The full-size picture (the viewer); the copy she sees when it was small already.
@application.route("/attachments/<int:attachment_id>/original", methods=["GET"])
def attachment_original(attachment_id):
    return _send_attachment_file(attachment_id, thumb=False, original=True)


# Cards not sent yet, worked out again (a document's "she will read the first
# N pages" / "no room" warning changes when her desk or the tray changes).
@application.route("/attachments/cards", methods=["GET"])
def attachment_cards():
    conv = request.args.get("conversation_id", type=int)
    ids = [int(i) for i in (request.args.get("ids") or "").split(",") if i.strip().isdigit()]
    return jsonify({"status": "ok",
                    "items": [attachments.card(r, conv) for r in attachments.pending(ids)]})


@application.route("/attachments/desk", methods=["GET"])
def attachments_desk():
    conv = request.args.get("conversation_id", type=int)
    return jsonify({"status": "ok", "items": memory.attachments_for_ui(attachments.desk(conv))})


@application.route("/memory/<int:message_id>/recalled-attachments/<int:attachment_id>", methods=["GET"])
def recalled_attachment(message_id, attachment_id):
    details = memory.load_message_read_details(message_id)
    if any(item["id"] == attachment_id for item in details.get("recalled_attachments", [])):
        row = attachments.get(attachment_id)
        if row and (row["message_id"] is not None or row.get("detached")) and attachments.file_path(attachment_id):
            payload = memory.attachments_for_ui([row])[0]
            msg_id = row.get("message_id")
            msg_exists = msg_id is not None and memory.message_row_exists(msg_id)
            payload["message_exists"] = msg_exists
            if not msg_exists:
                payload["message_id"] = None
                payload["detached"] = True
            conv_id = row.get("conversation_id")
            if conv_id is not None:
                titles = {c["id"]: c["title"] for c in memory.list_conversations()}
                payload["conversation_title"] = titles.get(conv_id, "")
            response = jsonify(payload)
            response.headers["Cache-Control"] = "no-store"
            return response
    return jsonify({"message": "This attachment is no longer available."}), 404


@application.route("/gallery", methods=["GET"])
def list_gallery():
    conv = request.args.get("conversation_id", type=int)
    category = request.args.get("category", "all")
    query = request.args.get("q", "")
    sort = request.args.get("sort", "newest")
    offset = request.args.get("offset", 0, type=int)
    limit = request.args.get("limit", gallery.DEFAULT_LIMIT, type=int)
    response = jsonify(gallery.list_items(
        conversation_id=conv, category=category, query=query,
        sort=sort, offset=offset, limit=limit,
    ))
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/gallery/<int:attachment_id>", methods=["DELETE"])
def delete_gallery_item(attachment_id):
    result = gallery.delete_item(attachment_id, allow_attached=False)
    if result is None:
        return jsonify({"message": "Attachment not found"}), 404
    if not result.get("deleted"):
        return jsonify({"message": "This file is still attached to a chat message. Delete the message to remove it."}), 409
    return jsonify({"status": "ok", "result": "deleted"})


@application.route("/conversations/search", methods=["GET"])
def search_conversations():
    query = request.args.get("q", "")
    conv = request.args.get("conversation_id", type=int)
    mode = request.args.get("mode", "keyword")
    limit = request.args.get("limit", chat_search.DEFAULT_LIMIT, type=int)
    response = jsonify(chat_search.search(
        query, conversation_id=conv, mode=mode, limit=limit,
    ))
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/attachments/capabilities", methods=["GET"])
def attachments_capabilities():
    response = jsonify(attachments.capabilities(request.args.get("conversation_id", type=int)))
    response.headers["Cache-Control"] = "no-store"
    return response


# Her one line when something is attached (D8): {"attachment_ids": [...]};
# answers {"status": "skipped"} when the reaction setting says quiet, 409
# when the user sent first (the line is dropped).
@application.route("/attachments/react", methods=["POST"])
@chatgpt_llm.background_task
def attachments_react():
    if not chatgpt_llm.background_allowed():
        return jsonify({"status": "skipped"})
    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    data = request.get_json(silent=True) or {}
    ids = data.get("attachment_ids")
    if not isinstance(ids, list) or not ids:
        return jsonify({"message": "Missing 'attachment_ids'"}), 400
    conv = _conversation_from(data)
    if reply_jobs.current(conv) is not None:
        return jsonify({"status": "skipped", "busy": True})
    try:
        result = chat.generate_attach_reaction(ids, conv, client=_request_client(data))
    except GreetingSuperseded:
        return jsonify({"status": "superseded"}), 409
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except Exception as exc:
        print("[Flask] Attach reaction failed:", repr(exc))
        return _llm_error_response(exc)
    if result is None:
        return jsonify({"status": "skipped"})
    pack, assistant_id, conv_id = result
    speech_id = uuid.uuid4().hex
    _register_speech(speech_id, pack.assistant_reply_JPS, assistant_id)
    return jsonify({"status": "ok", "response": pack.assistant_reply_ENG,
                    "japanese": pack.assistant_reply_JPS, "speech_id": speech_id,
                    "assistant_id": assistant_id, "conversation_id": conv_id,
                    **_thoughts_field(assistant_id)})


@application.route("/attachments/reactionSetting", methods=["GET"])
def get_attach_reaction_setting():
    return jsonify({"status": "ok", "value": attachments.load_reaction_setting(),
                    "choices": list(attachments.REACT_CHOICES)})


@application.route("/attachments/reactionSetting", methods=["POST"])
def set_attach_reaction_setting():
    data = request.get_json(silent=True) or {}
    try:
        value = attachments.save_reaction_setting(data.get("value"))
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", "value": value})


# How long after her last startup greeting a reopen / refresh / reconnect
# keeps it instead of a new one (0 = off). Settings -> Preferences.
@application.route("/greetingCooldown", methods=["GET"])
def get_greeting_cooldown():
    return jsonify({"status": "ok", "value": greeting_cooldown.load_seconds(),
                    "choices": list(greeting_cooldown.CHOICES)})


@application.route("/greetingCooldown", methods=["POST"])
def set_greeting_cooldown():
    data = request.get_json(silent=True) or {}
    try:
        value = greeting_cooldown.save_seconds(data.get("value"))
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", "value": value})


def _conversation_from(body, *, check_exists=True):
    if not isinstance(body, dict):
        abort(400)
    conv = body.get("conversation_id")
    if conv is None:
        return memory.load_active_conversation()
    if type(conv) is not int or conv < 1:
        abort(400)
    if check_exists and not memory.conversation_exists(conv):
        abort(404)
    return conv


def _request_client(body):
    if "client" in body:
        return client_context.valid_device(body["client"])
    return client_context.request_device(None, request.headers)


def _busy_reply(conv):
    return jsonify({"code": "reply_busy", "busy": True, "conversation_id": conv}), 409


def _reply_payload(conv, user_id, assistant_id, display, spoken):
    speech_id = _mint_speech_id_text(spoken, assistant_id) if spoken else None
    return {
        "phase": "reply", "response": display or spoken or "", "japanese": spoken,
        "speech_id": speech_id, "user_id": user_id, "assistant_id": assistant_id,
        "conversation_id": conv,
        "sources": memory.sources_for_ui(memory.load_message_sources(assistant_id)),
        **memory.load_message_read_details(assistant_id),
        **_thoughts_field(assistant_id),
    }


def _inner_thought_field(assistant_id):
    if not inner_thoughts.is_on():
        return {}
    pending = inner_thoughts.is_pending(assistant_id)   # read first: it may be saved in between
    if inner := memory.inner_thought_for_page(assistant_id):
        return {"inner_thought": inner}
    return {"inner_thought_pending": True} if pending else {}


def _thoughts_field(assistant_id):
    """What goes under her message, each part only while its switch is on (no
    database read while it is off): "thoughts" / "translation_thoughts" = the
    model's reasoning (thoughts.py), "inner_thought" = her own passing thought
    (inner_thoughts.py; a private one without its text), "inner_thought_pending"
    = it is still being written (GET /messages/<id>/inner_thought waits for it)."""
    if assistant_id is None:
        return {}
    fields = {}
    try:
        if thoughts.is_on():
            fields.update(memory.load_message_thoughts(assistant_id))
        fields.update(_inner_thought_field(assistant_id))
    except Exception as exc:  # noqa: BLE001 - showing thoughts never breaks a reply
        print(f"[Flask] Thoughts not read for message {assistant_id}: {type(exc).__name__}")
    return fields


@application.route("/conversations/<int:conversation_id>/reply-status", methods=["GET"])
def reply_status(conversation_id):
    if not memory.conversation_exists(conversation_id):
        abort(404)
    job = reply_jobs.current(conversation_id)
    busy = job is not None
    request_id = client_context.request_uuid(request.args.get("request_id"))
    user_id, reply = (None, None) if busy else memory.load_request_turn(conversation_id, request_id)
    busy = busy or reply_jobs.current(conversation_id) is not None
    outcome = memory.load_reply_outcome(conversation_id, user_id) if user_id is not None and not reply else None
    state = ("busy" if busy else "done" if reply else outcome if outcome in ("cancelled", "failed")
             else "interrupted" if user_id else "unknown")
    response = jsonify({"busy": busy, "state": state, "conversation_id": conversation_id,
                        "user_id": user_id, "assistant_id": reply[0] if reply else None,
                        **reply_jobs.progress_fields(job)})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/conversations/<int:conv>/reply-jobs/<uuid:job_id>/cancel", methods=["POST"])
def cancel_reply(conv, job_id):
    return jsonify({"state": reply_jobs.cancel(conv, str(job_id))})


@application.route("/conversations/<int:conv>/messages/<int:message_id>/reply-outcome", methods=["DELETE"])
def dismiss_reply_outcome(conv, message_id):
    job = reply_jobs.claim(conv)
    if job is None:
        return _busy_reply(conv)
    try:
        if not memory.dismiss_reply_outcome(conv, message_id):
            abort(404)
        return jsonify({"status": "ok"})
    finally:
        reply_jobs.finish(job)


@application.route("/", methods=["POST"])
def request_message():
    content = request.get_json(silent=True)
    if not isinstance(content, dict) or not isinstance(content.get("user_input", ""), str):
        abort(400)
    conv = _conversation_from(content, check_exists=False)
    request_id = client_context.request_uuid(content.get("request_id"))
    if content.get("request_id") is not None and request_id is None:
        abort(400)
    return _request_turn(content, conv, request_id=request_id)


@application.route("/conversations/<int:conv>/messages/<int:message_id>/ask-again", methods=["POST"])
def ask_again(conv, message_id):
    content = request.get_json(silent=True)
    if content is not None and not isinstance(content, dict):
        abort(400)
    return _request_turn(content or {}, conv, existing_user_id=message_id)


def _request_turn(content, conv, *, request_id=None, existing_user_id=None):
    live = content.get("live_reply") is True
    job = reply_jobs.claim(conv, request_id, recovery=live)
    if job is None:
        return _busy_reply(conv)
    handed_off = False
    try:
        if ((existing_user_id is not None or content.get("conversation_id") is not None)
                and not memory.conversation_exists(conv)):
            return jsonify({"message": "Conversation not found"}), 404
        user_id, saved = memory.load_request_turn(conv, request_id)
        if saved:
            return jsonify(_reply_payload(conv, user_id, *saved))
        if user_id is not None:
            # A restart left the outcome unknown. Preserve this ID so an
            # automatic replay cannot launch generation again.
            return jsonify({"code": "reply_interrupted", "conversation_id": conv}), 409
        if not has_api_key():
            return jsonify({"message": "No API key. Add one in Settings."}), 400
        attachment_ids = None
        if existing_user_id is not None:
            user_input = memory.load_unanswered_content(conv, existing_user_id)
            if user_input is None:
                return jsonify({"code": "reply_unavailable",
                                "message": "Only the latest unanswered message can be asked again."}), 409
            options = {"conversation_id": conv, "existing_user_id": existing_user_id}
        else:
            user_input = content.get("user_input", "")
            attachment_ids = content.get("attachment_ids") or None
            if attachment_ids is not None:
                problem = _check_attachments_for_send(attachment_ids, user_input, conv)
                if problem:
                    return jsonify({"message": problem}), 400
            options = {"conversation_id": conv, "client": _request_client(content), "request_id": request_id}
        started = timing.now()
        timing.start_reports()

        web_on = bool(chat.store.load_web_access())
        single_call_cloud = (
            not web_on
            and not bool(content.get("voice_early"))
            and display_lang.get() != "ja"
            and not summary_policy.is_main_local_provider()
        )
        if web_on or single_call_cloud:
            timing_label = ("her reply (web access on, both lines)" if web_on
                            else "her reply (single call, both lines)")

            def finish(result):
                pack, user_id, assistant_id, conv_id = result
                timing.line_ready(assistant_id, started, timing_label)
                self_awareness.safe_call(
                    self_awareness.note_line_ready,
                    elapsed=getattr(pack, "_model_elapsed_s", None),
                    local=lambda: summary_policy.is_main_local_provider())
                return _reply_payload(conv_id, user_id, assistant_id,
                                      pack.assistant_reply_ENG, pack.assistant_reply_JPS)

            def work():
                chat._turn.web_on = web_on
                try:
                    return getOutputPacked(user_input, attachment_ids, **options)
                finally:
                    chat._turn.web_on = None

            def live_packed(emit):
                chat._turn.aside_emit = (lambda mid, pack: _emit_aside(emit, mid, pack)
                                         ) if (web_on and existing_user_id is None) else None
                try:
                    result = work()
                    reply_jobs.report("preparing_voice")
                    yield finish(result)
                finally:
                    chat._turn.aside_emit = None

            if live:
                response = _live_reply_stream(job, live_packed)
                handed_off = True
                return response
            if web_on:
                response = _web_stream(work, finish, with_aside=existing_user_id is None, job=job)
                handed_off = True
                return response
            with reply_jobs.work(job):
                result = work()
            return _sse_response((_sse(finish(result)),))

        if live:
            def live_voice(_emit):
                turn = chat.getOutputPackedVoiceFirst(user_input, attachment_ids, job=job, **options)
                yield from _voice_first_events(turn, content, started)

            response = _live_reply_stream(job, live_voice)
            handed_off = True
            return response

        with reply_jobs.work(job):
            turn = chat.getOutputPackedVoiceFirst(user_input, attachment_ids, job=job, **options)
        handed_off = getattr(turn, "job", None) is job
        return _voice_first_response(turn, content, started)
    except Exception as exc:
        print("[Flask] LLM failure during send:", repr(exc))
        return _llm_error_response(exc)
    finally:
        if not handed_off:
            reply_jobs.finish(job)


def _voice_first_response(turn, content, started):
    return _sse_response(_sse(event) for event in _voice_first_events(turn, content, started))


def _voice_first_events(turn, content, started):
    timing.line_ready(turn.assistant_id, started)
    self_awareness.safe_call(
        self_awareness.note_line_ready,
        elapsed=getattr(turn.pack, "_model_elapsed_s", None),
        local=lambda: summary_policy.is_main_local_provider())
    print("\n[Flask]: JPS (voice-first call 1):", turn.pack.assistant_reply_JPS)

    want_voice = voice_engine.is_enabled() and not bool(content.get("voice_muted"))
    speech_id = uuid.uuid4().hex
    _register_speech(speech_id, turn.pack.assistant_reply_JPS, turn.assistant_id,
                     expect_voice=want_voice)
    # The page says whether it starts her voice before the display line
    # ("Voice playback: Early / Right away"); then, with her voice on the
    # processor, the display line waits until she has finished speaking.
    # Skip holding translation when muted or when the voice engine is off so
    # silent replies never stall for EXPECT_GRACE_S (30 s).
    voice_ready = getattr(turn, "voice_ready", None)
    if voice_ready is not None:
        voice_ready(speech_id if want_voice else None,
                    hold_english=bool(content.get("voice_early")) and want_voice)

    yield {"phase": "voice", "speech_id": speech_id, "user_id": turn.user_id,
             "assistant_id": turn.assistant_id, "conversation_id": turn.conv_id,
             "japanese": turn.pack.assistant_reply_JPS,
             **memory.load_message_read_details(turn.assistant_id),
             **_thoughts_field(turn.assistant_id)}
    # In early-voice mode on a processor, translation waits until speech finishes.
    # A rate limit can also put translation into its own background retry.
    pending = getattr(turn, "en_pending", None)
    deadline = getattr(getattr(turn, "job", None), "deadline", None)
    if deadline is None:
        deadline = time.monotonic() + reply_jobs.REPLY_DEADLINE_S
    if pending is not None:
        told = False
        while time.monotonic() < deadline:
            if turn._en_event.wait(max(0, min(1.0, deadline - time.monotonic()))):
                break
            if not told and pending.is_set():
                told = True
                yield {"phase": "text_pending", "assistant_id": turn.assistant_id}
        english = turn.wait_en(timeout=0)
    else:
        english = turn.wait_en(timeout=max(0, deadline - time.monotonic()))
    failed = bool(getattr(turn, "en_failed", False))
    incomplete = pending is not None and not turn._en_event.is_set()
    error = getattr(turn, "en_error", "")
    yield {"phase": "text", "assistant_id": turn.assistant_id, "response": english,
             # True: no display line - "response" is her Japanese line (old
             # clients show it); the page shows "Translate again" instead.
             "translation_failed": failed, "incomplete": incomplete,
             **({"message": error} if error else {}),
             # Now with the display line's own thoughts (chat._backfill_english).
             **_thoughts_field(turn.assistant_id)}

@application.route("/speech/<speech_id>", methods=["GET"])
def speech(speech_id):
    if request.method == "HEAD":
        return "", 405
    with _speech_requests_lock:
        item = _speech_requests.pop(speech_id, None)

    if item is None or time.monotonic() - item[0] > 300:
        return jsonify({"message": "Speech request not found"}), 404

    if not voice_engine.is_enabled():
        voice_gate.finished(speech_id)
        return jsonify({"message": "Voice engine is turned off.", "voice_disabled": True}), 503

    _, jps_text, assistant_id = item[:3]
    fixed_english = item[3] if len(item) > 3 else ""
    # What she speaks is decided HERE, at request time (voice_lang): the
    # voice language may have changed since the id was minted, and the
    # display line may not be written yet ("start voice early").
    text, lang = _voice_for_speech(jps_text, assistant_id, fixed_english)
    if not text:
        voice_gate.finished(speech_id)
        return _silent_speech()
    save_path = None
    rel = None
    if assistant_id:
        # A non-ja clip carries its language in the name, so a Japanese
        # clip is never replayed for an English request (voice_lang).
        rel = "generated/" + _speech_clip_name(assistant_id, lang, jps_text)
        save_path = Path(__file__).resolve().parent / rel
    voice_gate.started(speech_id)
    watch = timing.VoiceWatch(assistant_id)
    if lang == "ja":
        chunks = streamVoiceChunks(text, save_path=save_path)
    else:
        chunks = streamVoiceChunks(text, save_path=save_path, lang=lang)
    try:
        first = next(chunks)
    except Exception:
        chunks.close()
        watch.finish()
        voice_gate.finished(speech_id)
        self_awareness.safe_call(self_awareness.note_speech_failure)
        return jsonify({"message": "Speech generation failed"}), 502
    self_awareness.safe_call(self_awareness.note_speech_success)

    def generate():
        try:
            for chunk in chain((first,), chunks):
                watch.feed(chunk)
                yield chunk
        finally:
            chunks.close()
            watch.finish()
            voice_gate.finished(speech_id)
            # Keep the line for replay only if it was actually generated.
            if assistant_id and save_path is not None and save_path.exists():
                memory.set_message_audio(assistant_id, rel)
                try:
                    # Enforce the "keep last N recordings" cap from Settings.
                    memory.prune_voice_files()
                except Exception:
                    pass

    response = Response(generate(), mimetype="audio/wav")
    response.headers["Cache-Control"] = "no-store"
    # How long her line is (characters): the page estimates the clip's
    # length from it (smooth start + the "preparing her voice" bar).
    response.headers["X-Amadeus-Voice-Chars"] = str(len((text or "").strip()))
    # The engine language of THIS clip: the page keeps its timing guesses
    # per language.
    response.headers["X-Amadeus-Voice-Lang"] = lang
    response.headers["Access-Control-Expose-Headers"] = (
        "X-Amadeus-Voice-Chars, X-Amadeus-Voice-Lang")
    def closed():
        chunks.close()
        voice_gate.finished(speech_id)
    response.call_on_close(closed)
    return response


@application.route("/voice/diag", methods=["POST"])
def voice_diag_route():
    if request.content_length is not None and request.content_length > voice_diag.MAX_BODY_BYTES:
        return "", 413
    raw = request.get_data(cache=False, as_text=False)
    parsed, status = voice_diag.parse_body(raw)
    if parsed is None:
        return "", status
    _, rec_status = voice_diag.record(parsed)
    return "", rec_status


@application.route("/voice/engine", methods=["GET"])
def get_voice_engine_route():
    """Live voice engine status + persisted on/off preference (voice_engine.py)."""
    return jsonify(voice_engine.get_status())


@application.route("/voice/engine", methods=["POST"])
def set_voice_engine_route():
    """Start or stop GPT-SoVITS via the launcher and save the preference."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("enabled"), bool):
        return jsonify({"message": "Expected a JSON object with boolean 'enabled'."}), 400
    action = "start" if data["enabled"] else "stop"
    try:
        result = voice_engine.request_action(action)
    except OSError as exc:
        print("[Flask] Voice engine toggle failed:", repr(exc))
        return jsonify({"message": "Could not update the voice engine."}), 500
    if not result["ok"]:
        reason = result["reason"]
        if reason == "no-launcher":
            message = ("Voice engine control works only when Amadeus was started "
                       "with its launcher (start it once more after this update).")
        else:
            message = "Her voice engine is already starting or stopping."
        return jsonify({"message": message, "reason": reason,
                        **({"status": result["status"]} if "status" in result else {})}), 409
    print(f"[Flask] Voice engine {action} requested from Settings.")
    if action == "start":
        import tts as _tts
        threading.Thread(target=_tts.warm_up, kwargs={"wait_s": 210.0},
                         daemon=True, name="voice-warm-up-live").start()
    return jsonify({"ok": True, **result["status"]})


@application.route("/reaction_audio/<path:filename>", methods=["GET"])
def reaction_audio(filename):
    # Serve prerecorded interaction lines from backend/assets/reaction_audio.
    response = send_from_directory(voice_lang.REACTION_AUDIO_DIR, filename, conditional=True)
    response.headers["Cache-Control"] = "no-store"
    return response


# pre
# post:
# - clears all stored conversation memory
# - returns confirmation status
@application.route("/memory_reset", methods=["POST"])
def memory_reset():
    print("[Flask] /memory_reset triggered")  
    # Without a body this clears the active session (legacy callers still work).
    data = request.get_json(silent=True)
    conv_id = None
    if isinstance(data, dict) and type(data.get("conversation_id")) is int:
        conv_id = data["conversation_id"]
    resetMemory(conv_id)
    return jsonify({"status": "ok", "message": "Memory reset"})


# pre:
# - JSON body contains "model" option as string
#
# post:
# - updates the active LLM model if provided
# - returns success or error status
@application.route("/setLLMModel", methods=["POST"])
def settingLLMModel():
    print("[Flask] /setLLMModel triggered")  
    data = request.get_json() or {}
    new_model = data.get("model", "").strip()
    if new_model:
        setLLMModel(new_model)
        return jsonify({"status": "ok", "message": "new model recieved!"})
    else:
        return jsonify({"status": "error", "message": "No model recieved"}), 400

# pre
# post:
# - returns the currently active LLM model name as a string
@application.route("/getCurrLLMModel", methods=["GET"])
def getCurrLLMModel():
    print("[Flask] /getCurrLLMModel triggered")
    # Settings' model field is the user's OWN (custom) model. In built-in
    # mode getLLMModel() names the built-in one, and saving that back would
    # overwrite the user's custom choice - so the field gets the saved one.
    if builtin_llm.active() or chatgpt_llm.active():
        LLM_Model = (chat.LLM_Model or "").strip() or "No Model Selected."
    else:
        LLM_Model = getLLMModel()
    if LLM_Model:
        return jsonify({"status": "ok", "message": LLM_Model})
    else:
        return jsonify({"status": "error", "message": "No Model Selected"}), 400

# pre
# post:
# - returns all stored conversation messages in list of Jsons
@application.route("/getMemory", methods=["POST"])
def getMemory():
    print("[Flask] /getMemory triggered")
    conv = _conversation_from(request.get_json(silent=True) or {})
    touch_outcomes = []
    response = jsonify({"status": "ok", "messages": memory.load_memory_raw(conv, touch_outcomes=touch_outcomes),
                        "touch_outcomes": touch_outcomes,
                        "conversation_id": conv})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/getPersonality", methods=["GET"])
def get_personality():
    try:
        personality = getPersonality()
    except OSError:
        return jsonify({"message": "Could not load personality"}), 500
    response = jsonify({"status": "ok", "personality": personality})
    response.headers["Cache-Control"] = "no-store"
    return response


# pre: 
# - JSON body containing new context for personality as string.
#
# post:
# - overwrite the current personality.txt
# - return sucess or error status
@application.route("/setPersonality", methods=["POST"])
def settingPersonality():
    print("[Flask] /setPersonality triggered")  
    data = request.get_json(silent=True)
    new_personality = data.get("personality") if isinstance(data, dict) else None
    if not isinstance(new_personality, str) or not new_personality.strip():
        return jsonify({"status": "error", "message": "Enter a personality before saving."}), 400
    new_personality = new_personality.strip()
    try:
        setPersonality(new_personality)
    except OSError:
        return jsonify({"message": "Could not save personality. Please try again."}), 500
    return jsonify({"status": "ok", "message": "Personality updated", "personality": new_personality})


# Newer defaults for files the user changed (defaults_refresh): Settings shows
# a one-time note per file; untouched old defaults were already replaced at
# startup.
@application.route("/defaults/notices", methods=["GET"])
def default_notices():
    response = jsonify({"status": "ok", "notices": defaults_refresh.notices()})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/defaults/answer", methods=["POST"])
def default_answer():
    data = request.get_json(silent=True) or {}
    name, choice = data.get("name"), data.get("choice")
    if name not in defaults_refresh.OLD_DEFAULTS or choice not in ("use_new", "keep_mine"):
        return jsonify({"status": "error", "message": "Unknown choice."}), 400
    try:
        if choice == "use_new":
            backup = defaults_refresh.use_new_default(name)
            return jsonify({"status": "ok", "backup": backup})
        defaults_refresh.keep_mine(name)
    except (OSError, ValueError):
        return jsonify({"status": "error", "message": "Could not update the file. Please try again."}), 500
    return jsonify({"status": "ok"})


def _recorded_touch_payload(reply):
    audio = voice_lang.reaction_clip_path(reply["audio_url"])
    audio_url = "/reaction_audio/" + Path(audio).name if audio else None
    return {"status": "ok", **reply, "audio_url": audio_url}


@application.route("/doSpecialInteraction", methods=["POST"])
def doSpecialInteraction():
    trace = touch_reactions.TouchLog()
    data = request.get_json(silent=True)
    interaction_value = data.get("interaction_value") if isinstance(data, dict) else None
    if type(interaction_value) is not int:
        trace("failed", error_type="InvalidInteraction")
        return jsonify({"message": "Interaction must be an integer"}), 400
    spot = touch_reactions.legacy_spot(interaction_value)
    if spot is None:
        trace("failed", error_type="UnknownInteraction")
        return jsonify({"message": "Unknown interaction"}), 400
    trace.received((touch_reactions.Burst(spot, 1, 0, None),))
    try:
        reply = touch_reactions.recorded_reaction(memory.load_active_conversation(), spot)
    except touch_reactions.Superseded as exc:
        trace("superseded", why=str(exc) or "conversation changed")
        return jsonify({"message": "Conversation not found"}), 404
    except Exception as exc:
        trace("failed", error_type=type(exc).__name__)
        raise
    trace("saved", duration_s=f"{time.monotonic() - trace.started:.2f}")
    reply.pop("touch_detail", None)
    return jsonify(_recorded_touch_payload(reply))


@application.route("/touchReactionSetting", methods=["GET", "POST"])
def touch_reaction_setting():
    if request.method == "GET":
        return jsonify({"value": touch_reactions.load_mode()})
    data = request.get_json(silent=True)
    try:
        value = touch_reactions.save_mode(data.get("value") if isinstance(data, dict) else None)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"value": value})


def _touch_result(conversation_id, burst, mode, *, on_accepted=None, on_status=None, on_cancel=None,
                  trace=None, retry_id=None):
    trace = trace or touch_reactions.TouchLog()
    try:
        if mode == touch_reactions.PRE_RECORDED:
            trace.received(burst.bursts, interrupted=burst.interrupted)
            if touch_reactions.has_menu_item(burst) or not touch_reactions.has_recording(burst.bursts[0].spot):
                trace("failed", error_type="NoRecording")
                if retry_id:
                    return reply_errors.coded_fields(reply_errors.Coded(
                        "Switch to Natural to retry this touch.", "error.touch_retry_requires_natural",
                    )), 400
                return {"message": "No recorded line for this spot"}, 400
            payload = _recorded_touch_payload(touch_reactions.recorded_reaction(
                conversation_id, burst.bursts[0].spot, after_user_id=burst.after_user_id,
                burst=burst.bursts[0], retry_id=retry_id,
            ))
            trace("saved", duration_s=f"{time.monotonic() - trace.started:.2f}")
            return payload, 200
        available = memory.load_ceremony_state() == memory.CEREMONY_DONE and has_api_key()
        reply, owns_speech = touch_reactions.natural_reaction(
            conversation_id, burst, on_accepted=on_accepted, on_status=on_status, trace=trace,
            on_cancel=on_cancel, retry_id=retry_id, model_available=available,
        )
        if owns_speech:
            reply = {**reply, "speech_id": _mint_speech_id_text(reply["japanese"], reply["response_id"])}
        return {"status": "ok", **reply, **_thoughts_field(reply.get("response_id"))}, 200
    except touch_menu.LockedMenuItem as exc:
        trace("failed", error_type=type(exc).__name__)
        return {"message": str(exc)}, 400
    except touch_reactions.Superseded as exc:
        trace("superseded", why=str(exc) or "conversation changed")
        return {"superseded": True}, 409
    except reply_jobs.Cancelled:
        trace("cancelled")
        return {"cancelled": True}, 409
    except TimeoutError:
        trace("timed out")
        return {"message": "Touch reaction timed out"}, 504
    except Exception as exc:
        if reply_errors.is_timeout(exc):
            trace("timed out")
            return {"message": "Touch reaction timed out"}, 504
        trace("failed", error_type=type(exc).__name__)
        return {"message": "Touch reaction failed"}, 503 if isinstance(exc, touch_reactions.TouchUnavailable) else 502


def _touch_terminal_event(payload, status_code):
    if status_code == 200:
        return {"phase": "reply", **payload}
    phase = "cancelled" if payload.get("cancelled") else "superseded" if status_code == 409 else "error"
    return {"phase": phase, "status_code": status_code, **payload}


def _touch_stream(conversation_id, burst, mode, *, live=False, retry_id=None):
    events = queue.Queue()
    trace = touch_reactions.TouchLog()
    cancelled = threading.Event()

    def accepted(detail, joined, job_id):
        events.put({"phase": "accepted", "touch_detail": detail, "joined": joined,
                    **({"job_id": job_id} if live else {})})

    def on_cancel():
        cancelled.set()
        events.put(_touch_terminal_event({"cancelled": True}, 409))

    def runner():
        payload, status_code = _touch_result(
            conversation_id, burst, mode, on_accepted=accepted, trace=trace, retry_id=retry_id,
            on_cancel=on_cancel,
            on_status=(lambda step, text: events.put(_status_event(step, text))) if live else None,
        )
        if not cancelled.is_set():
            events.put(_touch_terminal_event(payload, status_code))

    # The request can finish saving the pair even if the page closes its stream.
    threading.Thread(target=runner, daemon=True).start()

    return _sse_response(_live_events(events, on_disconnect=lambda: trace("client disconnected"),
                                      show_slow=live))


@application.route("/conversations/<int:conversation_id>/touch", methods=["POST"])
def touch_conversation(conversation_id):
    data = request.get_json(silent=True)
    stream = (isinstance(data, dict) and data.get("mode") == touch_reactions.NATURAL
              and data.get("stream") is True)

    def reject(payload, status_code):
        if stream:
            return _sse_response(iter((_sse(_touch_terminal_event(payload, status_code)),)))
        return jsonify(payload), status_code

    try:
        burst = touch_reactions.validate_burst(data)
    except ValueError as exc:
        touch_reactions.TouchLog()("failed", error_type=type(exc).__name__)
        return reject({"message": str(exc)}, 400)
    mode = touch_reactions.load_mode()
    if data.get("mode") != mode:
        trace = touch_reactions.TouchLog()
        trace.received(burst.bursts, interrupted=burst.interrupted)
        trace("superseded", why="touch mode changed")
        return reject({"mode": mode, "superseded": True}, 409)
    if stream:
        return _touch_stream(conversation_id, burst, mode, live=data.get("live_reply") is True)
    payload, status_code = _touch_result(conversation_id, burst, mode)
    return jsonify(payload), status_code


@application.route("/conversations/<int:conv>/touch-jobs", methods=["GET"])
def touch_jobs(conv):
    """Touch reactions still running in this chat (a reloaded page shows them again)."""
    if not memory.conversation_exists(conv):
        abort(404)
    response = jsonify({"jobs": touch_reactions.active_touches(conv)})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/conversations/<int:conv>/touch-outcomes/<uuid:outcome_id>", methods=["DELETE", "POST"])
def touch_outcome(conv, outcome_id):
    key = str(outcome_id)
    if request.method == "DELETE":
        return (jsonify({"status": "ok"}) if touch_reactions.delete_outcome(conv, key)
                else (jsonify({"message": "Touch response is unavailable"}), 409))
    saved = memory.load_touch_retry(conv, key)
    if saved is None:
        abort(404)
    # A retry is a new reaction to the same gesture in the current chat.
    burst = touch_reactions.validate_burst({**saved, "after_user_id": memory.latest_user_message_id(conv)})
    mode = touch_reactions.load_mode()
    return _touch_stream(conv, burst, mode, live=True, retry_id=key)


@application.route("/getWebAccess", methods=["GET"])
def get_web_access():
    """Current state of the web-access toggle."""
    return jsonify({"enabled": memory.load_web_access()})


@application.route("/webReading", methods=["GET"])
def get_web_reading():
    """How she reads pages after a search: the saved choice and what is used
    right now ("quick" on a model server that runs one task at a time)."""
    effective, reason = chat.web_reading_plan()[0], chat.web_reading_reason()
    return jsonify({"mode": memory.load_web_reading(), "effective": effective,
                    "reason": reason})


@application.route("/webReading", methods=["POST"])
def set_web_reading():
    data = request.get_json(silent=True)
    try:
        mode = memory.save_web_reading((data or {}).get("mode") if isinstance(data, dict) else None)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", "mode": mode})


@application.route("/webVideoMode", methods=["GET"])
@application.route("/settings/web-video-mode", methods=["GET"])
def get_web_video_mode():
    """Settings -> Preferences -> Web video links behaviour (youtube.py)."""
    import youtube
    return jsonify({"mode": youtube.load_mode(), "modes": list(youtube.MODES)})


@application.route("/webVideoMode", methods=["POST"])
@application.route("/settings/web-video-mode", methods=["POST"])
def set_web_video_mode():
    import youtube
    data = request.get_json(silent=True)
    try:
        mode = youtube.save_mode((data or {}).get("mode") if isinstance(data, dict) else None)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", "mode": mode, "modes": list(youtube.MODES)})


# The page sees these status fields only (not the server log or its port).
_DECISION_FIELDS = ("state", "device", "note", "choice", "recommended", "installed")


def _decision_status(info: dict) -> dict:
    return {key: info.get(key) for key in _DECISION_FIELDS}


# Settings -> Preferences -> File recall check (decision_server.py):
# state ("not_installed" | "off" | "loading" | "ready" | "failed"), device
# ("card" | "processor" | ""), note (why, in English words), the saved
# choice ("auto" | "card" | "processor" | "off"), what auto means on this
# PC, and whether the decision model's files are in place.
@application.route("/decisionModel/download", methods=["GET", "POST"])
def decision_download():
    if not _from_this_pc():
        return jsonify({"message": "Local access required"}), 403
    if request.method == "POST":
        if not origin_guard.is_local_page_origin(request.headers.get("Origin", "")):
            return jsonify({"message": "Local page required"}), 403
        if request.get_json(silent=True) != {"action": "install"}:
            return jsonify({"message": "Invalid action"}), 400
        decision_install.start()
    return jsonify(decision_install.status())


@application.route("/decisionModel", methods=["GET"])
def get_decision_model():
    return jsonify(_decision_status(decision_server.status()))


# pre: body {"choice": "auto" | "card" | "processor" | "off"}
# post: the choice is saved and the decision model is stopped / started on
#       it in the background (recall uses the embedder meanwhile)
@application.route("/decisionModel", methods=["POST"])
def set_decision_model():
    data = request.get_json(silent=True)
    choice = data.get("choice") if isinstance(data, dict) else None
    if not isinstance(choice, str) or choice.strip().lower() not in decision_server.CHOICES:
        return jsonify({"message": "choice must be one of: "
                        + ", ".join(decision_server.CHOICES)}), 400
    try:
        info = decision_server.set_choice(choice)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", **_decision_status(info)})


@application.route("/language", methods=["GET"])
def get_language():
    """Settings -> Preferences -> Your language (display_lang.py): the code,
    whether it is written right to left, and the offered languages."""
    return jsonify(display_lang.listing())


@application.route("/language", methods=["POST"])
def set_language():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("code"), str):
        return jsonify({"message": "Send code, e.g. {\"code\": \"zh\"}"}), 400
    try:
        display_lang.set(data["code"])
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", **display_lang.listing()})


@application.route("/voice_language", methods=["GET"])
def get_voice_language():
    """Settings -> Preferences -> Voice language (voice_lang.py): the code,
    the offered languages, the display language, and whether her voice needs
    a translation call of its own."""
    return jsonify(voice_lang.listing())


@application.route("/voice_language", methods=["POST"])
def set_voice_language():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("code"), str):
        return jsonify({"message": "Send code, e.g. {\"code\": \"en\"}"}), 400
    try:
        voice_lang.set(data["code"])
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", **voice_lang.listing()})


@application.route("/crossTab", methods=["GET"])
def get_cross_tab():
    """Settings -> Preferences: "Remember my other chats" (catch_up) and
    "Search old chats" (search) - cross_tab.py."""
    return jsonify(cross_tab.load_settings())


@application.route("/crossTab", methods=["POST"])
def set_cross_tab():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"message": "Send catch_up and/or search as true or false"}), 400
    try:
        saved = cross_tab.save_settings(data)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify({"status": "ok", **saved})


@application.route("/setWebAccess", methods=["POST"])
def set_web_access():
    """Turn the web-access toggle on or off (persisted)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "enabled" not in data:
        return jsonify({"message": "Missing 'enabled' field"}), 400
    enabled = bool(data["enabled"])
    memory.save_web_access(enabled)
    return jsonify({"status": "ok", "enabled": enabled})


@application.route("/reasoning", methods=["GET"])
def get_reasoning():
    """Settings -> Reasoning: the three levels (defaults applied), which brain
    is active, and whether the custom model is a cloud service."""
    server = llm._configured_server_url()
    return jsonify({**llm.reasoning_levels(),
                    "mode": "builtin" if builtin_llm.active() else "custom",
                    "custom_is_cloud": not llm._is_local_host(server),
                    "edit_rewrite_is_cloud": helper_llm.edit_rewrite_is_cloud(server),
                    "levels": list(llm.REASONING_LEVELS)})


@application.route("/reasoning", methods=["POST"])
def set_reasoning():
    """Save one or more levels: {"replies_builtin": "off", ...}."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"message": "Expected a JSON object"}), 400
    bad = [k for k, v in data.items()
           if k not in memory.REASONING_KEYS or v not in memory.REASONING_LEVELS]
    if bad or not data:
        return jsonify({"message": "Unknown setting or level: " + ", ".join(map(str, bad or ["(none)"]))}), 400
    memory.save_reasoning(data)
    return get_reasoning()


@application.route("/show_thoughts", methods=["GET"])
def get_show_thoughts():
    """Settings -> Show model reasoning (thoughts.py): {"on": bool}."""
    response = jsonify({"on": thoughts.is_on()})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/show_thoughts", methods=["POST"])
def set_show_thoughts():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("on"), bool):
        return jsonify({"message": "Expected {\"on\": true|false}"}), 400
    return jsonify(thoughts.save(data["on"]))


@application.route("/inner_thoughts", methods=["GET"])
def get_inner_thoughts():
    """Settings -> Show her thoughts (inner_thoughts.py): {"on": bool}."""
    response = jsonify({"on": inner_thoughts.is_on()})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/inner_thoughts", methods=["POST"])
def set_inner_thoughts():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("on"), bool):
        return jsonify({"message": "Expected {\"on\": true|false}"}), 400
    return jsonify(inner_thoughts.save(data["on"]))


@application.route("/messages/<int:message_id>/inner_thought", methods=["GET"])
def get_message_inner_thought(message_id):
    """The thought of one message; waits a while for one still being written
    (?wait=0: answers at once, so a late one never holds a page connection).
    Neither field = there is none; "inner_thought_pending" = ask again."""
    if inner_thoughts.is_on() and request.args.get("wait") != "0":
        inner_thoughts.wait(message_id, inner_thoughts.PAGE_WAIT_S)
    response = jsonify({"assistant_id": message_id, **_inner_thought_field(message_id)})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/messages/<int:message_id>/ask_thought", methods=["POST"])
def ask_thought(message_id):
    """Ask her to show a thought she kept private. Both of her answers are a
    normal 200; an error means she was not asked and it stays locked."""
    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    try:
        shown = inner_thoughts.ask(message_id)
    except inner_thoughts.AskError as exc:
        return jsonify({"message": str(exc)}), exc.status
    except Exception as exc:
        # Fixed words: a provider's own error text can quote the request, and
        # the request holds the private thought.
        print("[Flask] Asking for her thought failed:", type(exc).__name__)
        return jsonify({"message": "She could not be asked. Please try again."}), 502
    return jsonify({"assistant_id": message_id, "inner_thought": shown})


# The old Deep thinking switch (replaced 2026-10-20) - kept one release for
# older pages: "on" = her replies above Off for the active brain.
@application.route("/getDeepThinking", methods=["GET"])
def get_deep_thinking():
    return jsonify({"enabled": llm.reasoning_for("replies") != "off"})


@application.route("/setDeepThinking", methods=["POST"])
def set_deep_thinking():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "enabled" not in data:
        return jsonify({"message": "Missing 'enabled' field"}), 400
    enabled = bool(data["enabled"])
    key = "replies_builtin" if builtin_llm.active() else "replies_custom"
    memory.save_reasoning({key: "medium" if enabled else "off"})
    return jsonify({"status": "ok", "enabled": enabled})


class _MessageEdits:
    def __init__(self):
        self.pending: dict[str, Future] = {}
        self.latest: Future | None = None


_MESSAGE_EDITS_LOCK = threading.Lock()
_MESSAGE_EDITS: dict[int, _MessageEdits] = {}


def _saved_edit_result(message_id, conversation_id=None):
    saved = memory.get_saved_edit(message_id, conversation_id)
    if saved is None:
        return {"message": "Message not found"}, 404
    return {"status": "ok", **saved}, 200


@application.route("/memory/<int:message_id>", methods=["GET"])
def read_message_edit(message_id):
    conv = request.args.get("conversation_id", type=int)
    result, status = _saved_edit_result(message_id, conv)
    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"
    return response, status


def _rewrite_message_edit(message_id, content):
    reply_ctx = memory.get_reply_edit_context(message_id)
    if reply_ctx is None:
        return None, None
    try:
        return chat.voice_line_for_edit(content, reply_ctx["prev_user"]), None
    except Exception as exc:
        print("[Flask] Edit: Japanese line rewrite failed:", repr(exc))
        return None, {"message": "Edit not saved - her Japanese line could not be "
                                 "rewritten. " + _llm_error_message(exc)}


@application.route("/memory/<int:message_id>", methods=["PATCH"])
def edit_message(message_id):
    data = request.get_json(silent=True)
    content = data.get("content") if isinstance(data, dict) else None
    if not isinstance(content, str) or not content.strip():
        return jsonify({"message": "No content received"}), 400
    content = content.strip()
    with _MESSAGE_EDITS_LOCK:
        edits = _MESSAGE_EDITS.get(message_id)
        if edits is None:
            edits = _MESSAGE_EDITS[message_id] = _MessageEdits()
        future = edits.pending.get(content)
        shared = future is not None and not future.done()
        if not shared:
            future = edits.pending[content] = Future()
            # A duplicate shares the original edit's order and result.
            edits.latest = future
    if shared:
        result, status = future.result()
        return jsonify(result), status

    try:
        japanese, failure = _rewrite_message_edit(message_id, content)
        with _MESSAGE_EDITS_LOCK:
            # Keep the ordering check and the SQLite write under the same lock.
            if edits.latest is not future:
                result, status = _saved_edit_result(message_id)
            elif failure is not None:
                result, status = failure, 502
            elif not memory.update_message_content(message_id, content, japanese=japanese):
                result, status = {"message": "Message not found"}, 404
            else:
                result, status = {"status": "ok", "content": content}, 200
                if japanese is not None:
                    _unlink_voice(message_id)
                    result["japanese"] = japanese
                    inner_thoughts.forget(message_id)   # it belonged to the old line
            future.set_result((result, status))
        return jsonify(result), status
    except BaseException as exc:
        if not future.done():
            future.set_exception(exc)
        raise
    finally:
        with _MESSAGE_EDITS_LOCK:
            if edits.pending.get(content) is future:
                del edits.pending[content]
            if not edits.pending and _MESSAGE_EDITS.get(message_id) is edits:
                del _MESSAGE_EDITS[message_id]


# pre: message_id exists
# post: the message row is removed from her memory
@application.route("/memory/<int:message_id>", methods=["DELETE"])
def delete_message(message_id):
    keep_param = (request.args.get("keep_attachments") or "").strip().lower()
    body = request.get_json(silent=True)
    keep_attachments = keep_param in ("1", "true", "yes") or (
        isinstance(body, dict) and bool(body.get("keep_attachments"))
    )
    titled = attachments.picture_titled_chat(message_id)   # (before the row is gone)
    paired_ids = []
    if not memory.delete_message(message_id, paired_ids=paired_ids, keep_attachments=keep_attachments):
        return jsonify({"message": "Message not found"}), 404
    for deleted_id in paired_ids or [message_id]:
        _unlink_voice(deleted_id)
    if titled is not None:
        attachments.untitle_chat(titled)   # its title came from the deleted picture
    return jsonify({"status": "ok", **({"deleted_ids": paired_ids} if paired_ids else {})})


# pre: at least one assistant reply exists in memory
# post: her newest reply (or, with UNDO_DELETES_VERSION, the viewed version
#       of it) is removed so the user can rephrase and retry
@application.route("/memory/undo", methods=["POST"])
def undo_last_reply():
    conv = _conversation_from(request.get_json(silent=True) or {})
    if reply_jobs.current(conv) is not None:
        return _busy_reply(conv)
    result = memory.undo_last_assistant(conv)
    if result is None:
        return jsonify({"message": "No reply to undo"}), 404
    if result["action"] in ("deleted", "deleted_version"):
        for message_id in result["deleted_ids"]:
            _unlink_voice(message_id)
    return jsonify({
        "status": "ok",
        "action": result["action"],
        "deleted_id": result.get("deleted_id"),
        "activated_id": result.get("activated_id"),
    })


# pre: an API key is configured and the newest message is a user turn
# post: her last reply is replaced with a fresh one (same flow as /)
@application.route("/messages/<int:message_id>/translate", methods=["POST"])
def translate_message(message_id):
    """Rebuild the display text from the saved Japanese line without changing it."""
    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    try:
        english = chat.retranslate_message(message_id)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except Exception as exc:
        print("[Flask] Translate again failed:", repr(exc))
        return _llm_error_response(exc)
    return jsonify({"assistant_id": message_id, "response": english,
                    **_thoughts_field(message_id)})


@application.route("/regenerate", methods=["POST"])
def regenerate():
    conv = _conversation_from(request.get_json(silent=True) or {})
    job = reply_jobs.claim(conv)
    if job is None:
        return _busy_reply(conv)
    handed_off = False

    def finish(result):
        pack, new_id = result
        return _reply_payload(conv, None, new_id, pack.assistant_reply_ENG, pack.assistant_reply_JPS)

    try:
        if not has_api_key():
            return jsonify({"message": "No API key. Add one in Settings."}), 400
        if chat.store.load_web_access():
            last = memory.get_last_message(conversation_id=conv)
            if last is not None and last["role"] == "assistant" and (
                    memory.get_message_is_greeting(last["id"])
                    or memory.get_message_is_aside(last["id"])):
                return jsonify({"message": "Nothing to regenerate here"}), 400
            response = _web_stream(lambda: regenerateReply(conv), finish, with_aside=False, job=job)
            handed_off = True
            return response
        with reply_jobs.work(job):
            return jsonify(finish(regenerateReply(conv)))
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except Exception as exc:
        print("[Flask] LLM failure during regenerate:", repr(exc))
        return _llm_error_response(exc)
    finally:
        if not handed_off:
            reply_jobs.finish(job)


# pre: JSON body contains "message_id" of a stored assistant reply
# post: that version becomes the one being viewed; her memory follows it
@application.route("/memory/versions/activate", methods=["POST"])
def activate_version():
    data = request.get_json(silent=True)
    message_id = data.get("message_id") if isinstance(data, dict) else None
    if not isinstance(message_id, int):
        return jsonify({"message": "Missing 'message_id' field"}), 400
    activated = memory.activate_version(message_id)
    if activated is None:
        return jsonify({"message": "Message not found"}), 404
    return jsonify({"status": "ok", "activated_id": activated})


def _recorded_replay(audio):
    clip = voice_lang.reaction_clip_path(audio)
    if clip is None:
        abort(404)
    return jsonify({"status": "ok", "audio_url": "/message_audio/" + clip})


# pre: message_id is an assistant reply with a saved Japanese voice line
# post: its voice is (re)synthesized on demand when the file is missing, so
#       any reply can be replayed even after its file was pruned by the cap
@application.route("/memory/<int:message_id>/voice", methods=["POST"])
def regenerate_voice(message_id):
    japanese, audio = memory.get_message_voice(message_id)
    if voice_lang.is_reaction_clip(audio):
        return _recorded_replay(audio)
    if japanese is None:
        return jsonify({"message": "This reply has no saved voice line to re-speak."}), 400
    # The CURRENT voice language decides the text and the clip's name.
    text, lang = _voice_for_speech(japanese, message_id)
    if not text:
        return jsonify({"status": "ok", "silent": True})
    rel = "generated/" + _speech_clip_name(message_id, lang, japanese)
    path = Path(__file__).resolve().parent / rel
    if not path.exists():
        if not voice_engine.is_enabled():
            return jsonify({"message": "Her voice engine is off. Turn it on in Settings to replay.",
                            "voice_disabled": True}), 503
        ok = (renderVoiceToPath(text, path) if lang == "ja"
              else renderVoiceToPath(text, path, lang=lang))
        if not ok:
            return jsonify({"message": "Voice generation failed. Is GPT-SoVITS running?"}), 502
    memory.set_message_audio(message_id, rel)
    return jsonify({"status": "ok", "audio_url": "/message_audio/" + rel})


# pre: message_id is one of her lines with a saved Japanese voice line
# post: Replay without a saved clip (2026-10-24, VM test: an interrupted line
#       is never saved, and /memory/<id>/voice above renders the WHOLE clip
#       before the first sound - minutes on a processor). A saved clip ->
#       {"audio_url"}; otherwise a single-use speech id for the same
#       streaming voice path her live lines use -> {"speech_id"}. The stream
#       keeps the clip for the next Replay when it is heard to the end.
_GENERATED_DIR = Path(__file__).resolve().parent / "generated"


@application.route("/memory/<int:message_id>/speak", methods=["POST"])
def speak_message(message_id):
    japanese, audio = memory.get_message_voice(message_id)
    if voice_lang.is_reaction_clip(audio):
        return _recorded_replay(audio)
    if japanese is None:
        return jsonify({"message": "This reply has no saved voice line to re-speak."}), 400
    # Only the clip for the CURRENT voice language counts as saved: a
    # Japanese clip is never replayed for an English request (voice_lang).
    if not voice_lang.clean(japanese):
        return jsonify({"status": "ok", "silent": True})
    name = _speech_clip_name(message_id, voice_lang.engine_lang(), japanese)
    rel = "generated/" + name
    if (_GENERATED_DIR / name).exists():
        memory.set_message_audio(message_id, rel)
        return jsonify({"status": "ok", "audio_url": "/message_audio/" + rel})
    if not voice_engine.is_enabled():
        return jsonify({"message": "Her voice engine is off. Turn it on in Settings to replay.",
                        "voice_disabled": True}), 503
    return jsonify({"status": "ok",
                    "speech_id": _mint_speech_id_text(japanese, message_id)})


@application.route("/getVoiceRetention", methods=["GET"])
def get_voice_retention():
    """How many voice recordings are kept on disk (0 = unlimited)."""
    return jsonify({"limit": memory.load_voice_retention()})


@application.route("/setVoiceRetention", methods=["POST"])
def set_voice_retention():
    """Persist the voice-recording cap (0 = unlimited)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "limit" not in data:
        return jsonify({"message": "Missing 'limit' field"}), 400
    try:
        limit = int(data["limit"])
    except (TypeError, ValueError):
        return jsonify({"message": "'limit' must be a number"}), 400
    saved = memory.save_voice_retention(limit)
    return jsonify({"status": "ok", "limit": saved})


@application.route("/getNames", methods=["GET"])
def get_names():
    """The user's name list (Settings -> Names she knows): how each name is
    written in her Japanese line and said by her voice."""
    return jsonify({"names": [{"word": w, "reading": r}
                              for w, r in speech_text.load_user_names()]})


@application.route("/setNames", methods=["POST"])
def set_names():
    """Replace the user's name list. Each reading must be kana; rows that are
    not (or have no name) are refused with the first bad row named."""
    data = request.get_json(silent=True)
    rows = data.get("names") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return jsonify({"message": "Missing 'names' list"}), 400
    pairs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        word = str(row.get("word") or "").strip()
        reading = str(row.get("reading") or "").strip()
        if not word and not reading:
            continue  # an empty row the user never filled
        if not word or "=" in word:
            return jsonify({"message": f"Name missing or not allowed: '{word}'"}), 400
        if not speech_text.is_kana(reading):
            return jsonify({"message": f"'{word}': write how she says it in katakana or hiragana"}), 400
        pairs.append((word, reading))
    saved = speech_text.save_user_names(pairs)
    return jsonify({"status": "ok", "names": [{"word": w, "reading": r} for w, r in saved]})


@application.route("/getContextBudget", methods=["GET"])
def get_context_budget():
    """Show the stored total cap and the effective model limits."""
    client = chat._reply_llm()
    configured, default, limits = llm.context_budget_info(client, wait=True)
    builtin = bool(getattr(client, "_amadeus_builtin", False))
    reserve = context_window.reply_allowance(*context_window.client_options(client))
    active_cap = llm.usable_prompt_cap(configured, default, limits, reserve)
    return jsonify({"budget": configured, "default": default,
                    "reply_reserve": reserve,
                    "usable_input": context_window.input_ceiling(limits, active_cap, reserve),
                    "cap_ignored": configured is not None and active_cap != configured,
                    "model_limit": limits.total_or(active_cap),
                    "model_input_limit": limits.input_limit, "estimated": limits.estimated,
                    "uses_prompt_cap": limits.total is None,
                    "mode": "builtin" if builtin else "custom"})


# pre: none
# post: how she thinks - the built-in model the installer set up (option A)
#       or the user's own / a cloud model. "available" = the installer set a
#       built-in model up on this install (option B never did).
@application.route("/brainMode", methods=["GET"])
def get_brain_mode():
    return jsonify(builtin_llm.describe())


# pre: body {"mode": "builtin" | "custom" | "chatgpt"}; "builtin" only when available
# post: the choice is saved in data/local_llm.json and applied at once:
#       "builtin" loads her model (in the background), "custom" unloads it
#       and frees its graphics memory.
@application.route("/setBrainMode", methods=["POST"])
def set_brain_mode():
    data = request.get_json(silent=True)
    mode = data.get("mode") if isinstance(data, dict) else None
    if mode not in ("builtin", "custom", "chatgpt"):
        return jsonify({"message": "Choose Built-in, Custom Model, or ChatGPT."}), 400
    was_chatgpt = chatgpt_llm.active()
    if (mode == "chatgpt" or was_chatgpt) and not _chatgpt_user_device():
        return jsonify({"message": _CHATGPT_PRIVATE}), 403
    if mode == "chatgpt" and not chatgpt_auth.status()["signed_in"]:
        return jsonify({"message": chatgpt_llm.SIGNED_OUT}), 400
    connection_memory.leave()
    helper_was_builtin = helper_llm.before_switch()
    try:
        builtin_llm.save_mode(mode)
    except LookupError as exc:
        return jsonify({"message": str(exc)}), 400
    except OSError as exc:
        return jsonify({"message": f"Could not save the choice: {exc}"}), 500
    connection_memory.enter()
    helper_llm.after_switch(helper_was_builtin)
    reset_llm()   # rebuild the model clients for the new server
    if mode == "builtin":
        try:
            if builtin_server.status()["state"] not in ("loading", "loaded"):
                builtin_server.load()
        except (LookupError, ValueError) as exc:
            print(f"[Flask] /setBrainMode: her model was not loaded: {exc}")
    else:
        if not helper_llm.uses_builtin():
            builtin_server.unload()
        # Back on the custom brain: if it is Vertex, renew the pass at once
        # - the keeper pauses while the built-in model is active, so the
        # pass in api_key.txt may be expired, and the first chat after the
        # switch must not race the keeper's next round.
        if mode == "custom" and not was_chatgpt:
            providers.refresh_vertex_if_due(force=True)
    info = builtin_llm.describe()
    info["restart_needed"] = False
    info["server"] = builtin_server.status()
    return jsonify(info)


_chatgpt_launch = None
_chatgpt_sign_in_error = ""
_chatgpt_launch_lock = threading.Lock()
_SIGN_IN_HERE = "Sign in on the PC running Amadeus"
_CHATGPT_PRIVATE = "Use ChatGPT from this PC or a device signed in to the PC owner's Tailscale account."


def _chatgpt_loopback():
    local = origin_guard.is_local_name
    return (_from_this_pc() and local(origin_guard._split_host(request.host))
            and not any(name.lower().startswith(("x-forwarded-", "tailscale-"))
                        or name.lower() == "forwarded" for name, _ in request.headers))


memory_plan_bridge.register(application, _chatgpt_loopback)


def _chatgpt_user_device():
    if _chatgpt_loopback():
        return True
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return False
    # Serve removes incoming identity headers and adds the actual caller.
    # Use the direct Host and the daemon's local device owner, not the
    # caller's name alone. Funnel supplies no identity.
    host = origin_guard._split_host(request.host)
    return host.endswith(origin_guard.TAILNET_SUFFIX) and remote_access.is_owner(
        request.headers.get("Tailscale-User-Login", ""), host)


@application.before_request
def _chatgpt_check_device():
    if request.path == memory_plan_bridge.PATH or request.method == "OPTIONS" or request.endpoint in (
            "chatgpt_signin", "chatgpt_authorize", "chatgpt_callback"):
        return None
    if (request.path.startswith("/chatgpt/") or chatgpt_llm.active()) and not _chatgpt_user_device():
        return jsonify({"message": _CHATGPT_PRIVATE}), 403
    return None


@application.after_request
def _chatgpt_private_response(response):
    if request.path.startswith(("/chatgpt/", _CALLBACK_PATH)):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


@application.errorhandler(chatgpt_auth.ChatGPTSignInError)
def _chatgpt_error(exc):
    return jsonify({"message": str(chatgpt_llm.safe_auth_error(exc))}), 400


@application.route("/chatgpt/signin", methods=["POST"])
def chatgpt_signin():
    if not _chatgpt_loopback() or not origin_guard.is_local_page_origin(request.headers.get("Origin", "")):
        return jsonify({"message": _SIGN_IN_HERE}), 403
    global _chatgpt_launch, _chatgpt_sign_in_error
    port = application.config["BACKEND_PORT"]
    launch_id = uuid.uuid4().hex
    with _chatgpt_launch_lock:
        target = chatgpt_auth.start_sign_in(port)
        _chatgpt_launch = (launch_id, target, time.monotonic() + chatgpt_auth.PENDING_TTL)
        _chatgpt_sign_in_error = ""
    return jsonify({"url": f"http://127.0.0.1:{port}/chatgpt/authorize/{launch_id}"})


@application.route("/chatgpt/authorize/<launch_id>", methods=["GET"])
def chatgpt_authorize(launch_id):
    # The authorization URL includes OAuth registration identifiers. Pass
    # them only in the browser's redirect, outside the Settings JSON.
    if not _chatgpt_loopback():
        return _SIGN_IN_HERE, 403
    global _chatgpt_launch
    with _chatgpt_launch_lock:
        launch = _chatgpt_launch
        if not launch or launch_id != launch[0] or time.monotonic() >= launch[2]:
            return "This ChatGPT sign-in attempt has expired. Start sign-in again.", 400
        _chatgpt_launch = None
    return Response(status=302, headers={"Location": launch[1]})


@application.route(_CALLBACK_PATH, methods=["GET"], strict_slashes=False, merge_slashes=False)
def chatgpt_callback():
    global _chatgpt_sign_in_error
    status = 200
    if not _chatgpt_loopback():
        message, status = _SIGN_IN_HERE, 403
    else:
        with _chatgpt_launch_lock:
            try:
                chatgpt_auth.finish_sign_in(request.args)
                message = "Signed in to ChatGPT - you can close this tab and go back to Amadeus."
                _chatgpt_sign_in_error = ""
            except chatgpt_auth.ChatGPTSignInError as exc:
                message, status = str(chatgpt_llm.safe_auth_error(exc)), 400
                _chatgpt_sign_in_error = message
    body = ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">"
            "<title>ChatGPT sign-in</title><p>" + escape(message) +
            "</p><script>window.close();</script></html>")
    return Response(body, status=status, mimetype="text/html",
                    headers={"Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; frame-ancestors 'none'"})


@application.route("/chatgpt/status", methods=["GET"])
def chatgpt_status():
    with chatgpt_auth.session_lock:
        return jsonify({**chatgpt_auth.status(), **chatgpt_llm.selection(),
                        "background_use_allowed": chatgpt_auth.get_background_use_allowed(),
                        "welcome_seen": chatgpt_auth.get_welcome_seen(),
                        "sign_in_error": _chatgpt_sign_in_error})


@application.route("/chatgpt/models", methods=["GET"])
def chatgpt_models():
    models, choices = chatgpt_llm.models_and_selection()
    return jsonify({"models": models, **choices})


@application.route("/chatgpt/model", methods=["POST"])
def chatgpt_save_model():
    data = request.get_json(silent=True)
    model = data.get("model") if isinstance(data, dict) else None
    if not isinstance(model, str) or not model:
        return jsonify({"message": "Choose a ChatGPT model from the list."}), 400
    _, choices = chatgpt_llm.models_and_selection(model)
    return jsonify(choices)


@application.route("/chatgpt/reasoning", methods=["POST"])
def chatgpt_save_reasoning():
    data = request.get_json(silent=True)
    level = data.get("level") if isinstance(data, dict) else None
    return jsonify({"level": chatgpt_llm.set_reasoning_level(level)})


@application.route("/chatgpt/signout", methods=["POST"])
def chatgpt_signout():
    global _chatgpt_launch, _chatgpt_sign_in_error
    with _chatgpt_launch_lock:
        _chatgpt_launch = None
        _chatgpt_sign_in_error = ""
        revocation_confirmed = chatgpt_auth.sign_out()
        response = chatgpt_status().get_json()
    return jsonify({**response, "revocation_confirmed": revocation_confirmed})


@application.route("/chatgpt/background", methods=["POST"])
def chatgpt_background():
    data = request.get_json(silent=True)
    allowed = data.get("allowed") if isinstance(data, dict) else None
    with chatgpt_auth.session_lock:
        if allowed is True and not chatgpt_auth.status()["signed_in"]:
            return jsonify({"message": chatgpt_llm.SIGNED_OUT}), 400
        return jsonify({"background_use_allowed": chatgpt_auth.set_background_use_allowed(allowed)})


@application.route("/chatgpt/welcome-seen", methods=["POST"])
def chatgpt_welcome_seen():
    with chatgpt_auth.session_lock:
        if not chatgpt_auth.status()["signed_in"]:
            return jsonify({"message": chatgpt_llm.SIGNED_OUT}), 400
        return jsonify({"welcome_seen": chatgpt_auth.set_welcome_seen(True)})


# pre: none
# post: her built-in model's server: state ("unloaded" | "loading" |
#       "loaded" | "failed"), the file it runs (or tried), why it failed,
#       every chat-model GGUF in the models folder (Settings' dropdown;
#       asking again = "Refresh list"), and the Vision file choice: the
#       vision-file GGUFs in the folder (picker options), the saved choice
#       ("" = Automatic, "none" = no pictures, else a file name), and what
#       Automatic finds for the model she loads.
@application.route("/builtinModel", methods=["GET"])
def get_builtin_model():
    info = builtin_llm.describe()
    info["server"] = builtin_server.status()
    info["files"] = builtin_llm.list_models()
    info["selected"] = builtin_llm.selected_file()
    folder = builtin_llm.models_dir()
    info["folder"] = str(folder) if folder else ""
    info["catalog"] = builtin_llm.catalog()
    info["vision_files"] = builtin_llm.vision_files()
    info["vision_choice"] = builtin_llm.vision_choice()
    info["vision_auto"] = os.path.basename(builtin_llm.vision_file(info["selected"]))
    info["context_choice"] = builtin_llm.chosen_context()   # server.context_asked: the one she was loaded with
    info["context_auto"] = builtin_llm.tier_context()
    info["context_next"] = builtin_llm.context_for(info["selected"])
    info["context_sizes"] = builtin_llm.context_sizes(info["selected"])
    return jsonify(info)


# pre: body {"file": "<a GGUF name from /builtinModel's files>"} (optional:
#      default = the saved choice); built-in mode on
# post: her model (re)loads in the background; a file that loads fine is
#       the one she starts with next time
@application.route("/builtinModel/load", methods=["POST"])
def load_builtin_model():
    data = request.get_json(silent=True)
    file = data.get("file") if isinstance(data, dict) else None
    if file is not None and not isinstance(file, str):
        return jsonify({"message": "'file' must be a file name"}), 400
    try:
        status = builtin_server.load(file or None)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"message": str(exc)}), 409
    return jsonify({"status": "ok", "server": status})


# pre: body {"file": "" | "none" | "<a vision GGUF name from /builtinModel's
#      visionFiles>"} ("" = Automatic, "none" = no pictures); built-in mode
#      on
# post: the Vision file choice is saved (kept like the chosen model file in
#       data/local_llm.json); the model is (re)loaded with it on the next
#       Load
@application.route("/builtinModel/vision", methods=["POST"])
def set_builtin_model_vision():
    data = request.get_json(silent=True)
    file = data.get("file") if isinstance(data, dict) else None
    if file is not None and not isinstance(file, str):
        return jsonify({"message": "'file' must be a file name, 'none', or empty"}), 400
    try:
        builtin_llm.save_selected_vision_file(file or "")
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"message": str(exc)}), 409
    return jsonify({"status": "ok", "choice": builtin_llm.vision_choice()})


# pre: body {"size": 0 | 16384-1048576} (0 = Automatic,
#      the installer's size for this PC)
# post: the size is saved (data/builtin_context.txt); her model runs with it
#       from the next Load on. One that cannot start goes back to Automatic.
@application.route("/builtinModel/context", methods=["POST"])
def set_builtin_model_context():
    data = request.get_json(silent=True)
    size = data.get("size") if isinstance(data, dict) else None
    if type(size) is not int:
        return jsonify({"message": "'size' must be a whole number"}), 400
    try:
        builtin_llm.save_chosen_context(size)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"message": str(exc)}), 409
    except OSError as exc:
        return jsonify({"message": f"Could not save: {exc}"}), 500
    return jsonify({"status": "ok", "choice": builtin_llm.chosen_context()})


# post: her models folder opens in Explorer / Finder (Settings' "Open
#       models folder", for putting a downloaded GGUF in place)
@application.route("/builtinModel/openFolder", methods=["POST"])
def open_builtin_models_folder():
    try:
        return jsonify({"status": "ok", "folder": builtin_llm.open_models_folder()})
    except LookupError as exc:
        return jsonify({"message": str(exc)}), 409
    except OSError as exc:
        return jsonify({"message": f"Could not open the folder: {exc}"}), 500


# post: her model stops and its graphics memory is free; she cannot answer
#       until it is loaded again
@application.route("/builtinModel/unload", methods=["POST"])
def unload_builtin_model():
    return jsonify({"status": "ok", "server": builtin_server.unload()})


@application.route("/setContextBudget", methods=["POST"])
def set_context_budget():
    """Persist the total prompt cap. Null selects the mode's default."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "budget" not in data:
        return jsonify({"message": "Missing 'budget' field"}), 400
    budget = data["budget"]
    if budget is not None:
        if type(budget) is not int or not context_window.MIN_TOTAL_CAP <= budget <= context_window.MAX_TOTAL_CAP:
            return jsonify({"message": "Enter a whole number from 500 to 1,000,000."}), 400
        client = chat._reply_llm()
        reserve = context_window.reply_allowance(*context_window.client_options(client))
        _, _, limits = llm.context_budget_info(client, wait=True)
        if context_window.input_ceiling(limits, budget, reserve) < llm.MIN_USABLE_INPUT:
            return jsonify({"message": "Too little input space. Raise the cap or reduce the reply limit."}), 400
    if builtin_llm.active():
        try:
            saved = builtin_llm.save_total_budget(budget)
        except (LookupError, OSError) as exc:
            return jsonify({"message": f"Could not save: {exc}"}), 500
    else:
        saved = memory.save_context_budget(budget)
    return jsonify({"status": "ok", "budget": saved})


@application.route("/getSampling", methods=["GET"])
def get_sampling():
    """The user's Model Sampling settings. Each parameter is
    {"enabled": bool, "value": number|null}; disabled = the server's own
    default applies. 'params' carries the allowed ranges for the UI and
    'rejected' lists params the current server refused this app session."""
    return jsonify({
        "sampling": memory.load_sampling(),
        "params": memory.SAMPLING_PARAMS,
        "local_only": list(memory.SAMPLING_LOCAL_ONLY),
        "rejected": llm.rejected_sampling_params(_model_server_address()),
    })


@application.route("/setSampling", methods=["POST"])
def set_sampling():
    """Persist the Model Sampling settings (validated + clamped server-side).
    The LLM client cache includes the settings, so the new values apply to
    the next message - no app restart needed."""
    data = request.get_json(silent=True)
    try:
        saved = memory.save_sampling(data)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    reset_llm()
    return jsonify({"status": "ok", "sampling": saved})


@application.route("/getLLMServer", methods=["GET"])
def get_llm_server():
    """The saved model-server address ('' = auto-detect local ports)."""
    return jsonify({"address": memory.load_llm_server()})


@application.route("/setLLMServer", methods=["POST"])
def set_llm_server():
    """Persist the model-server address; empty restores auto-detect."""
    data = request.get_json(silent=True)
    address = data.get("address") if isinstance(data, dict) else None
    if not isinstance(address, str):
        return jsonify({"message": "Missing 'address' field"}), 400
    model = providers.switch_server(address)
    if model:
        setLLMModel(model)
    saved = memory.load_llm_server()
    reset_llm()  # rebuild the client so the new address takes effect now
    return jsonify({"status": "ok", "address": saved})


# LLM provider picker (feature/provider-picker): Settings offers a list of
# providers; choosing one fills in the server address (for Google Vertex it
# signs in with the user's JSON key instead). Keys are saved per provider
# (data/api_keys.json, personal); api_key.txt stays "the key in use" for the
# memory sidecar.
def _can_reveal() -> bool:
    """The saved key may be shown back only on the PC itself or through the
    user's own Tailscale tunnel: `tailscale serve` adds Tailscale-User-Login
    for the user's own devices and strips it from public Funnel requests."""
    return _from_this_pc() or bool(request.headers.get("Tailscale-User-Login"))


@application.route("/llm/providers", methods=["GET"])
def llm_provider_listing():
    """The provider table (+ has_key per row), the active one, the saved
    address, Vertex's sign-in state, and whether this client may see keys."""
    data = providers.listing()
    data["can_reveal"] = _can_reveal()
    return jsonify(data)


@application.route("/llm/key", methods=["POST"])
def llm_save_key():
    """The Settings top "Save" (or Enter in the key / address box): store
    the typed key for the chosen provider (an EMPTY key leaves the saved
    one, if any, untouched), then make that provider the ACTIVE connection
    at once - its address, the key in use (api_key.txt) and a rebuilt
    client - all in this one call, so nothing is half-saved. The saved
    model is settled against the new server's model list (kept / cleared /
    left as is - _settle_model_after_switch). The reply carries the probe
    of that server so Settings can show which models it offers, plus the
    fresh listing fields (active, address, has_key) and the model now
    saved."""
    data = request.get_json(silent=True) or {}
    provider = data.get("provider")
    key = data.get("key")
    address = data.get("address")
    if not isinstance(provider, str) or not isinstance(key, str):
        return jsonify({"message": "Missing 'provider' or 'key' field"}), 400
    address = address if isinstance(address, str) else ""
    before = connection_memory.server_id()
    try:
        if key.strip():
            providers.save_provider_key(provider, key)
        result = providers.activate(provider, address)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except vertex_auth.VertexSignInError as exc:
        return jsonify({"message": str(exc)}), 400
    probe = providers.probe(provider, address)
    # A model the user picked in Settings rides along: it is THE choice
    # (stored as is, never settled away - the Test button is the proof).
    model = _save_picked_model(provider, data.get("model"),
                               switched=connection_memory.server_id() != before)
    if model is None:
        if result["model"]:
            setLLMModel(result["model"])   # the one last used there
        model = _settle_model_after_switch(provider, probe)
    return jsonify({"status": "ok", "active": result["id"],
                    "address": result["address"],
                    "has_key": providers.has_key(provider),
                    "model": model, **probe})


@application.route("/llm/models", methods=["POST"])
def llm_provider_models():
    """Probe one provider's model list (no chat, no model call)."""
    data = request.get_json(silent=True) or {}
    provider = data.get("provider")
    address = data.get("address")
    if not isinstance(provider, str) or providers.get(provider) is None:
        return jsonify({"message": "Unknown provider"}), 400
    return jsonify(providers.probe(provider, address if isinstance(address, str) else ""))


@application.route("/llm/test", methods=["POST"])
def llm_test_model():
    """The Settings "Test" button: one short message through the chosen
    model in Amadeus's own reply format (it proves the provider, the key
    and the model for HER - the model list alone does not). Nothing is
    saved or changed. 200 for every outcome; 400 only for an unknown
    provider."""
    data = request.get_json(silent=True) or {}
    provider = data.get("provider")
    address = data.get("address")
    model = data.get("model")
    if not isinstance(provider, str) or (providers.get(provider) is None and
                                         not (provider == "chatgpt" and chatgpt_llm.active())):
        return jsonify({"message": "Unknown provider"}), 400
    return jsonify(providers.test_model(
        provider, address if isinstance(address, str) else "",
        model if isinstance(model, str) else ""))


@application.route("/llm/key", methods=["GET"])
def llm_reveal_key():
    """The saved key for one provider - only on the PC itself or through the
    user's own Tailscale tunnel (never over a public Funnel)."""
    provider = request.args.get("provider") or ""
    row = providers.get(provider)
    if row is None:
        return jsonify({"message": "Unknown provider"}), 400
    if row["id"] == "vertex":
        return jsonify({"message": "Google Vertex uses a JSON key, not an API key."}), 400
    if not _can_reveal():
        return jsonify({"message": "Open Settings on the PC or one of your own devices to view the key."}), 403
    response = jsonify({"key": providers.key_for(provider)})
    response.headers["Cache-Control"] = "no-store"
    return response


@application.route("/llm/vertex", methods=["POST"])
def llm_save_vertex():
    """Save the Google Vertex JSON key (or just its endpoint = region). A
    saved key makes Vertex the ACTIVE provider at once - "Save connects at
    once", like the top "Save" for the other providers; a region-only
    change does the same when a key is saved (the user chose a new
    endpoint, so it is used now). A region the clean_region rule refuses is
    rejected before anything is written. A sign-in failure is reported, not
    raised - the saved key stands (the connection then keeps the previous
    provider). The saved model is settled against the new endpoint's
    catalogue like the top Save does (_settle_model_after_switch): the
    saved name is compared WITHOUT its "google/" prefix - in the list ->
    kept, not in it -> cleared, catalogue not loaded -> left as is. The
    reply carries the model now saved, Vertex's check (catalogue included)
    and the active provider."""
    data = request.get_json(silent=True) or {}
    key_text = data.get("json")
    region = data.get("region")
    region_given = isinstance(region, str) and region.strip()
    key_saved = False
    try:
        if isinstance(key_text, str) and key_text.strip():
            # No region in the request: keep the saved one (a blank region
            # would clobber it).
            key_saved = True
            vertex_auth.save_key(key_text, region if region_given else "",
                                 keep_region=not region_given)
        elif region_given:
            vertex_auth.save_region(region)
        else:
            return jsonify({"message": "Missing 'json' or 'region' field"}), 400
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    body = {"status": "ok", "vertex": vertex_auth.info()}
    before = connection_memory.server_id()
    # With a key saved - just stored, or standing from before - the chosen
    # endpoint becomes the connection at once.
    if key_saved or vertex_auth.info()["configured"]:
        try:
            remembered = providers.activate("vertex")["model"]
            if remembered:
                setLLMModel(remembered)   # the one last used there
        except (ValueError, vertex_auth.VertexSignInError) as exc:
            body["message"] = str(exc)
    body["active"] = providers.active_id()
    probe = providers.probe("vertex")
    # The model picked in Settings rides along (2026-11-12: it used to be
    # dropped, and the old saved model came back on screen). Stored only
    # when Vertex really is the connection now - a sign-in failure keeps
    # the previous provider, which must not get a google/ model name.
    picked = (_save_picked_model("vertex", data.get("model"),
                                 switched=connection_memory.server_id() != before)
              if body["active"] == "vertex" else None)
    body["model"] = (picked if picked is not None
                     else _settle_model_after_switch("vertex", probe))
    return jsonify({**body, **probe})


@application.route("/llm/vertex/locations", methods=["GET"])
def llm_vertex_locations():
    """The Vertex endpoints (locations) Settings may offer: "global" first,
    then the regions - the multi-regions are left out (they refuse chat
    calls). Without a saved JSON key only "global" is offered; a sign-in
    failure is read the same way (the real words then come from the check
    or the save). Same access as the other listing routes - it holds no
    key material."""
    try:
        locations = vertex_auth.list_locations()
    except vertex_auth.VertexSignInError:
        locations = [vertex_auth.DEFAULT_REGION]
    return jsonify({"locations": locations, "region": vertex_auth.load_region()})


# The Google Vertex "Priority" switch (Settings -> Custom Model, off by
# default): when on, every Vertex call the app makes carries the two
# priority headers (fewer "busy" 429s, at a higher rate - the user's
# choice). The choice lives in vertex_priority.txt next to memory.db
# (vertex_priority.py, mirrored in the sidecar).
@application.route("/llm/vertex/priority", methods=["GET"])
def get_llm_vertex_priority():
    return jsonify({"on": vertex_priority.is_on()})


@application.route("/llm/vertex/priority", methods=["POST"])
def set_llm_vertex_priority():
    data = request.get_json(silent=True) or {}
    value = data.get("on")
    if not isinstance(value, bool):
        return jsonify({"message": "Expected a boolean 'on' field"}), 400
    vertex_priority.set_on(value)
    # The switch changes the client's headers: rebuild her connections so
    # the next call already carries (or no longer carries) them.
    llm.reset_llm()
    return jsonify({"on": vertex_priority.is_on()})


@application.route("/llm/google/tier", methods=["GET"])
def get_llm_google_tier():
    return jsonify(google_tier.load())


@application.route("/llm/google/tier", methods=["POST"])
def set_llm_google_tier():
    data = request.get_json(silent=True) or {}
    replies = data.get("replies") if "replies" in data else None
    background = data.get("background") if "background" in data else None
    if replies is None and background is None:
        return jsonify({"message": "Expected 'replies' and/or 'background'"}), 400
    try:
        saved = google_tier.save(replies=replies, background=background)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    llm.reset_llm()
    return jsonify(saved)


@application.route("/llm/helper", methods=["GET"])
def get_llm_helper():
    return jsonify(helper_llm.load_public())


@application.route("/llm/helper", methods=["POST"])
def set_llm_helper():
    data = request.get_json(silent=True) or {}
    try:
        saved = helper_llm.save(
            mode=data.get("mode") if "mode" in data else None,
            model=data.get("model") if "model" in data else None,
            server_url=data.get("server_url") if "server_url" in data else None,
            api_key=data.get("api_key") if "api_key" in data else None,
            clear_key=bool(data.get("clear_key", False)),
        )
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify(saved)


@application.route("/llm/helper/test", methods=["POST"])
def test_llm_helper():
    data = request.get_json(silent=True) or {}
    result = helper_llm.test_custom_server(
        str(data.get("server_url") or ""),
        str(data.get("api_key") or ""),
        str(data.get("model") or ""),
    )
    return jsonify(result), (200 if result.get("ok") else 400)


# Google Vertex / Gemini API explicit "Prompt cache" switch (Settings -> Custom
# Model, off by default): keeps Amadeus's stable prompt prefix in Google's
# server cache for a short TTL so subsequent turns pay ~90% less on cached
# input tokens. Persisted in backend/data/gemini_cache.json (gemini_cache.py).
@application.route("/llm/gemini/cache", methods=["GET"])
def get_llm_gemini_cache():
    return jsonify(gemini_cache.load_settings())


@application.route("/llm/gemini/cache", methods=["POST"])
def set_llm_gemini_cache():
    data = request.get_json(silent=True) or {}
    on = data.get("on") if "on" in data else None
    ttl = data.get("ttl_minutes") if "ttl_minutes" in data else None
    if on is None and ttl is None:
        return jsonify({"message": "Expected 'on' and/or 'ttl_minutes'"}), 400
    try:
        saved = gemini_cache.save_settings(on=on, ttl_minutes=ttl)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    return jsonify(saved)


@application.route("/llm/provider", methods=["POST"])
def llm_set_provider():
    """Switch the active provider (address auto-filled from the table; an
    optional custom address / model name may ride along). For Vertex the
    model is saved as google/<name>."""
    data = request.get_json(silent=True) or {}
    provider = data.get("id")
    address = data.get("address")
    model = data.get("model")
    if not isinstance(provider, str) or providers.get(provider) is None:
        return jsonify({"message": "Unknown provider"}), 400
    before = connection_memory.server_id()
    try:
        result = providers.activate(provider, address if isinstance(address, str) else "")
    except (ValueError, vertex_auth.VertexSignInError) as exc:
        return jsonify({"message": str(exc)}), 400
    gemini_cache.clear_all(async_delete=True)
    saved_model = _save_picked_model(provider, model, switched=connection_memory.server_id() != before)
    if saved_model is None:
        if result["model"]:
            setLLMModel(result["model"])   # the one last used there
        saved_model = memory.load_llm_model()
    return jsonify({"status": "ok", "active": result["id"],
                    "address": result["address"], "model": saved_model})


# pre: none
# post: returns the user's saved name ('' = not set - she may still learn
#       one from conversation, but the Settings value always outranks it)
@application.route("/getUsername", methods=["GET"])
def get_username():
    response = jsonify({"username": memory.load_username(),
                        "reading": memory.load_username_reading()})
    response.headers["Cache-Control"] = "no-store"
    return response


# pre: JSON body contains "username" (a string; '' clears the name) and
#      optionally "reading" (how she says it, kana; '' clears it)
# post: the name is persisted (data/username.txt, personal - never in git)
#       and takes effect in the prompt from the next turn on (replies AND
#       greetings). The reading (data/username_reading.txt) is saved when
#       given; when it is NOT given and the name changed, the old reading
#       belonged to the old name and is cleared.
@application.route("/setUsername", methods=["POST"])
def set_username():
    data = request.get_json(silent=True)
    name = data.get("username") if isinstance(data, dict) else None
    if not isinstance(name, str):
        return jsonify({"message": "Missing 'username' field"}), 400
    reading = data.get("reading")
    if reading is not None and not isinstance(reading, str):
        return jsonify({"message": "'reading' must be a string"}), 400
    previous = memory.load_username()
    saved = memory.save_username(name)
    if reading is not None:
        saved_reading = memory.save_username_reading(reading)
    elif saved != previous:
        saved_reading = memory.save_username_reading("")
    else:
        saved_reading = memory.load_username_reading()
    return jsonify({"status": "ok", "username": saved, "reading": saved_reading})


# pre: none (works on the saved name)
# post: when a name is saved but has no reading yet, one is suggested
#       (rule for initials/kana, else ONE short model call, capped at 30 s)
#       and saved; returns the reading ('' = none could be made - the user
#       can type it). An existing reading is returned untouched.
def _name_reading_error_response(exc):
    if reply_errors.is_timeout(exc):
        return jsonify(_error_json(exc)), 504
    return _llm_error_response(exc)


@application.route("/suggestUsernameReading", methods=["POST"])
@chatgpt_llm.background_task
def suggest_username_reading():
    name = memory.load_username()
    reading = memory.load_username_reading()
    if name and not reading and chatgpt_llm.background_allowed():
        try:
            reading = chat.suggest_name_reading(name)
        except reply_jobs.Cancelled:
            raise
        except Exception as exc:
            return _name_reading_error_response(exc)
        if reading:
            memory.save_username_reading(reading)
    return jsonify({"status": "ok", "username": name, "reading": reading})


# pre: JSON body contains "name" (the name as typed in Settings - it need
#      not be saved yet)
# post: returns a suggested reading for it ('' = none could be made); saves
#       NOTHING - the Settings "Suggest" button fills the box and Save then
#       stores it (so Save makes no model call of its own). Initials / kana
#       need no model call; otherwise one request with the provider's timeout.
@application.route("/suggestNameReading", methods=["POST"])
def suggest_name_reading():
    data = request.get_json(silent=True)
    name = data.get("name") if isinstance(data, dict) else None
    if not isinstance(name, str):
        return jsonify({"message": "Missing 'name' field"}), 400
    name = name.strip()
    try:
        reading = chat.suggest_name_reading(name) if name else ""
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        return _name_reading_error_response(exc)
    return jsonify({"status": "ok", "name": name, "reading": reading})


# pre: none
# post: returns the user's pronouns ('' = not set) and what she calls them
#       ('auto' = let her decide from the trust tier, a key of
#       memory.ADDRESS_FORMS, or 'custom:<text>')
@application.route("/getUserProfile", methods=["GET"])
def get_user_profile():
    response = jsonify({"pronouns": memory.load_pronouns(),
                        "address": memory.load_address(),
                        "town": memory.load_town()})
    response.headers["Cache-Control"] = "no-store"
    return response


# pre: JSON body with "pronouns", "address" and/or "town" (strings; '' clears
#      the pronouns / the town, anything unknown for address means 'auto')
# post: the given fields are persisted (data/user_pronouns.txt,
#       data/user_address.txt, data/user_town.txt - personal, never in git);
#       her prompt uses them from the next turn on. The CharacterMemory
#       sidecar reads the pronouns when it starts.
@application.route("/setUserProfile", methods=["POST"])
def set_user_profile():
    data = request.get_json(silent=True)
    fields = ("pronouns", "address", "town")
    if not isinstance(data, dict) or not (set(fields) & data.keys()):
        return jsonify({"message": "Send 'pronouns', 'address' and/or 'town'"}), 400
    for field in fields:
        if field in data and not isinstance(data[field], str):
            return jsonify({"message": f"'{field}' must be a string"}), 400
    if "pronouns" in data:
        memory.save_pronouns(data["pronouns"])
    if "address" in data:
        memory.save_address(data["address"])
    if "town" in data:
        memory.save_town(data["town"])
    return jsonify({"status": "ok", "pronouns": memory.load_pronouns(),
                    "address": memory.load_address(), "town": memory.load_town()})


def _model_in_list(model_name: str, server_models: list[str]) -> bool:
    """Does the configured model match anything the server advertises?

    Server tags differ from the name Amadeus actually sends: e.g. Unsloth
    lists a model as "unsloth/Qwen3.8-27B-GGUF" while the app talks to it as
    "Qwen3.8-27B-GGUF". Both forms work, so a match is a full-name match OR a
    base-name match (the part after the final "/"). Comparison is case-
    sensitive on the base name so a genuine typo still shows the amber dot.
    """
    name = (model_name or "").strip()
    if not name:
        return False
    if name in server_models:
        return True
    name_base = name.rsplit("/", 1)[-1]
    for mid in server_models:
        if isinstance(mid, str) and mid.strip().rsplit("/", 1)[-1] == name_base:
            return True
    return False


def _save_picked_model(provider: str, model, *, switched: bool = False) -> "str | None":
    """Store the model the user picked in Settings with a provider / Vertex
    row Save (or the Save a Test does first). Vertex names are stored as
    google/<name>, like /llm/provider does. Returns the model now saved, or
    None when no model came with the request (the caller then settles the
    saved one against the new server's list as before). `switched`: this very
    request changed the connection. The Model box starts empty on a new one,
    so the name is the user's own pick even when the old one had the same."""
    if not isinstance(model, str) or not model.strip():
        return None
    saved = vertex_auth.model_name(model) if provider == "vertex" else model.strip()
    setLLMModel(saved)
    if switched:
        connection_memory.note_model(saved, confirmed=True)
    return saved


def _settle_model_after_switch(provider: str, probe: dict) -> str:
    """The saved model after the top "Save" (or a Vertex save) switched the
    connection: kept when the new server's model list says it is there (the
    same matching as the /testConnection dot), cleared (the "No Model
    Selected." state) when the list says it is not - she must not chat with
    a model name the new server does not list - and left as is when the list
    could not be loaded (unreachable, key rejected, still loading) or the
    server takes any model name ("any_model"). For Vertex the list is the
    endpoint's own catalogue when it loaded (catalogue True): the saved name
    is compared WITHOUT its leading "google/" prefix - in the list -> kept,
    not in it -> cleared (the catalogue lists what the endpoint OFFERS; it
    over-promises in the other direction too, a listed name may still 404,
    which is why the Test button stays the proof). With the fixed fallback
    list (the catalogue could not be loaded) the model is left as is.
    Returns the model now saved ("" = none, shown as "No Model Selected.")."""
    model = memory.load_llm_model()
    if provider == "vertex":
        if probe.get("catalogue"):
            bare = (model or "").strip()
            if bare.startswith("google/"):
                bare = bare[len("google/"):]
            if bare and bare not in (probe.get("models") or []):
                chat.setLLMModel("")
                return ""
            connection_memory.note_model(model, confirmed=True)
        return model
    if probe.get("any_model"):
        return model
    if not probe.get("reachable") or probe.get("error") or probe.get("loading"):
        return model
    if not model.strip():
        return model
    if _model_in_list(model, probe.get("models") or []):
        connection_memory.note_model(model, confirmed=True)
        return model
    chat.setLLMModel("")
    return ""


# pre: none
# post: probes the (saved, or auto-detected) model server's /v1/models
#       endpoint and reports reachability plus the model names it offers
@application.route("/testConnection", methods=["GET"])
def test_connection():
    if chatgpt_llm.active():
        ready = chatgpt_auth.status()["signed_in"]
        model = chatgpt_llm.selected_model()
        return jsonify({"address": chatgpt_auth.RESOURCE, "configured": True, "reachable": ready,
                        "models": [model] if model else [], "configured_model": model,
                        "model_configured": ready, "model_found": ready,
                        "error": "" if ready else chatgpt_llm.SIGNED_OUT,
                        "voice_reachable": _voice_engine_reachable(), "builtin": False})
    builtin = builtin_llm.active()
    configured = True if builtin else memory.load_llm_server()
    address = _model_server_address()
    probe = llm.test_server(address, api_key=chat.API_KEY)
    model_name = getLLMModel()
    model_configured = bool(model_name.strip()) and model_name != "No Model Selected."
    model_found = (
        bool(probe["reachable"])
        and model_configured
        and (probe.get("any_model") or _model_in_list(model_name, probe["models"]))
    )
    if (model_found and not builtin and not probe.get("any_model")
            and memory.load_llm_server() == configured):   # not switched meanwhile
        connection_memory.note_model(model_name, confirmed=True)
    # The trap that cost an evening on 2026-10-07: a ":batch" name IS in the
    # server's model list, so the test cheerfully says "model found" - but
    # chat cannot use a batch-only model. Warn the moment the name is found.
    batch_warning = None
    if model_found and model_name.strip().endswith(":batch"):
        batch_warning = (
            f'WARNING: "{model_name.strip()}" is a batch-only model - the server '
            "serves it only through its batch service (results up to 24 h later), "
            f"so chat won't work with it. Use the same model without the "
            '":batch" suffix instead.'
        )
    return jsonify({
        "address": address,
        "configured": bool(configured),
        "reachable": probe["reachable"],
        "loading": bool(probe.get("loading")),
        "models": probe["models"],
        "configured_model": model_name,
        "model_configured": model_configured,
        "model_found": model_found,
        "batch_warning": batch_warning,
        "error": probe["error"],
        "voice_reachable": _voice_engine_reachable(),
        "builtin": builtin,
        "builtin_model_missing": builtin and builtin_llm.model_missing(),
        "builtin_state": builtin_server.status()["state"] if builtin else None,
    })


def _voice_engine_reachable(timeout: float = 2.0) -> bool:
    """Is the voice engine (GPT-SoVITS) answering at all? Any HTTP reply
    counts - its root path is not a real endpoint, so a 404 still means
    "up". Read-only, never generates speech; feeds the footer's
    "voice offline" note."""
    url = getattr(tts_module, "GPTSOVITS_API_URL", "http://127.0.0.1:9880")
    try:
        requests.get(url, timeout=timeout)
        return True
    except Exception:
        return False


# pre: relpath points inside the backend folder (generated/ or assets/)
# post: a stored voice line is streamed back for replay
@application.route("/message_audio/<path:relpath>", methods=["GET"], merge_slashes=False)
def message_audio(relpath):
    # History may still hold a URL from before the voice language changed.
    if voice_lang.is_reaction_clip(relpath):
        relpath = voice_lang.reaction_clip_path(relpath)
        if relpath is None:
            abort(404)
    parts = relpath.split("/")
    if (parts[0] not in ("generated", "assets") or len(parts) < 2
            or any(part in ("", ".", "..") for part in parts)
            or any(char in relpath for char in ("\\", ":", "\x00"))
            or Path(parts[-1]).suffix.lower() not in MESSAGE_AUDIO_EXTENSIONS):
        abort(404)
    root = Path(__file__).resolve().parent / parts[0]
    try:
        target = root.joinpath(*parts[1:]).resolve()
    except (OSError, RuntimeError, ValueError):
        abort(404)
    if not target.is_relative_to(root) or target.suffix.lower() not in MESSAGE_AUDIO_EXTENSIONS:
        abort(404)
    # Lines saved before v2.1.2 kept the engine's "0 bytes" WAV header, which
    # Firefox will not replay: write the real sizes in on first replay.
    if parts[0] == "generated" and target.parent == root and target.suffix.lower() == ".wav":
        tts_module.fix_wav_sizes(target)
    response = send_from_directory(root, target.relative_to(root).as_posix(), conditional=True)
    response.headers["Cache-Control"] = "no-store"
    return response


# pre: None
# post: hidden relationship stats (trust, and any added later), for the Settings view
@application.route("/stats", methods=["GET"])
def get_stats():
    response = jsonify({
        "status": "ok",
        "stats": stats.all_stats(),
        "touch_menu": {
            "items": {key: {"min_trust": item.min_trust,
                            "tier": stats.tier_label("trust", item.min_trust) if item.min_trust else None}
                      for key, item in touch_menu.MENU_ITEMS.items()},
            "hidden_trust": touch_menu.HIDDEN_TRUST,
        },
    })
    response.headers["Cache-Control"] = "no-store"
    return response


# pre: None
# post: her mood right now in plain words ([] = all normal) and the things
#       on her mind about the user, for Settings -> Personality & mood
@application.route("/mood", methods=["GET"])
def get_mood():
    trust = stats.load_stat("trust")
    items = concerns.load(chat._concerns_path())
    descriptions, levels = feelings.for_settings(trust=trust, path=chat._feelings_path())
    response = jsonify({
        "status": "ok",
        "feelings": descriptions,
        "levels": levels,
        "concerns": [
            {"index": n, "text": i["text"], "status": i["status"],
             "added": i["added"].isoformat() if i["added"] else None,
             "due": i["due"].isoformat() if i["due"] else None,
             "done": i["done"].isoformat() if i["done"] else None}
            for n, i in enumerate(items)],
    })
    response.headers["Cache-Control"] = "no-store"
    return response


# pre: JSON body {"text": one of her lines}
# post: {"feeling": id or null} for the page's animation; nothing is stored
@application.route("/avatar/feeling", methods=["POST"])
def get_reply_feeling():
    body = request.get_json(silent=True)
    text = body.get("text") if isinstance(body, dict) else None
    if not isinstance(text, str):
        return jsonify({"message": "text is required"}), 400
    return jsonify({"status": "ok", "feeling": reply_feeling.of(text)})


# pre: index = a position in the /mood concerns list
# post: that concern is removed from data/concerns.txt
@application.route("/concerns/<int:index>", methods=["DELETE"])
def delete_concern(index):
    if not concerns.remove(index, path=chat._concerns_path()):
        return jsonify({"message": "That item is no longer on the list."}), 404
    return jsonify({"status": "ok"})


# ---------- CONVERSATIONS (chat sessions) ----------

# post: lists all sessions (newest activity first) and which one is active
@application.route("/conversations", methods=["GET"])
def list_conversations():
    return jsonify({"status": "ok", **memory.conversation_sidebar()})


# pre: optional JSON body {"title": str}
# post: a new session is created AND becomes active
@application.route("/conversations", methods=["POST"])
def create_conversation():
    data = request.get_json(silent=True)
    title = data.get("title") if isinstance(data, dict) else None
    previous = memory.load_active_conversation()
    conv_id = memory.create_conversation(title if isinstance(title, str) else None)
    cross_tab.on_tab_left(previous, conv_id)   # memory service learns the tab left
    return jsonify({"status": "ok", "id": conv_id})


# post: the given session becomes active (its messages then come from /getMemory)
@application.route("/conversations/<int:conversation_id>/activate", methods=["POST"])
def activate_conversation(conversation_id):
    previous = memory.load_active_conversation()
    try:
        active = memory.set_active_conversation(conversation_id)
    except ValueError:
        return jsonify({"message": "Conversation not found"}), 404
    cross_tab.on_tab_left(previous, active)   # memory service learns the tab left
    return jsonify({"status": "ok", "active_id": active})


@application.route("/conversation-groups", methods=["POST"])
@application.route("/conversation-groups/<int:group_id>", methods=["PATCH"])
def save_conversation_group(group_id=None):
    data = request.get_json(silent=True)
    name = data.get("name") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip():
        return jsonify({"message": "Enter a group name."}), 400
    saved_id = memory.save_conversation_group(name, group_id)
    if saved_id is None:
        return jsonify({"message": "Group not found."}), 404
    return list_conversations()


@application.route("/conversation-groups/<int:group_id>", methods=["DELETE"])
def delete_conversation_group(group_id):
    if not memory.delete_conversation_group(group_id):
        return jsonify({"message": "Group not found."}), 404
    return list_conversations()


@application.route("/conversations/<int:conversation_id>/organization", methods=["PATCH"])
def organize_conversation(conversation_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"message": "Invalid chat change."}), 400
    if data.keys() == {"archived"} and type(data["archived"]) is bool:
        if data["archived"] and reply_jobs.current(conversation_id) is not None:
            return jsonify({"message": "Wait until she finishes replying before archiving."}), 409
        ok = memory.set_conversation_archived(conversation_id, data["archived"])
    elif data.keys() == {"group_id"} and (data["group_id"] is None or type(data["group_id"]) is int):
        try:
            ok = memory.move_conversation(conversation_id, data["group_id"])
        except ValueError as exc:
            return jsonify({"message": str(exc)}), 404
    else:
        return jsonify({"message": "Invalid chat change."}), 400
    if not ok:
        return jsonify({"message": "Conversation not found"}), 404
    return list_conversations()


# pre: JSON body {"title": str}
# post: the session is renamed
@application.route("/conversations/<int:conversation_id>", methods=["PATCH"])
def rename_conversation(conversation_id):
    data = request.get_json(silent=True)
    title = data.get("title") if isinstance(data, dict) else None
    if not isinstance(title, str) or not title.strip():
        return jsonify({"message": "No title received"}), 400
    try:
        ok = memory.rename_conversation(conversation_id, title)
    except ValueError:
        return jsonify({"message": "Title must not be empty"}), 400
    if not ok:
        return jsonify({"message": "Conversation not found"}), 404
    return jsonify({"status": "ok"})


# post: the session and all of its messages are removed; at least one session
#       always remains, and when the deleted one was active the response carries
#       the id that took over so the client can load its messages
@application.route("/conversations/<int:conversation_id>", methods=["DELETE"])
def delete_conversation(conversation_id):
    try:
        was_active = memory.load_active_conversation() == conversation_id
    except Exception:
        was_active = False
    try:
        ok = memory.delete_conversation(conversation_id)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    if not ok:
        return jsonify({"message": "Conversation not found"}), 404
    resp = {"status": "ok"}
    if was_active:
        resp["active_id"] = memory.load_active_conversation()
    return jsonify(resp)


def model_ready() -> Dict[str, object]:
    """Is the configured model actually servable right now?

    Uses the same standard /models probe (test_server) and the same model-name
    matching (_model_in_list) as the /testConnection footer dot, so the /greet
    route only fires when the footer would show 'connected'. No LLM generation
    is attempted here - this is a cheap reachability + model-name check only.
    """
    if chatgpt_llm.active():
        signed_in = chatgpt_auth.status()["signed_in"]
        return {"ready": signed_in, "reason": "" if signed_in else chatgpt_llm.SIGNED_OUT}
    address = _model_server_address()
    model_name = getLLMModel()
    if builtin_llm.active() and builtin_llm.model_missing():
        return {"ready": False, "reason": "built-in model not installed"}
    if not model_name or model_name == "No Model Selected.":
        return {"ready": False, "reason": "no model configured"}
    probe = llm.test_server(address, api_key=chat.API_KEY, timeout=5.0)
    if not probe["reachable"]:
        return {"ready": False,
                "reason": f"model server unreachable at {address}"}
    if not (probe.get("any_model") or _model_in_list(model_name, probe["models"])):
        return {"ready": False,
                "reason": f"model '{model_name}' not served by {address}"}
    return {"ready": True, "reason": ""}


def _mint_speech_id_text(ja_text, assistant_id, fixed_english="") -> str:
    """Register a single-use speech id for an EXPLICIT Japanese text (the
    same table the /speech/<id> streaming endpoint reads). `fixed_english`:
    the English key when the text is one of her pre-written lines, so the
    voice language can speak its stored translation (voice_lang)."""
    speech_id = uuid.uuid4().hex
    with _speech_requests_lock:
        now = time.monotonic()
        for key in [k for k, item in _speech_requests.items()
                    if now - item[0] > 300]:
            _speech_requests.pop(key, None)
        _speech_requests[speech_id] = (now, ja_text, assistant_id, fixed_english)
        while len(_speech_requests) > 20:
            _speech_requests.pop(next(iter(_speech_requests)))
    voice_gate.expect(speech_id)
    return speech_id


# pre: the configured model is servable (see model_ready) and an API key set
def _mint_speech_id(pack, assistant_id) -> str:
    """Mint a single-use speech id for a stored assistant line (the same
    mechanism /greet uses for the startup greeting)."""
    return _mint_speech_id_text(pack.assistant_reply_JPS, assistant_id)


def _connection_settings_present() -> bool:
    """The minimum saved-settings signal for the first-launch ceremony:
    a real model name. The server address may be empty (= auto-detect the
    local ports) and the API key may be empty (servers that need no key),
    so the model name is what makes "settings saved" true."""
    model = getLLMModel()
    return bool(model) and model != "No Model Selected."


def _serve_ceremony_line(kind: str, ready: Dict[str, object],
                         new_state: str, conv, device):
    """Deliver one of the fixed first-launch lines (intro / trying /
    reminder): store it as a greeting line, mint the speech id from the
    SPOKEN text (separate from the shown Japanese for these lines - see
    ceremony.py), and return the /greet JSON with the ceremony fields.
    These lines never touch the model, so a fresh install can speak them
    with nothing configured yet."""
    en, ja_display, ja_voice = ceremony.line(kind)
    pack = AmadeusPack(assistant_reply_ENG=en, assistant_reply_JPS=ja_display)
    assistant_id, conv_id = _store_greeting_line(pack, conv, client=device)
    ceremony.note(kind, new_state)
    speech_id = _mint_speech_id_text(ja_voice, assistant_id, fixed_english=en)
    return jsonify({
        "ready": bool(ready["ready"]),
        "response": en,
        "speech_id": speech_id,
        "assistant_id": assistant_id,
        "conversation_id": conv_id,
        "ceremony": new_state,
        "kind": kind,
        # A wait line: spoken, but the ceremony goes on (box stays locked).
        "wait": True,
    })


def _serve_wake_up(conv, device):
    """Deliver the wake-up line and end the ceremony for good.

    The line is GENERATED (not fixed), through the same guard ladder as
    every other greeting - one forced call, one bounded retry, the
    time-lie net. If generation fails on a reachable model, the static
    fallback line ships instead: she is never left silent, and the chat
    box unlocks only after a line actually lands."""
    if not _wake_gate.acquire(blocking=False):
        # A wake-up is already being generated (e.g. a settings-save
        # re-fired the probe mid-generation): stay silent - the in-flight
        # call ships the line and flips the state to done, and the client
        # keeps polling until it does.
        return jsonify({"ready": False,
                        "reason": "wake-up in progress",
                        "ceremony": memory.load_ceremony_state()})
    try:
        kind = "wake"
        fixed_en = ""
        try:
            pack, assistant_id, conv_id = generate_greeting(mode="wake", conversation_id=conv, client=device)
            voice = pack.assistant_reply_JPS
        except (context_window.PromptTooLarge, chatgpt_llm.ChatGPTError) as exc:
            return _llm_error_response(exc)
        except Exception as exc:
            print("[Flask] Wake-up failure:", repr(exc))
            kind = "builtin_fallback" if builtin_llm.active() else "fallback"
            en, ja_display, ja_voice = ceremony.line(kind)
            pack = AmadeusPack(assistant_reply_ENG=en, assistant_reply_JPS=ja_display)
            assistant_id, conv_id = _store_greeting_line(pack, conv, client=device)
            voice = ja_voice
            fixed_en = en
        ceremony.note(kind, memory.CEREMONY_DONE)
        speech_id = _mint_speech_id_text(voice, assistant_id, fixed_english=fixed_en)
        return jsonify({
            "ready": True,
            "response": pack.assistant_reply_ENG,
            "speech_id": speech_id,
            "assistant_id": assistant_id,
            "conversation_id": conv_id,
            "ceremony": memory.CEREMONY_DONE,
            "kind": kind,
            **_thoughts_field(assistant_id),
        })
    finally:
        _wake_gate.release()


# post: if the first-launch ceremony (ceremony.py) is not done yet, this
#       route drives it: the fixed intro / trying / reminder lines (which
#       need no model at all), the generated wake-up line once the model
#       answers, or the static fallback if generation fails - adding the
#       "ceremony" + "kind" fields to the usual response. Once the
#       ceremony is done it behaves exactly as before: a key is required
#       (cloud providers only - keyless local / LAN / custom servers pass),
#       the model must be ready, and one generated greeting is stored as
#       a normal assistant message with a single-use speech id minted for
#       its Japanese line (the same voice mechanism a normal reply uses).
#       If the model is not ready yet, returns 200 with ready=false so
#       the client can wait (and re-fire when the model comes up) instead
#       of treating it as an error. The body may carry {"just_saved":
#       true} when the client just saved connection settings - a fresh
#       attempt, which re-says the "trying" line and restarts the
#       reminder clock even while already "connecting".
@application.route("/greet", methods=["POST"])
@chatgpt_llm.background_task
def greet():
    if not chatgpt_llm.background_allowed():
        return jsonify({"ready": False, "reason": chatgpt_llm.BACKGROUND_DISABLED,
                        "superseded": True, "ceremony": memory.CEREMONY_DONE})
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    just_saved = bool(body.get("just_saved"))
    # The page reloaded after a restart from Settings: she says she is back.
    restarted = bool(body.get("restarted"))
    state = memory.load_ceremony_state()
    conv = _conversation_from(body) if body.get("conversation_id") is not None else None
    device = _request_client(body)
    if conv is not None and reply_jobs.current(conv) is not None:
        return jsonify({"ready": False, "busy": True, "ceremony": state})

    if state != memory.CEREMONY_DONE:
        ready = model_ready()
        # A "ready" brain must also be ABLE TO TALK: a CLOUD provider
        # without a key would leave a fresh user with an unlocked box that
        # answers nothing (2026-10-07, fresh en-US VM: she woke on a
        # keyless probe and every message 400'd until a key value was
        # added), so until a key is present she stays on the waiting lines.
        # Keyless local / LAN / custom servers are NOT gated (2026-11-12,
        # MH's call): the client sends a placeholder and such a server
        # answers fine without one.
        if ready["ready"] and not has_api_key():
            ready = {"ready": False, "reason": "API key not set yet"}
        if builtin_llm.active():
            # Built-in model: nothing to connect, NAME FIRST (ceremony.py).
            kind, new_state = ceremony.decide_builtin(
                state, bool(ready["ready"]), builtin_llm.model_missing(),
                bool(memory.load_username().strip()), just_saved=just_saved,
                server_state=builtin_server.status()["state"],
                runner_missing=builtin_llm.runner_missing())
        else:
            kind, new_state = ceremony.decide(
                state, bool(ready["ready"]), _connection_settings_present(),
                just_saved=just_saved,
                name_set=bool(memory.load_username().strip()))
        if kind in ceremony.FIXED_KINDS or kind == "wake":
            conv = conv if conv is not None else memory.load_active_conversation()
            if reply_jobs.current(conv) is not None:
                return jsonify({"ready": False, "busy": True, "ceremony": state})
            if kind == "wake":
                return _serve_wake_up(conv, device)
            return _serve_ceremony_line(kind, ready, new_state, conv, device)
        if kind == "normal":
            # Brand-new install whose model is already running: record the
            # ceremony as done and run the normal greeting below.
            ceremony.note(kind, new_state)
        elif kind is None:
            # Nothing new to say this call (e.g. the reminder window has
            # not elapsed): the client keeps waiting - same shape as the
            # old not-ready reply, plus where the ceremony stands.
            return jsonify({"ready": False, "reason": ready["reason"],
                            "ceremony": state})
        # kind == "normal" falls through to the normal path below.

    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    ready = model_ready()
    if not ready["ready"]:
        return jsonify({"ready": False, "reason": ready["reason"],
                        "ceremony": memory.CEREMONY_DONE})
    # Greeting cooldown: the app was opened, refreshed or reconnected within
    # the configured window of her last startup greeting in this tab, and
    # the user wrote nothing since - keep that greeting instead of a new
    # one. The gate holds across the whole check -> generate -> note, so two
    # /greet requests arriving at the same moment (two tabs, a phone, a
    # reconnect) generate at most once: the second waits for the first, then
    # sees the cooldown. The page treats "superseded" as "greeted, no line,
    # no retry". Applies to startup AND restart mode; the first-launch
    # ceremony lines above and the tab-switch route are untouched.
    conv = conv if conv is not None else memory.load_active_conversation()
    with greeting_cooldown.gate:
        if reply_jobs.current(conv) is not None:
            return jsonify({"ready": False, "busy": True, "ceremony": state})
        if greeting_cooldown.recent_greeting(conv) is not None:
            return jsonify({"ready": False, "reason": "recent greeting",
                            "superseded": True, "cooldown": True,
                            "ceremony": memory.CEREMONY_DONE})
        try:
            pack, assistant_id, conv_id = generate_greeting(
                mode="restart" if restarted else "startup", conversation_id=conv, client=device)
        except GreetingSuperseded:
            # The user spoke first while the line was being written: no line,
            # not an error - the conversation is already going.
            return jsonify({"ready": False, "reason": "user spoke first",
                            "superseded": True,
                            "ceremony": memory.CEREMONY_DONE})
        except Exception as exc:
            print("[Flask] Greeting failure:", repr(exc))
            return _llm_error_response(exc)
        greeting_cooldown.note_greeting(conv_id, assistant_id)

    speech_id = _mint_speech_id(pack, assistant_id)
    return jsonify({
        "ready": True,
        "response": pack.assistant_reply_ENG,
        "speech_id": speech_id,
        "assistant_id": assistant_id,
        "conversation_id": conv_id,
        "ceremony": memory.CEREMONY_DONE,
        **_thoughts_field(assistant_id),
    })


# pre: the target conversation exists and the client has already activated
#      it (/conversations/<id>/activate); this route does NOT change the
#      active tab - the greeting is pinned to conversation_id, so it is
#      generated against and stored in exactly that tab even if the user
#      switches again while it is being written. The configured model is
#      servable. There are NO staleness/cooldown gates: a topic-switch
#      acknowledgment is voiced on every switch; the client sends the tab
#      the user left ({"previous_id": n}) to name the topic change.
# post: stores ONE line as a plain assistant line in the target tab and mints
#       the speech id - the same shape as /greet. A not-ready model returns
#       200 with {"ready": false, "reason": ...}: the client treats that as
#       "no line", never an error (a tab switch must never break).
@application.route("/conversations/<int:conversation_id>/greet", methods=["POST"])
@chatgpt_llm.background_task
def greet_conversation(conversation_id):
    if not chatgpt_llm.background_allowed():
        return jsonify({"ready": False, "reason": chatgpt_llm.BACKGROUND_DISABLED,
                        "superseded": True})
    # While the first-launch ceremony runs, tab switches deliver no line:
    # the chat box stays locked until the wake-up (or fallback) line lands,
    # and nothing may speak before it. The guard sits before ANY store
    # access.
    ceremony_state = memory.load_ceremony_state()
    if ceremony_state != memory.CEREMONY_DONE:
        return jsonify({"ready": False,
                        "reason": "first launch in progress",
                        "ceremony": ceremony_state})
    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    # The tab the user LEFT - the topic-switch line names it. The client
    # activates the target BEFORE asking for this greeting, so it sends the
    # previous tab as {"previous_id": n}; the active tab is only a fallback
    # for older clients (and is the target itself after a client-side
    # switch, which load_previous_tab_summary drops). Missing / invalid /
    # unknown -> None: the line simply can't name the previous tab.
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    raw_previous = body.get("previous_id")
    if isinstance(raw_previous, int) and not isinstance(raw_previous, bool):
        previous_id = raw_previous
    else:
        try:
            previous_id = memory.load_active_conversation()
        except Exception:
            previous_id = None
    # Existence check only - activating here would yank the active tab back
    # if the user has already switched on (2026-10-15 fix).
    if not memory.conversation_exists(conversation_id):
        return jsonify({"message": "Conversation not found"}), 404
    ready = model_ready()
    if not ready["ready"]:
        return jsonify({"ready": False, "reason": ready["reason"]})
    if reply_jobs.current(conversation_id) is not None:
        return jsonify({"ready": False, "busy": True})
    try:
        pack, assistant_id, conv_id = generate_greeting(
            mode="switch", conversation_id=conversation_id,
            previous_conversation_id=previous_id, client=_request_client(body))
    except GreetingSuperseded:
        return jsonify({"ready": False, "reason": "user spoke first",
                        "superseded": True})
    except Exception as exc:
        print("[Flask] Switch-greeting failure:", repr(exc))
        return _llm_error_response(exc)
    speech_id = _mint_speech_id(pack, assistant_id)
    return jsonify({
        "ready": True,
        "response": pack.assistant_reply_ENG,
        "speech_id": speech_id,
        "assistant_id": assistant_id,
        "conversation_id": conv_id,
        **_thoughts_field(assistant_id),
    })


# pre: the conversation exists and is the one the user is looking at; the
#      configured model is servable
# post: the user poked her (the Poke button or a tap on her shoulders): she
#       starts talking with ONE line, stored as a poke line in that tab, in
#       the /greet shape. Not ready / first launch / the user spoke first ->
#       200 {"ready": false, "reason": ...}; a model failure -> 502.
@application.route("/conversations/<int:conversation_id>/poke", methods=["POST"])
def poke_conversation(conversation_id):
    ceremony_state = memory.load_ceremony_state()
    if ceremony_state != memory.CEREMONY_DONE:
        return jsonify({"ready": False,
                        "reason": "first launch in progress",
                        "ceremony": ceremony_state})
    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    if not memory.conversation_exists(conversation_id):
        return jsonify({"message": "Conversation not found"}), 404
    ready = model_ready()
    if not ready["ready"]:
        return jsonify({"ready": False, "reason": ready["reason"]})
    if reply_jobs.current(conversation_id) is not None:
        return jsonify({"ready": False, "busy": True})
    try:
        pack, assistant_id, conv_id = generate_greeting(
            mode="poke", conversation_id=conversation_id,
            client=_request_client(request.get_json(silent=True) or {}))
    except GreetingSuperseded:
        return jsonify({"ready": False, "reason": "user spoke first",
                        "superseded": True})
    except Exception as exc:
        print("[Flask] Poke failure:", repr(exc))
        return _llm_error_response(exc)
    speech_id = _mint_speech_id(pack, assistant_id)
    return jsonify({
        "ready": True,
        "response": pack.assistant_reply_ENG,
        "speech_id": speech_id,
        "assistant_id": assistant_id,
        "conversation_id": conv_id,
        **_thoughts_field(assistant_id),
    })


# pre: the conversation exists and is the one the user is looking at; outfit is
#      a known Live2D outfit ID; the configured model is servable
# post: the user changed her outfit in Settings: she reacts naturally with one
#       line, stored as an outfit greeting in that tab, in the /greet shape.
#       Claims reply_jobs so /reply-status reports busy while she writes it.
@application.route("/conversations/<int:conversation_id>/outfit-reaction", methods=["POST"])
def outfit_reaction_route(conversation_id):
    ceremony_state = memory.load_ceremony_state()
    if ceremony_state != memory.CEREMONY_DONE:
        return jsonify({"ready": False,
                        "reason": "first launch in progress",
                        "ceremony": ceremony_state})
    if not has_api_key():
        return jsonify({"ready": False, "reason": "No API key"})
    if not memory.conversation_exists(conversation_id):
        return jsonify({"message": "Conversation not found"}), 404
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        abort(400)
    next_outfit = outfit_reaction.normalize_outfit(body.get("outfit"))
    if next_outfit is None:
        return jsonify({"message": "Unknown outfit"}), 400
    prev_outfit = outfit_reaction.normalize_outfit(body.get("previous_outfit"))
    if prev_outfit == next_outfit:
        return jsonify({"ready": False, "reason": "outfit unchanged"})
    ready = model_ready()
    if not ready["ready"]:
        return jsonify({"ready": False, "reason": ready["reason"]})
    job = reply_jobs.claim(conversation_id)
    if job is None:
        return jsonify({"ready": False, "busy": True})
    try:
        with reply_jobs.work(job):
            pack, assistant_id, conv_id = generate_greeting(
                mode="outfit",
                conversation_id=conversation_id,
                client=_request_client(body),
                outfit=(prev_outfit, next_outfit),
            )
    except GreetingSuperseded:
        return jsonify({"ready": False, "reason": "user spoke first",
                        "superseded": True})
    except reply_jobs.Cancelled:
        return jsonify({"ready": False, "cancelled": True})
    except Exception as exc:
        print("[Flask] Outfit reaction failure:", repr(exc))
        return _llm_error_response(exc)
    finally:
        reply_jobs.finish(job)
    speech_id = _mint_speech_id(pack, assistant_id)
    return jsonify({
        "ready": True,
        "response": pack.assistant_reply_ENG,
        "speech_id": speech_id,
        "assistant_id": assistant_id,
        "conversation_id": conv_id,
        **_thoughts_field(assistant_id),
    })


# pre: message_id is her latest visible line and a generated greeting
#      (chat.regenerate_greeting enforces both)
# post: a new version of that greeting is stored (the old one stays as an
#       earlier version) and returned in the /greet shape. Not allowed ->
#       400 with a plain message; unknown id -> 404; the user spoke first
#       -> 200 {"ready": false, "superseded": true}; a model failure -> 502
#       with the old version restored.
@application.route("/greetings/<int:message_id>/regenerate", methods=["POST"])
def regenerate_greeting_route(message_id):
    if memory.load_ceremony_state() != memory.CEREMONY_DONE:
        return jsonify({"message": "Not available during the first launch."}), 400
    if not has_api_key():
        return jsonify({"message": "No API key. Add one in Settings."}), 400
    ready = model_ready()
    if not ready["ready"]:
        return jsonify({"message": f"The AI server isn't ready: {ready['reason']}"}), 503
    row = memory.load_greeting_row(message_id)
    if row is None:
        return jsonify({"message": "Message not found"}), 404
    conv = row["conversation_id"]
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        abort(400)
    if body.get("conversation_id") is not None and _conversation_from(body) != conv:
        abort(404)
    job = reply_jobs.claim(conv)
    if job is None:
        return _busy_reply(conv)
    try:
        with reply_jobs.work(job):
            pack, assistant_id, conv_id = regenerate_greeting(message_id)
    except LookupError:
        return jsonify({"message": "Message not found"}), 404
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    except GreetingSuperseded:
        return jsonify({"ready": False, "reason": "user spoke first",
                        "superseded": True})
    except Exception as exc:
        print("[Flask] Greeting-regenerate failure:", repr(exc))
        return _llm_error_response(exc)
    finally:
        reply_jobs.finish(job)
    speech_id = _mint_speech_id(pack, assistant_id)
    return jsonify({
        "ready": True,
        "response": pack.assistant_reply_ENG,
        "speech_id": speech_id,
        "assistant_id": assistant_id,
        "conversation_id": conv_id,
        **_thoughts_field(assistant_id),
    })
