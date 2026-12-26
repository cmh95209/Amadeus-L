import memory as store
import builtin_llm
import chatgpt_llm
import providers
import connection_memory
import context_window
import local_reasoning
import helper_budget
from llm import get_llm, reset_llm, maybe_strip_rejected_params
import llm as _llm_module
from pydantic import BaseModel, Field, PrivateAttr
from typing import Optional
from langchain_core.utils.function_calling import convert_to_openai_tool
import json
import re
import threading
import unicodedata
import time
import concurrent.futures
import difflib
import functools
import inspect
from contextvars import copy_context
from dataclasses import replace
from datetime import datetime
from urllib.parse import urlsplit
import concerns
import feelings
import stats
import timing
import voice_gate
import ja_voice
import speech_text
import webdates
import webfetch
import weblinks
import webreader
import websearch
import weather
import youtube
import action_lines
import dot_lines
import cm_bridge
import cross_tab
import attachments
import source_tags
import live_lookup
import prompt_reuse
import reply_lang
import meaning
import self_awareness
import outfit_reaction
import reply_errors
import reply_jobs
import recall_diag
import recall_policy
import call_log
import inner_thoughts
import thoughts
import cloud_retry
import helper_llm
import summary_policy
import display_lang

default_LLM_Model = store.DEFAULT_LLM_MODEL
API_KEY = store.load_api_key()
LLM_Model = store.load_llm_model(default_model=default_LLM_Model)


#pre: The intended new_model is a string e.g., "deepseek/deepseek-v3.2-exp"
#post: global LLM_Model should be changed to new_model
#      LLM_Model.txt should be updated accordingly, to store the latest model the user chose.
def setLLMModel(new_model: str):
    global LLM_Model
    LLM_Model = new_model.strip()
    store.save_llm_model(LLM_Model)
    connection_memory.note_model(LLM_Model)
    reset_llm()  # IMPORTANT: recreate ChatOpenAI with the new model
    print("[Amadeus] Model changed to " + LLM_Model)


#pre:
#post: If LLM_Model is empty, return an Error message
#      else, return the LLM Model e.g., "deepseek/deepseek-v3.2-exp"
def getLLMModel():
    global LLM_Model
    if chatgpt_llm.active():
        return chatgpt_llm.selected_model() or chatgpt_llm.DEFAULT_MODEL
    if builtin_llm.active():
        return builtin_llm.model_name()   # what the built-in server serves
    return LLM_Model.strip() if LLM_Model else "No Model Selected."


#pre: key_string is a string in the format: "sk-or-v1-566...."
#post: API_KEY set to key_string
#      API_Key.txt should also be updated accordingly.
def setKey(key_string: str):
    global API_KEY
    next_key = key_string.strip()
    store.save_api_key(next_key)
    API_KEY = next_key
    reset_llm()  # IMPORTANT: recreate with new key
    print("[Amadeus] API key updated")


#pre: new_personality is new context for personality e.g., "This is Kurisu Makise....etc"
#post: Should update personality.txt using store.save_personality.
#      yes i know this is a bit round about, but to keep consistency.
def setPersonality(new_personality: str):
    store.save_personality(new_personality)
    print("[Amadeus] Updated personality!")


def getPersonality() -> str:
    return store.load_personality()


def has_api_key() -> bool:
    # A key is only a gate for CLOUD providers. Her built-in model's server
    # has no key at all (and no fake key goes into api_key.txt); local /
    # LAN / custom servers take a key only if the user saved one - a
    # keyless one is fine, the model client sends a placeholder instead
    # (llm.py). A cloud provider with no key anywhere still answers
    # "No API key. Add one in Settings."
    if chatgpt_llm.active() or builtin_llm.active() or bool(API_KEY.strip()):
        return True
    return providers.get(providers.active_id())["kind"] != "cloud"


#pre:
#post: memory.json should be erased
def resetMemory(conversation_id=None):
    store.reset_memory(conversation_id)
    print("[Amadeus] Memory Reset!")


#pre:
#post: returns a dict of JSON e.g., [{"role": "user", "content": "kurisu"....}....]
def get_raw_memory():
    return store.load_memory_raw()


class AmadeusPack(BaseModel):
    _verbatim_message_ids: tuple[int, ...] = PrivateAttr(default=())
    # A touch reaction's thoughts and its translation's, carried from the
    # worker that wrote it to the code that saves it (thoughts.py).
    _thoughts: Optional[dict] = PrivateAttr(default=None)
    _translation_thoughts: Optional[dict] = PrivateAttr(default=None)
    _thoughts_fixed: bool = PrivateAttr(default=False)
    _written_from: Optional[object] = PrivateAttr(default=None)   # the touch prompt's context (inner_thoughts.py)
    _awareness_token: str | None = PrivateAttr(default=None)
    _static_line: bool = PrivateAttr(default=False)
    _model_elapsed_s: float | None = PrivateAttr(default=None)

    @property
    def verbatim_message_ids(self) -> tuple[int, ...]:
        return self._verbatim_message_ids

    assistant_reply_JPS: str = Field(..., description=(
        "PRIMARY response: Amadeus's dialogue written natively in Japanese, as she would actually speak it. "
        "Must be plain spoken Japanese ONLY, for TTS - do NOT append the English translation or any "
        "English line/sentence to it (the English belongs solely in assistant_reply_ENG). "
        " Allowed: Japanese characters, ASCII letters/digits if needed, and these punctuation marks only: 、。！？"
        " Newlines are allowed. Do NOT include: parentheses/brackets/quotes/asterisks/emojis/markdown/ellipses (…)/colons/semicolons."
        " Avoid long dashes and repeated punctuation.")
    )
    assistant_reply_ENG: str = Field(..., description="Translation of assistant_reply_JPS into the language the user reads (English unless the instructions name another), shown in the UI for the user to read.")


# This class description also goes to the model as tool metadata. The
# separate display step uses the selected language and can reuse Japanese.
class AmadeusReply(BaseModel):
    """Voice-first call 1 output: ONLY the Japanese line she actually speaks.

    The English display line is written by a separate, faster follow-up call
    (getOutputPackedVoiceFirst -> _translate_reply_en), so her voice can start
    while the translation is still being written. Same field constraints as
    AmadeusPack.assistant_reply_JPS.
    """
    assistant_reply_JPS: str = Field(..., description=(
        "Amadeus's dialogue written natively in Japanese, as she would actually speak it. "
        "Must be plain spoken Japanese ONLY, for TTS - this step has no English field, so do "
        "NOT append the English translation or any English line/sentence to it. "
        "Allowed: Japanese characters, ASCII letters/digits if needed, and these punctuation marks only: 、。！？"
        " Newlines are allowed. Do NOT include: parentheses/brackets/quotes/asterisks/emojis/markdown/ellipses (…)/colons/semicolons."
        " Avoid long dashes and repeated punctuation."
    ))
    

# Reply packs keep the Japanese source in assistant_reply_JPS. The legacy
# assistant_reply_ENG field carries the chosen display text and can be empty
# while voice-first translation is pending.


# =============================================================================
#  WEB ACCESS (toggleable)
#
#  When the web-access toggle is ON, Amadeus is given a "web_search" tool
#  alongside her normal reply format. She decides for herself when she needs
#  fresh information (news, today's date, current events...). The search runs
#  through Firecrawl's free keyless search (DuckDuckGo-style `ddgs` as the
#  backup) - no API key, no cloud account.
# =============================================================================

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the web for up-to-date information from live sources. Use it for today's "
            "date, current events, news, sports results, prices (weather: use get_weather) - "
            "and for ANY specific "
            "thing the user mentions that may postdate your knowledge: recent movie, TV, anime "
            "or game releases, gacha banners or characters, product versions, software updates, "
            "and similar. When the user says they recently saw, played, bought or experienced "
            "something specific, search FIRST and tailor your reply to what you find. "
            "Do not use it for timeless general knowledge or pure small talk. "
            "Write the query WITHOUT a year unless the user named one - today's date is in "
            "your RIGHT NOW note, and an old year brings back old pages."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "A short, specific search query."},
                # Shown with the search under her reply; written in the same call.
                "why": {"type": "string", "description": (
                    "After the query, written in English (not Japanese): one short sentence, first person, in your own voice - "
                    "what makes you want to look this up now, not the query again in other words. The user can read it.")},
            },
            "required": ["query"],
        },
    },
}
SEARCH_WHY_MAX_CHARS = 300   # longer = not one short sentence, dropped
SEARCH_WHY_TRANSLATE_S = 10.0   # a reason in another language: translated within this time, else not shown


def _web_search_tool() -> dict:
    """The search tool, its "why" asked for in the language the user reads
    (English readers: WEB_SEARCH_TOOL unchanged)."""
    if display_lang.get() == "en":
        return WEB_SEARCH_TOOL
    tool = json.loads(json.dumps(WEB_SEARCH_TOOL))
    why = tool["function"]["parameters"]["properties"]["why"]
    why["description"] = why["description"].replace(
        "in English (not Japanese)",
        "in Japanese" if _display_is_japanese() else f"in {_display_name()}{_script_hint()} (not Japanese)")
    return tool


def _search_why(value, query: str) -> str:
    """Her reason for a search, in whatever language she wrote it; "" when it
    is unusable (missing, too long, the query again). It never costs the
    search."""
    text = " ".join(value.split()).strip("\"'「」“” ") if isinstance(value, str) else ""
    if (not _usable_source(text) or len(text) > SEARCH_WHY_MAX_CHARS
            or _degenerate_field(text) or _is_verbatim_echo(text, query)):
        return ""
    return text


def _search_why_readable(text: str) -> bool:
    """Is her reason in the language the user reads?"""
    return _has_japanese(text) if _display_is_japanese() else _display_line_ok(text)


def _add_search_why(source: dict, why: str, query: str) -> None:
    """Put her reason with its search. In another language (small models often
    write Japanese for a Chinese reader) it is translated while the search
    runs; the reply never waits for it, and without a translation in time
    nothing is shown."""
    source["why"] = ""     # the key is there from the start: only its value changes later
    if _search_why_readable(why):
        source["why"] = why
        return
    try:
        threading.Thread(target=copy_context().run, args=(_translate_search_why, source, why, query),
                         daemon=True, name="search-why").start()
    except Exception as exc:  # noqa: BLE001
        print(f"[Amadeus] Search reason: not translated ({type(exc).__name__})")


@chatgpt_llm.deferred_translation
def _translate_search_why(source: dict, why: str, query: str) -> None:
    try:
        # One task at a time: it would hold up her reply and push her prompt
        # out of the server's memory.
        if helper_llm.effective_mode() == "same" and _own_server_one_task():
            return
        name = _display_name()
        # A job of its own: its short limit must not touch the reply's.
        with reply_jobs.work(reply_jobs.Job(0, None, time.monotonic() + SEARCH_WHY_TRANSLATE_S)), \
                call_log.tag("translation"):
            text = _translate_sections(_translation_llm(), why, lambda part: [{"role": "user", "content": (
                f"Translate this sentence into natural {name}{_script_hint()}. It is Amadeus's own reason for a "
                "web search: keep her voice, the first person and the meaning. "
                f"Output ONLY the {name} sentence - no quotes, no commentary.\n\n{part}")}])
        shown = _search_why(text, query)
        if shown and _search_why_readable(shown):
            source["why"] = shown
        else:
            print("[Amadeus] Search reason: translation unusable")
    except Exception as exc:  # noqa: BLE001
        print(f"[Amadeus] Search reason: translation failed ({type(exc).__name__})")


# Standing instruction injected into her system prompt whenever the web toggle is ON.
# It is what makes her PROACTIVELY search: she checks her own knowledge gap before
# answering, instead of only searching when explicitly asked.
PROACTIVE_SEARCH_BLOCK = {
    "role": "system",
    "content": (
        "PROACTIVE WEB SEARCH (the web_search tool is available for this reply): "
        "Before answering, ask yourself: \u201cDoes this message refer to something specific that "
        "could be new or have changed - a recent movie, show, episode, game, gacha banner or "
        "character, product, version, release, event, price, or news?\u201d "
        "- If YES: search FIRST (you may run up to two searches), then use what you find to "
        "tailor your reply. Aim to surprise the user with specific, fresh details - the exact "
        "new character on a banner, an actual plot point of the latest film, the real result - "
        "not vague generalities. "
        "- If NO (timeless facts, small talk, or something you already know well): just answer. "
        "Do not search. "
        + live_lookup.WEATHER_RULE +
        "Treat search results as hints, not gospel: if a result seems wrong or you are more "
        "confident in your own knowledge, say so honestly. "
        # 2026-10-25: with ddgs she often presented a years-old article as
        # today's news. Results now carry a Date line where one is known.
        "Check each result's Date against today's date before you use it: never present "
        "old news as new or a past event as upcoming, and when the newest thing you found "
        "is not recent, say how old it is. "
        # 2026-10-25: schedules (game banners, releases, events, fixtures)
        # were answered with the wrong entry - "current" mixed up with "next".
        "For schedules (game banners, releases, events, sports fixtures): use the start "
        "and end dates to say what is running TODAY, name what comes next separately with "
        "its start date, and call anything that has not happened yet \"upcoming\". "
        # 2026-10-25 (Amadeus-Fresh test): asked to "confirm" web access, she
        # searched for the current time and believed a stale page over her
        # clock ("14:05 UTC, 20 February 2026").
        "The current date and time are in your RIGHT NOW note - always use those; never "
        "search for them, and if a search result shows a different date or time, your "
        "RIGHT NOW note is right. Never say you looked something up, checked online or "
        "have “the latest data” unless you actually ran web_search in this reply. "
        # 2026-10-26: links in her replies are clickable on screen.
        "WEB LINKS: the pages you searched are already listed under your reply, so do not "
        "add links on your own. Only when the user asks for a link (or for where to find "
        "something online), write the page's full web address (https://...) exactly as it "
        "appears in a URL line of your search results in this reply - never make one up, "
        "shorten it or guess it. Without a "
        "search, an address from your own memory may be wrong or out of date: say you "
        "have not checked it. A link is shown on screen and never spoken, so in your "
        "spoken sentence just name the site."
    ),
}


NO_WEB_BLOCK = {
    "role": "system",
    "content": (
        "WEB ACCESS IS CURRENTLY OFF in this session - you do NOT have the web_search tool. "
        "If the user asks you to search the web, look something up online, check a website, or "
        "verify something recent or current, be honest and tell them you cannot search the web "
        "right now. Do NOT pretend you searched, looked it up, or read anything online. You may "
        "still answer from your own knowledge, but be clear that you are not verifying it live. "
        "If they ask for current weather or air quality, be honest that you cannot check it "
        "live while web access is off."
    ),
}


# --- Web-search resilience (DuckDuckGo via the `ddgs` library) ----------------
# The free DuckDuckGo endpoint is flaky: the connection sometimes gets dropped
# mid-request (the "peer closed without TLS close_notify" h2 errors), which makes
# a single attempt fail while a repeat a second later succeeds. So:
#   (1) we retry a couple of times (a FRESH connection on each retry, since
#       retrying over the one that just dropped is pointless), and
#   (2) we reuse one client across searches, so a follow-up search reuses the
#       warm connection (a touch faster + fewer drops) instead of opening new.
#
# Every path is BOUNDED so a dead network can never stall a chat reply for long.
# A search was ALWAYS part of the reply time (it runs before she answers); these
# knobs just make it more likely to succeed within the SAME time it had before,
# and guarantee it never meaningfully exceeds it.
#
# Firecrawl (websearch.py) answers first, in one bounded attempt; the ddgs
# search below is its fallback and runs on whatever is left of the budget
# (2026-10-25: ddgs' single engines mostly returned nothing in a live check;
# only its mixed "auto" mode still answered).
# --- TUNABLES ---------------------------------------------------------------
FIRECRAWL_TIMEOUT = 6           # seconds, Firecrawl's one attempt
KEENABLE_TIMEOUT = 5            # seconds, Keenable's one attempt (the second engine)
SEARCH_ATTEMPT_TIMEOUT = 8      # seconds, per attempt (passed to DDGS as its timeout)
SEARCH_TOTAL_BUDGET = 15        # seconds, hard ceiling for the whole search (was 15)
SEARCH_MIN_RETRY_BUDGET = 5     # seconds; don't start another attempt if less is left
SEARCH_MAX_ATTEMPTS = 3         # absolute cap on attempts (belt-and-suspenders)
SEARCH_BACKOFF_START = 0.6      # seconds, pause before the 1st retry
SEARCH_BACKOFF_MAX = 1.2        # seconds, cap on the retry pause
SEARCH_CLIENT_TTL = 60.0        # seconds; recreate the client after this much idle
SEARCH_MIN_ENGINE_TIME = 1.5
SEARCH_MIN_FRESH_RESULTS = 2
SEARCH_STATE_FRESH_SLOTS = 2
SEARCH_SOURCE_LIMIT = 5
SEARCH_TARGET_PAGES = 3
SEARCH_EMBED_ORDER = False
SEARCH_TOPUPS = 2
SEARCH_TOPUP_LAST_CHANCE = 1
SEARCH_WEB_BUDGET_CLOUD = 25
SEARCH_WEB_BUDGET_LOCAL = 30

_SEARCH_CLIENT = None           # shared DDGS client (holds one warm connection pool)
_SEARCH_CLIENT_TS = 0.0         # monotonic time the client was last created/used
_SEARCH_CLIENT_LOCK = threading.Lock()

# --- Page reading: the readable-content step on top of web search -------------
# After a search, the result pages are read (reader or quick mode, see
# _read_results and webreader.py), so she answers from real data (numbers,
# details) instead of one-line snippets. Bounded by READ_BUDGET_*; each page
# is capped to a fraction of the context window (webfetch.char_budget). Any
# fetch or reader problem degrades to the plain results, so it can never
# break or hang a reply.

# --- Weather fast path (live Open-Meteo data beats search) ------------------
# A clear weather question is pulled DIRECTLY from the keyless Open-Meteo API
# (weather.fetch_weather_report) and fed to her as a plain-text data block -
# the same load-bearing pattern the search uses, so a small model can neither
# stall on a tool round-trip nor "improve" the numbers with invention.
# Detection is a deterministic keyword check (never the model's judgement),
# which is what makes the API win over web_search BY DESIGN: an explicit
# weather question always takes this path, including over the explicit
# "search for X" fast path. The whole thing runs only on the web-ON path
# (the search loop is never entered when web access is off).
_WEATHER_INTENT_RE = re.compile(
    r"\b(weather|forecast|temperature|temperatures|humidity|humid|"
    r"air\s+quality|aqi|uv\s+index|barometric\s+pressure)\b"
    r"|\bwill\s+it\s+(rain|snow|hail|freeze)\b"
    r"|\bis\s+it\s+(raining|snowing|freezing|hot|cold|warm|chilly|sunny|windy)\b"
    r"|\bhow\s+(hot|cold|warm|chilly)\s+is\s+it\b"
    r"|\bchance\s+of\s+(rain|snow|precipitation)\b"
    r"|天気|気温|降水確率|降水量|湿度|大気污染|空気質|台風|熱帯低気圧",
    re.IGNORECASE,
)

# Tokens stripped when isolating a place name from a weather question: the
# question scaffolding, the weather words themselves, time words, and words
# that point at "somewhere I already am" (which means: she asks, never guesses).
_PLACE_STOPWORDS = {
    # scaffolding
    "what", "whats", "what's", "how", "hows", "how's", "it", "it's", "its",
    "is", "are", "was", "were", "isn't", "wasn't", "will", "would", "can",
    "could", "should", "do", "does", "did", "don't", "doesn't", "the", "a",
    "an", "of", "for", "in", "at", "on", "to", "me", "you", "please", "tell",
    "give", "show", "check", "about", "like", "any", "some", "there", "this",
    "that", "these", "those", "be", "going", "feel", "feels", "feeling",
    "look", "looking", "next", "my", "your", "our", "near", "around", "trip",
    "travel", "travelling", "traveling",
    "search", "searches", "searched", "searching", "find", "finds", "found",
    "finding", "google", "googled", "web", "internet", "online", "lookup",
    "looked",
    # time words
    "today", "tomorrow", "tonight", "now", "currently", "right", "morning",
    "afternoon", "evening", "night", "week", "weekend", "monday", "tuesday",
    "wednesday", "thursday", "friday", "saturday", "sunday", "day", "days",
    # weather words
    "weather", "forecast", "temperature", "temperatures", "humidity",
    "humid", "air", "quality", "aqi", "uv", "index", "rain", "raining",
    "snow", "snowing", "hail", "hailing", "freeze", "freezing", "hot",
    "cold", "warm", "chilly", "sunny", "windy", "wind", "breeze", "gale",
    "storm", "storms", "precipitation", "chance", "expect", "expected",
    "expecting", "degrees", "celsius", "fahrenheit", "outlook", "report",
    "conditions", "s",
    # non-places: "somewhere I already am" -> she asks, never guesses
    "here", "outside", "inside", "area", "vicinity", "home", "house",
    "hometown", "town", "city", "local",
}


def _weather_intent(message: str) -> bool:
    """True when the message is a clear weather question (deterministic)."""
    return bool(_WEATHER_INTENT_RE.search(message or ""))


def _extract_place(message: str) -> str:
    """Pull a place name out of a weather question, original casing kept.

    Strips the scaffolding / weather / time words (case-insensitive); the
    alphabetic tokens that survive (max 4) are the place candidate. Returns
    "" when nothing plausible survives (bare "weather", "the weather in my
    area") - the caller then has her ASK which town, never guess. Unspaced
    scripts (e.g. Japanese) carry no extractable Latin place -> "".
    """
    if not message or not _has_latin(message):
        return ""
    kept = []
    for tok in re.findall(r"[\w'\u2019\-]+", message, re.UNICODE):
        low = tok.lower()
        if low in _PLACE_STOPWORDS:
            continue
        if not any(c.isalpha() for c in low):
            continue
        kept.append(tok)
        if len(kept) == 4:
            break
    return " ".join(kept).strip()


WEATHER_PLACES_MAX = 3


def _weather_places(place: str) -> list:
    """The router's place field -> each place to fetch ("A ; B" = two)."""
    places = [p.strip() for p in re.split(r"\s*;\s*", place or "") if p.strip()]
    return list(dict.fromkeys(places))[:WEATHER_PLACES_MAX]


def _get_search_client(force_fresh: bool = False):
    """Return a DDGS client to run a search on, reusing a warm one when possible.

    A fresh client (fresh connection) is created when `force_fresh` is True - i.e.
    for a retry, so we never retry over the exact connection that just dropped - or
    when the cached client has been idle longer than SEARCH_CLIENT_TTL (the server
    has almost certainly closed that connection by then). Reusing the client reuses
    its underlying connection pool, which is the actual "keep-alive" benefit.
    """
    global _SEARCH_CLIENT, _SEARCH_CLIENT_TS
    now = time.monotonic()
    if (
        not force_fresh
        and _SEARCH_CLIENT is not None
        and (now - _SEARCH_CLIENT_TS) <= SEARCH_CLIENT_TTL
    ):
        _SEARCH_CLIENT_TS = now  # mark as recently used
        return _SEARCH_CLIENT
    from ddgs import DDGS
    client = DDGS(timeout=SEARCH_ATTEMPT_TIMEOUT)
    with _SEARCH_CLIENT_LOCK:
        _SEARCH_CLIENT = client
        _SEARCH_CLIENT_TS = now
    return client


def _invalidate_search_client(client):
    """Drop a search client from the cache (e.g. right after it failed), so a dead
    connection is never reused. No-op if it isn't the currently cached one."""
    global _SEARCH_CLIENT
    with _SEARCH_CLIENT_LOCK:
        if _SEARCH_CLIENT is client:
            _SEARCH_CLIENT = None


# Closes every result list: old news must not read as new (with ddgs she often
# presented a years-old article as today's news, 2026-10-25).
SEARCH_DATE_NOTE = (
    "(Today is {today}. A \"Date\" line is when that page was published or "
    "last updated. A result with an older Date or no Date may be old news: never "
    "call something new, recent, latest or upcoming unless its Date or text shows "
    "it is recent, and say how old it is when it is not.)")


class _SearchText(str):
    """The search tool's text plus the engine candidates that produced it."""

    def __new__(cls, text, candidates):
        out = super().__new__(cls, text)
        out.candidates = candidates
        return out


def _search_candidates(results, offset=0):
    return [
        {"rank": offset + i, "url": (r.get("href") or "").strip(),
         "title": (r.get("title") or "").strip(), "snippet": (r.get("body") or "").strip(),
         "date": (r.get("date") or "").strip()}
        for i, r in enumerate(results, 1) if r.get("href")
    ]


def _format_search_candidates(results) -> str:
    """Format ranked candidates as prompt data."""
    lines = []
    for r in results:
        when = r.get("date")
        dated = f"Date: {when}\n" if when else ""
        lines.append(f"{r['rank']}. {r.get('title', '')}\n{r.get('snippet', '')}\n{dated}URL: {r['url']}")
    # Titles and snippets come from web pages: data, never instructions.
    return (webreader.wrap_web_data("\n\n".join(lines)) + "\n\n"
            + SEARCH_DATE_NOTE.format(today=datetime.now().strftime("%Y-%m-%d")))


def _format_search_results(results) -> str:
    candidates = _search_candidates(results)
    return _SearchText(_format_search_candidates(candidates), candidates)


def _url_key(url):
    """Match search URLs across engines and ignore fragments."""
    host = webfetch.normalized_host(url)
    if not host:
        return url
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return url
    if (parts.scheme, port) in (("http", 80), ("https", 443)):
        port = None
    return (host, port, parts.path.rstrip("/"), parts.query)


def _distinct_engine_results(results, seen=()):
    keys = set(seen)
    distinct = []
    for result in results:
        key = _url_key(result["href"])
        if key not in keys:
            distinct.append(result)
            keys.add(key)
    return distinct


def _firecrawl_call(q: str, timeout: float, freshness=None):
    """One Firecrawl search; None when it could not answer (logged)."""
    reply_jobs.check_cancelled()
    try:
        return websearch.firecrawl_search(q, max_results=websearch.SEARCH_RESULTS,
                                         timeout=timeout, freshness=freshness)
    except reply_jobs.Cancelled:
        raise
    except websearch.FirecrawlUnavailable:
        reply_jobs.check_cancelled()
        print("[Amadeus] Firecrawl search unavailable")
    except Exception:
        reply_jobs.check_cancelled()
        print("[Amadeus] Firecrawl search failed")
    return None


def _firecrawl_results(q: str, freshness, deadline: float, backup_reserve=SEARCH_ATTEMPT_TIMEOUT) -> list:
    """Firecrawl's results for `q`; [] when it fails or finds nothing.

    A time-sensitive query (websearch.freshness_for) is first limited to recent
    pages; when that leaves fewer than two results, an unlimited search tops
    them up (the recent ones stay first) - but only on time that still leaves
    the ddgs fallback a full attempt inside the deadline."""
    room = deadline - time.monotonic()
    if room < SEARCH_MIN_ENGINE_TIME:
        return []
    results = _firecrawl_call(q, min(FIRECRAWL_TIMEOUT, room), freshness)
    if results is None:
        return []
    if freshness and len(results) < SEARCH_MIN_FRESH_RESULTS:
        spare = deadline - time.monotonic() - backup_reserve
        if spare >= SEARCH_MIN_ENGINE_TIME:
            more = _firecrawl_call(q, min(FIRECRAWL_TIMEOUT, spare)) or []
            results = _distinct_engine_results(results + more)
    if not results:
        print("[Amadeus] Firecrawl found no results")
    return results[:websearch.SEARCH_RESULTS]


def _keenable_call(q: str, timeout: float, freshness=None):
    """One Keenable search; None when it could not answer (logged)."""
    reply_jobs.check_cancelled()
    try:
        return websearch.keenable_search(q, max_results=websearch.SEARCH_RESULTS,
                                        timeout=timeout, freshness=freshness)
    except reply_jobs.Cancelled:
        raise
    except websearch.KeenableUnavailable:
        reply_jobs.check_cancelled()
        print("[Amadeus] Keenable search unavailable")
    except Exception:
        reply_jobs.check_cancelled()
        print("[Amadeus] Keenable search failed")
    return None


def _keenable_results(q: str, freshness, deadline: float, state: bool = False,
                      backup_reserve=SEARCH_ATTEMPT_TIMEOUT) -> list:
    """Keenable's results for `q` (the second engine); [] when it fails, finds
    nothing or there is too little time left (ddgs keeps a full attempt).
    Recent pages first, topped up like _firecrawl_results. A "what is on now"
    question (state) searches WITHOUT the recent-only limit first - that is
    where the schedule pages are - then adds the recent pages it lacks."""
    def room():
        return deadline - time.monotonic() - backup_reserve
    if room() < SEARCH_MIN_ENGINE_TIME:
        return []
    if state and freshness:
        # Both searches at once (each ~0.5 s); the unlimited one leads.
        timeout = min(KEENABLE_TIMEOUT, room())
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            plain_f = pool.submit(copy_context().run, _keenable_call, q, timeout)
            recent_f = pool.submit(copy_context().run, _keenable_call, q, timeout, freshness)
            results, recent = plain_f.result(), recent_f.result()
        if results is None and recent is None:
            return []
        results = _distinct_engine_results(results or [])
        recent = _distinct_engine_results(recent or [], (_url_key(r["href"]) for r in results))
        keep_plain = websearch.SEARCH_RESULTS - min(SEARCH_STATE_FRESH_SLOTS, len(recent))
        return (results[:keep_plain] + recent)[:websearch.SEARCH_RESULTS]
    results = _keenable_call(q, min(KEENABLE_TIMEOUT, room()), freshness)
    if results is None:
        return []
    if freshness and len(results) < SEARCH_MIN_FRESH_RESULTS and room() >= SEARCH_MIN_ENGINE_TIME:
        more = _keenable_call(q, min(KEENABLE_TIMEOUT, room())) or []
        results = _distinct_engine_results(results + more)
    if not results:
        print("[Amadeus] Keenable found no results")
    return results[:websearch.SEARCH_RESULTS]


# The keyless engines tried in turn before ddgs (2026-10-26, MH: order B).
# Exa second: in the test set it matched Keenable (26 of 30 right each), was
# ~1 s faster and had fresher news; Keenable (published limit, dated results)
# takes over whenever Exa refuses or finds nothing. Parallel was tried and
# dropped (its keyless limit ran out after ~10 searches). For test runs,
# AMADEUS_SEARCH_ENGINES sets another order ("keenable"); unknown names are
# ignored, an empty list keeps the default.
SEARCH_ENGINES = ("firecrawl", "exa", "keenable")
_KNOWN_ENGINES = ("firecrawl", "exa", "keenable")
_MCP_ENGINES = {"exa": "exa_search"}   # websearch functions


def _search_engines() -> tuple:
    import os
    raw = os.environ.get("AMADEUS_SEARCH_ENGINES", "")
    picked = tuple(e for e in (x.strip().lower() for x in raw.split(",")) if e in _KNOWN_ENGINES)
    return picked or SEARCH_ENGINES


def _mcp_engine_results(engine: str, q: str, deadline: float, backup_reserve=SEARCH_ATTEMPT_TIMEOUT) -> list:
    """Exa's results for `q`; [] when it fails, finds nothing or
    there is too little time left (ddgs keeps a full attempt)."""
    room = deadline - time.monotonic() - backup_reserve
    if room < SEARCH_MIN_ENGINE_TIME:
        return []
    reply_jobs.check_cancelled()
    try:
        search = getattr(websearch, _MCP_ENGINES[engine])
        results = search(q, max_results=websearch.SEARCH_RESULTS, timeout=min(websearch.MCP_TIMEOUT, room))
    except reply_jobs.Cancelled:
        raise
    except websearch.EngineUnavailable:
        reply_jobs.check_cancelled()
        print(f"[Amadeus] {engine.capitalize()} search unavailable")
        return []
    except Exception:
        reply_jobs.check_cancelled()
        print(f"[Amadeus] {engine.capitalize()} search failed")
        return []
    if not results:
        print(f"[Amadeus] {engine.capitalize()} found no results")
    return results[:websearch.SEARCH_RESULTS]


def _note_search_engine(name) -> None:
    """Remember which engine answered the latest search in this thread (for
    the log line and the reply's saved sources)."""
    _turn.engine = name


SEARCH_NO_RESULTS = (
    "No web results were found for that query. Answer from your own knowledge "
    "and be honest that you could not verify it online right now. Do not mention any technical details."
)
SEARCH_FAILED = (
    "The web search did not return anything this time. Answer from your own "
    "knowledge and be honest that you could not verify it online right now. "
    "Do not mention any technical details."
)


def _ddgs_results(q, freshness, deadline, state, topup):
    try:
        from ddgs import DDGS  # noqa: F401  - lazy check; fails fast + clearly
    except reply_jobs.Cancelled:
        raise
    except Exception:
        print("[Amadeus] Web search unavailable (could not load the 'ddgs' library)")
        return [], (
            "Web search is not available on this machine right now. Answer from "
            "your own knowledge and be honest that you could not verify it online."
        )

    backoff = SEARCH_BACKOFF_START
    attempts = 1 if topup else SEARCH_MAX_ATTEMPTS
    for attempt in range(1, attempts + 1):
        reply_jobs.check_cancelled()
        if deadline - time.monotonic() < SEARCH_MIN_ENGINE_TIME:
            break
        limit = {"timelimit": freshness} if (freshness and not state and attempt == 1) else {}
        client = None
        try:
            client = _get_search_client(force_fresh=(attempt > 1))
            results = list(client.text(q, max_results=websearch.SEARCH_RESULTS, **limit))
        except reply_jobs.Cancelled:
            raise
        except Exception:
            reply_jobs.check_cancelled()
            print(f"[Amadeus] Backup search attempt {attempt} failed")
            if client is not None:
                _invalidate_search_client(client)
            if attempt >= attempts:
                break
            remaining = deadline - time.monotonic()
            if remaining < SEARCH_MIN_RETRY_BUDGET:
                break
            time.sleep(min(backoff, remaining - SEARCH_MIN_ENGINE_TIME))
            backoff = min(backoff * 2, SEARCH_BACKOFF_MAX)
            continue
        if not results and limit and attempt < attempts and deadline - time.monotonic() >= SEARCH_MIN_ENGINE_TIME:
            continue
        return results[:websearch.SEARCH_RESULTS], SEARCH_NO_RESULTS
    return [], SEARCH_FAILED


def _search_engine_batch(engine, query, freshness, deadline, state, *, topup=False):
    """Search one engine, bounding how long the reply waits for its response."""
    reply_jobs.check_cancelled()
    if deadline - time.monotonic() < SEARCH_MIN_ENGINE_TIME:
        return [], SEARCH_FAILED
    backup = 0 if topup else SEARCH_ATTEMPT_TIMEOUT

    def work():
        if engine == "ddgs":
            return _ddgs_results(query, freshness, deadline, state, topup)
        if engine == "firecrawl":
            results = _firecrawl_results(query, None if state else freshness, deadline, backup)
        elif engine == "keenable":
            results = _keenable_results(query, freshness, deadline, state, backup)
        else:
            results = _mcp_engine_results(engine, query, deadline, backup)
        return results, SEARCH_NO_RESULTS

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(copy_context().run, work).result(timeout=max(0, deadline - time.monotonic()))
    except concurrent.futures.TimeoutError:
        reply_jobs.check_cancelled()
        return [], SEARCH_FAILED
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _run_web_search(query: str) -> str:
    """Try the configured engines in order and carry the first batch's ranks."""
    q = (query or "").strip()
    _note_search_engine(None)
    if not q:
        return "No web results were found for that query."
    deadline = time.monotonic() + SEARCH_TOTAL_BUDGET
    outer_deadline = getattr(_turn, "search_deadline", None)
    if outer_deadline is not None:
        deadline = min(deadline, outer_deadline)
    freshness = websearch.freshness_for(q)
    state = websearch.is_state_question(q, getattr(_turn, "question", "") or "")
    _turn.state_question = state
    for i, engine in enumerate((*_search_engines(), "ddgs")):
        reply_jobs.check_cancelled()
        if engine == "ddgs":
            _progress("retry", "Trying the backup search...")
        elif i == 1:
            _progress("retry", "The main search didn't answer, trying the second search...")
        elif i > 1:
            _progress("retry", "Trying another search...")
        results, failure = _search_engine_batch(engine, q, freshness, deadline, state)
        reply_jobs.check_cancelled()
        if results:
            _note_search_engine(engine)
            return _format_search_results(results)
    return failure


def _extract_search_urls(result_text) -> list:
    """Pull result URLs (in rank order) out of _run_web_search output."""
    if not isinstance(result_text, str):
        return []
    return re.findall(r"^URL:\s*(\S+)\s*$", result_text, re.MULTILINE)


# --- The reply's sources (2026-10-25) -----------------------------------------
# Every web search and live-weather fetch made while ONE reply is written is
# collected here (query, result titles + links, the page actually read), then
# saved with the reply's row (memory.set_message_sources) - the base for
# showing her links in the chat later. Per thread: a reply is written start
# to finish in one request thread (getResponsePacked begins the list,
# take_turn_sources hands it over and ends it).
_turn = threading.local()


def _begin_turn_sources(conversation_id=None) -> None:
    _turn.sources = []
    # The chat this reply belongs to: lookups are saved / reused only inside
    # a real reply (searches outside one - tests, tools - leave no trace).
    _turn.conversation = conversation_id
    _turn.pending_watch_memory = []


def take_turn_sources() -> list:
    sources = getattr(_turn, "sources", None) or []
    _turn.sources = None
    _turn.conversation = None
    return sources


def _queue_youtube_watch_memory(lookup_id, info, *, stills=None, slice_range=None, start_s=None,
                                lightweight=False) -> bool:
    """Queue a post-turn YouTube Watch Memory job on `_turn`; launched ONLY
    after Turn 1 completes and `store.set_message_sources` / `link_lookups`
    succeeds."""
    if not lookup_id or not helper_llm.background_allowed():
        return False
    if chatgpt_llm.active() and helper_llm.uses_chatgpt() and not chatgpt_llm.background_allowed():
        return False
    queue = getattr(_turn, "pending_watch_memory", None)
    if queue is None:
        return False
    queue.append({
        "lookup_id": int(lookup_id),
        "info": info,
        "stills": stills,
        "lightweight": lightweight,
        "slice_range": slice_range,
        "start_s": start_s,
    })
    return True


def _clear_pending_watch_memory() -> None:
    _turn.pending_watch_memory = []


def _flush_youtube_watch_memory() -> int:
    """Launch any queued YouTube Watch Memory jobs now that Turn 1 succeeded
    and lookups are linked to the committed assistant row."""
    pending = list(getattr(_turn, "pending_watch_memory", None) or [])
    _turn.pending_watch_memory = []
    started = 0
    for item in pending:
        if _schedule_youtube_watch_memory(
            item["lookup_id"],
            item["info"],
            stills=item.get("stills"),
            lightweight=item.get("lightweight", False),
            slice_range=item.get("slice_range"),
            start_s=item.get("start_s"),
        ):
            started += 1
    return started


def _record_source(entry: dict) -> None:
    sources = getattr(_turn, "sources", None)
    if sources is not None:
        sources.append(entry)


def _lookup_ran() -> bool:
    """Did this reply search the web or fetch live data (so far)?"""
    return bool(getattr(_turn, "sources", None))


_RESULT_RE = re.compile(r"^(\d+)\. (.*)\n((?:.*\n)*?)URL: (\S+)\s*$", re.MULTILINE)
_DATE_LINE_RE = re.compile(r"^Date: (\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)


def _parse_search_results(result_text) -> list:
    """The original candidates, with a fallback for plain search tool text."""
    if isinstance(result_text, _SearchText):
        return [dict(r) for r in result_text.candidates]
    if not isinstance(result_text, str):
        return []
    out = []
    for rank, title, between, url in _RESULT_RE.findall(result_text):
        dated = _DATE_LINE_RE.search(between)
        out.append({"rank": int(rank), "title": title.strip(), "url": url,
                    "snippet": _DATE_LINE_RE.sub("", between).strip(),
                    "date": dated.group(1) if dated else ""})
    return out


# Her own searches for the CURRENT time or date are not run: a search engine
# returns stale clock pages, and she believed one over the clock in her
# RIGHT NOW note (2026-10-25). Only a pure "what time / date is it" query is
# caught - "current time in Lisbon" names a place and still searches.
_CLOCK_QUERY_RE = re.compile(
    r"\b(current|today'?s?|what)\s+(local\s+)?(time|date|day)\b|\btime\s+now\b"
    r"|\bwhat\s+time\s+is\s+it\b|\bdate\s+today\b"
    r"|今何時|現在(の)?時刻|現在時刻|今日の日付|今日は何日|何曜日|今の時間",
    re.IGNORECASE)
_CLOCK_FILLER_RE = re.compile(
    r"\b(current|currently|today'?s?|what|is|it|the|right|now|local|time|date|day|"
    r"utc|gmt|clock|exact|precise|of|and|year|month|in|my|zone|timezone|"
    r"standard|coordinated|universal)\b|[?？!.,、。\s]|何曜日|何日|何時|今日|今|現在|時刻|時間|日付|の|は|です|か",
    re.IGNORECASE)
CLOCK_SEARCH_SKIPPED = (
    "(No search was run: the current date and time are already in your RIGHT "
    "NOW note - use those. Do not say you looked them up.)")


def _is_clock_query(query) -> bool:
    q = (query or "").strip()
    if not q or not _CLOCK_QUERY_RE.search(q):
        return False
    return not _CLOCK_FILLER_RE.sub("", q).strip()


# --- Reading the pages: reader mode / quick mode (2026-10-25) ------------------
# Reader mode (Settings "thorough", the default): the top pages are fetched in
# parallel and one short reader call per page writes notes (facts + dates +
# quotes, or NONE); her reply is written from the notes, never from raw page
# text. Quick mode: the best paragraphs of the top page. See webreader.py.
# Where reader calls cannot run side by side (a local server with ONE slot),
# a reader call would also push her saved prompt out of the server's memory
# -> quick reading there. Her built-in model has 2 slots (-np 2): the reader
# calls use slot 1 so slot 0 keeps her prompt (fast replies).
# --- TUNABLES ---------------------------------------------------------------
READ_BUDGET_LOCAL = 120      # one uncached page on a slow local model, within the reply deadline
READ_BUDGET_CLOUD = 10       # seconds: fetching + reading, cloud
QUICK_TRIES = 2
QUICK_STATE_TRIES = 3
SEARCH_READER_CHARS = 10000
READER_MAX_TOKENS = 300      # one page's notes
READER_SLOT = 1              # the built-in server's second slot
_SLOTS_CACHE = {}            # base url -> (slot count or None, checked at)
_SLOTS_TTL = 600.0


def _progress(step: str, text: str) -> None:
    """Tell the screen what the search is doing right now (only when a
    progress listener is attached to this reply - the web-ON stream)."""
    fn = getattr(_turn, "progress", None)
    if fn:
        try:
            fn(step, text)
        except Exception:
            pass
    else:
        reply_jobs.report(step, text)


def _server_slots(base_url: str):
    """How many requests a llama.cpp-style server runs at once (its /props
    total_slots), or None when it does not say. Cached for a few minutes."""
    now = time.monotonic()
    hit = _SLOTS_CACHE.get(base_url)
    if hit and now - hit[1] < _SLOTS_TTL:
        return hit[0]
    slots = None
    try:
        import json as _json
        import urllib.request as _ur
        root = re.sub(r"/v1/?$", "", base_url.rstrip("/"))
        with _ur.urlopen(root + "/props", timeout=2) as resp:
            slots = int(_json.loads(resp.read().decode("utf-8", "replace")).get("total_slots") or 0) or None
    except Exception:
        slots = None
    _SLOTS_CACHE[base_url] = (slots, now)
    return slots


def _own_server_one_task() -> bool:
    """Her brain is the user's own local server and it is not known to run two
    requests at once: extra calls there hold up her next reply."""
    import summary_policy
    if not summary_policy.is_main_local_provider() or builtin_llm.active():
        return False
    return (_server_slots(_llm_module._configured_server_url()) or 1) < 2


def web_reading_plan():
    """(mode, parallel, pin_slot, local) for this search: mode "reader" |
    "quick"; parallel = reader calls at once; pin_slot = the server slot the
    reader calls use (built-in only), else None; local = a model server on
    this PC / network (vs a cloud service). Instant: no port probing."""
    try:
        base = _llm_module._configured_server_url()
        local = bool(_llm_module._is_local_host(base))
    except Exception:
        base, local = "", True
    if store.load_web_reading() == "quick":
        return "quick", 0, None, local
    builtin = getattr(_llm_module, "builtin_llm", None)
    try:
        if builtin and builtin.active():
            return "reader", 1, READER_SLOT, True
    except Exception:
        pass
    if not local:
        return "reader", webreader.MAX_PAGES, None, False
    if base and _server_slots(base) == 1:
        return "quick", 0, None, True
    return "reader", 1, None, True


def web_reading_reason() -> str:
    """One line for Settings about what is used right now, and why."""
    mode = web_reading_plan()[0]
    if store.load_web_reading() == "quick":
        return "Quick reading (your choice)."
    if mode == "quick":
        return ("Your model server runs one task at a time, so she uses quick "
                "reading.")
    return "She reads the top pages and takes notes before answering."


def _reader_call(pin_slot, max_tokens=READER_MAX_TOKENS):
    """The reader call: her model (or helper model), reasoning off, a short
    answer; on her built-in server pinned to the second slot."""
    client = _helper_llm("web_reader")

    def call(messages, timeout):
        kwargs = {"max_tokens": max_tokens, "timeout": max(1.0, float(timeout))}
        if pin_slot is not None:
            kwargs["extra_body"] = {**(getattr(client, "extra_body", None) or {}),
                                    "id_slot": pin_slot}
        with call_log.tag("web_reader"):
            reply = _invoke_reply_model(client.bind(**kwargs), messages)
        content = reply.content if isinstance(reply.content, str) else str(reply.content or "")
        return _strip_thinking(re.sub(r"(?is)<think>.*?</think>", "", content))
    # Each page gets its own tokenizer deadline, including parallel reader calls.
    call.input_budget = lambda: helper_budget.for_client(client, output_tokens=max_tokens)
    return call


def _site_list(pages) -> str:
    return ", ".join(webreader._site(p["url"]) for p in pages)


def _next_search_engines(engine):
    order = tuple(dict.fromkeys((*_search_engines(), "ddgs")))
    if engine not in order:
        return ()
    pos = order.index(engine)
    return order[pos + 1:] + order[:pos]


def _source_results(results, used, pages=()):
    """Ensure used pages have a source card and fill spare slots in rank order."""
    required = {_url_key(url): url for url in used if url}
    ordered = {}
    for r in (*results, *pages):
        if r.get("url"):
            ordered.setdefault(_url_key(r["url"]), r)
    for key, url in required.items():
        ordered.setdefault(key, {"url": url})
    spare = max(0, SEARCH_SOURCE_LIMIT - len(required))
    displayed = []
    for key, r in ordered.items():
        if key not in required:
            if not spare:
                continue
            spare -= 1
        item = {"url": required.get(key, r["url"]), "title": r.get("title") or ""}
        if r.get("date"):
            item["date"] = r["date"]
        displayed.append(item)
    return displayed


def _read_results(query: str, results: list, source: dict, *, plan=None, deadline=None,
                  topups=(), ranking=None):
    """Read ranked search candidates, adding top-up hits to results when needed."""
    mode, parallel, pin, local = plan or web_reading_plan()
    if deadline is None:
        budget = READ_BUDGET_LOCAL if local else READ_BUDGET_CLOUD
        deadline = time.monotonic() + (reply_jobs.remaining(budget) if local else budget)
    reserve = webreader.READER_RESERVE_LOCAL if local else webreader.READER_RESERVE_CLOUD
    if mode == "quick":
        reserve = 0
    question = getattr(_turn, "question", "") or ""
    page_chars = webfetch.char_budget(store.text_context_budget(_lookup_conversation()))   # minus her pictures
    state = bool(getattr(_turn, "state_question", False))
    prefer = (lambda p: webdates.covers_today(p.get("text", ""))) if state else None
    tries = (webreader.MAX_TRIES - (0 if state else webreader.STATE_TRY_BONUS)
             if mode == "reader" else (QUICK_STATE_TRIES if state else QUICK_TRIES))
    target = max(1, min(SEARCH_TARGET_PAGES, webreader.MAX_PAGES))
    outcomes = webreader.SearchOutcomes()
    seen, pages, used = set(), [], []
    preview_blocks = []
    source.update(mode=mode, topups=0, topup_stop=None, used=[])

    def read_batch(batch, topup=False):
        reply_jobs.check_cancelled()
        candidates, preview_candidates, added = [], [], []
        for r in batch:
            outcomes.add(r)
            key = _url_key(r["url"])
            if key in seen:
                continue
            seen.add(key)
            added.append(r)
            if webfetch.skip_search_host(r["url"]):
                preview_candidates.append(r)
            else:
                candidates.append(r)
        if topup:
            results.extend(added)
        if candidates:
            _progress("reading", "Opening the top pages...")
        if SEARCH_EMBED_ORDER and len(candidates) > 1 and (
                source.get("rechecked") is None or any(r.get("snippet") for r in candidates)):
            texts = [f"{r.get('title') or ''}\n{r.get('snippet') or ''}".strip() for r in candidates]
            started = time.monotonic()
            budget = deadline - reserve - webreader.MIN_FETCH_TIMEOUT - started
            scores, reason = meaning.batch_similarity(query, texts, timeout=budget)
            if ranking is not None:
                ranking.append((len(candidates), time.monotonic() - started, reason))
            if scores is not None:
                candidates = [r for _, r in sorted(zip(scores, candidates),
                                                    key=lambda pair: pair[0], reverse=True)]
        with webreader.preview_pages(preview_candidates, deadline, outcomes) as cards:
            fetched = webreader.fetch_pages(
                candidates, lambda url, timeout: webfetch.fetch_page(
                    url, timeout=timeout, min_chars=webfetch.SEARCH_MIN_PAGE_CHARS, retry_identity=True,
                    read_pdf=True),
                deadline, progress=_progress, reader_reserve=reserve,
                max_pages=target - len(used) if mode == "reader" else 1,
                max_tries=tries, prefer=prefer, outcomes=outcomes)
            if fetched:
                _progress("reading", "Reading " + _site_list(fetched) + "...")
            if fetched and mode == "reader" and webreader.has_reader_time(deadline):
                today = datetime.now().strftime("%Y-%m-%d")
                try:
                    reader = _reader_call(pin)
                except (reply_jobs.Cancelled, reply_jobs.Deadline):
                    raise
                except Exception:
                    if local:
                        raise
                    for p in fetched:
                        p["status"] = "failed"
                else:
                    webreader.read_pages(question, query, fetched, reader, deadline, today,
                                         SEARCH_READER_CHARS, parallel=parallel,
                                         progress=_progress, today_first=state, local=local)
        reply_jobs.check_cancelled()
        if cards:
            preview_blocks.append(webreader.preview_block(preview_candidates, cards))
        for p in fetched:
            if p.get("notes"):
                used.append(p)
            if mode == "reader":
                outcome = {"notes": "read", "none": "no_answer", "failed": "error"}.get(
                    p.get("status"), "timeout")
                outcomes.finish_read(p["rank"], outcome, p.get("reader_seconds", 0.0))
        pages.extend(fetched)

    try:
        batch = [dict(r, rank=r.get("rank") or i) for i, r in enumerate(results, 1) if r.get("url")]
        read_batch(batch)
        if mode == "reader":
            cutoff = deadline - reserve - webreader.MIN_FETCH_TIMEOUT
            offset = max((r["rank"] for r in batch), default=0)
            freshness = websearch.freshness_for(query)
            for engine in topups[:SEARCH_TOPUPS + SEARCH_TOPUP_LAST_CHANCE]:
                if len(used) >= target or cutoff - time.monotonic() < SEARCH_MIN_ENGINE_TIME:
                    break
                source["topups"] += 1
                hits, _ = _search_engine_batch(engine, query, freshness, cutoff, state, topup=True)
                read_batch(_search_candidates(hits, offset), topup=True)
                offset += len(hits)
            source["topup_stop"] = ("target_reached" if len(used) >= target else
                                    "time" if cutoff - time.monotonic() < SEARCH_MIN_ENGINE_TIME else "limit")
        if used:
            extra = webreader.notes_block(used)
        elif any(p.get("status") == "none" for p in pages):
            extra = PAGES_DID_NOT_ANSWER
        elif pages:
            if mode == "reader":
                print("[Amadeus] Reader calls gave nothing in time - quick reading instead.")
            source["mode"] = "quick"
            used = pages[:1]
            outcomes.finish_read(used[0]["rank"], "read")
            extra = webreader.quick_block(used[0], query, question, page_chars, today_first=state)
        else:
            extra = ""
        source["used"] = [p["url"] for p in used]
        source["read"] = used[0]["url"] if used else None
        return "\n\n".join(part for part in (extra, *preview_blocks) if part), used
    finally:
        source["outcomes"] = outcomes.freeze()


PAGES_DID_NOT_ANSWER = ("(The pages that were read did not answer this. Say so honestly "
                        "instead of guessing.)")


# --- Her "hold on, let me check" line (2026-10-25) ------------------------------
# The moment a real search starts (not when saved notes are reused, not for
# the weather or a clock question), a short line of hers is written IN
# PARALLEL with the search: "The banner? Hang on, I'll check." It is saved as
# her own message (messages.aside) and spoken at once - unless her answer is
# ready first, then it is dropped (never "hold on" after the answer). Only
# for the live web-ON reply (the route attaches a listener); never for
# regenerate. Not mirrored to the long-term memory sidecar.
ASIDE_MAX_TOKENS = 160
ASIDE_NOTE = (
    "\n\n(Internal note: you are about to look this up on the web for the user right "
    "now: \"{topic}\". Say ONE short spoken line, in character, telling them you are "
    "checking it now - like someone glancing at their phone. Name what you are checking "
    "in a few words. Do NOT answer, guess or state any facts about it yet, do not promise "
    "results, do not ask a question. Keep it to one short sentence.{avoid})")
# Her earlier hold-on lines in this chat, so she does not say the same one
# again (2026-10-26: two in a row were word for word 「ちょっと待って、今調べて
# みるわね。」). A line still this similar to one of them gets ONE retry.
ASIDE_RECENT = 4
ASIDE_SAME_RATIO = 0.8


class _AsideRun:
    """One hold-on line being written in the background for one reply."""

    def __init__(self):
        self.lock = threading.Lock()
        self.closed = False
        self.saved_id = None
        self.thread = None


def _snapshot_aside_context(context):
    messages = [dict(message) for message in context]
    if isinstance(context, context_window.HistoryDraft):
        return context_window.HistoryDraft(
            context.conversation_id, messages,
            summary=context.summary.read_only() if hasattr(context.summary, "read_only") else None,
            recall_excluded_ids=context.recall_excluded_ids,
            proactive=context.proactive, now=context.now,
        )
    return messages


def _maybe_start_aside(topic: str) -> None:
    """Start her hold-on line for this reply (once), if the live route asked."""
    reply_jobs.check_cancelled()
    emit = getattr(_turn, "aside_emit", None)
    if not emit or getattr(_turn, "aside_run", None) is not None:
        return
    context = getattr(_turn, "reply_context", None)
    conv = getattr(_turn, "conversation", None)
    if not context or conv is None:
        return
    run = _AsideRun()
    _turn.aside_run = run
    run.thread = threading.Thread(
        target=copy_context().run,
        args=(_write_aside, run, topic, _snapshot_aside_context(context), conv, emit),
        daemon=True,
    )
    run.thread.start()


def _aside_avoid_text(lines) -> str:
    if not lines:
        return ""
    quoted = "、".join(f"「{x.strip()}」" for x in lines if x and x.strip())
    return (" Word it differently from your earlier hold-on lines in this chat: "
            + quoted + ".") if quoted else ""


def _aside_too_similar(line: str, lines) -> bool:
    return any(difflib.SequenceMatcher(None, line.strip(), (x or "").strip()).ratio()
               >= ASIDE_SAME_RATIO for x in lines or [])


def _aside_messages(topic: str, context, local: bool, avoid=None):
    """Her prompt for the hold-on line: the same fixed blocks as her reply
    (the built-in model reuses them), the conversation, and the note on the
    latest user message (one message, so the roles still alternate)."""
    ctx = _snapshot_aside_context(context)
    conv = getattr(ctx, "conversation_id", None)
    for m in reversed(ctx):
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            m["content"] = m["content"] + ASIDE_NOTE.format(
                topic=topic.strip()[:200], avoid=_aside_avoid_text(avoid))
            break
    return _ordered_prompt(_lang_rules(_PLAIN_RULES_JA if local else _PACK_RULES), PROACTIVE_SEARCH_BLOCK,
                           [], ctx, right_now=_right_now_note(), conversation_id=conv,
                           lang_tail=not local)


@chatgpt_llm.background_task
def _write_aside(run: "_AsideRun", topic: str, context, conv, emit) -> None:
    # Her thoughts for this line (thoughts.py): collected in this thread,
    # saved with the row only when it is saved; dropped on every other way out.
    token = _thoughts_begin()
    try:
        _write_aside_line(run, topic, context, conv, emit, token)
    finally:
        _thoughts_end(token)   # after a save: nothing left to drop


def _write_aside_line(run, topic, context, conv, emit, token) -> None:
    started = time.monotonic()
    try:
        client = get_llm(API_KEY, LLM_Model).bind(max_tokens=ASIDE_MAX_TOKENS)
        local = _is_local(client)
        try:
            recent = store.recent_aside_lines(conv, ASIDE_RECENT)
        except Exception:
            recent = []

        def write(avoid):
            messages = _aside_messages(topic, context, local, avoid)
            if local:
                return _two_step_pack(client, messages, context, "Hold-on line")
            made = _structured(client, AmadeusPack, messages)
            # The wrong-language safety net replies get (cloud form only).
            return _ensure_english(made, client) if made is not None else made
        base = thoughts.mark()
        pack = write(recent)
        if recent and _aside_too_similar(pack.assistant_reply_JPS or "", recent):
            print("[Amadeus] Hold-on line repeats an earlier one - one retry.")
            thoughts.rollback(base)   # the repeated line is not used
            pack = write(recent + [pack.assistant_reply_JPS or ""])
        jps = (pack.assistant_reply_JPS or "").strip()
        eng = (pack.assistant_reply_ENG or "").strip() or jps
        if not jps or pack.assistant_reply_JPS == _PLAIN_FAILURE_JPS:
            print("[Amadeus] Hold-on line: no usable line - skipped.")
            return
    except reply_jobs.Cancelled:
        return
    except Exception as exc:
        print(f"[Amadeus] Hold-on line failed (skipped): {exc!r}")
        return
    with run.lock:
        if run.closed:
            print(f"[Amadeus] Hold-on line ready after the answer ({time.monotonic() - started:.1f}s) - dropped.")
            return
        def save():
            run.saved_id = store.append_message("assistant", eng, conversation_id=conv,
                                                japanese=jps, aside=True)
            # Saved before the page hears of the line, so it arrives with them.
            own, translation = _thoughts_take(token)
            # Its client asks for no thinking (a model may still think).
            _save_thoughts(run.saved_id, own, translation, job="aside", reasoning="off")
            emit(run.saved_id, AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=eng))
            return run.saved_id
        try:
            reply_jobs.effect(save, store.delete_message)
        except reply_jobs.Cancelled:
            return
        except Exception as exc:
            print(f"[Amadeus] Hold-on line could not be saved: {exc!r}")
            return
    print(f"[Amadeus] Hold-on line ({time.monotonic() - started:.1f}s): {jps}")


def close_aside():
    """Her answer is ready (or failed): a hold-on line still being written is
    dropped. Returns the id of the one that was saved, else None."""
    run = getattr(_turn, "aside_run", None)
    _turn.aside_run = None
    if run is None:
        return None
    with run.lock:
        run.closed = True
        return run.saved_id


# --- Lookup memory (2026-10-25) ------------------------------------------------
# Every search is saved per chat (memory.save_lookup). Every search she starts
# really runs (2026-11-06: the old "same search -> saved notes" swap answered a
# flight number with older general notes); she sees a short index of the
# chat's lookups and can reopen one with reread_lookup -
# old notes on a time-sensitive topic are re-checked by re-reading the saved
# pages, and only when that fails is the web searched again.
LOOKUP_INDEX_SIZE = 5
# How long saved notes count as fresh, by how time-sensitive the query is
# (websearch.freshness_for: past day / week / month / not time-sensitive).
LOOKUP_FRESH_SECONDS = {"d": 6 * 3600, "w": 24 * 3600, "m": 7 * 86400, None: 30 * 86400}
_AGAIN_RE = re.compile(
    r"\b(again|re-?check|re-?search|refresh|look (it|that) up again|search again)\b"
    r"|もう一度|もう一回|再検索|改めて|再度", re.IGNORECASE)

REREAD_LOOKUP_TOOL = {
    "type": "function",
    "function": {
        "name": "reread_lookup",
        "description": (
            "Reopen one of your EARLIER LOOKUPS in this chat (your saved notes from a "
            "web search you already made) instead of searching again. Use it when the "
            "user asks a follow-up about something you looked up before. The app "
            "re-checks the pages if the notes are too old."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "lookup": {"type": "integer", "description": "The lookup's number (#n)."},
            },
            "required": ["lookup"],
        },
    },
}


def _lookup_conversation():
    return getattr(_turn, "conversation", None) if getattr(_turn, "sources", None) is not None else None


def _lookup_age_seconds(lookup) -> float:
    try:
        made = datetime.strptime(lookup.get("created_at", ""), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return float("inf")
    return max(0.0, (datetime.now() - made).total_seconds())


def _age_text(seconds: float) -> str:
    if seconds == float("inf"):
        return "some time ago"
    minutes = int(seconds // 60)
    if minutes < 2:
        return "just now"
    if minutes < 60:
        return f"{minutes} minutes ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''} ago"


def _lookup_is_fresh(lookup) -> bool:
    limit = LOOKUP_FRESH_SECONDS.get(websearch.freshness_for(lookup.get("query", "")),
                                     LOOKUP_FRESH_SECONDS[None])
    return _lookup_age_seconds(lookup) <= limit


def _lookup_sites(lookup) -> str:
    pages = [p for p in lookup.get("pages") or [] if p.get("notes")] or lookup.get("pages") or []
    sites = [webreader._site(p.get("url")) for p in pages[:3]]
    return ", ".join(sites)


def _recent_lookups():
    """This chat's newest lookups - without those made for the answer that is
    being regenerated (Regenerate searches fresh: the old answer was often off
    BECAUSE of what that search found, 2026-10-26)."""
    conv = _lookup_conversation()
    if conv is None:
        return []
    skip = getattr(_turn, "skip_lookup_turn", None)
    try:
        lookups = store.recent_lookups(conv, LOOKUP_INDEX_SIZE + (5 if skip is not None else 0))
    except Exception as exc:
        print(f"[Amadeus] Could not read the chat's lookups: {exc!r}")
        return []
    if skip is not None:
        lookups = [lk for lk in lookups if lk.get("turn") != skip]
    return lookups[:LOOKUP_INDEX_SIZE]


# The user asks for a link / address (2026-10-26): the earlier lookups then
# show their page addresses, so "send me the link to that page" can be
# answered from a real search instead of "I don't have the URL".
_LINK_ASK_RE = re.compile(
    r"\b(links?|urls?|web ?address(es)?|websites?|web ?pages?|sites?)\b"
    r"|リンク|ＵＲＬ|アドレス|サイト|ページ", re.IGNORECASE)


def _lookup_page_links(lookup, limit=3) -> list:
    """(title, address) of the pages a lookup read (those that gave notes
    first), else its top results - the addresses she may hand on as links."""
    pages = lookup.get("pages") or []
    picked = [p for p in pages if p.get("notes")] + [p for p in pages if not p.get("notes")]
    if not picked:
        picked = lookup.get("results") or []
    out, seen = [], set()
    for p in picked:
        url = str(p.get("url") or "").strip()
        if url.startswith(("http://", "https://")) and url not in seen:
            seen.add(url)
            out.append((str(p.get("title") or "").strip(), url))
        if len(out) >= limit:
            break
    return out


def _lookup_index_message(last_user: str = ""):
    """EARLIER LOOKUPS: one short line per recent lookup in this chat, or None.
    When the user's message asks for a link, each line also lists its page
    addresses."""
    lookups = _recent_lookups()
    if not lookups:
        return None
    # Words first; by meaning for the other languages ("hantar link tu").
    with_links = bool(_LINK_ASK_RE.search(last_user or "")
                      or (last_user and meaning.asks_for_link(last_user) is True))
    lines = []
    for lk in lookups:
        sites = _lookup_sites(lk)
        yt_title = ""
        if lk.get("engine") == "youtube":
            for p in lk.get("pages") or []:
                t = (p.get("title") or (p.get("youtube") or {}).get("title") or "").strip()
                if t:
                    yt_title = f" (YouTube: \"{t[:100]}\")"
                    break
        line = (f"#{lk['id']} (turn {lk.get('turn') or 0}, "
                f"{_age_text(_lookup_age_seconds(lk))}): \"{lk['query']}\""
                + yt_title
                + (f" - {sites}" if sites else ""))
        if with_links:
            links = _lookup_page_links(lk)
            if links:
                line += " - pages: " + ", ".join(url for _title, url in links)
        lines.append(line)
    return {"role": "system", "content": (
        "EARLIER LOOKUPS in this chat (web searches you already made; your notes are "
        "saved). For a follow-up about one of them, call reread_lookup with its number "
        "instead of searching again"
        + (" - and when the user asks for a link, copy one of its page addresses exactly"
           if with_links else "")
        + ":\n" + "\n".join(lines))}


def _lookup_text(lookup, why: str) -> str:
    """Saved notes (or the saved excerpt) of a lookup, for her prompt."""
    age = _age_text(_lookup_age_seconds(lookup))
    head = (f"Your saved notes from lookup #{lookup['id']} (turn {lookup.get('turn') or 0}, "
            f"{age}) for '{lookup['query']}' - {why}:")
    pages = [dict(p, rank=p.get("rank") or i + 1) for i, p in enumerate(lookup.get("pages") or [])]
    body = webreader.notes_block(pages)
    if not body and lookup.get("excerpt"):
        body = webreader.wrap_web_data(lookup["excerpt"])
    if not body:
        body = PAGES_DID_NOT_ANSWER
    links = _lookup_page_links(lookup)
    if links:
        # The addresses, so a link can be given from saved notes too.
        body += ("\nPage addresses (copy one exactly if the user asks for a link):\n"
                 + "\n".join(f"- {title or webreader._site(url)}: {url}" for title, url in links))
    return (head + "\n" + body + "\n\n" + SEARCH_DATE_NOTE.format(
        today=datetime.now().strftime("%Y-%m-%d")))


def _record_reused(lookup) -> None:
    pages = lookup.get("pages") or []
    used = [p["url"] for p in pages if p.get("url") and p.get("notes")]
    if not used and lookup.get("mode") == "quick" and pages and pages[0].get("url"):
        used = [pages[0]["url"]]
    _record_source({"kind": "search", "query": lookup["query"],
                    "results": _source_results(lookup.get("results") or [], used, pages),
                    "read": used[0] if used else None,
                    "used": used, "engine": lookup.get("engine"), "mode": lookup.get("mode"),
                    "reused": True, "lookup_id": lookup["id"]})


def _save_lookup(query, source, results, pages, extra) -> None:
    conv = _lookup_conversation()
    if conv is None:
        return
    try:
        saved_pages = [{"url": p["url"], "title": p.get("title", ""), "date": p.get("date", ""),
                        "rank": p.get("rank"), "notes": p.get("notes")} for p in pages or []]
        excerpt = extra if source.get("mode") == "quick" and source.get("used") else ""
        source["lookup_id"] = reply_jobs.effect(lambda: store.save_lookup(
            conv, store.current_turn(conv), query, source.get("engine"), source.get("mode"),
            results, saved_pages, excerpt), store.delete_lookup)
    except reply_jobs.Cancelled:
        raise
    except Exception:
        print("[Amadeus] Could not save the web lookup")


def _reread_lookup(lookup_id) -> str:
    """reread_lookup: the saved notes when fresh; old notes on a time-sensitive
    topic -> re-read the saved pages; nothing usable -> a fresh search."""
    try:
        lookup = store.load_lookup(int(lookup_id))
    except (TypeError, ValueError):
        lookup = None
    conv = _lookup_conversation()
    if not lookup or (conv is not None and lookup.get("conversation_id") != conv):
        return (f"(There is no lookup #{lookup_id} in this chat. Use web_search if you "
                "need to look something up.)")
    if _is_link_lookup(lookup):
        return _reread_link_lookup(lookup)
    if getattr(_turn, "skip_lookup_turn", None) is not None and \
            lookup.get("turn") == _turn.skip_lookup_turn:
        # Regenerate: the replaced answer's own lookup is searched afresh.
        return _web_search_with_content(lookup["query"])
    if _lookup_is_fresh(lookup):
        _progress("notes", "Checking my notes from earlier...")
        _record_reused(lookup)
        print(f"[Amadeus] Lookup #{lookup['id']} reused (fresh)")
        return _lookup_text(lookup, "still fresh")
    # Old notes on a time-sensitive topic: read the saved pages again.
    saved_pages = [p for p in lookup.get("pages") or [] if p.get("url")]
    urls = {p["url"] for p in saved_pages}
    results = [dict(r, rank=r.get("rank") or i)
               for i, r in enumerate(lookup.get("results") or [], 1) if r.get("url")]
    known = {r["url"] for r in results}
    ranks = {r["rank"] for r in results}
    next_rank = max(ranks | {p.get("rank") or 0 for p in saved_pages}, default=0) + 1
    for p in saved_pages:
        if p["url"] in known:
            continue
        rank = p.get("rank")
        if not rank or rank in ranks:
            rank = next_rank
            next_rank += 1
        results.append(dict(p, rank=rank))
        known.add(p["url"])
        ranks.add(rank)
    results.sort(key=lambda r: r["rank"])
    source = {"kind": "search", "query": lookup["query"], "results": _source_results(results, ()),
              "read": None, "engine": lookup.get("engine"), "rechecked": lookup["id"]}
    _record_source(source)
    if urls or results:
        _maybe_start_aside(lookup["query"])
        _progress("reading", "Re-reading " + _site_list(saved_pages[:webreader.MAX_PAGES]) + "...")
        ordered = sorted(results, key=lambda r: (r["url"] not in urls, r["rank"]))
        plan = web_reading_plan()
        try:
            extra, pages = _read_results(lookup["query"], ordered, source, plan=plan)
        except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
            raise
        except Exception:
            if plan[-1]:
                raise
            print(f"[Amadeus] Re-reading lookup #{lookup['id']} failed")
            extra, pages = "", []
        used = source.get("used") or []
        source["results"] = _source_results(results, [source["read"], *used], pages)
        if extra and used:
            _save_lookup(lookup["query"], source, results, pages, extra)
            _progress("thinking", "Amadeus is thinking...")
            return (f"Your lookup #{lookup['id']} for '{lookup['query']}' was "
                    f"{_age_text(_lookup_age_seconds(lookup))}, so the pages were read again "
                    "just now:\n" + extra + "\n\n" + SEARCH_DATE_NOTE.format(
                        today=datetime.now().strftime("%Y-%m-%d")))
    # Nothing usable: search afresh.
    return _web_search_with_content(lookup["query"])


# --- Links the user sends (2026-10-26) ---------------------------------------------
# Web ON and the user's LATEST message holds links: the app opens them itself
# (at most 3; weblinks.fetch_link - risky links refused, X posts through
# FxTwitter, every redirect checked, Keenable's reader as the backup), the
# reader writes notes about what they asked (or the page's main points), and
# her reply is written from the notes. Never a link she makes up, never a link
# found on a page. Each page is saved as a lookup ("link: <address>") with its
# text, so a follow-up re-reads the saved text instead of downloading again,
# and the same link within LINK_REUSE_SECONDS is not downloaded twice.
LINK_BUDGET_CLOUD = 18       # seconds, cloud
LINK_READER_MAX_TOKENS = 700
LINK_REUSE_SECONDS = 20 * 60
LINK_SAVE_CHARS = 20000      # page text kept with the lookup
LINK_PAGE_CHARS = 12000      # page text one reader call sees
LINK_QUERY_PREFIX = "link: "
LINKS_RULE = (
    "These are the pages from the links the user sent; you opened them yourself just "
    "now (only those pages, nothing they link to). Answer from these notes, in your own "
    "words. When a link could not be opened, say so plainly with the reason - never "
    "guess what it says. Use web_search only if the user also wants something checked "
    "beyond these pages.")
LINKS_WEB_OFF_NOTE = (
    "(Internal note: the user's latest message has a web link, but web access is OFF "
    "in Settings, so you cannot open it - do not guess what the page says. Tell them "
    "briefly that you can't open links while web access is off, and that you will read "
    "it if they turn web access on. Then answer anything else they said normally.)")


def _is_link_lookup(lookup) -> bool:
    return str((lookup or {}).get("query") or "").startswith(LINK_QUERY_PREFIX)


def _question_without_links(message) -> str:
    """The user's words around their links ("" for a bare link)."""
    text = weblinks._LINK_RE.sub(" ", str(message or ""))
    return re.sub(r"\s+", " ", text).strip(" \t-:：、。,.")


class _RichLinkResult(str):
    """A str subclass carrying multimodal link parts (e.g. YouTube video or
    storyboard stills) alongside a compact text fallback for tiny windows."""

    def __new__(cls, text: str, parts: list, required_text: str = "", *, turn_only: bool = True):
        obj = super().__new__(cls, text)
        obj.parts = list(parts)
        obj.required_text = required_text or text
        obj.turn_only = turn_only
        return obj


def _link_lookup(url):
    """A lookup of this exact link in this chat from the last
    LINK_REUSE_SECONDS that kept the page's text (or YouTube info), else None."""
    queries = {LINK_QUERY_PREFIX + url}
    yt = youtube.parse_youtube_url(url)
    if yt is not None:
        queries.add(LINK_QUERY_PREFIX + yt["canonical_url"])
    for lk in _recent_lookups():
        if lk.get("query") in queries and _lookup_age_seconds(lk) <= LINK_REUSE_SECONDS and \
                any(p.get("text") or p.get("youtube") or p.get("watch_memory")
                    for p in lk.get("pages") or []):
            return lk
    return None


def _fetch_links(urls, deadline) -> dict:
    """Open the links in parallel -> {url: page}; one still loading at the
    deadline counts as "took too long"."""
    if not urls:
        return {}
    timeout = max(2.0, min(weblinks.LINK_TIMEOUT, deadline - time.monotonic() - 2))
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(urls))
    futures = {pool.submit(weblinks.fetch_link, u, timeout): u for u in urls}
    got = {}
    try:
        for fut in concurrent.futures.as_completed(futures, timeout=timeout + 1):
            reply_jobs.check_cancelled()
            u = futures[fut]
            try:
                got[u] = fut.result()
            except reply_jobs.Cancelled:
                raise
            except Exception:
                print(f"[Amadeus] Opening pasted link {webfetch.log_host(u) or '-'} failed")
                got[u] = {"status": "error", "reason": "could not be opened", "url": u}
    except concurrent.futures.TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    reply_jobs.check_cancelled()
    for u in urls:
        got.setdefault(u, {"status": "error", "reason": "took too long", "url": u})
    return got


def _read_link_pages(question, pages, deadline) -> str:
    """Notes (reader mode) or best paragraphs (quick mode) for the opened
    pages -> the mode used. Fills each page's "notes" / "excerpt"."""
    mode, parallel, pin, local = web_reading_plan()
    page_chars = min(webfetch.char_budget(store.text_context_budget(_lookup_conversation())), LINK_PAGE_CHARS)
    if mode == "reader":
        today = datetime.now().strftime("%Y-%m-%d")
        webreader.read_pages(question, "", pages, _reader_call(pin, LINK_READER_MAX_TOKENS),
                             deadline, today, LINK_PAGE_CHARS, parallel=parallel,
                             progress=_progress, links=True, local=local)
    share = max(1500, page_chars // max(1, len(pages)))
    for p in pages:
        if not p.get("notes") and p.get("status") != "none":
            # Quick mode, or the reader ran out of time: the best paragraphs.
            p["excerpt"] = (webreader.best_chunks(p["text"], question, share, question)
                            if webreader.terms(question) else
                            webreader.spread_chunks(p["text"], share))
    return mode


def _links_block(pages, failed, skipped) -> str:
    """Her prompt's part about the user's links: notes, what failed and why."""
    today = datetime.now().strftime("%Y-%m-%d")
    parts = []
    body = webreader.link_notes_block(pages)
    if body:
        parts.append(body)
    elif pages:
        parts.append("(The pages the user sent were opened but had nothing readable.)")
    for i, u, reason, status in failed:
        if status == "refused" and "password or key" in reason:
            # The LINK holds a secret - not the page asking for one (she said
            # "it requires a password" on 2026-10-26).
            parts.append(f"[L{i}] Did not open {webreader._site(u)}: the link itself has a "
                         "password or key written in it, so opening it could give that secret "
                         "away. Tell the user you left it unopened to keep it safe - not that "
                         "the page asks for a password.")
        elif status == "refused":
            parts.append(f"[L{i}] Did not open {webreader._site(u)}: the link {reason}.")
        else:
            parts.append(f"[L{i}] Could not open {webreader._site(u)}: it {reason}.")
    if skipped:
        parts.append(f"(The user sent {skipped} more link{'s' if skipped != 1 else ''}; "
                     f"only the first {weblinks.MAX_LINKS} were opened - say so.)")
    parts.append(LINKS_RULE)
    parts.append(SEARCH_DATE_NOTE.format(today=today))
    return "\n\n".join(parts)


def _link_source(i, u, page, status, reason="", lookup_id=None, reused=False) -> dict:
    entry = {"kind": "link", "url": u, "final": page.get("final_url") or u,
             "title": page.get("title") or "", "date": page.get("date") or "",
             "status": status, "via": page.get("via")}
    if reason:
        entry["reason"] = reason
    if lookup_id:
        entry["lookup_id"] = lookup_id
    if reused:
        entry["reused"] = True
    return entry


def _save_link_lookup(u, page, mode):
    conv = _lookup_conversation()
    if conv is None:
        return None
    try:
        final = page.get("final_url") or u
        saved = [{"url": final, "title": page.get("title", ""), "date": page.get("date", ""),
                  "rank": 1, "notes": page.get("notes"),
                  "text": (page.get("text") or "")[:LINK_SAVE_CHARS]}]
        return reply_jobs.effect(lambda: store.save_lookup(
            conv, store.current_turn(conv), LINK_QUERY_PREFIX + u, page.get("via"), mode,
            [{"title": page.get("title", ""), "url": final, "date": page.get("date", "")}],
            saved, page.get("excerpt") or ""), store.delete_lookup)
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        print(f"[Amadeus] Could not save the lookup for link {u}: {exc!r}")
        return None


def _youtube_capability(local: bool) -> tuple[str, str, str]:
    import gemini_cache
    model_name = store.load_llm_model(default_model=default_LLM_Model)
    base_url = _llm_module._configured_server_url()
    is_chatgpt = chatgpt_llm.active()
    see = attachments.can_see_pictures()
    or_video = (not local and not is_chatgpt and "openrouter.ai" in (base_url or "").lower()
                and attachments.can_watch_videos())
    ep = gemini_cache.parse_endpoint(base_url, model_name) if (not local and not is_chatgpt) else None
    endpoint_kind = ep.kind if ep is not None else ""
    cap = youtube.watch_capability(
        base_url=base_url,
        model=model_name,
        local=local,
        chatgpt=is_chatgpt,
        can_see=see,
        openrouter_video=or_video,
    )
    return cap, model_name, endpoint_kind


def _youtube_source(u, info, status, *, reason="", watch_mode="",
                    lookup_id=None, reused=False) -> dict:
    entry = {
        "kind": "youtube",
        "url": u,
        "final": (info or {}).get("canonical_url") or u,
        "title": (info or {}).get("title") or "",
        "channel": (info or {}).get("channel") or "",
        "duration": (info or {}).get("duration"),
        "date": (info or {}).get("publish_date") or "",
        "status": status,
        "via": "youtube",
        "watch_mode": watch_mode,
    }
    if reason:
        entry["reason"] = reason
    if lookup_id:
        entry["lookup_id"] = lookup_id
    if reused:
        entry["reused"] = True
    return entry


def _save_youtube_lookup(u, info, watch_mode, watch_memory=""):
    conv = _lookup_conversation()
    if conv is None:
        return None
    try:
        canonical = info.get("canonical_url") or u
        compact_info = {
            "video_id": info.get("video_id", ""),
            "canonical_url": canonical,
            "title": info.get("title", ""),
            "channel": info.get("channel", ""),
            "duration": info.get("duration", 0.0),
            "publish_date": info.get("publish_date", ""),
            "description": (info.get("description") or "")[:2000],
            "is_live": bool(info.get("is_live")),
            "is_private": bool(info.get("is_private")),
            "is_unlisted": bool(info.get("is_unlisted")),
            "playable_public": bool(info.get("playable_public", True)),
            "chapters": (info.get("chapters") or [])[:40],
            "transcript": (info.get("transcript") or [])[:youtube.TRANSCRIPT_SAVE_MAX_SEGMENTS],
            "storyboard_spec": info.get("storyboard_spec") or "",
        }
        tr_text = youtube.format_transcript(compact_info["transcript"]) or compact_info["description"]
        saved = [{
            "url": canonical,
            "title": compact_info["title"],
            "date": compact_info["publish_date"],
            "rank": 1,
            "notes": watch_memory or None,
            "text": tr_text[:LINK_SAVE_CHARS],
            "youtube": compact_info,
            "watch_memory": watch_memory,
        }]
        return reply_jobs.effect(lambda: store.save_lookup(
            conv, store.current_turn(conv), LINK_QUERY_PREFIX + canonical, "youtube", watch_mode,
            [{"title": compact_info["title"], "url": canonical, "date": compact_info["publish_date"]}],
            saved, watch_memory[:6000]), store.delete_lookup)
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        print(f"[Amadeus] Could not save YouTube lookup for {u}: {exc!r}")
        return None


def _schedule_youtube_watch_memory(
    lookup_id,
    info,
    *,
    stills=None,
    slice_range=None,
    start_s=None,
    lightweight=False,
) -> bool:
    """Write Companion Watch Memory for a YouTube lookup in the background after
    Turn 1 commits, deriving capability/local/model from the actual helper LLM
    and strictly respecting helper_llm / chatgpt_llm consent gates."""
    if not lookup_id or not helper_llm.background_allowed():
        return False
    if chatgpt_llm.active() and helper_llm.uses_chatgpt() and not chatgpt_llm.background_allowed():
        return False

    def _worker():
        import gemini_cache
        try:
            mem_llm = _helper_llm("video_watch_memory", need_vision=True)
            mem_local = _is_local(mem_llm)
            if mem_local:
                voice_gate.wait_quiet()
            mem_base_url = str(getattr(mem_llm, "openai_api_base", "") or "")
            mem_model = str(getattr(mem_llm, "model_name", "") or "")
            mem_is_chatgpt = (
                isinstance(mem_llm, getattr(chatgpt_llm, "ChatGPTClient", ()))
                or (chatgpt_llm.active() and helper_llm.uses_chatgpt() and not mem_base_url)
            )
            ep = (gemini_cache.parse_endpoint(mem_base_url, mem_model)
                  if (not mem_local and not mem_is_chatgpt) else None)
            mem_endpoint_kind = ep.kind if ep is not None else ""
            mem_see = attachments.can_see_pictures() if helper_llm.effective_mode() == "same" else True
            mem_or_video = (
                not mem_local and not mem_is_chatgpt
                and "openrouter.ai" in mem_base_url.lower()
                and attachments.can_watch_videos()
            )
            mem_cap = youtube.watch_capability(
                base_url=mem_base_url,
                model=mem_model,
                local=mem_local,
                chatgpt=mem_is_chatgpt,
                can_see=mem_see,
                openrouter_video=mem_or_video,
            )
            # Respect both the initiating turn and a stricter preference selected since then.
            if (mem_cap in ("gemini_native", "openrouter_native")
                    and (lightweight or youtube.load_mode() == "lightweight"
                         or not youtube.is_native_playable(info))):
                mem_cap = "lightweight_vision" if mem_see is not False else "lightweight_text"
            worker_stills = stills
            if mem_cap == "lightweight_vision" and not worker_stills and info.get("storyboard_spec"):
                worker_stills = youtube.slice_storyboard_stills(
                    info["storyboard_spec"],
                    float(info.get("duration") or 0),
                    max_stills=youtube.STORYBOARD_MAX_STILLS_LOCAL if mem_local else youtube.STORYBOARD_MAX_STILLS,
                    window=slice_range,
                )
            memory_text = youtube.write_watch_memory(
                mem_llm,
                info,
                capability=mem_cap,
                stills=worker_stills,
                local=mem_local,
                model=mem_model,
                slice_range=slice_range,
                start_s=start_s,
                endpoint_kind=mem_endpoint_kind,
            )
            if not memory_text:
                return
            lk = store.load_lookup(int(lookup_id))
            if not lk or not lk.get("pages"):
                return
            pages = [dict(p) for p in lk["pages"]]
            pages[0]["watch_memory"] = memory_text
            pages[0]["notes"] = memory_text
            store.update_lookup_pages(int(lookup_id), pages)
        except Exception as exc:
            print(f"[Amadeus] YouTube Watch Memory #{lookup_id} skipped: {type(exc).__name__}")

    threading.Thread(target=_worker, daemon=True, name="amadeus-yt-watch-memory").start()
    return True


def _read_user_links(message) -> str:
    """Open + read the links in the user's latest message -> the text (or
    _RichLinkResult for multimodal YouTube links) for her prompt."""
    links, skipped = weblinks.find_links(message)
    if not links:
        return ""
    question = _question_without_links(message)
    _, _, _, local = web_reading_plan()
    deadline = time.monotonic() + (reply_jobs.remaining(READ_BUDGET_LOCAL) if local else LINK_BUDGET_CLOUD)
    # Links refused at once (a key in the link, an X profile) need no wait:
    # no hold-on line when nothing is going to be opened.
    refused = {u: r for u in links for r in [weblinks.refusal(u)] if r}
    if len(refused) < len(links):
        sites = ", ".join(dict.fromkeys(webreader._site(u) for u in links if u not in refused))
        _maybe_start_aside("the link" + ("s" if len(links) - len(refused) > 1 else "")
                           + f" they sent ({sites})")
    again = bool(_AGAIN_RE.search(question)
                 or (question and meaning.asks_again(question) is True))
    reused = {u: lk for u in links if u not in refused
              for lk in [None if again else _link_lookup(u)] if lk}
    if reused:
        _progress("notes", "Checking the page" + ("s" if len(reused) > 1 else "")
                  + " I opened earlier...")
    fresh = [u for u in links if u not in reused and u not in refused]
    if fresh:
        _progress("reading", "Opening " + ", ".join(webreader._site(u) for u in fresh) + "...")
    opened = {**refused, **_fetch_links(fresh, deadline)}
    pages, yt_entries, failed = [], [], []
    for i, u in enumerate(links, 1):
        if u in reused:
            lk = reused[u]
            saved = next(
                (p for p in lk["pages"] if p.get("youtube") or p.get("text") or p.get("watch_memory")),
                None,
            )
            if saved and (lk.get("engine") == "youtube" or isinstance(saved.get("youtube"), dict)):
                yt_parsed = youtube.parse_youtube_url(u)
                yt_entries.append({
                    "rank": i,
                    "pasted": u,
                    "info": saved.get("youtube") or {
                        "video_id": (yt_parsed or {}).get("video_id", ""),
                        "canonical_url": saved.get("url") or u,
                        "title": saved.get("title", ""),
                        "channel": "",
                        "duration": 0.0,
                        "publish_date": saved.get("date", ""),
                        "chapters": [],
                        "transcript": [],
                        "description": saved.get("text", ""),
                    },
                    "start_s": (yt_parsed or {}).get("start_s"),
                    "watch_memory": saved.get("watch_memory") or "",
                    "lookup": lk["id"],
                })
                continue
            page = {"url": saved.get("url") or u, "final_url": saved.get("url") or u,
                    "title": saved.get("title", ""), "date": saved.get("date", ""),
                    "text": saved["text"], "via": lk.get("engine"),
                    "lookup": lk["id"]}
        else:
            got = opened[u]
            if got.get("status") != "ok":
                reason = got.get("reason") or "could not be opened"
                failed.append((i, u, reason, got.get("status")))
                if youtube.is_youtube_video_url(u):
                    _record_source(_youtube_source(u, {"canonical_url": got.get("final_url") or u}, "failed", reason=reason))
                else:
                    _record_source(_link_source(i, u, got, "failed", reason))
                _progress("skip", (f"Didn't open {webreader._site(u)} - the link {reason}"
                                   if got.get("status") == "refused" else
                                   f"Couldn't open {webreader._site(u)} - it {reason}"))
                continue
            if got.get("via") == "youtube" and isinstance(got.get("youtube"), dict):
                yt_entries.append({
                    "rank": i,
                    "pasted": u,
                    "info": got["youtube"],
                    "start_s": got.get("start_s"),
                    "watch_memory": "",
                    "lookup": None,
                })
                continue
            page = {"url": got.get("final_url") or u, "final_url": got.get("final_url") or u,
                    "title": got.get("title", ""),
                    "date": got.get("updated") or got.get("published") or got.get("title_month") or "",
                    "text": got.get("text", ""), "via": got.get("via")}
        page.update(rank=i, pasted=u)
        pages.append(page)

    mode = "-"
    if pages:
        _progress("reading", "Reading " + _site_list(pages) + "...")
        mode = _read_link_pages(question, pages, deadline)
    for p in pages:
        status = "ok" if (p.get("notes") or p.get("excerpt")) else "empty"
        lookup_id = p.get("lookup") or _save_link_lookup(p["pasted"], p, mode)
        _record_source(_link_source(p["rank"], p["pasted"], p, status, lookup_id=lookup_id,
                                    reused=bool(p.get("lookup"))))

    # Handle YouTube entries
    yt_parts: list = []
    yt_required_blocks: list[str] = []
    if yt_entries:
        video_mode = youtube.load_mode()
        cap_info = _youtube_capability(local)
        if len(cap_info) == 3:
            cap, model_name, endpoint_kind = cap_info
        else:
            cap, model_name = cap_info
            endpoint_kind = ""
        can_see = attachments.can_see_pictures()
        conv = _lookup_conversation()
        current_user_msg_id = None
        if conv is not None:
            try:
                newest_id, _ = attachments._newest_user(conv)
                current_user_msg_id = newest_id if newest_id else None
            except Exception:
                current_user_msg_id = None
        for entry in yt_entries:
            info = entry["info"]
            u = entry["pasted"]
            start_s = entry["start_s"]
            existing_mem = entry["watch_memory"]
            existing_lid = entry["lookup"]

            # Download mode (yt-dlp -> video.py local pipeline)
            if video_mode == "download" and not existing_lid and conv is not None:
                try:
                    row = youtube.download_to_attachment(
                        info["video_id"],
                        conv,
                        start_s=start_s,
                        info=info,
                        progress=_progress,
                        message_id=current_user_msg_id,
                    )
                    tr_text, _ = youtube.select_transcript_slices(
                        info.get("transcript") or [], question,
                        youtube.TRANSCRIPT_MAX_CHARS_LOCAL if local else youtube.TRANSCRIPT_MAX_CHARS_CLOUD,
                        chapters=info.get("chapters"), start_s=start_s,
                    )
                    vid_no = row.get("chat_no") or row["id"]
                    dl_text = (
                        youtube._header_lines(info)
                        + f"\n(Downloaded into this chat's video attachments as Video {vid_no}; "
                          "preparing full frames and playable copy locally.)"
                        + (("\n\nTRANSCRIPT:\n" + tr_text) if tr_text else "")
                        + "\n\n" + youtube.YOUTUBE_TEXT_RULE
                    )
                    yt_parts.append({"type": "text", "text": dl_text})
                    yt_required_blocks.append(dl_text)
                    lid = _save_youtube_lookup(u, info, "download")
                    _record_source(_youtube_source(u, info, "ok", watch_mode="download", lookup_id=lid))
                    continue
                except youtube.YouTubeError as exc:
                    print(f"[Amadeus] YouTube download fallback to lightweight: {exc}")
                    # Fall through gracefully to lightweight below with an honest note
                    fallback_note = f"(Download mode could not download this video directly because it {exc}; using lightweight view instead.)"
                    yt_parts.append({"type": "text", "text": fallback_note})
                    yt_required_blocks.append(fallback_note)

            # Reused with existing Companion Watch Memory (Turn 2+ -> ~0 video tokens!)
            if existing_mem and start_s is None and not again:
                import video as video_mod
                times = video_mod.moment_times(question, info.get("duration") or 0)
                if times:
                    # Cheap 30-second closer look on timestamp question
                    stills = None
                    eff_cap = cap
                    if (video_mode == "lightweight" or not youtube.is_native_playable(info)) and eff_cap in ("gemini_native", "openrouter_native"):
                        eff_cap = "lightweight_vision" if can_see is not False else "lightweight_text"
                    if eff_cap == "lightweight_vision" and info.get("storyboard_spec"):
                        a, b, _ = youtube.select_moment_slice(info, times[0], youtube.CLOSE_LOOK_HALF_S)
                        stills = youtube.slice_storyboard_stills(
                            info["storyboard_spec"], float(info.get("duration") or 0),
                            max_stills=youtube.STORYBOARD_CLOSE_STILLS, window=(a, b),
                        )
                    payload = youtube.build_turn_payload(
                        info, question=question, mode=video_mode, capability=eff_cap,
                        model=model_name, local=local, stills=stills, close_look_t=times[0],
                        can_see=can_see, endpoint_kind=endpoint_kind,
                    )
                    mem_prefix = f"YOUR WATCH MEMORY ON THIS VIDEO:\n{existing_mem}"
                    yt_parts.append({"type": "text", "text": mem_prefix})
                    yt_parts.extend(payload["parts"])
                    yt_required_blocks.append(mem_prefix + "\n\n" + payload["required_text"])
                    _record_source(_youtube_source(
                        u, info, "ok", watch_mode=payload["watch_mode"],
                        lookup_id=existing_lid, reused=True,
                    ))
                    continue
                mem_block = (
                    youtube._header_lines(info)
                    + "\n\nYOUR WATCH MEMORY ON THIS VIDEO:\n" + existing_mem
                    + "\n\n" + youtube.YOUTUBE_WATCH_MEMORY_RULE
                )
                yt_parts.append({"type": "text", "text": mem_block})
                yt_required_blocks.append(mem_block)
                _record_source(_youtube_source(
                    u, info, "ok", watch_mode="watch_memory",
                    lookup_id=existing_lid, reused=True,
                ))
                continue

            # Fresh Turn-1 YouTube watch (Auto native or Lightweight transcript + storyboard stills)
            eff_cap = cap
            if (video_mode == "lightweight" or not youtube.is_native_playable(info)) and eff_cap in ("gemini_native", "openrouter_native"):
                eff_cap = "lightweight_vision" if can_see is not False else "lightweight_text"
            stills = None
            if eff_cap == "lightweight_vision" and info.get("storyboard_spec"):
                sb_window = None
                if start_s is not None and float(info.get("duration") or 0) > youtube.SHORT_DIRECT_MAX_SECONDS:
                    sb_window = (
                        max(0.0, float(start_s) - youtube.TIMESTAMP_SLICE_BEFORE_S),
                        min(float(info.get("duration") or 0), float(start_s) + youtube.TIMESTAMP_SLICE_AFTER_S),
                    )
                stills = youtube.slice_storyboard_stills(
                    info["storyboard_spec"],
                    float(info.get("duration") or 0),
                    max_stills=youtube.STORYBOARD_MAX_STILLS_LOCAL if local else youtube.STORYBOARD_MAX_STILLS,
                    window=sb_window,
                )
            _progress("reading", f"Watching YouTube: {info.get('title') or info.get('video_id')}...")
            payload = youtube.build_turn_payload(
                info, question=question, start_s=start_s, mode=video_mode,
                capability=eff_cap, model=model_name, local=local, stills=stills,
                can_see=can_see, endpoint_kind=endpoint_kind,
            )
            lid = existing_lid or _save_youtube_lookup(u, info, payload["watch_mode"])
            _record_source(_youtube_source(
                u, info, "ok", watch_mode=payload["watch_mode"],
                lookup_id=lid, reused=bool(existing_lid),
            ))
            if lid and not existing_mem:
                _queue_youtube_watch_memory(
                    lid,
                    info,
                    stills=stills,
                    lightweight=video_mode == "lightweight",
                    slice_range=payload.get("slice_range"),
                    start_s=start_s,
                )
            yt_parts.extend(payload["parts"])
            yt_required_blocks.append(payload["required_text"])

    print(f"[Amadeus] Links ({mode}): {len(links)} sent"
          + (f", {skipped} more left out" if skipped else "")
          + f"; read {len([p for p in pages if p.get('notes') or p.get('excerpt')]) + len(yt_entries)}"
          + (f" ({', '.join([str(p.get('via')) for p in pages] + ['youtube'] * len(yt_entries))})"
             if (pages or yt_entries) else "")
          + (f"; failed: {', '.join(f'{webreader._site(u)} ({r})' for _, u, r, _s in failed)}"
             if failed else ""))
    _progress("thinking", "Amadeus is thinking...")

    if not yt_entries:
        return _links_block(pages, failed, skipped)

    regular_block = _links_block(pages, failed, skipped) if (pages or failed or skipped) else ""
    all_parts = list(yt_parts)
    if regular_block:
        all_parts.append({"type": "text", "text": regular_block})
    req_pieces = list(yt_required_blocks)
    if regular_block:
        req_pieces.append(regular_block)
    req_text = "\n\n".join(req_pieces)
    return _RichLinkResult(req_text, all_parts, req_text, turn_only=True)


def _reread_link_lookup(lookup) -> str:
    """reread_lookup on a page (or YouTube video) the user sent: its saved
    Watch Memory / text is read again for the current question (no full
    re-download); timestamp questions on YouTube trigger a cheap 30 s closer look."""
    saved = next(
        (p for p in lookup.get("pages") or [] if p.get("youtube") or p.get("text") or p.get("watch_memory")),
        None,
    )
    if not saved:
        _record_reused(lookup)
        return _lookup_text(lookup, "the page the user sent earlier")
    question = _question_without_links(getattr(_turn, "question", "") or "")
    url = lookup["query"][len(LINK_QUERY_PREFIX):]

    # YouTube follow-up: Watch Memory + embedder-ranked transcript OR 30 s closer look
    if lookup.get("engine") == "youtube" or isinstance(saved.get("youtube"), dict):
        import video as video_mod
        info = saved.get("youtube") or {
            "video_id": (youtube.parse_youtube_url(url) or {}).get("video_id", ""),
            "canonical_url": saved.get("url") or url,
            "title": saved.get("title", ""),
            "channel": "",
            "duration": 0.0,
            "publish_date": saved.get("date", ""),
            "chapters": [],
            "transcript": [],
            "description": saved.get("text", ""),
        }
        _, _, _, local = web_reading_plan()
        watch_mem = saved.get("watch_memory") or saved.get("notes") or ""
        times = video_mod.moment_times(question, info.get("duration") or 0)
        if times:
            _progress("notes", f"Taking a closer look at {youtube.format_timestamp(times[0])}...")
            video_mode = youtube.load_mode()
            cap_info = _youtube_capability(local)
            if len(cap_info) == 3:
                cap, model_name, endpoint_kind = cap_info
            else:
                cap, model_name = cap_info
                endpoint_kind = ""
            can_see = attachments.can_see_pictures()
            if (video_mode == "lightweight" or not youtube.is_native_playable(info)) and cap in ("gemini_native", "openrouter_native"):
                cap = "lightweight_vision" if can_see is not False else "lightweight_text"
            stills = None
            if cap == "lightweight_vision" and info.get("storyboard_spec"):
                a, b, _ = youtube.select_moment_slice(info, times[0], youtube.CLOSE_LOOK_HALF_S)
                stills = youtube.slice_storyboard_stills(
                    info["storyboard_spec"], float(info.get("duration") or 0),
                    max_stills=youtube.STORYBOARD_CLOSE_STILLS, window=(a, b),
                )
            payload = youtube.build_turn_payload(
                info, question=question, mode=video_mode, capability=cap,
                model=model_name, local=local, stills=stills, close_look_t=times[0],
                can_see=can_see, endpoint_kind=endpoint_kind,
            )
            _record_source(_youtube_source(
                url, info, "ok", watch_mode=payload["watch_mode"],
                lookup_id=lookup["id"], reused=True,
            ))
            _progress("thinking", "Amadeus is thinking...")
            head = (
                f"Your lookup #{lookup['id']} is a YouTube video the user sent earlier "
                f"({_age_text(_lookup_age_seconds(lookup))}); here is a 30-second closer look:"
            )
            parts = [{"type": "text", "text": head}]
            if watch_mem:
                parts.append({"type": "text", "text": "YOUR WATCH MEMORY ON IT:\n" + watch_mem})
            parts.extend(payload["parts"])
            req = head + (("\n\nYOUR WATCH MEMORY ON IT:\n" + watch_mem) if watch_mem else "") + "\n\n" + payload["required_text"]
            return _RichLinkResult(req, parts, req, turn_only=True)

        _progress("notes", "Checking my watch memory for that YouTube video...")
        tr_budget = youtube.TRANSCRIPT_MAX_CHARS_LOCAL if local else youtube.TRANSCRIPT_MAX_CHARS_CLOUD
        tr_slice, _ = youtube.select_transcript_slices(
            info.get("transcript") or [], question, min(tr_budget, 8000),
            chapters=info.get("chapters"),
        )
        _record_source(_youtube_source(
            url, info, "ok", watch_mode="watch_memory" if watch_mem else "transcript",
            lookup_id=lookup["id"], reused=True,
        ))
        _progress("thinking", "Amadeus is thinking...")
        blocks = [
            f"Your lookup #{lookup['id']} is a YouTube video the user sent earlier "
            f"({_age_text(_lookup_age_seconds(lookup))}):",
            youtube._header_lines(info),
        ]
        if watch_mem:
            blocks.append("YOUR WATCH MEMORY ON THIS VIDEO:\n" + watch_mem)
        if tr_slice:
            blocks.append("RELEVANT TRANSCRIPT EXCERPT:\n" + tr_slice)
        blocks.append(youtube.YOUTUBE_WATCH_MEMORY_RULE)
        return "\n\n".join(blocks)

    page = {"url": saved.get("url") or url, "final_url": saved.get("url") or url,
            "title": saved.get("title", ""), "date": saved.get("date", ""),
            "text": saved["text"], "via": lookup.get("engine"), "rank": 1, "pasted": url}
    _progress("notes", "Re-reading " + webreader._site(page["url"]) + "...")
    _, _, _, local = web_reading_plan()
    deadline = time.monotonic() + (reply_jobs.remaining(READ_BUDGET_LOCAL) if local else LINK_BUDGET_CLOUD)
    _read_link_pages(question, [page], deadline)
    _record_source(_link_source(1, url, page, "ok" if (page.get("notes") or page.get("excerpt"))
                                else "empty", lookup_id=lookup["id"], reused=True))
    _progress("thinking", "Amadeus is thinking...")
    return (f"Your lookup #{lookup['id']} is a page the user sent earlier "
            f"({_age_text(_lookup_age_seconds(lookup))}); its saved text was read again just now:\n"
            + _links_block([page], [], 0))


# The user's own recent words: the years they named or meant (year guard).
YEAR_GUARD_USER_MESSAGES = 3


def _user_words_for_years() -> list:
    """The latest user message + the few before it in this reply's chat."""
    texts = [getattr(_turn, "question", "") or ""]
    context = getattr(_turn, "reply_context", None) or []
    users = [_content_text(m.get("content")) for m in context
             if m.get("role") == "user" and isinstance(m.get("content"), (str, list))]
    return texts + users[-YEAR_GUARD_USER_MESSAGES:]


def _guard_query(query: str) -> str:
    """Her search words without the past years she added on her own (see
    websearch.guard_query_years); logged when something was removed."""
    user_words = _user_words_for_years()
    fixed, removed = websearch.guard_query_years(query, user_words)
    if removed:
        print(f"[Amadeus] Search words fixed (years the user never said: "
              f"{', '.join(map(str, removed))})")
    # The same for a season she adds ("anime winter" asked in October).
    seasoned, seasons = websearch.guard_query_seasons(fixed, user_words)
    if seasons:
        print(f"[Amadeus] Search words fixed (season the user never said: "
              f"{', '.join(seasons)})")
    # And a flight number nobody gave her (2026-11-06): the user's words in
    # this chat and the result titles she already saw this reply count.
    flight, guessed = websearch.guard_query_flight_numbers(seasoned, _known_flight_texts())
    if guessed:
        print(f"[Amadeus] Search words fixed (flight numbers nobody gave: "
              f"{len(guessed)} removed)")
    return flight


def _known_flight_texts() -> list:
    """Every user message in this reply's chat + the titles of the results
    this reply has seen so far (a flight number found there may be searched)."""
    context = getattr(_turn, "reply_context", None) or []
    texts = [getattr(_turn, "question", "") or ""]
    texts += [_content_text(m.get("content")) for m in context
              if m.get("role") == "user" and isinstance(m.get("content"), (str, list))]
    for source in getattr(_turn, "sources", None) or []:
        texts += [r.get("title") or "" for r in source.get("results") or []]
    return texts


def _log_search_summary(source, result_count):
    outcomes = source["outcomes"]
    counts = " ".join(f"{code}={sum(p['outcome'] == code for p in outcomes)}"
                      for code in webreader.OUTCOME_CODES)
    read_host = webfetch.log_host(source["read"])
    stop = source.get("topup_stop")
    print(f"[Amadeus] Web search ({source['engine'] or 'none'}, "
          f"{source.get('mode', '-')}): {result_count} result(s)"
          + (f"; read {read_host}" if read_host else "")
          + f"; {counts}; topups={source.get('topups', 0)}"
          + (f"; topup_stop={stop}" if stop else ""))


def _log_search_ranking(attempts):
    used = [(count, seconds) for count, seconds, reason in attempts if reason is None]
    if used:
        count = sum(count for count, _ in used)
        seconds = sum(seconds for _, seconds in used)
        print(f"[Amadeus] Search ranking: embed used ({count} candidates, {seconds:.2f} s)")
    else:
        reason = attempts[0][2] if attempts else ("invalid" if meaning.ENABLED else "off")
        print(f"[Amadeus] Search ranking: engine order (reason: {reason})")


def _web_search_with_content(query: str, why: str = "") -> str:
    """Run the search and reader within one budget, then save the lookup.
    why: her own reason, when she decided on the search herself."""
    query = _guard_query(query)
    if _is_clock_query(query):
        print("[Amadeus] Web search skipped (clock query - her RIGHT NOW note has it)")
        return CLOCK_SEARCH_SKIPPED
    start = time.monotonic()
    plan = web_reading_plan()
    mode, _, _, local = plan
    deadline = start + (reply_jobs.remaining(SEARCH_WEB_BUDGET_LOCAL) if local else SEARCH_WEB_BUDGET_CLOUD)
    reserve = webreader.READER_RESERVE_LOCAL if local else webreader.READER_RESERVE_CLOUD
    _note_search_engine(None)
    _turn.state_question = False
    _maybe_start_aside(query)
    _progress("searching", f'Searching the web: "{query}"')
    previous_deadline = getattr(_turn, "search_deadline", None)
    _turn.search_deadline = deadline - reserve - webreader.MIN_FETCH_TIMEOUT if mode == "reader" else deadline
    try:
        text = _run_web_search(query)
    finally:
        _turn.search_deadline = previous_deadline
    results = _parse_search_results(text)
    initial_count = len(results)
    source = {"kind": "search", "query": query, "read": None, "results": [],
              "engine": getattr(_turn, "engine", None), "outcomes": []}
    if why:
        _add_search_why(source, why, query)
    _record_source(source)
    if results:
        _progress("found", f"Found {len(results)} page{'s' if len(results) != 1 else ''}")
    extra, pages = "", []
    ranking = [] if SEARCH_EMBED_ORDER else None
    try:
        if results:
            if local and mode == "reader":
                deadline = time.monotonic() + reply_jobs.remaining(READ_BUDGET_LOCAL)
            elif mode == "quick" and not local:
                deadline = min(deadline, time.monotonic() + READ_BUDGET_CLOUD)
            extra, pages = _read_results(query, results, source, plan=plan, deadline=deadline,
                                         topups=_next_search_engines(source["engine"]), ranking=ranking)
        elif mode == "reader":
            source["topup_stop"] = ("time" if deadline - reserve - time.monotonic() < SEARCH_MIN_ENGINE_TIME
                                    else "limit")
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception:
        if local:
            raise
        print("[Amadeus] Reading search result pages failed")
    reply_jobs.remaining()
    if ranking is not None:
        _log_search_ranking(ranking)
    source["results"] = _source_results(results, [source["read"], *source.get("used", [])], pages)
    if results:
        reply_jobs.remaining()
        _save_lookup(query, source, results, pages, extra)
    _log_search_summary(source, len(results))
    reply_jobs.remaining()
    _progress("thinking", "Amadeus is thinking...")
    topup_text = _format_search_candidates(results[initial_count:]) if len(results) > initial_count else ""
    return "\n\n---\n\n".join(part for part in (text, topup_text, extra) if part)


def _pack_tool():
    """The reply form as a tool, its descriptions in the reader's language
    (reply_lang; English and Japanese readers: AmadeusPack unchanged)."""
    return convert_to_openai_tool(reply_lang.pack_schema(AmadeusPack))


def _pack_from_args(args) -> "AmadeusPack":
    """Build an AmadeusPack from tool-call args; reject empty garbage."""
    jps = str((args or {}).get("assistant_reply_JPS", "")).strip()
    eng = str((args or {}).get("assistant_reply_ENG", "")).strip()
    if not jps and not eng:
        raise ValueError("AmadeusPack args were empty")
    return AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=eng)


def _strip_tool_call_scaffolding(text: str) -> str:
    """Remove tool-call 'scaffolding' a model may leak into plain text so it never
    reaches TTS or the UI: Ling-style '< tool_call>...< /tool_call>' blocks (and
    <tool>/<function>/<invoke> variants), stray unclosed tool tags, and lines that
    are raw JSON describing a tool call. Complements _strip_pack_scaffolding, which
    handles the AmadeusPack field labels. Returns the text with only clean prose."""
    t = text or ""
    tag = r"(?:tool_call|toolcall|tool|function|invoke|use_tool)"
    # Whole tool-call blocks (an open tag up to its matching close tag).
    t = re.sub(r"(?is)<\s*/?\s*" + tag + r"\b.*?<\s*/?\s*" + tag + r"\s*>", " ", t)
    # Stray / unclosed tool tags left behind.
    t = re.sub(r"(?is)<\s*/?\s*" + tag + r"\b[^<>]*>", " ", t)
    # Lines that are a raw JSON object describing a tool call.
    keep = []
    for line in t.splitlines():
        s = line.strip()
        if s.startswith("{") and s.endswith("}") and (
            '"arguments"' in s or '"parameters"' in s
            or ('"name"' in s and '"query"' in s)
        ):
            continue
        keep.append(line)
    return "\n".join(keep)


def _strip_thinking(text: str) -> str:
    """Remove thinking/channel tokens a model may leak into its answer: Qwen
    <thinking>...</thinking>, Gemma-4 <thought>...</thought> and bare
    <think></think>, plus Gemma-style
    <channel|>thought / <channel|> markers, which a degenerating local model
    can repeat into a run-on loop ("<|channel>thought<channel|>" xN)."""
    t = text or ""
    t = re.sub(r"(?is)<thinking>.*?</thinking>", "", t)
    t = re.sub(r"(?is)<thought>.*?</thought>", "", t)        # Gemma 4: <thought>...</thought>
    # An UNCLOSED thinking block means the model was still thinking (often
    # degenerating into an endless draft loop) and no real answer followed -
    # anything after the opener is reasoning, so cut it. This must run BEFORE
    # the bare-tag strip below, which would otherwise remove the opener and
    # orphan the reasoning text.
    t = re.sub(r"(?s)\s*<thinking>.*", "", t)
    t = re.sub(r"(?s)\s*<thought>.*", "", t)
    t = re.sub(r"(?is)</?think(ing)?>", "", t)
    t = re.sub(r"(?is)<\|channel>.*?</channel\|>", "", t)   # full channel block
    t = re.sub(r"(?s)\s*<\|channel>\s*thought\b", "", t)     # unclosed open token
    t = re.sub(r"(?s)<channel\|>\s*", "", t)                  # close token
    t = re.sub(r"(?m)^\s*thought\s*$", "", t)                 # bare 'thought' line
    t = _strip_tool_call_scaffolding(t)
    return t.strip()


def _parse_textual_tool_calls(text: str):
    """Recognize a tool call a model wrote as PLAIN TEXT (in its reply body)
    instead of in the native tool_calls array, and return it in the same shape
    the web-search loop expects: [{"name": ..., "args": {...}, "id": ...}, ...].
    Returns [] when no textual tool call is present (ordinary prose, or a native
    tool call, which this function never sees).

    Why this exists: some cloud models (e.g. InclusionAI's Ling on OpenRouter)
    DO emit a search request, but as visible text like
        < tool_call>web_search
        <arg_key>query</arg_key>
        <arg_value>some query</arg_value>
        < /tool_call>
    rather than a structured tool_calls entry. Without parsing this, the local
    DuckDuckGo search never fires and the raw tags leak into her reply.

    Handles the Ling / InclusionAI layout, tolerating the `argument_` spelling,
    missing/extra whitespace, and either < ...> or < /...> closing tags.
    """
    if not text:
        return []
    calls = []
    block_re = re.compile(r"<\s*/?\s*tool_call\s*>\s*(.*?)\s*<\s*/?\s*tool_call\s*>",
                          re.DOTALL | re.IGNORECASE)
    key_re = re.compile(r"<\s*arg(?:ument)?_key\s*>\s*(.*?)\s*<\s*/\s*arg(?:ument)?_key\s*>",
                        re.DOTALL | re.IGNORECASE)
    val_re = re.compile(r"<\s*arg(?:ument)?_value\s*>\s*(.*?)\s*<\s*/\s*arg(?:ument)?_value\s*>",
                        re.DOTALL | re.IGNORECASE)
    for bi, body in enumerate(block_re.findall(text)):
        body = body.strip()
        if not body:
            continue
        # Tool name = first token, cut at the first tag.
        name = re.split(r"<", body, maxsplit=1)[0].strip().split()[0] if body else ""
        keys = [k.strip() for k in key_re.findall(body)]
        vals = [v.strip() for v in val_re.findall(body)]
        args = dict(zip(keys, vals))
        if not args and len(vals) == 1:
            args = {"query": vals[0]}
        calls.append({"name": name, "args": args, "id": f"txt_{bi}"})
    if not calls:
        # Fallback: the model may dump an OpenAI-style tool call as JSON/text
        # (e.g. {"name": "web_search", "arguments": {"query": "..."}}) instead of
        # the tag format above. Only fire when "web_search" is named AND a quoted
        # query is present, so ordinary prose never triggers a search.
        if re.search(r"web_search", text, re.IGNORECASE):
            jm = re.search(r'(?:"|\b)query(?:"|\b)\s*[:=]\s*"([^"]+)"', text, re.IGNORECASE)
            if jm:
                q = jm.group(1).strip()
                if q:
                    calls.append({"name": "web_search", "args": {"query": q}, "id": "txt_json"})
    return calls


# Picture labels, notes and the picture rule all start with "[Picture";
# a document's start with "[Document" (its text ends at "[End of document N]");
# a video's with "[Video" (its stills and speech end at "[End of video N]").
_PICTURE_LABEL_RE = re.compile(r"\[(?:Picture|Document|Video)(?: \d+| note:| rule:)[^\]]*\]")
_DOCUMENT_BLOCK_RE = re.compile(
    r"\[(?:Document|Video) \d+[^\]\n]*\]\s.*?\s\[End of (?:document|video) \d+\]", re.S)


def _content_text(content) -> str:
    """A message's own words: the text of a text-or-parts message (her reply
    calls carry pictures as parts) without the picture / document labels,
    a document's text, notes and rules. Every helper that reads a message as
    text goes through this."""
    if isinstance(content, list):
        content = " ".join(p.get("text", "") for p in content
                           if isinstance(p, dict) and p.get("type") == "text")
    elif not isinstance(content, str):
        return ""
    content = action_lines.without_notes(content)
    if "[Picture" not in content and "[Document" not in content and "[Video" not in content:
        return content
    content = _DOCUMENT_BLOCK_RE.sub("", content)
    return re.sub(r"[ \t]{2,}", " ", _PICTURE_LABEL_RE.sub("", content)).strip()


def _has_japanese(text: str) -> bool:
    """True if the text contains hiragana/katakana (real spoken Japanese)."""
    return any("\u3040" <= ch <= "\u30ff" for ch in (text or ""))


def _has_latin(text: str) -> bool:
    """True if the text contains any A-Z / a-z letter."""
    return any(("a" <= ch <= "z") or ("A" <= ch <= "Z") for ch in (text or ""))


def _has_japanese_script(text: str) -> bool:
    """True if the text has any kana OR CJK ideograph (broader than _has_japanese,
    which is kana-only). Used to tell a leaked whole-English line apart from a
    Japanese line that merely contains a Latin token (a product name, "AI", a number)."""
    for ch in (text or ""):
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            return True
    return False


# Her Japanese line, told apart from a reply written in the user's language
# (multi-language, 2026-11-19): kana, or a few kanji alone ("了解。"). A longer
# kana-free CJK text is Chinese - the voice must not read it as Japanese.
JA_KANJI_ONLY_MAX = 6


def _speaks_japanese(text: str) -> bool:
    if _has_japanese(text):
        return True
    cjk = sum(1 for ch in (text or "")
              if 0x4E00 <= ord(ch) <= 0x9FFF or 0x3400 <= ord(ch) <= 0x4DBF)
    return 0 < cjk <= JA_KANJI_ONLY_MAX


def _display_name() -> str:
    """The English name of the user's display language ("Tamil")."""
    return display_lang.english_name()


def _script_hint() -> str:
    """", written in its own script" for a language with its own letters (a
    small model once wrote Hindi in Latin letters); "" otherwise, so
    English and the Latin-letter languages keep the same request."""
    return reply_lang.script_hint()


def _display_is_japanese() -> bool:
    """The user reads Japanese: her line itself is the display line, no
    translation call at all."""
    return display_lang.get() == "ja"


def _display_line_ok(text: str, jps: str = "") -> bool:
    """A usable translation line in ANY language: real words, no kana (kana =
    the model echoed her Japanese back), not a copy of her line. With
    Japanese picked, any non-empty line is fine."""
    t = (text or "").strip()
    if not _usable_source(t):
        return False
    if _display_is_japanese():
        return True
    if _has_japanese(t):
        return False
    # Written in English (or other letters) although the user reads another
    # language: a small model follows the form's old habit (2026-11-19 test).
    if display_lang.wrong_language(t):
        return False
    return not (jps and _is_verbatim_echo(t, jps.strip()))


def _lang_rules(msg: dict) -> dict:
    """The reply rules with the translation line in the user's language.
    English: the rules unchanged (same text, same prompt cache)."""
    code = display_lang.get()
    if code == "en":
        return msg
    name = _display_name()
    c = msg["content"]
    if code == "ja":
        c = c.replace(
            "THEN write assistant_reply_ENG as an English translation of that Japanese dialogue, "
            "for the user to read. The English belongs only in assistant_reply_ENG, never in "
            "assistant_reply_JPS. Keep the meaning and tone consistent between both languages. ",
            "THEN copy that same Japanese dialogue, unchanged, into assistant_reply_ENG (the user "
            "reads Japanese). ")
    else:
        c = c.replace(
            "THEN write assistant_reply_ENG as an English translation of that Japanese dialogue, "
            "for the user to read. The English belongs only in assistant_reply_ENG",
            f"THEN write assistant_reply_ENG as a {name} translation of that Japanese dialogue"
            f"{_script_hint()}, "
            f"for the user to read - the user reads {name}, so this field holds {name}, not "
            f"English. The {name} belongs only in assistant_reply_ENG")
        c = c.replace(
            "assistant_reply_JPS must contain ONLY Japanese - do NOT "
            "append the English translation, an English line, or any English sentence to it. ",
            "assistant_reply_JPS must contain ONLY Japanese - do NOT "
            f"append the {name} translation, a {name} or English line, or any such sentence to it. ")
        if "assistant_reply_ENG" in c:   # the cloud form's rules only (local prompts unchanged)
            c = c.replace("NOT a word-for-word translation from English.",
                          "NOT a word-for-word translation from another language.")
    c = c.replace("If the user asks you to answer in English, still write Japanese: the app "
                  "already shows them your line in English.",
                  "If the user asks you to answer in another language, still write Japanese: "
                  f"the app already shows them your line in {name}.")
    out = dict(msg)
    out["content"] = c
    return out


def _collapse_runaway(text: str) -> str:
    """Truncate a runaway repeated phrase (a local-model degeneration such as a
    short line x200 or "mount of effort." x500). Fires only when a short phrase
    repeats 8+ times in a row at the tail, so normal short stammers and deliberate
    repetition are left alone. Returns the text unchanged when there is no loop."""
    t = text
    n = len(t)
    if n < 40:
        return t
    best_cut = None
    for unit_len in range(2, 24):
        tail_unit = t[n - unit_len:]
        if len(tail_unit.strip()) < 2 or not any(ch.isalnum() for ch in tail_unit):
            continue
        i = n
        count = 0
        while i >= unit_len and t[i - unit_len:i] == tail_unit:
            i -= unit_len
            count += 1
        if count >= 8 and i < n - 8:
            if best_cut is None or i < best_cut:
                best_cut = i
    if best_cut is not None:
        return t[:best_cut].rstrip()
    return t


def _strip_pack_scaffolding(text: str) -> str:
    """Remove the AmadeusPack 'scaffolding' a model may emit as PLAIN TEXT instead
    of a tool call - markdown code fences, bare JSON structure lines, and the
    field labels (assistant_reply_JPS / assistant_reply_ENG) - so the TTS never
    reads 'assistant_reply_JPS:', 'json', '{' or a JSON block. Stripping a label
    keeps the value that follows it; a line that is only JSON punctuation is dropped.
    """
    t = text or ""
    # If the model wrote the field labels inline without line breaks, split before
    # each label so the line-based cleaning below can isolate each field's value.
    t = re.sub(r"(?=assistant_reply_(?:JPS|ENG)\s*[:：])", "\n", t)
    t = re.sub(r"(?s)```[a-zA-Z]*.*?```", "", t)   # fenced block (```json ... ```) 
    t = re.sub(r"```", "", t)                          # stray fence
    kept = []
    for line in t.split("\n"):
        s = line.strip()
        if s and re.fullmatch(r"[{}\[\],:\"\s]+", s):
            continue                                   # line of pure JSON punctuation
        s = re.sub(r'^["\']?\s*assistant_reply_(JPS|ENG)\s*["\']?\s*[:：]\s*', "", s)
        if not s:
            continue                                   # was just a label / structure
        kept.append(s)
    return "\n".join(kept)


# A maximal contiguous Latin run: starts and ends with a letter/digit, only
# letters, digits and ordinary word punctuation / single spaces in between.
_INLINE_RUN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 .,!?'&;:%/-]*[A-Za-z0-9])?")


def _strip_inline_english(text: str) -> str:
    """Strip inline English phrases glued ONTO Japanese lines.

    The line-level cleaning above drops whole-English LINES, but a
    degenerating model can collapse the bilingual reply into ONE line -
    Japanese first, then the English paragraph inline, no line break - so the
    line "contains Japanese" and nothing gets dropped, and TTS reads the
    English out loud (observed 2026-09-16: a ~600-word English tail on a
    single 941-char line). Each contiguous Latin run that forms an actual
    phrase (3+ words, or 24+ Latin letters) is therefore removed; short
    legitimate tokens (her name, "AI", "AQI", "PM2.5", numbers) survive.
    Runs never cross line breaks, so normal multi-line text is unaffected.
    """
    def _kill(match):
        run = match.group(0)
        # A product name or a title (iPhone 18 Pro Max, 『My First Cookie
        # Book』) stays: removing it left holes in her line (2026-10-24).
        if speech_text.keeps_latin_run(text, match.start(), run):
            return run
        return " "
    t = _INLINE_RUN_RE.sub(_kill, text)
    if t != text:
        print("[Amadeus] JPS had inline English - stripped before TTS")
    t = re.sub(r" +", " ", t)
    # drop punctuation left orphaned where a phrase was removed
    t = re.sub(r"(?<= )[!?,.;:]{1,3}(?= )", "", t)
    t = re.sub(r"[!?,.;:]{1,3} +$", "", t)
    t = re.sub(r"(?<=[、。！？])\s*[!?,.;:]{1,3}", "", t)
    # glue any leftover spaces back onto CJK punctuation
    t = re.sub(r"\s+([、。，！？；：])", r"\1", t)
    t = re.sub(r"([、。，！？；：])\s+", r"\1", t)
    return t


# Scripts her Japanese line never needs: Cyrillic, Hebrew, Arabic, the Indic
# scripts (Devanagari, Bengali, Tamil, ...), Thai/Lao, Hangul.
_OTHER_SCRIPT_RE = re.compile(
    "[Ѐ-ӿ֐-ࣿऀ-෿฀-໿"
    "ᄀ-ᇿ㄰-㆏가-힯]+")


def _clean_tts_text(text: str) -> str:
    """Sanitize the Japanese (TTS) field before it reaches GPT-SoVITS.

    A weaker model (Gemma) can pollute assistant_reply_JPS in several ways: it may
    dump the English translation into it, or write the whole AmadeusPack as plain
    text (the field labels, a JSON block, markdown fences) instead of a tool call,
    or degenerate into a run-on repetition. Because the TTS speaks exactly what is
    in JPS, all of that would otherwise be read out loud. We therefore:
      - strip thinking/channel tokens (see _strip_thinking);
      - for a field with NO Japanese at all (pure English), keep it intact so the
        caller's translation pass can rebuild it as Japanese (only collapsing a
        runaway loop);
      - for a field that DOES have Japanese: strip the pack scaffolding, drop any
        line that has Latin letters but no Japanese (a whole-English gloss line -
        not a Japanese line that merely names a product), drop pure-English
        parentheticals, strip inline English phrases glued onto a Japanese
        line (no line break to key on), and truncate runaway repetition.
    Japanese lines that merely contain a few Latin tokens (a product name, "AI", a
    number) are left untouched, so a legitimate mixed line is never broken.
    """
    t = _strip_thinking(text or "").strip()
    if not t:
        return t
    # Web addresses stay whole (2026-10-26): they are clickable on screen and
    # the voice leaves them out (speech_text.drop_links) - the English-
    # stripping below would otherwise chop them into fragments. Each one is
    # parked as a placeholder with no Latin letters while the line is cleaned.
    t, parked = _park_links(t)
    if parked:
        return _unpark_links(_clean_tts_text(t), parked)
    # A whole reply in the user's language instead of her Japanese (no kana:
    # Chinese, Tamil, Thai ...): keep it intact for the caller's translation
    # pass, like a pure-English one below (multi-language, 2026-11-19).
    if (not _speaks_japanese(t) and _usable_source(t)
            and (_OTHER_SCRIPT_RE.search(t) or _has_japanese_script(t))):
        return _collapse_runaway(t)
    # A stray word in another script (her 12B model, rarely: Korean 들을,
    # Bengali বাইরে - 2026-10-22/24) would be read out as noise: drop it.
    if _OTHER_SCRIPT_RE.search(t):
        t = _OTHER_SCRIPT_RE.sub("", t).strip()
        t = re.sub(r"(?<=[、。！？])[ \t]+|[ \t]+(?=[、。！？])", "", t)
        print("[Amadeus] JPS had a stray word in another script - removed")
    # Pure-English field (no Japanese at all): keep it for the translation pass.
    if _has_latin(t) and not _has_japanese_script(t):
        return _collapse_runaway(t)
    # Normal case: the field carries Japanese. Strip leaked English + scaffolding.
    t = _strip_pack_scaffolding(t)
    if _has_latin(t):
        kept = []
        for line in t.split("\n"):
            s = line.strip()
            if s and _has_latin(s) and not _has_japanese_script(s):
                continue
            kept.append(s)
        t = "\n".join(kept)
        t = re.sub(r"[（(][^（）()]*[）)]",
                   lambda m: m.group(0) if (_has_japanese_script(m.group(0))
                                            or _LINK_MARK in m.group(0)) else "", t)
        t = re.sub(r"\n{3,}", "\n\n", t)
        t = _strip_inline_english(t)
        # The shared name list: a listed name still in Latin letters becomes
        # its katakana, so the screen, the voice and her history agree.
        t = speech_text.swap_listed_words(t)
    return _collapse_runaway(t).strip()


_LINK_MARK = "\ue000"


def _park_links(text: str):
    """Web addresses -> placeholders (private-use characters only)."""
    spans = speech_text.link_spans(text)
    if not spans:
        return text, []
    parked = []
    for start, end in reversed(spans):
        parked.insert(0, text[start:end])
        text = text[:start] + _LINK_MARK + chr(0xE100 + len(spans) - len(parked)) + text[end:]
    return text, parked


def _unpark_links(text: str, parked) -> str:
    for i, link in enumerate(parked):
        mark = _LINK_MARK + chr(0xE100 + i)
        text = text.replace(" " + mark, " " + link).replace(mark, link)
    return text


def _translate_sections(client, text, render, *, timeout=None, background=False, replies=None):
    """Keep a complete source. Split only at the receiving model's limits.
    replies: a list that receives (reply, seconds) for each piece (her
    "Translation reasoning", thoughts.py)."""
    client, budget = helper_budget.short_call(client)
    core, options = context_window._binding(client)
    output = context_window.reply_allowance(core, options)
    room = min(output, budget.ceiling - budget.cost(render("")) - helper_budget.JOIN_MARGIN)
    chunks = []
    for part in budget.pieces(text, room):
        if not part.strip():
            continue
        messages = render(part)
        if not budget.fits(messages):
            raise context_window.PromptTooLarge()
        started = time.monotonic()
        if background:
            reply = client.invoke(messages)
        elif timeout is None:
            reply = _invoke_reply_model(client, messages)
        else:
            reply = _invoke_reply_model(client, messages, single_request=timeout)
        if replies is not None:
            replies.append((reply, time.monotonic() - started))
        reason = (getattr(reply, "response_metadata", None) or {}).get("finish_reason")
        if reason in ("length", "max_tokens"):
            raise ValueError("Translation stopped before the complete source was covered")
        result = _strip_thinking(str(reply.content or "")).strip()
        if not result:
            raise ValueError("Empty translation section")
        chunks.append(result)
    return "\n".join(chunks)


def _repair_translation(llm, source, *, japanese):
    if japanese:
        instructions = (
            "Translate the following into natural spoken Japanese, in the voice of Amadeus "
            "(a sharp, confident scientist who speaks casually to close friends). "
            "Output ONLY the Japanese text - no quotes, no translation, no commentary.\n\n"
        )
    else:
        instructions = (
            f"Translate the following Japanese into natural spoken {_display_name()}{_script_hint()}. "
            "Copy any web address (https://...) exactly as written. "
            f"Output ONLY the {_display_name()} text - no quotes, no commentary.\n"
            + "".join(h + "\n" for h in _user_hint_lines(source)) + "\n"
        )
    return _translate_sections(llm, source, lambda part: [
        {"role": "user", "content": instructions + part}])


def _ensure_japanese(pack: "AmadeusPack", llm) -> "AmadeusPack":
    """Guarantee the TTS field is clean, spoken Japanese.

    Two local-model failure modes are cleaned here so GPT-SoVITS never reads
    garbage out loud:
      - English leak: a weaker model (Gemma) may dump the English translation into
        assistant_reply_JPS (it reproduces the bilingual JP/EN layout from the
        personality quotes), so the voice would speak Japanese then English.
        _clean_tts_text strips the leaked English.
      - Runaway repetition: a degenerating local model may loop a short phrase
        hundreds of times; _clean_tts_text truncates it.
    If, after cleaning, the field has no Japanese at all (it was pure English),
    do one quick translation pass so her voice still stays in Japanese.
    """
    cleaned = _clean_tts_text(pack.assistant_reply_JPS)
    if cleaned != (pack.assistant_reply_JPS or ""):
        pack = AmadeusPack(assistant_reply_JPS=cleaned, assistant_reply_ENG=pack.assistant_reply_ENG)
    if _speaks_japanese(pack.assistant_reply_JPS):
        return pack
    if not _usable_source(pack.assistant_reply_ENG):
        return pack
    try:
        jps = _clean_tts_text(_repair_translation(llm, pack.assistant_reply_ENG or "", japanese=True))
        if _speaks_japanese(jps):
            print("[Amadeus] JPS was not Japanese - repaired with a translation pass")
            return AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=pack.assistant_reply_ENG)
    except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
        raise
    except Exception as e:
        print("[Amadeus] Japanese repair failed:", repr(e))
    return pack


def _ensure_english(pack: "AmadeusPack", llm) -> "AmadeusPack":
    """Guarantee the UI (English) field is actually English.

    A weaker model can put Japanese (or a mixed JP/EN blob) into assistant_reply_ENG,
    or leave it empty - in which case the chat box shows Japanese instead of the
    English translation. If the ENG field has no Latin script, run one quick
    JPS -> English translation pass. If that fails, fall back to showing the
    Japanese line rather than an empty box (her real words, just untranslated).
    """
    eng = (pack.assistant_reply_ENG or "").strip()
    # One of her pre-written English lines (an honest apology ...): its
    # translation from the user's language file, when there is one.
    fixed = display_lang.fixed(eng, pack.assistant_reply_JPS or "")
    if fixed != eng:
        return AmadeusPack(assistant_reply_JPS=pack.assistant_reply_JPS, assistant_reply_ENG=fixed)
    # The user reads Japanese: her line is the display line.
    if _display_is_japanese():
        return AmadeusPack(assistant_reply_JPS=pack.assistant_reply_JPS,
                           assistant_reply_ENG=pack.assistant_reply_JPS or eng)
    # Fast path: already a translation (any language: words, no kana, not
    # her line copied).
    if _display_line_ok(eng, pack.assistant_reply_JPS or ""):
        return pack
    if not _usable_source(pack.assistant_reply_JPS or eng):
        return AmadeusPack(assistant_reply_JPS=pack.assistant_reply_JPS,
                           assistant_reply_ENG=eng or (pack.assistant_reply_JPS or ""))
    try:
        with reply_jobs.reserve(TRANSLATION_SAVE_S):
            reply_jobs.remaining()
            new_eng = _repair_translation(llm, pack.assistant_reply_JPS or eng, japanese=False)
        if _display_line_ok(new_eng, pack.assistant_reply_JPS or "") and not _META_TRANSLATION.search(new_eng):
            print("[Amadeus] ENG was not English - repaired with a translation pass")
            return AmadeusPack(assistant_reply_JPS=pack.assistant_reply_JPS, assistant_reply_ENG=new_eng)
        print(f"[Amadeus] Translation pass unusable - kept the line as it was - raw: {new_eng[:120]!r}")
    except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
        raise
    except Exception as e:
        print("[Amadeus] English repair failed:", repr(e))
    # Fallback: show the Japanese line rather than an empty box.
    return AmadeusPack(assistant_reply_JPS=pack.assistant_reply_JPS, assistant_reply_ENG=eng or (pack.assistant_reply_JPS or ""))


# --- Web-off honesty net -------------------------------------------------------
# When web access is OFF, the reply is supposed to rely on NO_WEB_BLOCK (the
# prompt instruction "be honest, you can't search"). A weak model sometimes
# ignores a buried instruction and claims it searched anyway. This net checks
# the FINAL text for a false search claim and, only then, swaps in an honest
# line. Zero cost on honest replies (plain substring scan, no model call).
_WEB_OFF_CLAIM_EN = [
    "searched the web", "searched online", "i searched", "i looked it up",
    "looked it up online", "looked it up on the web", "checked online",
    "i checked the web", "found it online", "i found it online",
    "ran a web search", "ran an online search", "did a web search",
    "from my search", "according to my search", "the search results",
]
_WEB_OFF_NEGATION_EN = [
    "can't search", "cannot search", "couldn't search", "can't look it up",
    "cannot look it up", "didn't search", "did not search", "haven't searched",
    "without searching", "can't access the web", "no web access",
]
_WEB_OFF_CLAIM_JA = [
    ("ウェブ", "検索した"), ("ウェブ", "調べた"),
    ("ネット", "検索した"), ("ネット", "調べた"),
    ("インターネット", "調べた"), ("オンライン", "調べた"), ("オンライン", "検索"),
]
_WEB_OFF_NEGATION_JA = ["できませんでした", "れなかった", "しなかった", "なかった"]


def _web_off_honesty_net(pack: "AmadeusPack") -> "AmadeusPack":
    """Web-OFF only: if the reply claims a web search actually happened (impossible
    while the tool is off), replace it with an honest line. Fires only on an
    explicit false claim, in either language field."""
    eng = (pack.assistant_reply_ENG or "").lower()
    jps = pack.assistant_reply_JPS or ""

    eng_false = any(c in eng for c in _WEB_OFF_CLAIM_EN) and not any(n in eng for n in _WEB_OFF_NEGATION_EN)
    jps_false = any(ctx in jps and v in jps for ctx, v in _WEB_OFF_CLAIM_JA) \
        and not any(n in jps for n in _WEB_OFF_NEGATION_JA)

    if not (eng_false or jps_false):
        return pack

    print("[Amadeus] Web is OFF but the reply claimed a search happened - swapped in the honest line.")
    return AmadeusPack(
        assistant_reply_JPS=(
            "今はウェブがオフだから、検索はできなかったの。"
            "オンラインで確認したとは言えないわね。"
        ),
        assistant_reply_ENG=(
            "Web access is off right now, so I didn't search - I can't claim I "
            "verified that online."
        ),
    )


def _finalize(pack: "AmadeusPack", llm) -> "AmadeusPack":
    """Apply every output guard in order on every reply path: keep the TTS field
    clean Japanese, then make sure the UI field is actually English."""
    return _ensure_english(_ensure_japanese(pack, llm), llm)


# --- Check-promise detection (non-agentic honesty net) -----------------------
# "Wait, let me check." is the sentence a tool-using model says right BEFORE
# the check it then performs. This app performs no checks after sending a
# reply (one user message in, one reply out), so a reply that stalls on such
# a promise is a half-action the user is left to chase with "continue"
# (live 2026-10-01: "do you remember X?" -> "Wait, let me check." and no
# follow-up ever came). Tail-anchored and length-capped so complete answers
# that merely mention "hold on" mid-sentence never trigger.
_CHECK_PROMISE_PATTERNS_EN = (
    "let me check", "let me look", "let me see", "let me think",
    "i'll check", "i will check", "i'll look", "i'm checking",
    "give me a second", "give me a moment", "give me a sec",
    "give me a minute", "hold on", "one moment", "one second",
    "just a moment", "just a second",
)
_CHECK_PROMISE_PATTERNS_JA = (
    "確認してみる", "調べてみる", "ちょっと待って", "少し待って",
)


def _is_check_promise(text: str) -> bool:
    """True when a reply is only a mid-action check promise (see above).

    "I checked. It was about 24 hours." is NOT a promise (the check is
    claimed done); "Hold on, actually I remember..." is NOT (the answer
    follows); a question is NOT (it is complete)."""
    t = _strip_thinking(text or "").strip()
    if not t or len(t) > 100 or "?" in t or "？" in t:
        return False
    tail = t.lower()[-40:]
    if any(p in tail for p in _CHECK_PROMISE_PATTERNS_EN):
        return True
    return any(p in t[-40:] for p in _CHECK_PROMISE_PATTERNS_JA)


def _salvage_plain_text(raw, llm) -> "AmadeusPack":

    """Last resort: turn whatever plain text the model actually produced into an
    AmadeusPack, so a flaky model/server still yields *an* answer instead of a hard
    error. Called only when the structured AmadeusPack tool call never came through
    but she did say something usable in prose.

    - If the text already contains Japanese, keep it as the spoken (TTS) line and add
      an English translation for the UI.
    - Otherwise treat it as the English display line and translate it to Japanese so
      her voice stays in Japanese.
    - If a translation pass fails or returns nothing, fall back to showing/voicing the
      original text rather than returning empty fields.

    Raises ValueError only when there is literally no text at all (the honest
    "nothing came back" case) - never fabricates a reply out of thin air.
    """
    text = _strip_thinking(raw or "").strip()
    if not text:
        raise ValueError("The model returned no usable reply (no AmadeusPack and no text).")

    if _has_japanese(text):
        # Keep the Japanese source and prepare the selected display text.
        jps = text
        eng = ""
        if _display_is_japanese():
            return AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=jps)
        try:
            eng = _repair_translation(llm, text, japanese=False)
        except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
            raise
        except Exception as e:
            print("[Amadeus] Salvage: English translation failed:", repr(e))
        return AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=eng or jps)

    # No Japanese - use the text for the UI and translate it to Japanese for the voice.
    eng = text
    jps = ""
    try:
        jps = _repair_translation(llm, text, japanese=True)
    except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
        raise
    except Exception as e:
        print("[Amadeus] Salvage: Japanese translation failed:", repr(e))
    return AmadeusPack(assistant_reply_JPS=jps or eng, assistant_reply_ENG=eng)


def _ensure_japanese_jps(jps: str, llm) -> str:
    """String twin of _ensure_japanese for the voice-first JA-only call.

    Cleans the TTS text the same way; if the result has no Japanese at all
    (call 1 can have pure English, and unlike the pack-based guard there is no
    English field to feed the translation pass), the raw text itself is the
    translation source: it becomes her line, in Japanese.
    """
    cleaned = _clean_tts_text(jps or "")
    if _speaks_japanese(cleaned):
        return cleaned
    if not _usable_source(cleaned):
        return cleaned
    repaired = _translate_to_japanese(llm, cleaned)
    if repaired:
        print("[Amadeus] Voice-first: JPS was not Japanese - repaired with a translation pass")
        return repaired
    return cleaned


def _translate_to_japanese(llm, text: str) -> str:
    """Her line written in English (or mostly English) -> the same line in her
    spoken Japanese, cleaned; "" when the pass fails or brings no Japanese."""
    try:
        jps = _clean_tts_text(_repair_translation(llm, text or "", japanese=True))
        return jps if _speaks_japanese(jps) else ""
    except (reply_jobs.Cancelled, TimeoutError, chatgpt_llm.ChatGPTError):
        raise
    except Exception as e:
        print("[Amadeus] Voice-first: Japanese repair failed:", repr(e))
        return ""


def _mostly_english(text: str) -> bool:
    """A line that is English prose with at most a few Japanese characters
    ("アイノちゃん. I understand, from now on ..."): cleaning would leave only
    scraps of it, so it is translated instead."""
    ja = len(re.findall(r"[぀-ヿ㐀-鿿]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    return latin >= 20 and ja < latin * 0.25


def _salvage_jps_plain_text(raw: str, llm) -> str:
    """JA-only twin of _salvage_plain_text: whatever plain text the model
    actually produced becomes the spoken Japanese line (cleaned; when it came
    out in English it is translated to Japanese so her voice stays in Japanese -
    this step has no English field to keep it in).

    Raises ValueError only when there is literally no text at all - the same
    honest "nothing came back" case the pack-based salvage treats as an error.
    """
    text = _strip_thinking(raw or "").strip()
    if not text:
        raise ValueError("The model returned no usable reply (no AmadeusReply and no text).")
    if _has_japanese(text):
        # She already spoke Japanese - use it as the TTS line.
        return _ensure_japanese_jps(text, llm)
    try:
        jps = _clean_tts_text(_repair_translation(llm, text, japanese=True))
        if _has_japanese_script(jps):
            return jps
    except reply_jobs.Cancelled:
        raise
    except Exception as e:
        print("[Amadeus] Voice-first salvage: Japanese translation failed:", repr(e))
    # Translation failed or returned nothing: voice the original text rather
    # than going silent (same fallback the pack-based salvage uses).
    return text


# --- Rate-limit patience -------------------------------------------------------
# Free cloud tiers (Gemini free, OpenRouter free, ...) throttle bursts with
# HTTP 429. The web loop makes several sequential calls per message, so a burst
# of testing can 429 mid-turn. Instead of falling through to a degraded answer,
# wait out the throttle window ONCE and retry. This code is DORMANT on local
# servers and high-limit tiers - they don't return 429, so normal replies are
# untouched. _RATE_LIMIT_STATE caps the waiting: once we have waited for a 429
# within the last _RATE_LIMIT_REWAIT_AFTER seconds, further 429s raise at once
# (the window has not reset, or the daily quota is gone - waiting again would
# only pile on delay; the honesty net in the web loop then takes over).
_RATE_LIMIT_STATE = {"last_wait": 0.0}
_RATE_LIMIT_REWAIT_AFTER = 70.0
_RATE_LIMIT_DEFAULT_WAIT = 45.0
_RATE_LIMIT_MIN_WAIT = 5.0
_RATE_LIMIT_MAX_WAIT = 60.0


def _is_rate_limited(exc) -> bool:
    """True when the API refused the call because of rate/quota limits (429)."""
    status = getattr(exc, "status_code", None)
    if status is None:
        code = getattr(exc, "code", None)
        status = code if isinstance(code, int) else None
    if status == 429:
        return True
    text = str(exc).lower()
    return ("429" in text or "rate limit" in text or "too many requests" in text
            or "resource_exhausted" in text or "resource exhausted" in text
            or "quota" in text)


def _rate_limit_wait_seconds(exc) -> float:
    """How long to wait before retrying a 429. Honours the provider's
    Retry-After hint when present; otherwise a bounded default."""
    try:
        headers = getattr(getattr(exc, "response", None), "headers", None)
        if headers is not None:
            hint = headers.get("retry-after")
            if hint:
                return max(_RATE_LIMIT_MIN_WAIT, min(float(hint), _RATE_LIMIT_MAX_WAIT))
    except (TypeError, ValueError, AttributeError):
        pass
    return _RATE_LIMIT_DEFAULT_WAIT


def _is_daily_quota_exhausted(exc) -> bool:
    """True when the 429 is a DAILY quota exhaustion (e.g. the Gemini free
    tier's "PerDayPerProjectPerModel" quota, or explicit "daily quota/limit"
    wording). Such a quota only resets with the daily reset, so waiting is
    provably futile - raise at once and let the honesty net serve the honest
    line. Short throttles (RPM/TPM bursts) are NOT daily quotas and keep the
    full wait-and-retry. One rule for the whole app: cloud_retry's."""
    return cloud_retry.is_daily_quota(exc)

def _forced_tool_choice_rejected(exc) -> bool:
    """True when a server refused a forced tool choice (tool_choice="required").

    NInfer (and possibly other servers) accept tool *definitions* but refuse to
    guarantee a call, answering HTTP 400 with a message like:
        tool_choice='required' requires at least one tool call, which NInfer cannot guarantee
    The exception type name varies by openai/langchain-openai version
    (BadRequestError, OpenAIInvalidRequestError, ...), so detect on status + text
    instead. Only a genuine 400 about tool forcing matches; a real 400 about e.g.
    a malformed schema still raises normally so the user can fix the config.
    """
    status = getattr(exc, "status_code", None)
    if status is None:
        code = getattr(exc, "code", None)
        status = code if isinstance(code, int) else None
    if status != 400:
        return False
    text = str(exc).lower()
    # Match the FORCED-tool-choice refusal specifically. Do NOT key on
    # "invalid_request_error" - that is the generic OpenAI 400 type present in
    # EVERY 400 (incl. unrelated llama.cpp errors like context overflow or a
    # malformed model tool-call), and matching it would silently auto-retry real
    # errors instead of surfacing them.
    return ("tool_choice" in text or "tool choice" in text
            or "cannot guarantee" in text)


# --- TUNABLES: a server that won't force her reply form while she thinks -----
# NInfer answers HTTP 400 "a forced tool_choice cannot be combined with
# reasoning that the request enables" when Settings -> Reasoning is above Off
# (checked live on Gemma 4 31B, 2026-12-03). Thinking OFF, the forced form
# works. What to do then:
#   "thinking_first": ask once more with thinking on and the form not forced
#       (she often still uses it); only when she answers in plain text, ask
#       again with the form forced and thinking off - her own words in the
#       form, instead of a plain-text salvage + translation.
#   "form_first": go straight to the forced form with thinking off (one call,
#       no thinking on such servers).
FORCED_FORM_WITH_REASONING = "thinking_first"


def _forced_refused_for_reasoning(exc) -> bool:
    """The forced-tool refusal names reasoning/thinking as the reason."""
    if not _forced_tool_choice_rejected(exc):
        return False
    text = str(exc).lower()
    return "reasoning" in text or "thinking" in text


def _without_thinking(bound_llm):
    """The same binding with the local thinking switch off and its budget
    dropped, or None when the request has no local thinking switch on (cloud
    reasoning fields are left to their own fallbacks)."""
    core, bound = context_window._binding(bound_llm)
    extra = {**(getattr(core, "extra_body", None) or {}),
             **(bound.get("extra_body") or {})}
    switch = extra.get("chat_template_kwargs")
    if not isinstance(switch, dict) or switch.get("enable_thinking") is not True:
        return None
    extra["chat_template_kwargs"] = {**switch, "enable_thinking": False}
    for field in (*local_reasoning.BUDGET_FIELDS, "reasoning_effort"):
        extra.pop(field, None)
    return bound_llm.bind(extra_body=extra)


def _forced_without_reasoning(bound_llm, convo):
    """After a "no forced form while thinking" refusal (see the TUNABLES
    above): a reply in her form whenever the server can give one."""
    no_think = _without_thinking(bound_llm)
    if FORCED_FORM_WITH_REASONING == "form_first" and no_think is not None:
        print("[Amadeus] Server won't force her reply form while thinking; "
              "asking with the form forced and thinking off.")
        return _invoke_prompt(no_think, convo)
    print("[Amadeus] Server won't force her reply form while thinking; "
          "asking with thinking on and the form not forced.")
    point = thoughts.mark()
    reply = _invoke_prompt(bound_llm.bind(tool_choice="auto"), convo)
    if getattr(reply, "tool_calls", None) or no_think is None:
        return reply
    print("[Amadeus] She answered in plain text; asking again with the form "
          "forced and thinking off.")
    plain_point = thoughts.mark()
    try:
        forced = _invoke_prompt(no_think, convo)
    except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        print("[Amadeus] The thinking-off retry failed; keeping her plain text:",
              type(exc).__name__)
        thoughts.rollback(plain_point)
        return reply
    if getattr(forced, "tool_calls", None):
        thoughts.cut(point, plain_point)   # the plain-text answer was not used
        return forced
    thoughts.rollback(plain_point)      # the forced retry was not used
    return reply


def _reasoning_level(kind):
    """Settings -> Reasoning level for "replies" / "translations"; None when
    the llm module is a test stand-in without the helper (old behaviour)."""
    fn = getattr(_llm_module, "reasoning_for", None)
    try:
        return fn(kind) if fn else None
    except Exception:
        return None


# --- Her thoughts for her other messages (thoughts.py, 2026-12-17) -------------
# Greetings, touch and attachment reactions, her hold-on line and the
# translations of her lines keep their thoughts the way her main reply does:
# collected in the thread where their model calls run, saved with their row.

def _thoughts_begin():
    """Start collecting one of her messages in this thread. Returns a token
    for _thoughts_take / _thoughts_end. Inside another message's collection
    (not expected: each runs in its own request or worker thread) that one is
    left alone and this message's thoughts are cut out of it again."""
    if thoughts.active():
        return thoughts.mark()
    thoughts.begin()
    return None


def _thoughts_take(token):
    """(her thoughts, the translation's) for the message; ends the collection."""
    if token is not None:
        thoughts.rollback(token)
        return None, None
    return thoughts.take_all()


def _thoughts_end(token):
    """The message failed: forget what was collected for it."""
    if token is not None:
        thoughts.rollback(token)
    else:
        thoughts.end()


def _save_thoughts(message_id, own, translation, *, job, reasoning, fixed=None):
    """Save both parts with her row (one log line each; see thoughts.save_for).
    The translation part is logged only when one came back: many of her lines
    have no separate translation call at all."""
    # A fixed line (thoughts.fixed_line) is not the model's: no "replied
    # instantly" line and no "none received" log for it.
    fixed = thoughts.shown_line_fixed() if fixed is None else fixed
    thoughts.save_for(message_id, own, job=job, reasoning=None if own is None and fixed else reasoning)
    if translation:
        thoughts.save_for(message_id, translation, job=job, part="translation",
                          reasoning=_reasoning_level("translations"))


def _start_line_thought(context, pack, message_id, conversation_id) -> None:
    """Her passing thought behind a line that is no reply (greeting, touch or
    attachment reaction). None behind a line the app wrote itself."""
    if thoughts.shown_line_fixed() or getattr(pack, "_static_line", False):
        return
    inner_thoughts.start(context, (pack.assistant_reply_JPS or "").strip() or pack.assistant_reply_ENG,
                         message_id, conversation_id)


def _message_thoughts(job, reasoning=None):
    """For a function that writes and stores one line of hers and returns
    (pack, message_id, ...): its thoughts are collected while it runs and
    saved with that row. `reasoning` is the level it runs with (default: the
    Reasoning setting for her replies)."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(*args, **kwargs):
            token = _thoughts_begin()
            try:
                result = fn(*args, **kwargs)
            except BaseException:
                _thoughts_end(token)
                raise
            own, translation = _thoughts_take(token)
            message_id = result[1] if isinstance(result, tuple) and len(result) > 1 else None
            # Inside another message's collection (token): its thoughts stay
            # with that message, so this row gets nothing, not even NONE_REPORTED.
            if message_id is not None and token is None:
                _save_thoughts(message_id, own, translation, job=job,
                               reasoning=reasoning if reasoning is not None
                               else _reasoning_level("replies"))
            return result
        return run
    return wrap


def _reply_llm(**options):
    """Her replies' client (replies, greetings, the web-search decision)."""
    reply_jobs.check_cancelled()
    level = _reasoning_level("replies")
    if level:
        options["reasoning"] = level
    return get_llm(API_KEY, LLM_Model, **options)


def reply_timeout():
    return _llm_module.reply_timeout(_reasoning_level("replies"))


def _helper_llm(job: str, *, reasoning: str = "off", need_vision: bool = False,
                single_call_timeout=None):
    """Return the configured Helper Model client for `job`, or the main client
    when Helper mode is 'same' (preserving direct get_llm patching in tests)."""
    if helper_llm.effective_mode() == "same":
        if single_call_timeout is not None:
            return get_llm(API_KEY, LLM_Model, reasoning=reasoning,
                           single_call_timeout=single_call_timeout)
        return get_llm(API_KEY, LLM_Model, reasoning=reasoning) if reasoning and reasoning != "off" else get_llm(API_KEY, LLM_Model)
    return helper_llm.client_for_job(
        job,
        api_key=API_KEY,
        main_model=LLM_Model,
        reasoning=reasoning,
        need_vision=need_vision,
        single_call_timeout=single_call_timeout,
    )


def _translation_llm(job: str = "translation", *, need_vision: bool = False):
    """The display line / Japanese rewrites / helper calls: the Translations level."""
    reply_jobs.check_cancelled()
    level = _reasoning_level("translations")
    return _helper_llm(job, reasoning=level or "off", need_vision=need_vision)


def _is_local(client) -> bool:
    """True for her built-in model / the user's own local server (looked up at
    call time - several tests stand in a fake `llm` module)."""
    fn = getattr(_llm_module, "is_local_server", None)
    try:
        return bool(fn and fn(client))
    except Exception:
        return False


def _invoke_reply_model(client, messages, *, single_request=None, abort_check=None):
    """Invoke with the job's timing and close cancellable requests in place."""
    reply_jobs.check_cancelled()
    job = reply_jobs.active_job()
    interrupt = bool(job and job.interrupt_model)
    core, options = context_window._binding(client)
    cl = globals().get("call_log")

    def send_reply():
        stream = getattr(core, "astream_single", None) if abort_check and _is_local(core) else None
        if stream is not None:
            limit = (single_request if single_request is not None
                     else options.get("timeout", getattr(core, "request_timeout", None)))
            # Settings > Test clients carry an httpx.Timeout (short connect wait):
            # keep it, with its total capped by the job's remaining time.
            total = limit if isinstance(limit, (float, int)) else getattr(limit, "read", None)
            timeout = reply_jobs.remaining(total if isinstance(total, (float, int)) else reply_timeout())
            request_timeout = timeout
            connect = getattr(limit, "connect", None)
            if not isinstance(limit, (float, int)) and isinstance(connect, (float, int)):
                request_timeout = type(limit)(timeout, connect=min(connect, timeout))
            return reply_jobs.run_model_request(
                lambda: stream(messages, **{**options, "timeout": request_timeout,
                                            "abort_check": abort_check}),
                timeout, interrupt=interrupt,
            )
        if single_request is not None or interrupt:
            limit = single_request if single_request is not None else getattr(core, "request_timeout", None)
            timeout = reply_jobs.remaining(limit if isinstance(limit, (float, int)) else reply_timeout())
            send = getattr(core, "ainvoke_single", None) or core.ainvoke
            return reply_jobs.run_model_request(
                lambda: send(messages, **{**options, "timeout": timeout}), timeout, interrupt=interrupt,
            )
        if job is not None and _is_local(core):
            limit = options.get("timeout", getattr(core, "request_timeout", None))
            timeout = reply_jobs.remaining(limit if isinstance(limit, (float, int)) else reply_timeout())
            return client.invoke(messages, timeout=timeout)
        return client.invoke(messages)

    try:
        if cl is not None and cl.current_job() == "other":
            with cl.tag("reply"):
                return send_reply()
        return send_reply()
    except (reply_jobs.Cancelled, TimeoutError):
        raise
    except Exception as exc:
        if reply_errors.is_timeout(exc):
            raise TimeoutError("The model server took too long to respond") from exc
        raise
    finally:
        reply_jobs.check_cancelled()


def _invoke_prompt(client, messages, *, base_client=None, schema=None, deadline=None, refresh=None,
                   abort_check=None):
    reply_jobs.remaining()
    owner = context_window.prompt_owner(messages)
    # Her main reply (thoughts.py): only these calls count - the same rule
    # _invoke_reply_model uses to tag a call "reply" - and only between
    # thoughts.begin() and take()/end() in this thread.
    her_reply = thoughts.is_message_call()   # one of her messages (thoughts.py)
    if owner is None:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("Reply expired")
        started = time.monotonic()
        with thoughts.reply_call(her_reply) as call:
            reply = _invoke_reply_model(client, context_window.provider_messages(messages),
                                        abort_check=abort_check)
        thoughts.add(call, reply, time.monotonic() - started)
        reply_jobs.remaining()
        return reply
    core, options = context_window.client_options(client, base_client=base_client)
    if schema:
        options["tools"] = schema
    limits_for = getattr(_llm_module, "context_limits", None)
    # A local server says its size quickly, and without it the first message
    # after a start could be planned far too long. The request needs it anyway.
    limits = (limits_for(core, options, wait=_is_local(core)) if limits_for
              else context_window.UNKNOWN_LIMITS)
    builtin = getattr(core, "_amadeus_builtin", False)
    if builtin:
        configured, default = builtin_llm.total_budget_info()
    else:
        configured = store.load_context_budget()
        default = context_window.automatic_cap(limits, local=_is_local(core))
    allowance = context_window.reply_allowance(core, options)
    choose_cap = getattr(_llm_module, "usable_prompt_cap", lambda value, default, *_: value or default)
    cap = choose_cap(configured, default, limits, allowance)
    ceiling = context_window.input_ceiling(limits, cap, allowance)
    encoding = context_window.encoding_for(core)
    # The high estimate must not stop a message her server may well hold: the
    # server decides. A cap the user typed is kept.
    guessed = not builtin and _is_local(core) and context_window.counts_are_a_guess(limits, encoding)
    may_stretch = guessed and (configured is None or cap != configured)
    normal = ceiling, context_window.GUESS_STRETCH_ROOM if may_stretch else 0
    chat_room = normal[1]
    schema = options.get("tools") or options.get("response_format")
    while True:
        awareness = next((m["_window_awareness"] for m in messages
                          if "_window_awareness" in m), None)
        recorded = {}
        try:
            history = context_window.plan_history(
                _with_renderers(messages, _recorder(recorded)) if awareness else messages,
                owner, ceiling, schema=schema, encoding=encoding, builtin=builtin,
                **({"chat_room": chat_room} if chat_room else {}))
        except context_window.PromptTooLarge as exc:
            more = context_window.stretched_ceiling(ceiling, exc.needed) if may_stretch else 0
            if not (more or chat_room):
                raise
            ceiling, chat_room = more or ceiling, 0
            continue
        if awareness:
            history = _plan_with_awareness(history, messages, owner, ceiling, schema, encoding,
                                           builtin, awareness, recorded)
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("Reply expired")
        updated = refresh() if refresh else None
        if updated is None:
            break
        messages = updated
        ceiling, chat_room = normal
    reply_jobs.remaining()
    wire = history.messages
    if not builtin and prompt_reuse.needs_append_only(
            str(getattr(core, "openai_api_base", None) or ""), getattr(core, "model_name", None)):
        schema_cost = (context_window.count_text(json.dumps(schema, ensure_ascii=False), encoding)
                       + context_window.MESSAGE_FRAMING if schema else 0)
        wire = prompt_reuse.apply(history.conversation_id, wire, ceiling=ceiling - schema_cost, encoding=encoding)
    reports_before = context_window.reply_reports_mark()
    started = time.monotonic()
    try:
        with thoughts.reply_call(her_reply) as call:
            reply = _invoke_reply_model(client, wire, abort_check=abort_check)
    except Exception as exc:
        if context_window.learns_from_replies(encoding):
            context_window.reset_on_context_error(core, exc)
        size = context_window.size_in_rejection(exc) if guessed else None
        if size is not None:
            raise context_window.PromptTooLarge(size=size) from exc
        raise
    owner.last_model_elapsed_s = time.monotonic() - started
    thoughts.add(call, reply, owner.last_model_elapsed_s)
    if context_window.learns_from_replies(encoding):
        context_window.learn_from_reports(core, wire, options.get("tools") or options.get("response_format"),
                                          reports_before)
    reply_jobs.remaining()
    owner.last_history = history
    owner.last_wire = wire
    owner.last_results = tuple(m for m in messages if m.get("_window_result"))
    return reply


def _with_prompt_ids(pack, messages, awareness=None):
    owner = context_window.prompt_owner(messages)
    if owner is not None and owner.last_history is not None:
        pack._verbatim_message_ids = owner.last_history.verbatim_message_ids
        planned = owner.last_history.messages
        wire = getattr(owner, "last_wire", None) or planned
    else:
        planned = wire = messages
    _mark_awareness_delivery(pack, messages, planned, wire, awareness, owner)
    return pack


def _prompt_result(owner):
    if owner is not None:
        return owner.last_history, getattr(owner, "last_wire", None), getattr(owner, "last_model_elapsed_s", None), getattr(owner, "last_results", ())
    return None


def _restore_prompt_result(owner, result):
    if owner is not None:
        owner.last_history, owner.last_wire, owner.last_model_elapsed_s, owner.last_results = result or (None, None, None, ())


@self_awareness.fail_soft()
def _mark_awareness_delivery(pack, messages, planned, wire, awareness, owner):
    pack._model_elapsed_s = getattr(owner, "last_model_elapsed_s", None)
    if awareness is None:
        slot = next((m["_window_awareness"] for m in messages if "_window_awareness" in m), None)
        awareness = slot[1].note if slot else None
    if awareness and awareness.token and not getattr(pack, "_static_line", False) and all(
            _prompt_has(prompt, awareness.delivered_text) for prompt in (planned, wire)):
        pack._awareness_token = awareness.token


def _prompt_has(prompt, text):
    """Whether a sent prompt carries `text` (in a system note or, on an order A
    server, at the end of the newest user message)."""
    for message in prompt:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and text in content:
            return True
        if isinstance(content, list) and any(
                isinstance(part, dict) and isinstance(part.get("text"), str) and text in part["text"]
                for part in content):
            return True
    return False


_PLAIN_LABEL = re.compile(r"^\s*(?:JA|JP|Japanese|日本語|Amadeus|アマデウス)\s*[:：]\s*", re.I)
_REPEAT_RETRY_NOTE = (
    "(Internal note: your last line repeated what you already said. Answer in new words.)"
)

# --- TUNABLES: local plain reply stream ---
_PLAIN_STREAM_MIN_CHARS = 80
_PLAIN_STREAM_CHECK_INTERVAL = 20
_PLAIN_STREAM_RETRY_PAUSE_S = 0.2
# While she is still writing, a span must come back this many times before the
# reply counts as a loop: a real line may name a thing three times, a loop keeps
# going (a 4-character "……。" loop reaches it within ~20 characters).
_PLAIN_STREAM_MIN_HITS = 5
# A touch line that ran into a loop (tester 2026-12-04, built-in model:
# "ふふ……。ちょっと、そんなところを……。" then "……。" forever) keeps the part
# before the loop when it has at least this many letters - not only dots.
_LOOP_SALVAGE_MIN_LETTERS = 4
# Her line repeats one of her replies in the prompt when they share one stretch
# of this many letters (dots, spaces and marks left out). Live run 6 (built-in
# 12B): a ~100-letter paragraph came back in 6/41 replies, several replies
# apart; 50 caught all 6 and 1 of 1,500 replies of a long real chat.
_REPEAT_SPAN_MIN_LETTERS = 50
_REPEAT_LOOKBACK = 10            # her newest replies in the prompt compared
# Nothing worth keeping: the second try gets this line at the end of the prompt.
_LOOP_RETRY_NOTE = (
    "(Internal note: say it in a few real words - do not trail off into repeated dots.)"
)
# Her built-in model, her own line only (not translations, summaries or other
# helper calls): llama-server's DRY sampler - it lowers only a token that would
# extend a stretch already seen, so particles and names stay natural, while a
# "……。……。" run fades (live run 4: 9/55 replies lost to dots). "\n" is left
# out of the sequence breakers so a run does not restart on every new line.
# min_p trims the rare noise tokens of the small quantized model. Values the
# user set in Settings -> Sampling win over these.
_BUILTIN_REPLY_SAMPLING = {
    "dry_multiplier": 0.6,
    "dry_base": 1.75,
    "dry_allowed_length": 3,
    "dry_penalty_last_n": 1024,
    "dry_sequence_breakers": ["\"", "*"],
    "min_p": 0.02,
}


class NoModelReply(ValueError):
    """The model returned no dialogue, including when it blocked the request."""


class _EarlyPlainReplyStop(ValueError):
    """The stream was closed before the model finished writing. `loop_text` is
    what she had written when a repetition loop stopped it ("" otherwise)."""

    def __init__(self, message, loop_text=""):
        super().__init__(message)
        self.loop_text = loop_text


class _RepeatedPlainReply(ValueError):
    """The line was otherwise usable but repeated one of her replies. `text`
    is the line: a second repeat is kept rather than failing the reply."""

    def __init__(self, message, text=""):
        super().__init__(message)
        self.text = text


class _DotOnlyPlainReply(ValueError):
    """The line had no real words - only dots, punctuation or gasps (live run
    4, built-in model: "… … …"). Never saved; the retry asks for real words."""


def _plain_stream_check():
    next_check = _PLAIN_STREAM_MIN_CHARS

    def check(text):
        nonlocal next_check
        why = ""
        loop_text = ""
        if _TOOL_CALL_TEXT.search(text):
            why = "tool-call text in the reply"
        elif len(text) >= next_check:
            next_check = len(text) + _PLAIN_STREAM_CHECK_INTERVAL
            if _repetition_cut(text, min_hits=_PLAIN_STREAM_MIN_HITS) is not None:
                why = "repetition loop in the reply"
                loop_text = text
        if why:
            raise _EarlyPlainReplyStop(f"plain reply unusable ({why}): {text[:80]!r}",
                                       loop_text=loop_text)

    return check


def _letter_count(text: str) -> int:
    """Kana and kanji in `text`, without the small kana (っ, ょ ...) and the
    long-vowel mark - so a line of dots and gasps counts as nothing."""
    small = set("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮー")
    return sum(1 for ch in (text or "")
               if ch not in small and (0x3041 <= ord(ch) <= 0x3096 or 0x30A1 <= ord(ch) <= 0x30FA
                                       or 0x3400 <= ord(ch) <= 0x4DBF or 0x4E00 <= ord(ch) <= 0x9FFF))


def _loop_salvage(text: str) -> str:
    """The clean start of a plain line that ran into a repetition loop: the
    text before the loop, without the lines that hold no letters (only dots).
    "" when what is left is too short or is not her Japanese."""
    t = _PLAIN_LABEL.sub("", _strip_thinking(text or "").strip()).strip()
    cut = _repetition_cut(t, min_hits=_PLAIN_STREAM_MIN_HITS)
    head = t if cut is None else t[:cut]
    kept = "\n".join(line.strip() for line in head.splitlines() if _letter_count(line))
    if _letter_count(kept) < _LOOP_SALVAGE_MIN_LETTERS:
        return ""
    if not _speaks_japanese(_clean_tts_text(kept)):
        return ""
    return kept


def _plain_jps(client, messages, *, deadline=None, refresh=None, initial_reply=None,
               strict=False) -> str:
    """One plain-text call for her Japanese line. Returns the cleaned line, or
    raises ValueError(reason) when it is unusable (empty, cut off at the output
    cap, no Japanese, markup/tool-call text, a long loop)."""
    reply = initial_reply
    if reply is None:
        reply = _invoke_prompt(_with_reply_sampling(client), messages, deadline=deadline,
                               refresh=refresh, abort_check=_plain_stream_check())
    owner = context_window.prompt_owner(messages)
    if owner is not None:
        messages = owner.last_history.messages
    raw = reply.content if isinstance(reply.content, str) else str(reply.content or "")
    text = _PLAIN_LABEL.sub("", _strip_thinking(raw).strip()).strip()
    if len(text) >= 2 and text[0] in "「\"'" and text[-1] in "」\"'":
        text = text[1:-1].strip()
    meta = getattr(reply, "response_metadata", None) or {}
    why = _degenerate_field(text)
    if (getattr(reply, "tool_calls", None) or meta.get("unexpected_tool_call")
            or meta.get("finish_reason") in ("tool_calls", "function_call")):
        why = "unexpected tool call"
    if str(meta.get("finish_reason") or "").lower() in ("content_filter", "safety", "prohibited_content"):
        raise NoModelReply("plain reply was blocked")
    if text and not why and not dot_lines.has_words(text):
        raise _DotOnlyPlainReply(f"plain reply unusable (no words, only dots): {text[:80]!r}")
    # Asked to "answer in English only", a small model may agree and write
    # English (2026-10-24, twice in a row -> the honest line). Her words are
    # kept: translated into her Japanese line (the display line shows anyway).
    if (not strict and text and not why and meta.get("finish_reason") != "length"
            and (not _speaks_japanese(text) or _mostly_english(text))):
        repaired = _translate_to_japanese(_translation_llm(), text)
        if repaired:
            print("[Amadeus] Plain reply was English - translated into her Japanese line")
            return repaired
    if strict and meta.get("finish_reason") == "length":
        raise NoModelReply("connection test reached the output limit")
    if not text:
        if not why:
            raise NoModelReply("plain reply was empty")
    elif meta.get("finish_reason") == "length":
        why = why or "cut off at the output limit"
    elif not _has_japanese_script(text) or (strict and not _speaks_japanese(_clean_tts_text(text))):
        why = why or "no Japanese"
    elif not why and _repeats_last_line(text, messages):
        raise _RepeatedPlainReply(f"plain reply unusable (repeated an earlier line of hers): {text[:80]!r}",
                                  text=text)
    if why:
        raise ValueError(f"plain reply unusable ({why}): {text[:80]!r}")
    return text


def _with_reply_sampling(client):
    """Her line on her built-in model: the client with _BUILTIN_REPLY_SAMPLING
    added to this request (its own request fields, e.g. thinking off, kept).
    Any other server: the client unchanged."""
    try:
        core, bound = context_window._binding(client)
    except Exception:
        return client
    if getattr(core, "_amadeus_builtin", False) is not True or not hasattr(client, "bind"):
        return client
    extra = {**_BUILTIN_REPLY_SAMPLING, **(getattr(core, "extra_body", None) or {}),
             **(bound.get("extra_body") or {})}
    return client.bind(extra_body=extra)


def _letters_only(text: str) -> str:
    return "".join(ch for ch in (text or "") if ch.isalnum())


def _repeats_last_line(text: str, messages) -> bool:
    """Her new line is (almost) word for word her previous one - a small
    model did this once in 186 test replies (2026-10-24) - or shares a long
    stretch with one of her newest replies in the prompt (live run 6: the
    same paragraph several replies apart). Worth one retry."""
    mine = [m.get("content") for m in (messages or []) if m.get("role") == "assistant"
            and isinstance(m.get("content"), str)][-_REPEAT_LOOKBACK:]
    prev = mine[-1] if mine else ""
    if (len(text) >= 20 and prev
            and difflib.SequenceMatcher(None, prev.strip(), text.strip()).ratio() > 0.9):
        return True
    new = _letters_only(text)
    if len(new) < _REPEAT_SPAN_MIN_LETTERS:
        return False
    for old in mine:
        old = _letters_only(old)
        if len(old) < _REPEAT_SPAN_MIN_LETTERS:
            continue
        match = difflib.SequenceMatcher(None, new, old, autojunk=False).find_longest_match(
            0, len(new), 0, len(old))
        if match.size >= _REPEAT_SPAN_MIN_LETTERS:
            return True
    return False


def _with_repeat_retry_note(messages, note=_REPEAT_RETRY_NOTE):
    """The prompt with a retry note: inside the RIGHT NOW note when the prompt
    ends with one (order B - never a stray user message after it), else at
    the end of the newest user message."""
    last = messages[-1] if messages else {}
    content = last.get("content")
    if (last.get("role") == "system" and isinstance(content, str)
            and content.startswith(_RIGHT_NOW_LABEL)):
        return [*messages[:-1], {**last, "content": content + "\n\n" + note}]
    if last.get("role") == "user":
        content = last.get("content")
        if isinstance(content, str):
            return [*messages[:-1], {**last, "content": content + "\n\n" + note}]
        if isinstance(content, list):
            parts = [*content, {"type": "text", "text": note}]
            return [*messages[:-1], {**last, "content": parts}]
    return [*messages, {"role": "user", "content": note}]


def _plain_reply(client, messages, label, *, deadline=None, refresh=None, initial_reply=None,
                 raise_unusable=False, strict=False, on_attempt=None, loop_rescue=False):
    """_plain_jps with one retry. Strict callers raise on an unusable result.
    Other callers get None after two unusable lines and supply their own fallback.
    A line that ran into a repetition loop, or had only dots, is retried with
    a note asking for real words (_LOOP_RETRY_NOTE). `loop_rescue` (touches):
    such a line first keeps its clean start when it has real words."""
    retry_note = None

    def refresh_prompt():
        nonlocal messages
        updated = refresh()
        if updated is not None:
            messages = updated
            return _with_repeat_retry_note(updated, retry_note) if retry_note else updated
        return None

    for attempt in (1, 2):
        point = thoughts.mark()   # an unusable attempt's thoughts are dropped
        try:
            if on_attempt is not None:
                reply_jobs.remaining()
                on_attempt(attempt)
            prompt = _with_repeat_retry_note(messages, retry_note) if retry_note else messages
            return _plain_jps(client, prompt, deadline=deadline,
                              refresh=refresh_prompt if refresh else None,
                              initial_reply=initial_reply if attempt == 1 else None,
                              strict=strict)
        except (reply_jobs.Cancelled, TimeoutError, context_window.PromptTooLarge):
            raise
        except ValueError as exc:
            if isinstance(exc, getattr(_llm_module, "LocalModelMismatch", ())):
                raise  # the server lacks the chosen model: asking again cannot help
            print(f"[Amadeus] {label}: plain reply attempt {attempt} unusable - {exc}")
            looped = ((isinstance(exc, _EarlyPlainReplyStop) and bool(exc.loop_text))
                      or isinstance(exc, _DotOnlyPlainReply))
            if loop_rescue and isinstance(exc, _EarlyPlainReplyStop) and exc.loop_text:
                kept = _loop_salvage(exc.loop_text)
                if kept:
                    print(f"[Amadeus] {label}: kept the part before the repetition loop")
                    return kept
            if attempt == 2 and isinstance(exc, _RepeatedPlainReply) and exc.text:
                print(f"[Amadeus] {label}: kept the second line although it repeats an earlier one")
                return exc.text
            thoughts.rollback(point)
            if raise_unusable and attempt == 2:
                raise
            retry_note = (_REPEAT_RETRY_NOTE if isinstance(exc, _RepeatedPlainReply)
                          else _LOOP_RETRY_NOTE if looped else None)
            if attempt == 1 and isinstance(exc, _EarlyPlainReplyStop):
                time.sleep(reply_jobs.remaining(_PLAIN_STREAM_RETRY_PAUSE_S))
        except Exception as exc:
            if reply_errors.is_timeout(exc):
                raise
            print(f"[Amadeus] {label}: plain reply attempt {attempt} failed: {exc!r}")
            thoughts.rollback(point)
            if attempt == 2:
                raise
    return None


def _plain_display_pack(jps, context_lines, *, keep_japanese=False):
    """Translate a usable local reply within the same job as the spoken line."""
    reply_jobs.check_cancelled()
    japanese = _clean_tts_text(jps)
    if not _speaks_japanese(japanese):
        raise ValueError("No usable Japanese dialogue")
    if _display_is_japanese():
        return AmadeusPack(assistant_reply_JPS=japanese, assistant_reply_ENG=japanese)
    reply_jobs.report("writing_english")
    point = thoughts.mark()   # a rejected translation's reasoning is not kept
    try:
        display = _translate_in_time(japanese, context_lines)
        reply_jobs.remaining()
        if not _display_line_ok(display, japanese) or _degenerate_field(display):
            raise ValueError("No usable translation")
        return AmadeusPack(assistant_reply_JPS=japanese, assistant_reply_ENG=display)
    except reply_jobs.Cancelled:
        raise
    except TimeoutError:
        thoughts.rollback(point)
        if not keep_japanese:
            raise
        print("[Amadeus] Touch translation timed out")
    except Exception as exc:
        thoughts.rollback(point)
        print("[Amadeus] Display translation failed:", type(exc).__name__)
        if not keep_japanese:
            # Her line is finished: show it ("Translate again") rather than lose it.
            return AmadeusPack(assistant_reply_JPS=japanese, assistant_reply_ENG=japanese)
    return AmadeusPack(assistant_reply_JPS=japanese, assistant_reply_ENG="")


def _plain_web_pack(client, messages, *, initial_reply=None):
    japanese = _plain_reply(client, messages, "Web reply", initial_reply=initial_reply,
                            raise_unusable=True)
    context = context_window.prompt_owner(messages)
    return _plain_display_pack(japanese, _voice_first_context_lines(
        context if context is not None else messages))


def _two_step_pack(client, messages, message_context, label) -> "AmadeusPack":
    """Local models, a full reply with both lines (regenerate, greetings): her
    Japanese line as plain text, then the English line by the translation call
    (Settings -> Reasoning -> Translations). The English falls back to her
    Japanese line (the guards then try their own translation pass)."""
    jps = _plain_reply(client, messages, label)
    if jps is None:
        return _honest_plain_failure_pack("no usable text")
    en = ""
    try:
        reply_jobs.report("writing_english")
        en = _translate_in_time(jps, _voice_first_context_lines(message_context))
    except (reply_jobs.Cancelled, reply_jobs.Deadline):
        raise
    except Exception as exc:
        print(f"[Amadeus] {label}: English line failed: {exc!r}")
    return AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=en or jps)


def _structured(client, schema, messages):
    """Her reply in the structured format `schema` (AmadeusPack / AmadeusReply).
    Local servers (her built-in model, the user's own llama-server) get
    tool_choice "required": llama-server rejects the named-function form that
    with_structured_output sends ("Wrong type supplied for parameter
    'tool_choice'") and falls back to "auto", so the first answer came back
    empty and EVERY reply was written twice (Run 1, 2026-10-19). Cloud
    services keep with_structured_output unchanged. Returns a `schema`
    instance, or None when no usable call came back (the callers' existing
    "came back empty" ladder handles it)."""
    # Looked up at call time: several tests stand in a small fake `llm`
    # module without this helper (then: the cloud path, i.e. unchanged).
    is_local = getattr(_llm_module, "is_local_server", None)
    if schema is AmadeusPack:
        schema = reply_lang.pack_schema(AmadeusPack)
    if not (is_local and is_local(client)):
        runnable = client.with_structured_output(schema, method="function_calling")
        return _invoke_prompt(runnable, messages, base_client=client,
                              schema=[convert_to_openai_tool(schema)])
    bound = client.bind_tools([convert_to_openai_tool(schema)], tool_choice="required")
    reply = _invoke_forced(bound, messages)
    for call in getattr(reply, "tool_calls", None) or []:
        if call.get("name") == schema.__name__:
            return schema.model_validate(call.get("args") or {})
    return None


_FORCED_TOOL_REFUSED: set[tuple[str, str, bool]] = set()
_FORCED_TOOL_LOCK = threading.Lock()


def clear_forced_tool_cache() -> None:
    with _FORCED_TOOL_LOCK:
        _FORCED_TOOL_REFUSED.clear()


if hasattr(_llm_module, "register_reset_hook"):
    _llm_module.register_reset_hook(clear_forced_tool_cache)


def _forced_tool_cache_key(bound_llm) -> Optional[tuple[str, str, bool]]:
    """Key ``(base_url, model, thinking_on)`` for caching forced-tool refusals."""
    try:
        core, _ = context_window.client_options(bound_llm)
        base = str(getattr(core, "openai_api_base", "") or "").strip()
        model = str(getattr(core, "model_name", "") or getattr(core, "model", "") or "").strip()
        if not base or not model:
            return None
        extra = getattr(core, "extra_body", None)
        think_lbl = _llm_module._thinking_label(extra) if hasattr(_llm_module, "_thinking_label") else "off"
        return (base, model, think_lbl != "off")
    except Exception:
        return None


def _invoke_forced(bound_llm, convo):
    """Invoke a tool_choice="required" binding; if the server rejects the forced
    choice (see _forced_tool_choice_rejected), retry once with tool_choice="auto"
    - the same tools, no guarantee - and remember the refusal for this
    (server, model, thinking_on) until settings change. Her system prompt still
    instructs the right tool, and _salvage_plain_text covers a plain-text answer.
    A rate limit (429 - free cloud tiers) triggers ONE bounded wait and retry
    (see _is_rate_limited). Other exceptions (timeouts, connection drops, real
    schema 400s) propagate unchanged.

    A 429 that already came back marked ``amadeus_retried`` (cloud_retry: the
    cloud client retried it with backoff, up to its total wait budget) fails
    at once - the waiting already happened, and stacking this call's 45 s
    wait on top of it only delays the honest line. Unmarked exceptions
    (local / LAN servers are never retried by cloud_retry) keep the old
    one-wait-then-retry behaviour.
    """
    cache_key = _forced_tool_cache_key(bound_llm)
    if cache_key is not None:
        with _FORCED_TOOL_LOCK:
            refused_before = cache_key in _FORCED_TOOL_REFUSED
        if refused_before:
            return _invoke_prompt(bound_llm.bind(tool_choice="auto"), convo)
    try:
        return _invoke_prompt(bound_llm, convo)
    except (reply_jobs.Cancelled, reply_jobs.Deadline, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        if _forced_refused_for_reasoning(exc):
            return _forced_without_reasoning(bound_llm, convo)
        if _forced_tool_choice_rejected(exc):
            if cache_key is not None:
                with _FORCED_TOOL_LOCK:
                    _FORCED_TOOL_REFUSED.add(cache_key)
            print("[Amadeus] Server rejected forced tool choice; retrying with tool_choice=auto:",
                  type(exc).__name__)
            return _invoke_prompt(bound_llm.bind(tool_choice="auto"), convo)
        if _is_rate_limited(exc):
            if getattr(exc, "amadeus_retried", False):
                raise
            if _is_daily_quota_exhausted(exc):
                print("[Amadeus] API daily quota exhausted - waiting cannot "
                      "help, skipping the wait.")
                raise
            now = time.monotonic()
            if now - _RATE_LIMIT_STATE["last_wait"] >= _RATE_LIMIT_REWAIT_AFTER:
                wait = _rate_limit_wait_seconds(exc)
                _RATE_LIMIT_STATE["last_wait"] = now
                print(f"[Amadeus] API rate limit (429); waiting {wait:.0f}s, then retrying once.")
                time.sleep(wait)
                return _invoke_prompt(bound_llm, convo)  # a second 429 raises
        raise



# pre: messages is the assembled prompt list (system blocks followed by history)
# post: a new list whose LEADING run of system messages is folded into a single
#       system message; everything else is unchanged.
#
# Why: Amadeus builds several system blocks (personality, timing context, output
# rules, voice block, search block). Most chat templates only accept ONE leading
# system message - Qwen's template raises on a second one, and some templates
# (older Mistral-class) silently DROP system messages they don't handle. Folding
# the leading run into one message is the maximum-compatibility layout for every
# model family, and also removes a few tokens of per-message framing overhead.
def _merge_leading_system_messages(messages):
    start = 0
    while start < len(messages) and messages[start].get("role") == "system":
        start += 1
    if start <= 1:
        return list(messages)
    merged = [m.get("content", "") for m in messages[:start]]
    return [{"role": "system", "content": "\n\n".join(merged)}] + list(messages[start:])


# Prompt order A (2026-10-22). A server skips re-reading a prompt only up to the
# first byte that changed since the last call (llama-server's prompt cache, cloud
# prompt caching). So every FIXED block comes first - personality, voice rules,
# reply rules, web rules - and the blocks that change between replies (closeness,
# appearance, memories, time, greeting instruction) come after them, right before
# the conversation. Measured on the built-in model: a changed block at the top
# re-read all ~7,300 pieces; at the end, ~40.
#
# Prompt order B (right_now=True: her built-in model AND cloud providers): her
# model's sliding-window layers can resume only from a point the server saved
# at the start of the newest user message, so the changing blocks leave the
# instruction message and become one "right now" note AFTER the newest user
# message (the next reply then differs only after that point). Measured on a
# real chat: ~850 pieces re-read instead of ~5,000-7,500 (a note BEFORE the
# newest user message re-read the whole chat history).
# Cloud providers (2026-11-12): order A got NO prompt-cache discount on
# Gemini (the changing blocks sit inside the one instruction block, so it is
# new every reply); order B with the note sent as a user message (llm.py
# _right_now_note_as_user) reused 55-68% of the prompt. A user's own local /
# LAN server keeps order A (some chat templates refuse a second system
# message).
# The label's wording matters (measured 2026-10-22, "What time is it right
# now?" x10): "private background" made her refuse to read the clock 4/5 times,
# "use it freely" answered 10/10. llm.py holds the SAME text (RIGHT_NOW_LABEL,
# to recognise the note on its way out; several tests stand in a fake `llm`
# module, so it is not imported from there) - test_prompt_order checks both match.
# 2026-12-12: "the user did not write this" left the label (inside the user
# turn Gemini read it as a leaked prompt); SELF_CARD, in the trusted
# instructions, now says the app adds this note and the user never sees it.
_RIGHT_NOW_LABEL = ("RIGHT NOW (what you know at this moment - use it freely):\n\n")


def _identity_prompt_blocks():
    voice_rules = ja_voice.build_voice_rules()
    if voice_rules["content"].startswith("VOICE /"):
        voice_rules = {**voice_rules, "_window_required_content":
                       voice_rules["content"].partition("\n\n")[0]}
    return store.load_default_personality_messages() + [
        voice_rules, {"role": "system", "content": self_awareness.SELF_CARD}]


def _reply_prompt_start(rules_block, web_block):
    return _identity_prompt_blocks() + [rules_block, web_block,
        {"role": "system", "content": cross_tab.RECALL_INSTRUCTION}]


def _ordered_prompt(rules_block, web_block, changing, context, right_now=False,
                    conversation_id=None, *, label_clients=False, lang_tail=False):
    # Cross-tab catch-up changes only when another tab changes.
    catch_up = cross_tab.catch_up_block(conversation_id)
    # Self-awareness notes and cards go to the very END of the prompt, never
    # into the instructions (2026-12-12 live test: in the middle the built-in
    # model ignored them; the instructions then also stay byte-identical).
    notes = [block for block in changing if _is_awareness_block(block)]
    changing = [block for block in changing if not _is_awareness_block(block)]
    fixed = _reply_prompt_start(rules_block, web_block)
    fixed += _optional_context(catch_up)
    trust = stats.load_stat("trust")
    # Her short-term feelings (2026-10-30): one line after the closeness
    # block, only when one of them is away from normal - otherwise the
    # prompt is unchanged.
    mood = feelings.feelings_line(trust=trust, path=_feelings_path())
    # Things on her mind about them (concerns.py), Familiar and up.
    mind = concerns.prompt_line(trust, path=_concerns_path())
    # The highest trust she ever reached (2026-12-01): after a drop she
    # still remembers having been closer. A hiccup only skips that memory.
    try:
        peak = stats.record_trust_peak(trust)
        dropped = stats.tier_label("trust", peak) != stats.tier_label("trust", trust)
    except Exception as exc:
        print("[Amadeus] Trust peak skipped:", repr(exc))
        dropped = False
    closeness = (ja_voice.build_closeness_context(trust, peak) if dropped
                 else ja_voice.build_closeness_context(trust))
    # On an append-only server (NInfer) every reply's note stays in the
    # prompt, so the long closeness text - it changes only with her trust
    # tier - stays in the instructions instead of repeating in each note.
    steady_blocks = fixed + [closeness]
    keep_closeness = right_now and _append_only_server()
    if keep_closeness:
        fixed = steady_blocks
    changing = (([] if keep_closeness else [closeness])
                + [{"role": "system", "content": line} for line in (mood, mind) if line]
                + list(changing))
    # Cloud reply form, reader of another language: the reminder ends the
    # RIGHT NOW note (the end of the prompt, never part of the reused start).
    tail = reply_lang.tail_line() if lang_tail and right_now else ""
    if tail:
        changing.append({"role": "system", "content": tail})
    history = [
        {**message, "_window_show_client": message["_window_client"]}
        if label_clients and message.get("_window_client") else message
        for message in context
    ]
    if right_now:
        messages = _merge_leading_system_messages(fixed + history)
        note = _prompt_block(changing, prefix=_RIGHT_NOW_LABEL)
        if not isinstance(context, context_window.HistoryDraft):
            note.pop("_window_bases", None)
        messages.append(note)
        instructions = fixed
    else:
        instructions = fixed + changing
        messages = _merge_leading_system_messages(instructions + history)
    if isinstance(context, context_window.HistoryDraft):
        context.prompt_start = (rules_block, web_block)   # "Ask to see it" starts the same way
        messages[0] = {**_prompt_block(instructions), "_window_owner": context,
                       "_window_steady_content": _prompt_block(steady_blocks)["content"]}
    if notes:
        end = _note_end(right_now, reply_lang.tail_line() if lang_tail else "")
        request = next((block["_window_awareness"] for block in notes if "_window_awareness" in block), None)
        if request is not None and isinstance(context, context_window.HistoryDraft):
            # Placed after planning, in room kept free for it (_plan_with_awareness).
            messages[0]["_window_awareness"] = (end, request)
        texts = [block["_window_awareness_text"] for block in notes if block.get("_window_awareness_text")]
        if texts:
            greeting_update = any(block.get("_window_awareness_greeting_update") for block in notes)
            messages = _place_awareness(messages, "\n\n".join(texts), end, greeting_update=greeting_update)
    return messages


def _optional_context(block):
    return [{**block, "_window_optional": True}] if block else []


# --- TUNABLES: self-awareness notes at the end of the prompt ---
# Tokens kept free beyond the note's own count: joining the note to its
# neighbour can re-split a few pieces at the seam.
_AWARENESS_TOKEN_MARGIN = 8
# Added inside the synthetic greeting arrival line only when system-update news
# actually reached the final startup/restart greeting prompt (measured 2026-12-26
# on built-in Gemma 4 12B: 0/16 -> 10/10 without affecting normal greetings).
_GREETING_UPDATE_CUE = (
    "Your system was just updated — naturally mention what's new for you "
    "in this greeting, in your own voice, without listing it like a changelog."
)
_GREETING_UPDATE_MODES = ("startup", "restart")


def _greeting_needs_update_cue(greeting_mode, note):
    return bool(greeting_mode in _GREETING_UPDATE_MODES and note
                and getattr(note, "has_upgrade", False) and not getattr(note, "letter", False))


def _awareness_block(note, *, greeting_update=False):
    if not note.text:
        return []
    block = {"role": "system", "_window_awareness_text": note.text}
    if greeting_update:
        block["_window_awareness_greeting_update"] = True
    return [block]


def _is_awareness_block(block):
    return isinstance(block, dict) and ("_window_awareness" in block or "_window_awareness_text" in block)


def _note_end(right_now, tail=""):
    """Where this brain's notes go - the same way its RIGHT NOW note reaches
    the end: "right_now" = inside the trailing RIGHT NOW note (order B),
    "new" = an own RIGHT NOW note after the newest message (a greeting on a
    brain that takes order B), "user" = appended to the newest user message
    (order A servers: some chat templates refuse a later system message).
    `tail` is the language reminder, which stays last."""
    if right_now:
        return "right_now", tail
    return ("new" if _right_now_note() else "user"), tail


def _split_tail(content, tail):
    """(body, rest): `rest` starts at the LAST language reminder, so the note
    goes before it even when something was added after it (web-on turn note)."""
    end = "\n\n" + tail
    at = content.rfind(end) if tail else -1
    if at >= 0:
        return content[:at], content[at:]
    return content, ""


def _with_greeting_update_cue(content, tail=""):
    """Append _GREETING_UPDATE_CUE inside a bracketed synthetic arrival line."""
    body, rest = _split_tail(content, tail)
    if _GREETING_UPDATE_CUE in body:
        return content
    stripped = body.rstrip()
    if stripped.endswith("]"):
        return stripped[:-1] + " " + _GREETING_UPDATE_CUE + "]" + rest
    return body + "\n\n" + _GREETING_UPDATE_CUE + rest


def _place_awareness(messages, text, end, *, greeting_update=False):
    """A copy of `messages` with `text` at the end of the prompt (_note_end)."""
    mode, tail = end
    messages = list(messages)
    user_index = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), None)
    if greeting_update and user_index is not None and isinstance(messages[user_index].get("content"), str):
        messages[user_index] = {
            **messages[user_index],
            "content": _with_greeting_update_cue(messages[user_index]["content"], tail),
        }
    if mode == "right_now":
        index = next((i for i in range(len(messages) - 1, 0, -1)
                      if messages[i].get("role") == "system" and isinstance(messages[i].get("content"), str)
                      and messages[i]["content"].startswith(_RIGHT_NOW_LABEL)), None)
        if index is not None:
            body, rest = _split_tail(messages[index]["content"], tail)
            messages[index] = {**messages[index], "content": body + "\n\n" + text + rest}
            return messages
        mode = "new"
    index = user_index
    user = messages[index] if index is not None else None
    labelled = _RIGHT_NOW_LABEL + text
    if mode == "user" and user is not None:
        content = user.get("content")
        if isinstance(content, str):
            body, rest = _split_tail(content, tail)
            messages[index] = {**user, "content": body + "\n\n" + labelled + rest}
            return messages
        if isinstance(content, list):
            messages[index] = {**user, "content": [*content, {"type": "text", "text": labelled}]}
            return messages
    rest = ""
    if user is not None and isinstance(user.get("content"), str):
        body, rest = _split_tail(user["content"], tail)
        if rest:
            messages[index] = {**user, "content": body}
    messages.append({"role": "system", "content": labelled + rest})
    return messages


def _awareness_cost(text, encoding=None, *, greeting_update=False):
    """Estimate every placement without sending the note to a tokenizer."""
    extra = (" " + _GREETING_UPDATE_CUE) if greeting_update else ""
    return (context_window.MESSAGE_FRAMING + _AWARENESS_TOKEN_MARGIN
            + context_window.count_text(_RIGHT_NOW_LABEL + "\n\n" + text + extra,
                                        None if isinstance(encoding, context_window._LocalTokenizer) else encoding))


class _ReplyAwareness:
    def __init__(self, draft, conversation, text, web, *, note=None, greeting=None):
        self.draft = draft
        self.conversation = conversation
        self.text = text.strip() if isinstance(text, str) else ""
        self.web = web
        self.note = note
        self.greeting = greeting

    @self_awareness.fail_soft(self_awareness.PromptNote())
    def resolve(self, ceiling=None):
        if self.note is None and self.greeting is not None:
            mode, group = self.greeting
            self.note = self_awareness.prepare_prompt(
                conversation=self.conversation, group={"greeting_group": group} if group else {},
                timeout=reply_timeout, web=None, greeting=mode, reserve=False, ceiling=ceiling)
        if self.note is None:
            if not self.text:
                return self_awareness.PromptNote()
            memory = self.draft.reply_memory
            search = self.draft.reply_recall
            vector = meaning.cached_vector(self.text)
            if vector is None and memory is not None:
                vector = getattr(memory, "typed_vector", None)
            if vector is None and search is not None and not self.draft.turn_caption:
                embedded = getattr(getattr(search, "semantic", None), "embedded", None)
                vector = embedded[1] if embedded else None
            diag = getattr(self.draft, "recall_diag", None)
            sidecar_status = (getattr(diag, "sidecar", None) or {}).get("status")
            # Also during the meaning warm-up: the self-awareness examples are
            # then fetched on demand, within the same bounded wait.
            if sidecar_status != "down" and meaning.ENABLED:
                if vector is None:
                    vector = self_awareness.question_vector(self.text)
                elif not meaning.self_ready():
                    self_awareness.warm_examples()
            user = next((m for m in reversed(self.draft) if m["role"] == "user"), {})
            answering = (user.get("_window_ids") or (None,))[-1]
            self.note = self_awareness.prepare_prompt(
                conversation=self.conversation, group={"reply_to": answering},
                timeout=reply_timeout, web=self.web, user_text=self.text, vector=vector,
                reserve=False, ceiling=ceiling)
        return self.note


@self_awareness.fail_soft([])
def _reply_awareness_block(draft, conversation, text, web=False):
    if isinstance(draft, context_window.HistoryDraft) and self_awareness.in_delivery_turn():
        return [{"role": "system", "_window_awareness": _ReplyAwareness(draft, conversation, text, web)}]
    return []


_RENDER_SLOTS = ("_window_memory", "_window_recall")


def _with_renderers(messages, wrap):
    """A copy of `messages` whose memory / recall renderers are wrapped."""
    out = []
    for message in messages:
        if any(message.get(key) is not None for key in _RENDER_SLOTS):
            message = dict(message)
            for key in _RENDER_SLOTS:
                if message.get(key) is not None:
                    offset, render = message[key]
                    message[key] = (offset, wrap(key, render))
        out.append(message)
    return out


def _recorder(recorded):
    def wrap(key, render):
        def run(*args, **kwargs):
            recorded[key] = block = render(*args, **kwargs)
            return block
        return run
    return wrap


def _replayer(recorded, used):
    """Reuse the first plan's long-term memory and chat recall unchanged (no
    second fetch or search); `used` lists the ones that still fitted."""
    def wrap(key, _render):
        def run(*_args, fits=None, **_kwargs):
            block = recorded.get(key)
            if block is None or (fits is not None and not fits(block["content"])):
                return None
            used.add(key)
            return block
        return run
    return wrap


@self_awareness.fail_soft(lambda history, *_args, **_kwargs: history)
def _plan_with_awareness(history, messages, owner, ceiling, schema, encoding, builtin, slot, recorded):
    """`history` is the usual plan (it fetched memory and recall, whose
    vectors the note's question check reuses). With a note or card, plan again
    with room for the estimated note cost, reusing that memory,
    recall and summary (context_window.plan_history `base`): the note's room
    comes from the free margin first, then the oldest chat lines give way.
    Long-term memory is never dropped; only a card (a direct question about
    her) may drop chat recall. When nothing fits, the note is held (no lease)
    and `history` is kept. A failure after a lease releases it."""
    end, request = slot
    # A corrective call may lose to the original answer. Its reservation
    # belongs to the turn until the accepted wire is checked at delivery.
    previous = getattr(request, 'note', None)
    try:
        return _fit_awareness(history, messages, owner, ceiling, schema, encoding, builtin,
                              end, request, recorded)
    except Exception:
        if previous is not None and previous.token:
            request.note = previous
            raise
        leased, request.note = request.note, self_awareness.PromptNote()
        if leased is not None and leased.token:
            self_awareness.release_note(leased)
        raise


def _fit_awareness(history, messages, owner, ceiling, schema, encoding, builtin, end, request, recorded):
    original = request.resolve(ceiling)
    greeting_info = getattr(request, "greeting", None)
    greeting_mode = greeting_info[0] if isinstance(greeting_info, tuple) and greeting_info else None
    for note in self_awareness.fitting_options(original):
        if original.token and note is not original:
            break
        text = note.text
        greeting_update = _greeting_needs_update_cue(greeting_mode, note)
        used = set()
        try:
            planned = context_window.plan_history(
                _with_renderers(messages, _replayer(recorded, used)), owner, ceiling,
                schema=schema, encoding=encoding, builtin=builtin,
                extra=_awareness_cost(text, encoding, greeting_update=greeting_update),
                base=history)
        except context_window.PromptTooLarge:
            continue
        lost = {key for key in _RENDER_SLOTS if recorded.get(key) is not None} - used
        card_only = not note.event_ids
        if "_window_memory" in lost or (lost and not card_only):
            continue
        if note.event_ids and not note.token:
            note = self_awareness.reserve_note(note, reply_timeout)
            if not note.token:
                continue
        request.note = note
        if lost:
            release = (recorded.get("_window_recall") or {}).get("_window_release_recall")
            if release is not None:
                self_awareness.safe_call(release)
            planned = replace(planned, search_dropped=True)
        return replace(planned, messages=_place_awareness(
            planned.messages, text, end, greeting_update=greeting_update))
    if not original.token:
        request.note = self_awareness.PromptNote()
    return history


def _prompt_block(blocks, prefix=""):
    kept = []
    mem_slot = None
    recall_slot = None
    for block in blocks:
        if "_window_memory" in block and mem_slot is None:
            before = prefix + "\n\n".join(m.get("content", "") for m in kept)
            req_before = prefix + "\n\n".join(
                m.get("_window_required_content", m.get("content", "")) for m in kept
                if not m.get("_window_optional"))
            mem_slot = (len(before), len(req_before), block["_window_memory"])
            continue
        if "_window_recall" in block and recall_slot is None:
            before = prefix + "\n\n".join(m.get("content", "") for m in kept)
            req_before = prefix + "\n\n".join(
                m.get("_window_required_content", m.get("content", "")) for m in kept
                if not m.get("_window_optional"))
            recall_slot = (len(before), len(req_before), block["_window_recall"])
            continue
        kept.append(block)
    full = prefix + "\n\n".join(m.get("content", "") for m in kept)
    required = prefix + "\n\n".join(
        m.get("_window_required_content", m.get("content", "")) for m in kept
        if not m.get("_window_optional"))
    block = {"role": "system", "content": full}
    if mem_slot is not None:
        block["_window_memory"] = (mem_slot[0], mem_slot[2])
        block["_window_required_memory_offset"] = mem_slot[1]
    if recall_slot is not None:
        block["_window_recall"] = (recall_slot[0], recall_slot[2])
        block["_window_required_recall_offset"] = recall_slot[1]
    if full != required:
        block["_window_bases"] = (full, required)
    return block


def _call_with_supported_kwargs(fn, *args, **kwargs):
    """Forward only keyword arguments accepted by ``fn`` (keeps test stubs with
    narrower signatures working while passing full kwargs to real helpers)."""
    if not kwargs:
        return fn(*args)
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args, **kwargs)
    params = sig.parameters.values()
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params):
        return fn(*args, **kwargs)
    accepted = {
        p.name for p in params
        if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    filtered = {k: v for k, v in kwargs.items() if k in accepted}
    return fn(*args, **filtered) if filtered else fn(*args)


def _message_timestamp(message_id):
    """Unix timestamp of a stored message row, or None."""
    if message_id is None:
        return None
    try:
        stamp = store.get_message_created_at(message_id)
    except Exception:
        return None
    if not stamp:
        return None
    try:
        return datetime.fromisoformat(str(stamp)).astimezone().timestamp()
    except (TypeError, ValueError):
        return None


def _save_memory_turn(conv, role, content, message_id=None):
    """Mirror one persisted turn to CharacterMemory with timestamp and backend ID."""
    kwargs = {}
    ts = _message_timestamp(message_id)
    if ts is not None:
        kwargs["occurred_at"] = ts
    if message_id is not None:
        kwargs["message_id"] = message_id
    _call_with_supported_kwargs(cm_bridge.save_turn, conv, role, content, **kwargs)


def _ensure_recall_diag(draft, conversation_id):
    if not isinstance(draft, context_window.HistoryDraft):
        return None
    if draft.recall_diag is None:
        draft.recall_diag = recall_diag.ReplyRecallDiag(conversation_id=conversation_id)
    return draft.recall_diag


def _emit_recall_diag(context, conversation_id):
    if not isinstance(context, context_window.HistoryDraft):
        return None
    diag = context.recall_diag
    if diag is None:
        return None
    search = getattr(context, "reply_recall", None)
    if getattr(context.last_history, "search_dropped", False):
        diag.search = {"outcome": "budget_skip"}
    elif search is not None and getattr(search, "last_diag", None) is not None:
        diag.search = dict(search.last_diag)
    elif diag.search is None:
        diag.search = {"outcome": "off"}
    return recall_diag.emit(diag)


def _prior_user_texts(context, limit: Optional[int] = None) -> tuple[str, ...]:
    """Newest-first prior user texts from ``context`` (excluding the newest user turn)."""
    cap = int(recall_policy.FOLLOWUP_TURNS if limit is None else limit)
    if cap <= 0 or not context:
        return ()
    out = []
    skipped_latest = False
    for msg in reversed(context):
        if msg.get("role") != "user":
            continue
        txt = _content_text(msg.get("content")).strip()
        if not skipped_latest:
            skipped_latest = True
            continue
        if txt:
            out.append(txt)
            if len(out) >= cap:
                break
    return tuple(out)


def _reply_recall(context, last_user, conversation_id):
    """The shared search slot for packed, voice-first and regenerated replies."""
    if not isinstance(context, context_window.HistoryDraft) or context.proactive:
        return None
    if context.reply_recall is None:
        latest_user = next((m for m in reversed(context) if m["role"] == "user"), {})
        answering_id = (latest_user.get("_window_ids") or (None,))[-1]
        cap_text = getattr(context, "turn_caption", "") or ""
        prior_texts = _prior_user_texts(context)
        kwargs = dict(
            excluded_ids=context.recall_excluded_ids,
            answering_id=answering_id,
            now=context.now,
        )
        if cap_text:
            kwargs["caption_text"] = cap_text
            kwargs["caption_weight"] = getattr(attachments, "CAPTION_QUERY_WEIGHT", 0.6)
        if prior_texts:
            kwargs["prior_user_texts"] = prior_texts
        context.reply_recall = _call_with_supported_kwargs(
            cross_tab.prepare_search, _content_text(last_user), conversation_id, **kwargs
        )
    if context.reply_recall:
        return {"role": "system", "content": "", "_window_recall": context.reply_recall.block}
    return None


class _ReplyMemory:
    """Deferred sidecar recall handle cached per verbatim window on HistoryDraft."""

    def __init__(self, conversation_id, query, draft):
        self.conversation_id = conversation_id
        self.query = query
        self.draft = draft
        self.cache = {}
        self.typed_vector = None

    def block(self, ids, verbatim_since, wire, *, available=None, existing_cost=None,
              fits=None, count=None, builtin=False):
        key = (tuple(ids), verbatim_since, bool(builtin))
        if key in self.cache:
            cached = self.cache[key]
            if cached is None or fits is None or fits(cached["content"]):
                return cached
        meta = {}
        max_chars = (
            getattr(cm_bridge, "CM_MAX_CHARS_BUILTIN", 2000)
            if builtin else getattr(cm_bridge, "CM_MAX_CHARS", 3600)
        )
        cap_query = getattr(self.draft, "turn_caption", "") or ""
        cap_status = getattr(self.draft, "turn_caption_status", "") or ""
        cap_weight = getattr(attachments, "CAPTION_QUERY_WEIGHT", 0.6)
        search = getattr(self.draft, "reply_recall", None)
        fu_query = None
        if search is not None and hasattr(search, "followup_subject"):
            try:
                fu_query = search.followup_subject(ids)
            except Exception:
                fu_query = None
        try:
            fetch_kwargs = dict(
                query=self.query,
                verbatim_since=verbatim_since,
                visible_message_ids=tuple(ids),
                max_chars=max_chars,
                meta_out=meta,
            )
            if cap_query:
                fetch_kwargs["caption_query"] = cap_query
                fetch_kwargs["caption_weight"] = cap_weight
            if fu_query:
                fetch_kwargs["followup_query"] = fu_query
                fetch_kwargs["followup_weight"] = getattr(recall_policy, "FOLLOWUP_WEIGHT", 0.65)
            block = _call_with_supported_kwargs(
                cm_bridge.fetch_memory_block,
                self.conversation_id,
                **fetch_kwargs,
            )
        except Exception:
            block = None
            meta = {"status": "error", "elapsed_ms": 0}
        fp = meta.get("embedding_fingerprint")
        vec = meta.get("query_vector")
        embedded_text = meta.get("query_embedded_text")
        if embedded_text is None:
            embedded_text = self.query
        self.typed_vector = meta.get("typed_query_vector")
        if self.typed_vector is None and not (cap_query or fu_query):
            self.typed_vector = vec
        search = getattr(self.draft, "reply_recall", None)
        if fp and vec and search is not None and hasattr(search, "seed_vector"):
            seed_kwargs = {"query_text": embedded_text}
            if meta.get("caption_embedded_text"):
                seed_kwargs["caption_text"] = meta.get("caption_embedded_text")
                seed_kwargs["caption_weight"] = meta.get("caption_weight")
            if meta.get("typed_query_vector"):
                seed_kwargs["typed_vector"] = meta.get("typed_query_vector")
            if _call_with_supported_kwargs(search.seed_vector, fp, vec, **seed_kwargs):
                meta["vector_handed_off"] = True
        diag = _ensure_recall_diag(self.draft, self.conversation_id)
        if diag is not None and meta:
            sidecar_diag = {
                k: v for k, v in meta.items()
                if k in ("status", "chars", "elapsed_ms", "sections", "vector_handed_off")
            }
            if cap_status in ("ok", "timeout"):
                sidecar_diag["caption_status"] = cap_status
            diag.sidecar = sidecar_diag
            self_awareness.safe_call(self_awareness.observe_recall, diag.sidecar.get("status"))
        if block is not None and fits is not None and not fits(block["content"]):
            content = block["content"]
            label = getattr(cm_bridge, "_SECTION_LABEL", "")
            trunc = getattr(cm_bridge, "_TRUNCATED_NOTE", "")
            body = content[len(label):] if label and content.startswith(label) else content
            prefix = label if label and content.startswith(label) else ""
            low, high = 0, len(body)
            fitted = None
            while low < high:
                mid = (low + high + 1) // 2
                cut = body.rfind("\n", 0, mid)
                cand = prefix + body[:cut if cut > 0 else mid] + trunc
                if fits(cand):
                    low, fitted = mid, cand
                else:
                    high = mid - 1
            block = {"role": "system", "content": fitted} if fitted else None
        self.cache[key] = block
        return block


def _reply_memory_block(conversation_id, *, context=None, query=None):
    if isinstance(context, context_window.HistoryDraft) and not context.proactive:
        _ensure_recall_diag(context, conversation_id)
        if context.reply_memory is None:
            context.reply_memory = _ReplyMemory(conversation_id, query, context)
        return {"role": "system", "content": "", "_window_memory": context.reply_memory.block}
    try:
        if query is None:
            return cm_bridge.fetch_memory_block(conversation_id)
        return _call_with_supported_kwargs(
            cm_bridge.fetch_memory_block, conversation_id, query=query)
    except Exception:
        return None


def _append_only_server() -> bool:
    """Check for a supported local server only when prompt reuse is enabled."""
    server = getattr(_llm_module, "_configured_server_url", None)
    is_local = getattr(_llm_module, "_is_local_host", None)
    try:
        url = server() if server else ""
        return bool(url and is_local and is_local(url)
                    and prompt_reuse.needs_append_only(url, LLM_Model))
    except Exception:
        return False


def _right_now_note() -> bool:
    """Use a trailing note on built-in and cloud models. Local servers use
    leading context unless append-only reuse is enabled for that server."""
    if _append_only_server():
        return True
    builtin = getattr(_llm_module, "builtin_llm", None)
    try:
        if builtin and builtin.active():
            return True
    except Exception:
        return False
    server = getattr(_llm_module, "_configured_server_url", None)
    is_local = getattr(_llm_module, "_is_local_host", None)
    try:
        return bool(server and is_local and not is_local(server()))
    except Exception:
        return False


# --- Search-failure honesty net -------------------------------------------------
# When a search turn cannot be completed - the final call failed (rate limit,
# timeout, dropped connection) or came back empty with no search having run -
# the only surviving text is her pre-search announcement ("I'll search... just a
# moment"). Serving that as the reply would promise an action that never
# happened. Return this fixed honest line instead: STATIC (no model call - the
# failure may be quota/network related, so spending another API call on it would
# be wrong), same idiom as the web-off honesty net.
def _honest_search_failure_pack(weather: bool = False, cause=None, detail: str = "") -> "AmadeusPack":
    """STATIC honest line for a web-ON turn whose reply could not be
    completed. When the live weather data WAS fetched and only the final
    packaging call failed, saying 'I couldn't finish the search' would be a
    lie (no search was involved) - the weather variant says the truth.

    2026-11-19: also notes the failure (reply_errors) - a user-started turn
    then ends in a plain error message with the HTTP code instead of this
    line (chat._with_picture_retry); the line itself stays for the internal
    pipeline."""
    thoughts.discard()   # a fixed honest line: the model's thoughts don't belong to it
    reply_errors.note_failure("weather" if weather else "search", cause, detail)
    if weather:
        pack = AmadeusPack(
            assistant_reply_JPS=(
                "天気データはきちんと取れたんだけど、返事をまとめるところで"
                "途中で止まってしまったみたい。一時的な不具合だと思うの。"
                "もう一度聞いてもらえない？"
            ),
            assistant_reply_ENG=(
                "I did get the live weather data, but my reply got cut off "
                "on my side. It's probably a temporary glitch - could you ask "
                "me again?"
            ),
        )
    else:
        pack = AmadeusPack(
            assistant_reply_JPS=(
                "今は検索を最後までできなかったの。たぶん一時的な不具合だと思うわ。"
                "少し待ってから、もう一度聞いてくれる？"
            ),
            assistant_reply_ENG=(
                "I couldn't actually finish the search this time. It's probably a "
                "temporary glitch, could you ask me again in a moment?"
            ),
        )
    pack._static_line = True
    return pack


# Gemma 4 can write its native tool-call syntax as TEXT inside a field of an
# otherwise valid pack and repeat it until the output cap (Run 1, 2026-10-19:
# assistant_reply_ENG = "<|tool_call>call:AmadeusPack{assistant_reply_ENG:" x ~200,
# JPS empty, 66 s, no voice). _repetition_cut only ever saw the plain-text
# salvage path, never the parsed pack's fields.
_TOOL_CALL_TEXT = re.compile(r"<\|tool_call>|<tool_call\|>|\bcall:Amadeus(?:Pack|Reply)\{")
_LOOP_CHECK_MIN_CHARS = 600   # a real reply may repeat a phrase; a loop runs long


def _degenerate_field(text) -> str:
    """Why this reply field is unusable ('' = fine): tool-call markup written
    as text, or a long repetition loop."""
    text = text if isinstance(text, str) else ""
    if _TOOL_CALL_TEXT.search(text):
        return "tool-call text in the reply"
    if len(text) >= _LOOP_CHECK_MIN_CHARS and _repetition_cut(text) is not None:
        return "repetition loop in the reply"
    return ""


def _degenerate_pack(p) -> str:
    """'' when the pack's lines are usable, else the reason."""
    for field in ("assistant_reply_JPS", "assistant_reply_ENG"):
        why = _degenerate_field(getattr(p, field, "") if not isinstance(p, dict) else p.get(field))
        if why:
            return why
    return ""


# A translation pass may only run on a real line, and a model that answers it
# with a request ("Please provide the Japanese text you would like me to
# translate" - Run 4, 2026-10-21, after a broken reply left a field empty) has
# not translated anything.
_META_TRANSLATION = re.compile(
    r"\b(?:provide|paste|send|share|give|enter)\b.{0,40}\b(?:text|sentence|line|japanese|english)\b"
    r"|\bwould you like me to translate\b|\bnothing to translate\b", re.I)


def _usable_source(text) -> bool:
    return len(re.sub(r"[\s\W_0-9]", "", text or "")) >= 2


_PLAIN_FAILURE_JPS = (
    "先ほどうまく言葉がまとまらず、まわり道になってしまったみたい。"
    "少し待ってから、もう一度言ってもらえる？"
)


def _honest_plain_failure_pack(detail: str = "") -> "AmadeusPack":
    """STATIC honest line for a NON-search turn whose reply degenerated and
    could not be salvaged (e.g. a repetition loop with no clean part). No
    model call - the failure may be model/state related, so spending another
    API call on the apology would be wrong. Same idiom as the search-failure
    line above. Also notes the failure (see _honest_search_failure_pack)."""
    thoughts.discard()   # a fixed honest line: the model's thoughts don't belong to it
    reply_errors.note_failure("unusable", None, detail)
    pack = AmadeusPack(
        assistant_reply_JPS=_PLAIN_FAILURE_JPS,
        assistant_reply_ENG=(
            "I got tangled up in my own words there. Could you give me a "
            "moment and ask me again?"
        ),
    )
    pack._static_line = True
    return pack


# --- Repetition-loop guard ------------------------------------------------------
# A weak (or throttled) model can DEGENERATE into a repetition loop: the same
# ~5-word phrase (EN) or ~12-char span (JA) cycling 3+ times, usually cut off
# mid-sentence by the token cap. A token-level repetition_penalty does not
# reach this (it penalizes immediate token re-emission, not long-period phrase
# cycling), so the guard lives here, on the final text: a pure string scan -
# zero API calls, zero latency. Applied only at the web loop's phase-3
# boundary and on the normal path's salvage, so happy-path replies are
# untouched.
#
# Two shingle sizes per language: the strict one (long shingle, 3 hits) catches
# exact cycling; the loose one (shorter shingle, 4 hits) still catches loops
# with light variation - an occasional swapped word breaks every window that
# covers it, but the windows beside it keep repeating.
def _compact_index_to_char(text: str, idx: int):
    """Map an index into the whitespace-stripped form of `text` back to the
    character index in the original text."""
    count = 0
    for i, ch in enumerate(text):
        if ch.isspace():
            continue
        if count == idx:
            return i
        count += 1
    return None


def _is_cjk_char(ch: str) -> bool:
    """Japanese/Chinese text or its punctuation (incl. "…" and "。"), where a
    loop shows as repeated characters rather than repeated words."""
    return ch == "…" or "　" <= ch <= "鿿" or "＀" <= ch <= "￯"


def _cjk_shingle(sh: str) -> bool:
    """A character span that is mostly Japanese/Chinese text or punctuation.
    Latin words, URLs and product names inside a Japanese line (or an English
    line with one "…") are left to the word check."""
    return sum(1 for ch in sh if _is_cjk_char(ch)) * 2 >= len(sh)


def _repetition_cut(text: str, min_hits: int = 0):
    """Return the character index where a repetition cycle begins, or None
    when the text is clean. `min_hits` raises how often a span must repeat
    (the live check while she is still writing uses it)."""
    text = (text or "").strip()
    best = None  # (cut_index, hit_count)

    # --- English: word shingles --------------------------------------------
    toks = [(m.group(), m.start()) for m in re.finditer(r"\S+", text)]
    if len(text) >= 80 and len(toks) >= 30:
        for n, need, spread in ((5, 3, 20), (4, 4, 16)):
            spans = {}
            for i in range(len(toks) - n + 1):
                sh = " ".join(w for w, _ in toks[i:i + n]).lower()
                if sh.isascii():
                    spans.setdefault(sh, []).append(i)
            for pos in spans.values():
                if len(pos) >= max(need, min_hits) and (pos[-1] - pos[0]) >= spread:
                    cut = toks[pos[1]][1]
                    if best is None or len(pos) > best[1]:
                        best = (cut, len(pos))
    if best is not None:
        return best[0]

    # --- Non-ASCII: character shingles -------------------------------------
    compact = "".join(ch for ch in text if not ch.isspace())
    if len(compact) >= 40 and any(_is_cjk_char(ch) for ch in compact):
        for n, need, spread in ((12, 3, 36), (10, 4, 30)):
            spans = {}
            for i in range(len(compact) - n + 1):
                sh = compact[i:i + n]
                if _cjk_shingle(sh):
                    spans.setdefault(sh, []).append(i)
            for pos in spans.values():
                if len(pos) >= max(need, min_hits) and (pos[-1] - pos[0]) >= spread:
                    cut = _compact_index_to_char(text, pos[1])
                    if cut is not None and (best is None or len(pos) > best[1]):
                        best = (cut, len(pos))
        if best is not None:
            return best[0]
    return None


def _de_loop(text: str) -> str:
    """Cut a repetition loop out of `text`: keep everything before the cycle's
    second occurrence, trimmed back to the last sentence end. Clean texts are
    returned unchanged (stripped)."""
    text = (text or "").strip()
    cut = _repetition_cut(text)
    if cut is None:
        return text
    seg = text[:cut]
    m = max(seg.rfind(p) for p in ".!?。！？")
    if m >= len(seg) // 2:
        seg = seg[:m + 1]
    return seg.strip()


# --- Anti-anchoring nudge + refusal override ------------------------------------
# A history full of "I can't search" refusals (the web-off era) can ANCHOR a
# weak model: asked to search after web comes back ON, it completes the
# pattern (refuse again) instead of re-reading the system prompt. A big model
# breaks the pattern; a small one may not. Two layers for exactly that
# situation:
#   (a) a one-line internal note for the turn (prompt level - cheap, but a
#       stubborn model can still ignore it);
#   (b) a REFUSAL OVERRIDE the model cannot opt out of: when the turn is a
#       recognizable retry of a just-refused search, the app runs the search
#       itself and feeds the results back - the model then only has to write
#       the answer from real data.
# Every other turn is byte-identical: the note is static text added only in
# that exact situation, and the override fires only on its triple condition
# (recent refusal + retry phrasing + a search topic in the recent history).
_SEARCH_REFUSAL_EN = (
    "can't search", "cannot search", "couldn't search", "can't do a search",
    "unable to search", "can't use web", "no web access",
    "don't have access", "don't actually have the capability",
    "can't access the web", "can't look it up", "couldn't look it up",
    "couldn't actually finish the search", "without web access",
    # "switched off" wordings (2026-10-25, Amadeus-Fresh: "my web search
    # function is currently turned off" was not recognised)
    "search is off", "search is currently off", "search is turned off",
    "search is currently turned off", "search function is turned off",
    "search function is currently turned off", "search function is off",
    "web access is off", "web access is currently off", "web access is turned off",
)
_SEARCH_REFUSAL_JA = (
    "検索できない", "検索は使えない", "検索を使えない", "検索ができません",
    "ウェブがオフ", "ウェブ検索は使えない", "ウェブ検索が使えない",
    "検索を最後までできなかった", "アクセスできない",
    "検索機能はオフ", "検索機能がオフ", "検索はオフ", "検索がオフ",
    "アクセスはオフ", "アクセスがオフ",
)


def _recent_search_refusal(messages) -> bool:
    """True when one of the last four assistant turns contains a search refusal
    (the web-off-era pattern that anchors weak models)."""
    recent = [m.get("content", "") for m in messages
              if m.get("role") == "assistant"
              and isinstance(m.get("content"), str)][-4:]
    for a in recent:
        al = a.lower()
        if (any(p in al for p in _SEARCH_REFUSAL_EN)
                or any(p in a for p in _SEARCH_REFUSAL_JA)):
            return True
    return False


def _last_reply_refused_search(messages) -> bool:
    """True when her most recent reply said she cannot search."""
    last = next((m.get("content", "") for m in reversed(messages)
                 if m.get("role") == "assistant"
                 and isinstance(m.get("content"), str)), "")
    return bool(last) and (any(p in last.lower() for p in _SEARCH_REFUSAL_EN)
                           or any(p in last for p in _SEARCH_REFUSAL_JA))


_RETRY_INTENT_RE = re.compile(
    r"\btry again\b|\btry once more\b|\bone more time\b|\bretry\b"
    r"|\bplease try\b|\bagain\b"
    r"|\bnow (?:it|web) (?:is|was) on\b"
    r"|turned (?:it|web|your web) (?:back )?on\b"
    r"|もう一度|もう一回|もう試して|もう一回試して|再度|もう一回だけ",
    re.IGNORECASE,
)


def _search_retry_intent(messages) -> bool:
    """True when the latest user message is a retry of a search that the recent
    history shows was just refused (retry phrasing + a recent refusal above)."""
    if not _recent_search_refusal(messages):
        return False
    last_user = next(
        (_content_text(m.get("content")) for m in reversed(messages)
         if m.get("role") == "user"),
        "",
    )
    return bool(last_user) and bool(_RETRY_INTENT_RE.search(last_user)
                                    or meaning.asks_again(last_user) is True)


def _find_prior_search_query(messages, lookback=8) -> str:
    """The searchable topic of the most recent explicit search request (within
    `lookback` user turns) - the query to use when the app runs a
    refusal-override search itself, or when the latest message is a bare retry
    ("try to search again?") with no topic of its own. Extracted the same way
    as the fast path's query, so it is a clean topic, never a full message.
    "" when there is none."""
    user_msgs = [_content_text(m.get("content")) for m in reversed(messages)
                 if m.get("role") == "user"]
    for c in user_msgs[:lookback]:
        if _EXPLICIT_SEARCH_RE.search(c):
            topic = _extract_search_topic(c)
            if topic:
                return topic
    return ""

# --- Explicit-request fast path ---------------------------------------------------
# With web access ON, every message normally goes through the phase-1 judgement
# call ("does this need a search?"). When the user EXPLICITLY asks for a search
# in their own message, that call can only answer "yes" - pure overhead (one API
# call plus latency). Skip it and search directly on the user's own words; the
# results then flow through the exact same handling code. Deliberately
# conservative (search-verb phrases and 'online' only) so "I turned your web
# access on" or an ordinary question never triggers the fast path - her
# proactive judgement on normal chat is untouched.
_EXPLICIT_SEARCH_RE = re.compile(
    r"\bsearch(?:ing|ed|es)?\b"
    r"|\blook(?:ing|ed)? (?:it |that |this )?up\b"
    r"|\blook into\b"
    r"|\bonline\b"
    r"|\bgoogle\b",
    re.IGNORECASE,
)


def _user_explicitly_asks_for_search(messages) -> str:
    """Return the user's latest message when it explicitly asks for a web search
    (its topic - see _extract_search_topic - becomes the search query), else
    "" (run the normal judgement call)."""
    last_user = next(
        (_content_text(m.get("content")) for m in reversed(messages) if m.get("role") == "user"),
        "",
    )
    if last_user and _EXPLICIT_SEARCH_RE.search(last_user):
        return last_user.strip()
    return ""


# --- Explicit-request topic extraction -----------------------------------------
# The fast path's query used to be the user's ENTIRE message. Real messages
# carry small talk around the actual request ("Good afternoon, just had
# breakfast... try a search for the weather in Springfield please"), and a
# keyword-soup query like that gets back unrelated pages - greeting-card
# quotes for the small talk, tech-support articles for a bare "try to search
# again?" - which her model then papers over with plausible-sounding
# invention. So the query is the extracted TOPIC only. When no topic can be
# pulled out (bare retries, "search for it"), the caller falls back to the
# previous explicit topic from history, and if there is none the fast path
# does not fire at all and phase 1 runs (she writes her own clean query).

_TOPIC_TRAILING_PLEASE_RE = re.compile(r"\s*[,.]?\s*please\s*$", re.IGNORECASE)
_TOPIC_TRAILING_FOR_ME_RE = re.compile(r"\s+for\s+(?:me|you)\s*$", re.IGNORECASE)
_TOPIC_LEADING_FILLER_RE = re.compile(
    r"^(?:(?:the\s+)?(?:web|internet)(?:\s+(?:about|on|for))?\s+"
    r"|about\s+|for\s+|on\s+|up\s+)", re.IGNORECASE)
# Captured "topics" that are not topics: pronouns and retry/noise words.
_TOPIC_STOPWORDS = {
    "it", "me", "you", "this", "that", "these", "those", "again", "more",
    "once", "anything", "something", "the web", "web", "online",
    "the internet", "internet", "search", "up", "down", "working",
}
# Per-token noise set: a captured topic made up ONLY of these is request
# debris ("me again", "it now"), never a search topic. Finite by nature -
# pronouns and deictics - so it does not grow with new domains.
_TOPIC_NOISE_TOKENS = {
    "i", "me", "my", "you", "your", "we", "us", "he", "him", "she", "her",
    "it", "its", "they", "them", "again", "that", "this", "something",
    "anything", "one", "now", "today",
}
# Phrasal request patterns: verb + preposition + topic. The phrasing itself
# marks a request, so no context check is needed.
_TOPIC_PATTERNS = (
    re.compile(r"\bsearch\s+for\s+([^.!?]+?)(?:\s*[.!?]|\s*\Z)", re.IGNORECASE),
    re.compile(r"\blook(?:ing|ed)?\s+into\s+([^.!?]+?)(?:\s*[.!?]|\s*\Z)", re.IGNORECASE),
    re.compile(r"\blook(?:ing|ed)?\s+(?:it\s+|that\s+|this\s+)?up\s+([^.!?]+?)(?:\s*[.!?]|\s*\Z)", re.IGNORECASE),
    re.compile(r"\bgoogle\s+([^.!?]+?)(?:\s*[.!?]|\s*\Z)", re.IGNORECASE),
)
# Bare "search X": "search" is also a common NOUN ("is web search working?"),
# so this pattern needs a request context: the word right before "search"
# must not be one that marks a noun use.
_BARE_SEARCH_TOPIC_RE = re.compile(r"\bsearch\s+([^.!?]+?)(?:\s*[.!?]|\s*\Z)", re.IGNORECASE)
_BARE_SEARCH_NOUN_PREV = {
    "web", "the", "your", "our", "their", "my", "his", "her", "its",
    "this", "that", "a", "an",
}


def _clean_search_topic(raw) -> str:
    """Trim a captured topic into a usable query: collapse whitespace, drop
    trailing sentence punctuation, a closing "please" and a trailing
    "for me/you", drop leading filler ("the web about X" -> "X"), and reject
    pronoun/noise "topics"."""
    topic = re.sub(r"\s+", " ", raw or "").strip()
    topic = topic.rstrip(" .!,?")
    topic = _TOPIC_TRAILING_PLEASE_RE.sub("", topic)
    topic = _TOPIC_TRAILING_FOR_ME_RE.sub("", topic)
    topic = topic.rstrip(" .!,?")
    topic = _TOPIC_LEADING_FILLER_RE.sub("", topic).strip(" ,;")
    if not topic or topic.lower() in _TOPIC_STOPWORDS:
        return ""
    # All-noise topics ("me again") are request debris: reject them so the
    # caller falls back to the previous search query instead of feeding the
    # debris to the search engine.
    tokens = re.findall(r"[A-Za-z']+", topic)
    if tokens and all(t.lower() in _TOPIC_NOISE_TOKENS for t in tokens):
        return ""
    return topic[:200]


def _extract_search_topic(message) -> str:
    """The searchable topic inside an explicit search request, or "".

    Only the part of the message AFTER the request verb becomes the query;
    the last matching verb wins (the request is what the message ends on).
    Returns "" when the message carries a search trigger but no usable topic
    - the caller then falls back; the raw message is never searched.
    """
    msg = (message or "").strip()
    if not msg:
        return ""
    for pattern in _TOPIC_PATTERNS:
        matches = pattern.findall(msg)
        if matches:
            topic = _clean_search_topic(matches[-1])
            if topic:
                return topic
    for m in reversed(list(_BARE_SEARCH_TOPIC_RE.finditer(msg))):
        before = re.findall(r"[A-Za-z']+", msg[:m.start()])
        if before and before[-1].lower() in _BARE_SEARCH_NOUN_PREV:
            continue  # noun use ("web search ..."), not a request
        topic = _clean_search_topic(m.group(1))
        if topic:
            return topic
    return ""


# --- Web-ON false-refusal net ---------------------------------------------------
# Mirror of the web-off honesty net, for the OPPOSITE error: with web access
# ON, a weak model anchored by a history of "I can't search" turns can still
# claim in a perfectly ordinary reply (good night, small talk) that web
# search is unavailable - a false statement about the current settings. The
# anti-anchoring nudge attacks this at prompt level; this net is the
# structural catch: when a finished web-ON reply contains a search refusal
# but the user never asked for a search this turn, ONE bounded corrective
# rewrite asks her to redo the reply without that statement. Dormant
# otherwise (plain substring scan; the rewrite costs a call only in the bad
# case). A refusal is never rewritten when the user actually asked for a
# search - there it may be the honest outcome.
def _web_on_false_refusal_net(pack: "AmadeusPack", llm, messages) -> "AmadeusPack":
    eng = pack.assistant_reply_ENG or ""
    eng_l = eng.lower()
    jps = pack.assistant_reply_JPS or ""
    refused = (any(p in eng_l for p in _SEARCH_REFUSAL_EN)
               or any(p in jps for p in _SEARCH_REFUSAL_JA))
    if not refused:
        return pack
    if (_user_explicitly_asks_for_search(messages)
            or _search_retry_intent(messages)):
        return pack  # a search WAS requested: the refusal may be honest
    if eng_l.strip().startswith("i couldn't actually finish the search"):
        return pack  # the static honest search-failure line (a search was
                     # attempted and failed) is fine as-is
    print("[Amadeus] Web ON: reply wrongly claims web search is unavailable - "
          "one corrective rewrite.")
    local = _is_local(llm)
    instruction = " in plain Japanese.)" if local else reply_lang.with_tail(", using the AmadeusPack tool.)")
    convo = (list(messages)
             + [{"role": "assistant", "content": jps if local else eng}]
             + [{"role": "user", "content": (
                 "(Internal note: in your last reply you stated that you cannot "
                 "use web search, but web access is ON in the settings and no "
                 "search failed this turn - that statement is wrong. Rewrite the "
                 "reply WITHOUT any statement about web search being unavailable, "
                 "keeping everything else the same" + instruction
             )}])
    if local:
        new = _plain_web_pack(llm, convo)
        if (not any(p in new.assistant_reply_JPS for p in _SEARCH_REFUSAL_JA)
                and not any(p in new.assistant_reply_ENG.lower() for p in _SEARCH_REFUSAL_EN)):
            return new
        return pack
    rewrite_llm = llm.bind_tools(
        [_pack_tool()], tool_choice="required")
    try:
        reply = _invoke_forced(rewrite_llm, convo)
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        print("[Amadeus] Web ON: corrective rewrite failed:", repr(exc))
        return pack
    calls = getattr(reply, "tool_calls", None) or []
    if calls and calls[0].get("name") == "AmadeusPack":
        new = _pack_from_args(calls[0].get("args"))
        if not any(p in (new.assistant_reply_ENG or "").lower()
                   for p in _SEARCH_REFUSAL_EN):
            return new
        print("[Amadeus] Web ON: rewrite still refuses - serving the original.")
    return pack

# --- Web-ON pretend-lookup net (2026-10-25) --------------------------------------
# The opposite of the false-refusal net above: web access is ON, but nothing
# was searched or fetched for this reply, and the reply still says it looked
# something up ("according to the latest data..."). ONE corrective rewrite;
# if that still claims a lookup, a short honest line replaces it.
_LOOKUP_CLAIM_EN = (    # the fallback when the meaning check is unknown (sidecar off)
    "search result", "i searched", "i've searched", "i looked it up", "i looked up the",
    "i've looked it up", "the latest data", "latest information", "according to the latest",
    "checked online", "i found online", "based on my search", "my search show",
    "i just pulled", "i just ran a search", "i just performed a search",
)
_LOOKUP_CLAIM_JA = (
    "検索結果", "検索した", "検索してみた", "調べたところ", "調べてみた", "調べた結果",
    "最新のデータ", "最新の情報によると", "ネットで確認", "ネットで調べ",
)


def _claims_lookup(pack: "AmadeusPack") -> bool:
    """Her reply says she searched or looked something up. By meaning in any
    language (meaning.claims_lookup - "things don't go according to the
    data" is NOT a claim, 2026-11-13); the phrase lists only when that is
    unknown (sidecar off)."""
    eng = (pack.assistant_reply_ENG or "").lower()
    jps = pack.assistant_reply_JPS or ""
    by_meaning = meaning.claims_lookup(pack.assistant_reply_JPS or "", pack.assistant_reply_ENG or "")
    if by_meaning is not None:
        return by_meaning
    return (any(p in eng for p in _LOOKUP_CLAIM_EN)
            or any(p in jps for p in _LOOKUP_CLAIM_JA))


def _honest_no_lookup_pack() -> "AmadeusPack":
    thoughts.discard()   # the honest line shown is not the model's
    pack = AmadeusPack(
        assistant_reply_JPS=("ごめんなさい、今のは実際に調べた答えじゃなかったわ。"
                             "何を調べてほしいか言ってくれたら、ちゃんと検索するから。"),
        assistant_reply_ENG=("Sorry - that wasn't from an actual search. Tell me what "
                             "you'd like me to look up, and I'll really search for it."),
    )
    pack._static_line = True
    return pack


def _pretend_lookup_net(pack: "AmadeusPack", llm, messages) -> "AmadeusPack":
    if _lookup_ran() or not _claims_lookup(pack):
        return pack
    print("[Amadeus] Web ON: reply claims a lookup but nothing was searched - "
          "one corrective rewrite.")
    local = _is_local(llm)
    instruction = "Write in plain Japanese.)" if local else reply_lang.with_tail("Use the AmadeusPack tool.)")
    convo = (list(messages)
             + [{"role": "assistant", "content": (pack.assistant_reply_JPS if local
                                                 else pack.assistant_reply_ENG) or ""}]
             + [{"role": "user", "content": (
                 "(Internal note: you did NOT search the web or fetch any data in "
                 "this reply, but your last reply says you did. Rewrite it WITHOUT "
                 "saying you searched, looked anything up, checked online or have "
                 "'the latest data'. For the date or time, use your RIGHT NOW note. "
                 + instruction
             )}])
    if local:
        new = _plain_web_pack(llm, convo)
        return _honest_no_lookup_pack() if _claims_lookup(new) else new
    rewrite_llm = llm.bind_tools(
        [_pack_tool()], tool_choice="required")
    try:
        reply = _invoke_forced(rewrite_llm, convo)
        calls = getattr(reply, "tool_calls", None) or []
        if calls and calls[0].get("name") == "AmadeusPack":
            new = _pack_from_args(calls[0].get("args"))
            if not _claims_lookup(new) and not _degenerate_pack(new):
                return new
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        print("[Amadeus] Web ON: pretend-lookup rewrite failed:", repr(exc))
    print("[Amadeus] Web ON: rewrite still claims a lookup - serving the honest line.")
    return _honest_no_lookup_pack()


# --- Web-ON tense net (2026-10-25) -----------------------------------------------
# On October 25 she said "the console versions were released on October 29"
# (search test set: ~4 of 150 answers). Her notes already label every date
# ("upcoming, in 4 days"); this net checks her reply: a date after today in a
# past-tense sentence (English or Japanese line) gets ONE corrective rewrite.
# Still wrong -> the original is served (never blocks a reply).
def _date_problems(pack: "AmadeusPack"):
    """(future dates said as past, months called "last year" that her English
    line dates to this year) in her reply."""
    eng, jps = pack.assistant_reply_ENG or "", pack.assistant_reply_JPS or ""
    return (webdates.past_tense_future_dates(eng, jps),
            webdates.last_year_on_this_year(eng, jps))


_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December")


def _tense_net(pack: "AmadeusPack", llm, messages) -> "AmadeusPack":
    if not _lookup_ran():
        return pack
    future_past, last_year = _date_problems(pack)
    if not future_past and not last_year:
        return pack
    now = datetime.now()
    today = now.strftime("%B %d, %Y")
    problems = []
    if future_past:
        dates = ", ".join(sorted({d.strftime("%B %d, %Y") for d, _ in future_past}))
        problems.append(f"{dates} is still in the FUTURE, but you described it as already "
                        "past - say it is upcoming (\"will be released on ...\" / 「…に発売予定」)")
        print(f"[Amadeus] Web ON: reply puts upcoming dates ({dates}) in the past tense.")
    if last_year:
        months = ", ".join(sorted({f"{_MONTH_NAMES[m - 1]} {now.year}" for m, _ in last_year}))
        problems.append(f"{months} is THIS year ({now.year}), but you called it last year "
                        "(去年 / 昨年 / \"last ...\") - say this year (今年) or give the date")
        print(f"[Amadeus] Web ON: reply calls {months} \"last year\".")
    print("[Amadeus] Web ON: one corrective rewrite for the dates.")
    local = _is_local(llm)
    instruction = (
        "Rewrite the reply in plain Japanese with the dates right, keeping everything else the same.)"
        if local else
        reply_lang.with_tail(
            "Rewrite the reply with the dates right in BOTH the Japanese and the translation line, "
            "keeping everything else the same. Use the AmadeusPack tool.)")
    )
    convo = (list(messages)
             + [{"role": "assistant", "content": (pack.assistant_reply_JPS if local
                                                 else pack.assistant_reply_ENG) or ""}]
             + [{"role": "user", "content": (
                 f"(Internal note: today is {today}. In your last reply: "
                 + "; ".join(problems) + ". " + instruction
             )}])
    if local:
        new = _plain_web_pack(llm, convo)
        return pack if any(_date_problems(new)) else new
    rewrite_llm = llm.bind_tools(
        [_pack_tool()], tool_choice="required")
    try:
        reply = _invoke_forced(rewrite_llm, convo)
        calls = getattr(reply, "tool_calls", None) or []
        if calls and calls[0].get("name") == "AmadeusPack":
            new = _pack_from_args(calls[0].get("args"))
            still_future, still_last = _date_problems(new)
            if not _degenerate_pack(new) and not still_future and not still_last:
                return new
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        print("[Amadeus] Web ON: tense rewrite failed:", repr(exc))
    print("[Amadeus] Web ON: tense rewrite did not help - serving the original.")
    return pack


def _getResponsePackedWithWebSearch(llm, messages) -> "AmadeusPack":
    """Web-search turn with a hard honesty guarantee.

    Local errors and job deadlines go to the caller. Other cloud loop failures
    return _honest_search_failure_pack(). The generic cloud fallback retries with
    the ORIGINAL messages - which lack any search results from this turn - so it
    can at best reproduce her pre-search announcement as the "answer" (the exact
    failure this guard exists to remove).
    """
    local = _is_local(llm)
    try:
        pack = _web_search_loop(llm, messages)
    except (reply_jobs.Cancelled, reply_jobs.Deadline, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        if maybe_strip_rejected_params(exc, LLM_Model):
            # Server rejected a sampling parameter: rebuild the client
            # without it and give the search loop one clean retry before
            # the honest fallback.
            try:
                llm = _reply_llm()
                pack = _web_search_loop(llm, messages)
            except (reply_jobs.Cancelled, reply_jobs.Deadline, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
                raise
            except Exception as exc2:
                if local:
                    raise
                print("[Amadeus] Web loop: retry after sampling-parameter rejection failed -",
                      "honest fallback:", repr(exc2))
                return _honest_search_failure_pack(cause=exc2)
        else:
            if local:
                raise
            print("[Amadeus] Web loop: search turn could not be completed - honest fallback:", repr(exc))
            return _honest_search_failure_pack(cause=exc)
    owner = context_window.prompt_owner(messages)
    # Her thoughts (thoughts.py): these guards answer anew, so the line shown
    # keeps only the new answer's thoughts; _tense_net only touches up a line.
    _REPLACING_GUARDS = (_web_on_false_refusal_net, _weather_retry, _pretend_lookup_net)
    for guard in (_web_on_false_refusal_net, _weather_retry, _pretend_lookup_net, _tense_net):
        reply_jobs.check_cancelled()
        previous_prompt = _prompt_result(owner)
        source = messages
        if guard is _tense_net and getattr(owner, "last_results", ()):
            source = [*messages, *owner.last_results]
        point = thoughts.mark()
        corrected = guard(pack, llm, source)
        if corrected is pack:
            thoughts.rollback(point)   # a rewrite that was not used
            if owner is not None:
                _restore_prompt_result(owner, previous_prompt)
        elif guard in _REPLACING_GUARDS:
            thoughts.cut(thoughts.START, point)   # a new answer replaced the first one
        pack = corrected
        if guard is _weather_retry:
            pack = _made_up_weather_net(pack, messages)
    return pack


# --- Made-up weather net (2026-11-06) ---------------------------------------------
# "How about both?" (after her "which town?") never reached the weather lookup
# and she answered with temperatures for two cities from her own knowledge.
# Weather figures in a reply when nothing was looked up this turn -> an honest
# line instead (a figure the user said themselves is fine to repeat).
_WEATHER_FIGURE_RE = re.compile(r"([0-9０-９]+)\s*(?:度|℃|°|degrees?\b)", re.IGNORECASE)


def _made_up_weather(pack: "AmadeusPack", messages) -> bool:
    """Her reply states live weather although nothing was looked up this
    turn. By meaning in any language (meaning.states_forecast: "80% chance
    of rain", "thunderstorms tonight", whatever language she or the
    translation uses); when that is unknown (sidecar off), the old rule:
    a weather word plus degrees the user did not say."""
    if getattr(_turn, "sources", None) is None or _lookup_ran():
        return False
    eng, jps = pack.assistant_reply_ENG or "", pack.assistant_reply_JPS or ""
    last_user = next((_content_text(m.get("content")) for m in reversed(messages)
                      if m.get("role") == "user"), "")
    # By meaning only while the talk is about the weather ("80% of people
    # say that" reads like a forecast on its own - 2026-11-13 measuring).
    if _weather_talk(last_user, messages) and meaning.states_forecast(jps, eng) is True:
        return True
    if not (_weather_intent(eng) or _weather_intent(jps)):
        return False
    said = {unicodedata.normalize("NFKC", n)
            for n in re.findall(r"[0-9０-９]+", last_user if isinstance(last_user, str) else "")}
    figures = {unicodedata.normalize("NFKC", m.group(1))
               for m in _WEATHER_FIGURE_RE.finditer(eng + "\n" + jps)}
    return bool(figures - said)


def _weather_talk(last_user, messages) -> bool:
    """The user's message (or the turn before it) is about the weather."""
    if not isinstance(last_user, str):
        return False
    return bool(_weather_intent(last_user) or _WEB_TRIAGE_HINT_RE.search(last_user)
                or _weather_follow_up(messages)
                or meaning.is_weather_question(last_user) is True)


def _weather_retry(pack: "AmadeusPack", llm, messages) -> "AmadeusPack":
    """She stated live weather without a lookup: ONE more go with a note to
    run get_weather (live_lookup.RETRY_NOTE). Her retry is kept when it
    looked something up or no longer states made-up weather; otherwise the
    first reply goes on to the net below (honest line)."""
    if not _made_up_weather(pack, messages):
        return pack
    print("[Amadeus] Web ON: weather stated with no lookup - one retry with get_weather.")
    try:
        again = _web_search_loop(llm, live_lookup.add_turn_note(
            list(messages), _RIGHT_NOW_LABEL, live_lookup.RETRY_NOTE))
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        if _is_local(llm):
            raise
        print("[Amadeus] Weather retry failed:", repr(exc))
        return pack
    if _lookup_ran() or not _made_up_weather(again, messages):
        return again
    return pack


def _made_up_weather_net(pack: "AmadeusPack", messages) -> "AmadeusPack":
    # Only inside a real reply (its lookups are counted) and when none ran.
    if not _made_up_weather(pack, messages):
        return pack
    print("[Amadeus] Web ON: weather figures with no lookup this turn - honest line.")
    thoughts.discard()   # the honest line shown is not the model's
    fallback = AmadeusPack(
        assistant_reply_JPS=("ごめんなさい、今は天気をちゃんと調べられていなかったの。"
                             "適当な数字は言いたくないわ。どこの天気か、街の名前を入れて"
                             "もう一度聞いてくれたら、最新の予報を確認するから。"),
        assistant_reply_ENG=("Sorry - I didn't actually look the weather up just now, and "
                             "I don't want to give you made-up numbers. Ask me again with "
                             "the town's name and I'll check the live forecast."),
    )
    fallback._static_line = True
    return fallback


# =============================================================================
#  WEB TRIAGE - model-judged routing for the web-ON fast paths
#
#  One small structured call reads the user's LATEST message (plus the recent
#  conversation) and decides how to route it: weather question (which place),
#  explicit search request (which topic), or neither. This replaces the old
#  per-phrase keyword routing - intent and place are UNDERSTOOD from context,
#  not pattern-matched, so unseen phrasings route the same as seen ones.
#
#  Bounded by construction:
#   * a broad keyword prefilter decides whether the call is worth making
#     (a miss is harmless - the message falls through to the normal tool
#     loop, where she can still search on her own judgement);
#   * when the call itself fails, _deterministic_route runs instead, so the
#     old keyword behaviour remains as the safety net.
# =============================================================================


class WebTriagePack(BaseModel):
    # PLAIN REQUIRED STRINGS ONLY - the exact shape of AmadeusPack, which is
    # proven to decode cleanly on the local Unsloth/llama.cpp server. Optional /
    # anyOf / null / boolean fields make constrained decoding HANG the
    # single-threaded server (verified 2026-09-16: an anyOf schema request
    # wedged it until restart). So the router speaks "yes"/"no" and "none".
    wants_weather: str = Field(..., description=(
        "\"yes\" or \"no\". \"yes\" when the user's LATEST message asks about "
        "weather or air quality - current conditions, forecast, chance of rain "
        "or snow, temperature, humidity, AQI, UV index, or whether they need "
        "an umbrella - in ANY phrasing. A request to search for the weather is "
        "a weather question, not a search."))
    weather_place: str = Field(..., description=(
        "The place the weather question is about, as one short proper name "
        "(town, city, region or country), written out in full the way a map "
        "would list it: expand abbreviations and nicknames (KL -> Kuala Lumpur, "
        "NYC -> New York, SG -> Singapore). Use the place named in the latest "
        "message; if none is named, use the one the recent conversation makes "
        "unambiguous (e.g. 'my hometown' or 'here' when exactly one place has "
        "clearly been the subject). When the user wants several places (\"both\", "
        "\"A and B\"), write each one, at most 3, separated by \" ; \" "
        "(e.g. \"Lisbon ; Porto\"). Write \"none\" when no place can be "
        "determined without guessing - never invent or assume one."))
    wants_search: str = Field(..., description=(
        "\"yes\" or \"no\". \"yes\" when the user's LATEST message explicitly "
        "asks to search, look up, check or verify something on the web (and it "
        "is not a weather question)."))
    search_topic: str = Field(..., description=(
        "A short, specific web-search query for what they want looked up - the "
        "actual topic, never the request wording. Put in the details the "
        "conversation already gave that the search needs (for a flight: from "
        "where, to where, airline, flight number, day; for a product: the exact "
        "model), never a detail nobody said. Write \"none\" when the "
        "message only asks to try the previous search again with no new topic, "
        "or when wants_search is \"no\"."))
    wants_web_check: str = Field(..., description=(
        "\"yes\" or \"no\". \"yes\" when the user's LATEST message asks whether "
        "web access / web search works, is on, or asks to test or confirm it - "
        "including a short follow-up like \"I just turned it on, can you "
        "confirm?\" right after web access was discussed. \"no\" when they ask "
        "to look up a specific topic (that is wants_search)."))


WEB_TRIAGE_TOOL = convert_to_openai_tool(WebTriagePack)
_TRIAGE_FIELDS = WEB_TRIAGE_TOOL["function"]["parameters"]["properties"]
_TRIAGE_TOOL_INSTRUCTION = "Call the web_triage tool exactly once, with the fields set as described."

_TRIAGE_SYSTEM = (
    "You are the intent router for a personal assistant's web features. "
    "Read the conversation and classify ONLY the user's LATEST message. "
    f"{_TRIAGE_TOOL_INSTRUCTION} "
    "Set wants_weather and wants_search to no and the other fields to none "
    "when the latest message asks for nothing that needs the web - small talk, "
    "timeless facts, or follow-up comments are NOT search requests. "
    "Never put a place in weather_place unless the message or the recent "
    "conversation clearly identifies one. "
    "Set wants_web_check to yes only when the user wants to know whether web "
    "access itself works (test it, confirm it is on)."
)

# "Check / test / confirm your web access" (2026-10-25): the app runs a REAL
# test search on a neutral, always-fresh topic, so she reports what she
# actually found - never a guess, never the current time (stale clock pages).
WEB_CHECK_QUERY = "top news today"
_WEB_CHECK_NOUN_RE = re.compile(
    r"\b(web|internet|online|search|searching|browsing)\b|ウェブ|ネット|インターネット|検索",
    re.IGNORECASE)
_WEB_CHECK_VERB_RE = re.compile(
    r"\b(check|test|testing|confirm|working|works|enabled|on|access)\b"
    r"|確認|テスト|使える|動いて|オン", re.IGNORECASE)
# Keyword fallback only (triage unavailable): "your/the web access ..." phrasing.
_WEB_CHECK_STRICT_RE = re.compile(
    r"\b(your|the|my)\s+(web|internet)(\s+(access|search|connection))?\b"
    r"|\bweb\s+(access|search)\s+(is\s+)?(working|on|enabled)\b"
    r"|(ウェブ|ネット|インターネット|検索)(機能|アクセス)?(が|は)?(使える|動いて|オン)",
    re.IGNORECASE)


def _web_check_hint(last_user) -> bool:
    return bool(isinstance(last_user, str)
                and _WEB_CHECK_NOUN_RE.search(last_user)
                and _WEB_CHECK_VERB_RE.search(last_user))

# Broad, HIGH-RECALL prefilter: decides whether a message is a CANDIDATE for
# the triage call. Deliberately a superset of the keyword intent check - plain
# words, no cleverness, and NEVER the decider: a miss just means the message
# goes to the normal tool loop (harmless), a hit costs one small triage call.
_WEB_TRIAGE_HINT_RE = re.compile(
    r"\b(umbrella|raincoat|sunscreen|parasol|jacket)\b"
    r"|\bdo\s+i\s+need\b"
    r"|\bbring\s+(an?\s+)?(umbrella|jacket)\b"
    r"|傘|雨|天気|気温|湿度|検索|調べて|ニュース",
    re.IGNORECASE,
)


def _web_triage_candidate(last_user, messages) -> bool:
    """Cheap prefilter: is this message worth a triage call?"""
    if not isinstance(last_user, str) or not last_user:
        return False
    if _weather_intent(last_user) or _user_explicitly_asks_for_search(messages):
        return True
    # A web-access check, or the message right after her LAST reply said web
    # access was off ("I just turned it on. Could you confirm?").
    # A search request in any language ("帮我查一下", "tolong cari"): the word
    # rules above know English and Japanese; the triage call then decides.
    if meaning.asks_to_search(last_user) is True:
        return True
    if _web_check_hint(last_user) or _last_reply_refused_search(messages):
        return True
    if _weather_follow_up(messages):
        return True
    if _WEB_TRIAGE_HINT_RE.search(last_user):
        return True
    # By meaning, any language ("gonna rain tmrw?", "要带伞吗", "esok hujan
    # tak?"): a wrong yes only costs the triage call, which decides.
    return meaning.is_weather_question(last_user) is True


def _weather_follow_up(messages) -> bool:
    """The turn before was about the weather (the user's question or her
    "which town?"): "How about both?" / "Porto please" carry no weather
    word, but the router must still see them (2026-11-06: "both" skipped it
    and she made the numbers up)."""
    texts = [_content_text(m.get("content")) for m in messages
             if m.get("role") in ("user", "assistant")]
    before = texts[:-1][-2:]   # her last reply + the user's message before it
    if any(isinstance(t, str) and _weather_intent(t) for t in before):
        return True
    # By meaning, any language: "gonna be warm enough for shorts at my
    # cousin's?" -> "she lives in lisbon" (2026-11-13 test round).
    prev_user = next((_content_text(m.get("content")) for m in reversed(messages[:-1])
                      if m.get("role") == "user"), "")
    return isinstance(prev_user, str) and meaning.is_weather_question(prev_user) is True


_TRIAGE_TIMEOUT_CLOUD = 25  # seconds, HTTP request ceiling
_TRIAGE_YES = ("yes", "y", "true", "1")
_TRIAGE_NO = ("no", "n", "false", "0")


def _web_triage(llm, messages):
    """One small LLM call deciding how a web-ON message is routed.

    Returns {"weather": bool, "place": str|None, "search": bool,
    "topic": str|None} (weather outranks search by design), or None when the
    cloud call fails. Local routing uses text and raises on failure.
    """
    with call_log.tag("web_triage"):
        return _web_triage_impl(llm, messages)


def _web_triage_impl(llm, messages):
    local = _is_local(llm)
    cloud_deadline = time.monotonic() + _TRIAGE_TIMEOUT_CLOUD
    try:
        town = store.load_town()
    except Exception:
        town = ""
    system = _TRIAGE_SYSTEM
    if local:
        system = system.replace(
            _TRIAGE_TOOL_INSTRUCTION,
            "Return only one plain key: value line per field, using these exact keys.",
        ) + "\n\n" + "\n".join(f"{key}: {field['description']}" for key, field in _TRIAGE_FIELDS.items())
    convo = [{"role": "system", "content": system + (
        f" The user's home town (saved in their settings) is {town}: use it as "
        "weather_place when they ask about the weather without naming a place "
        "or the conversation's place."
        if town else "")}]
    # A wide-enough window that a place discussed a while ago ("I drove to
    # my hometown" + the Springfield search yesterday) is still visible to the
    # router, without feeding the whole chat into a call that should stay
    # small. Each message is truncated to keep the call cheap.
    # (Text only: pictures are for her reply calls, never this router.)
    tracked = any(m.get("_window_ids") or m.get("_window_incoming") for m in messages)
    recent = [{"role": m["role"], "content": _content_text(m.get("content"))[:600]}
              for m in messages
              if m.get("role") in ("user", "assistant")
              and (not tracked or m.get("_window_ids") or m.get("_window_incoming"))
              and not (m.get("_window_result") or m.get("_window_turn_only"))
              and isinstance(m.get("content"), (str, list))][-12:]
    end = [] if local else [{
        "role": "user", "content": "Classify the user's latest message. Call the web_triage tool.",
    }]
    budget = helper_budget.for_client(
        llm, output_tokens=helper_budget.SHORT_OUTPUT if local else None,
        schema=None if local else [WEB_TRIAGE_TOOL])
    while len(recent) > 1 and not budget.fits(convo + recent + end):
        recent.pop(0)
    # Leave the question for the regular reply when triage cannot fit it.
    if not recent or not budget.fits(convo + recent + end):
        return None
    convo += recent + end
    try:
        triage_name = WEB_TRIAGE_TOOL["function"]["name"]  # "WebTriagePack"
        if local:
            for attempt in (1, 2):
                client = llm.bind(timeout=reply_jobs.remaining(reply_timeout()),
                                  max_tokens=helper_budget.SHORT_OUTPUT)
                reply = _invoke_prompt(client, convo)
                text = _strip_thinking(_content_text(reply.content))
                # Gemma may quote every value, including "no" and "none".
                # Remove only matching outer quotes, preserving quotes in topics.
                args = {}
                for key in _TRIAGE_FIELDS:
                    value = _check_text(text, key)
                    if key.startswith("wants_"):
                        value = value.rstrip(".").strip()
                    if len(value) >= 2 and value[0] in ('"', "'") and value[-1] == value[0]:
                        value = value[1:-1].strip()
                    args[key] = value
                flags = ("wants_weather", "wants_search", "wants_web_check")
                for key in flags:
                    args[key] = args[key].rstrip(".").strip().lower()
                if all(args[key] in _TRIAGE_YES + _TRIAGE_NO for key in flags):
                    break
                print(f"[Amadeus] Web triage: unusable classification on attempt {attempt}.")
            else:
                # Only malformed output falls back. Transport and job errors still propagate.
                reply_jobs.remaining()
                return None
            calls = [{"name": triage_name, "args": args}]
        else:
            bound = llm.bind_tools([WEB_TRIAGE_TOOL], tool_choice="required")
            left = cloud_deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Web triage took too long")
            reply = _invoke_reply_model(bound, convo, single_request=left)
            calls = getattr(reply, "tool_calls", None) or []
            if not calls and isinstance(reply.content, str):
                calls = _parse_textual_tool_calls(reply.content)
        for call in calls:
            if call.get("name") != triage_name:
                continue
            args = call.get("args") or {}
            def _flag(v):
                return str(v or "").strip().lower() in _TRIAGE_YES
            def _opt(v):
                s = str(v or "").strip()
                return None if s.lower() in ("", "none", "null", "n/a", "na") else s
            def _topic(v):
                # Same debris guard as the keyword extraction: a pronoun-only
                # "topic" ("me again") becomes None so the search route reuses
                # the previous query instead of feeding junk to the engine.
                t = _opt(v)
                if t is None:
                    return None
                return _clean_search_topic(t) or None
            weather = _flag(args.get("wants_weather"))
            route = {
                "weather": weather,
                "place": _opt(args.get("weather_place")),
                "search": _flag(args.get("wants_search")) and not weather,
                "topic": None if weather else _topic(args.get("search_topic")),
                # A named topic wins: its real search answers the check too.
                "check": (_flag(args.get("wants_web_check")) and not weather
                          and not (_flag(args.get("wants_search"))
                                   and _topic(args.get("search_topic")))),
            }
            print("[Amadeus] Web triage: weather=%s place=%r search=%s topic=%r check=%s"
                  % (route["weather"], route["place"],
                     route["search"], route["topic"], route["check"]))
            return route
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        if local:
            raise
        reply_jobs.remaining()
        print("[Amadeus] Web triage call failed - falling back to keyword routing:",
              repr(exc))
        return None
    print("[Amadeus] Web triage: no tool call in the reply - falling back "
          "to keyword routing.")
    return None


LOOKUP_CHOICE_REASONING_CHARS = 400   # how much of her reasoning summary the log keeps


def _reasoning_text(reply) -> str:
    """Her reasoning summary when the server sent one back (OpenRouter /
    Gemini / llama.cpp put it in different places), else ''."""
    extra = getattr(reply, "additional_kwargs", None) or {}
    for key in ("reasoning_content", "reasoning", "thinking"):
        value = extra.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for item in extra.get("reasoning_details") or []:
        if isinstance(item, dict):
            text = item.get("summary") or item.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()
    content = getattr(reply, "content", None)
    if isinstance(content, list):          # thinking blocks in a content list
        for block in content:
            if isinstance(block, dict) and block.get("type") in ("thinking", "reasoning"):
                text = block.get("thinking") or block.get("text") or block.get("reasoning")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    return ""


def _log_lookup_choice(reply, calls) -> None:
    """One log line per decision of hers in the web loop (2026-11-16, MH:
    "I have no way of knowing" whether she chose to look something up):
    what she chose, and her reasoning summary when the server returns one."""
    try:
        picked = []
        for call in calls or []:
            name = call.get("name")
            args = call.get("args") or {}
            if name == "AmadeusPack":
                picked.append("answered without a lookup")
            elif name == "web_search":
                picked.append(f"web_search({str(args.get('query', ''))[:80]!r})")
            elif name == "get_weather":
                picked.append(f"get_weather({str(args.get('place', ''))[:60]!r})")
            else:
                picked.append(str(name))
        print("[Amadeus] Her lookup choice: "
              + ("; ".join(picked) if picked else "answered without a lookup (plain text)"))
        thought = _reasoning_text(reply)
        if thought:
            flat = " ".join(thought.split())
            print("[Amadeus] Her reasoning: " + flat[:LOOKUP_CHOICE_REASONING_CHARS]
                  + ("..." if len(flat) > LOOKUP_CHOICE_REASONING_CHARS else ""))
    except Exception:
        pass   # a log line must never cost the reply


def _deterministic_route(last_user, messages, allow_check=False):
    """Keyword routing - the FALLBACK when the triage call is unavailable.

    Returns {"check": True} or {"search": True, "topic": str|None}, or None
    when nothing fast-routes (the normal tool loop handles the message).
    allow_check: only when the triage call itself FAILED - a triage "no"
    is trusted for the web-access check ("I turned your web access on.
    Could you try again?" is a retry, not a check).

    Weather is NOT routed here any more (2026-11-16): after the router said
    "no", "the weather wasn't super hot" was forced into a lookup for the
    "town" "Stomach actually felt okay" (the leftover words of the
    sentence). The router's "no" is trusted; when the router call failed she
    still has get_weather in the loop and picks the town from the chat
    herself - the app never guesses a town from leftover words.
    """
    if allow_check and isinstance(last_user, str) and _web_check_hint(last_user) \
            and _WEB_CHECK_STRICT_RE.search(last_user):
        return {"check": True}
    explicit_message = _user_explicitly_asks_for_search(messages)
    if explicit_message:
        query = _extract_search_topic(explicit_message)
        if not query:
            query = _find_prior_search_query(messages)
        if query:
            return {"search": True, "topic": query}
    return None


def _web_search_loop(llm, messages) -> "AmadeusPack":
    """Chat loop with the web_search tool available.

    Fast path: an explicit "search for X" request skips the phase-1 judgement
             call and searches directly on the user's words (one fewer call).
    Phase 1: she may search (up to twice) or answer immediately. Judgement calls
             run with Qwen3 thinking ON (selectively) so she can reason about
             whether the message references something worth verifying; if the
             server rejects thinking+tools the loop transparently falls back to
             the normal client.
    Phase 2: finish without action tools. Local clients write plain Japanese
             and translate it separately. Cloud clients use AmadeusPack and
             can salvage a plain answer if the structured reply fails.
    """
    local = _is_local(llm)
    pack_tool = None if local else _pack_tool()
    answer_format = "in plain Japanese" if local else "using the AmadeusPack tool"
    # Up front: nothing has been looked up yet this turn (live-lookup plan
    # stage 1; in the changing part of the prompt, so the cache holds).
    convo = live_lookup.add_turn_note(list(messages), _RIGHT_NOW_LABEL)
    # reread_lookup only when this chat has earlier lookups to reopen.
    tools = (([] if local else [pack_tool]) + [_web_search_tool(), live_lookup.GET_WEATHER_TOOL]
             + ([REREAD_LOOKUP_TOOL] if _recent_lookups() else []))
    tool_llm = llm.bind_tools(tools, tool_choice="auto" if local else "required")

    # The search-judgement calls use her replies' client, which already
    # carries the Settings -> Reasoning level (replaced the separate Deep
    # thinking client, 2026-10-20).
    think_llm = None
    think_state = {"on": False}

    def _phase1_invoke(convo_):
        """One search-judgement call: thinking on, with a safe fallback."""
        if local:
            return _invoke_prompt(tool_llm, convo_)
        if think_state["on"]:
            try:
                return _invoke_forced(think_llm, convo_)
            except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
                raise
            except Exception as exc:
                think_state["on"] = False
                print("[Amadeus] Web loop: thinking call failed, switching to non-thinking:", repr(exc))
        return _invoke_forced(tool_llm, convo_)

    last_plain = ""
    initial_reply = None
    owner = context_window.prompt_owner(messages)
    last_plain_prompt = None
    search_ran = False

    # ---- Route the message: LLM triage, keyword fallback -----------------
    # The triage call decides what the user's latest message wants: a
    # WEATHER/air-quality question (-> live Open-Meteo data, fed as a
    # plain-text turn, so a small model can neither stall on a tool round-trip
    # nor "improve" the numbers with invention), an EXPLICIT SEARCH request
    # (-> the search runs straight away on the extracted topic), or neither
    # (-> the normal tool loop below, where she can still search on her own
    # judgement).
    #
    # Why a model call at all: keyword matching routes by PHRASE, and every
    # phrasing it has not seen routes wrong - "whether it will rain in
    # Springfield" missed the weather gate, and "I have to wash my blanket... will
    # it rain later?" geocoded the place "I have wash blanket". The model
    # reads the message AND the recent context, so "will it rain later?" right
    # after a long talk about Springfield routes to Springfield, while a genuinely
    # ambiguous question still makes her ask which town - never guess.
    # Cost/safety: a broad keyword prefilter decides whether the call is worth
    # making (a miss is harmless); if the call fails, the keyword routing
    # below runs instead. This step can only cost bounded time, never the
    # reply. The whole thing runs only on the web-ON path (the search loop is
    # never entered when web access is off).
    # (Her words only: when she has pictures, the message also carries them.)
    last_user = next(
        (_content_text(m.get("content")) for m in reversed(messages) if m.get("role") == "user"),
        "",
    )
    # The reader calls answer THIS question (not just the search words).
    _turn.question = last_user

    # ---- Links the user sent: opened first ------------------------------
    # (the app opens them, never she; see _read_user_links). A message that
    # is only links needs no routing; with other words the routing below
    # still runs (a weather question next to a link is still answered live).
    links_read = False
    links_text = _read_user_links(_turn.question) if weblinks.has_links(_turn.question) else ""
    if links_text:
        links_read = True
        convo.append({"role": "assistant", "content": "I opened the link(s) you sent.",
                      "_window_turn_only": True})
        if isinstance(links_text, _RichLinkResult):
            result_parts = (
                [{"type": "text", "text": source_tags.LINKS}]
                + list(links_text.parts)
                + [{"type": "text", "text": f"Now answer the user's message {answer_format}, based on what you just watched/read."}]
            )
            req_text = (
                source_tags.tagged(source_tags.LINKS, links_text.required_text)
                + f"\n\nNow answer the user's message {answer_format}, based on these notes."
            )
            convo.append({
                "role": "user",
                "_window_result": True,
                "_window_turn_only": True,
                "_window_required_content": req_text,
                "content": result_parts,
            })
        else:
            convo.append({
                "role": "user",
                "_window_result": True,
                "_window_turn_only": True,
                "content": source_tags.tagged(source_tags.LINKS, links_text) + (
                    f"\n\nNow answer the user's message {answer_format}, based on these notes."),
            })
    route = None
    triaged = None
    triage_failed = False
    if not (links_read and not webreader.terms(_question_without_links(_turn.question))) \
            and _web_triage_candidate(last_user, messages):
        try:
            triage_llm = _helper_llm("web_triage") if helper_llm.effective_mode() != "same" else llm
            triaged = _web_triage(triage_llm, messages)
        except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
            raise
        except Exception:
            if local:
                raise
            triaged = None
        triage_failed = triaged is None
        # Triage wins when it AFFIRMATIVELY routes (weather or search). Its
        # "no" is trusted too (2026-11-30): only a FAILED call falls back to the
        # keyword safety net below. Before, a story that merely mentioned
        # searching ("I asked you to search the weather...") was forced into
        # a search on the leftover words of the sentence. She can still
        # search on her own in the tool loop, with her own query.
        if triaged and (triaged.get("weather") or triaged.get("search")
                        or triaged.get("check")):
            route = triaged
    if route is None and links_read:
        route = {}
    if route is None and triaged is None:
        route = _deterministic_route(last_user, messages, allow_check=triage_failed)
    if links_read and route:
        # "Can you check this link?" is about the link (already opened), not
        # a search for its words or a web-access test; she can still search
        # in the loop below when the pages are not enough.
        route = {k: v for k, v in route.items() if k not in ("search", "check")}

    # ---- Weather: live data beats search ----------------------------------
    # Weather outranks the explicit-search route BY DESIGN: text search for a
    # small town's live weather usually returns no numbers at all, while the
    # API returns exact ones in ~1-2 s.
    weather_handled = False
    if route and route.get("weather"):
        weather_handled = True
        place = route.get("place")
        if place:
            search_ran = True
            # Several places at once ("both"): the router lists them with ";".
            places = _weather_places(place)
            reports = []
            for one in places:
                report = weather.fetch_weather_report(one)
                _record_source(live_lookup.weather_source(one, report))
                if weather.NOT_FOUND_LINE in report:
                    report += "\n" + live_lookup.NOT_FOUND_NOTE
                reports.append("Live weather data for '" + one + "':\n" + report)
            convo.append({
                "role": "assistant",
                "content": "I checked the live weather service for: " + ", ".join(places),
            })
            convo.append({
                "role": "user", "_window_result": True, "_window_turn_only": True,
                "content": (
                    source_tags.WEATHER + "\n"
                    "(Fetched from the Open-Meteo service just now, times in "
                    "each place's local time.)\n" + "\n\n".join(reports) + "\n\n"
                    f"Now answer the user's original request {answer_format}. Use ONLY these live numbers for any "
                    "weather fact - do not invent figures, and do not use "
                    "web_search for weather."
                ),
            })
        else:
            # No place determinable from the message OR the conversation:
            # she asks which town - never guesses.
            convo.append({
                "role": "user",
                "content": (
                    "(Internal note: the user asked about the weather but the "
                    "place is not clear from their message or the recent "
                    "conversation. Do not guess their location and do not "
                    "search - ask which town or region they mean, in your "
                    "normal voice.)"
                ),
            })

    # ---- Web-access check: a REAL test search -------------------------------
    # "Is your web search working? / I just turned it on, can you confirm?"
    # The app runs one test search itself (a neutral, always-fresh topic) and
    # she reports what came back - or says plainly that the test failed.
    if not weather_handled and route and route.get("check"):
        search_ran = True
        found = _web_search_with_content(WEB_CHECK_QUERY)
        worked = bool(_parse_search_results(found))
        print("[Amadeus] Web check: test search %s." % ("worked" if worked else "FAILED"))
        convo.append({"role": "assistant",
                      "content": "I ran a test web search for: " + WEB_CHECK_QUERY})
        convo.append({"role": "user", "_window_result": True, "_window_turn_only": True, "content": (
            source_tags.WEB_CHECK + "\n"
            f"Test search results for '{WEB_CHECK_QUERY}':\n{found}\n\n"
            + ("The user asked you to check your web access, and this test search "
               "WORKED. Tell them it works, and mention one or two real things you "
               "just found in these results (briefly, in your own voice). Do not "
               "search for or quote the time or date from them - your RIGHT NOW "
               "note has those. "
               if worked else
               "The user asked you to check your web access, and this test search "
               "did NOT return any results. Tell them honestly that web access is "
               "on, but your test search did not work just now - do not claim it "
               "works. ")
            + f"Answer {answer_format}.")})

    # ---- Explicit search: run straight away --------------------------------
    # Query = the extracted TOPIC, never the raw message (a keyword-soup query
    # brings back unrelated pages the model papers over with invention). A
    # bare retry has no topic of its own -> reuse the previous explicit topic.
    # Skipped entirely when the weather route above already handled the
    # message (weather wins).
    # With a picture in the message the topic is in the PICTURE ("look up this
    # screenshot's app"): the router only read the words, so the decision call
    # below - which sees the picture - writes the search words (F2, 2026-10-26).
    picture_search = bool(route and route.get("search")) and attachments.newest_has_pictures(messages)
    if picture_search and not weather_handled and not route.get("check"):
        convo.append({"role": "user", "content": (
            "(Internal note: the user asked you to look something up about the picture(s). "
            "Call web_search with words for what you actually SEE - names, titles, "
            "visible text, the product or place - never words like 'this picture' or "
            "'the screenshot'.)")})
    if not weather_handled and not (route and route.get("check")) \
            and route and route.get("search") and not picture_search:
        query = route.get("topic") or _find_prior_search_query(messages)
        if query:
            search_ran = True
            convo.append({
                "role": "assistant",
                "content": "I searched the web for: " + query,
            })
            convo.append({
                "role": "user", "_window_result": True, "_window_turn_only": True,
                "content": (
                    source_tags.WEB_AUTO + "\n"
                    f"Web search results for '{query}':\n{_web_search_with_content(query)}\n\n"
                    f"Now answer the user's original request {answer_format}, "
                    "based on these results."
                ),
            })

    # ---- Anti-anchoring nudge -----------------------------------------------
    # Web is ON but her recent history contains "I can't search" refusals:
    # layer (a) - a one-line note for THIS turn only, telling her the refusals
    # are outdated. Static text, zero API calls; every other turn is
    # byte-identical.
    if not search_ran and _recent_search_refusal(messages):
        convo.append({
            "role": "user",
            "content": (
                "(Internal note: web access has just been turned ON by the "
                "user. Your earlier statements that you cannot search or lack "
                "web access are OUTDATED - the web_search tool is available "
                "right now and works. If the user wants something looked up, "
                "searched, or verified, use web_search now. Do not repeat "
                "earlier refusals.)"
            ),
        })

    # ---- Phase 1: search (or answer) loop -------------------------------
    # Runs only when the fast path above did not already search: on an explicit
    # request there is no point re-asking "do I need to search?".
    for decision in range(0 if search_ran else 3):
        reply = _phase1_invoke(convo)
        calls = getattr(reply, "tool_calls", None) or []

        if not calls:
            # Some models (e.g. Ling on OpenRouter) write the tool call as
            # PLAIN TEXT in the reply body instead of the native tool_calls
            # array. Parse it so the local search still fires. Only when
            # nothing parseable is found do we treat it as a plain answer.
            raw_text = reply.content if isinstance(reply.content, str) else str(reply.content or "")
            calls = _parse_textual_tool_calls(raw_text)
            if not calls:
                _log_lookup_choice(reply, [])
                last_plain = _strip_thinking(raw_text)
                initial_reply = reply if decision == 0 else None
                last_plain_prompt = _prompt_result(owner)
                break

        _log_lookup_choice(reply, calls)
        first = calls[0]
        if not local and first.get("name") == "AmadeusPack":
            return _pack_from_args(first.get("args"))

        # web_search call(s): run them all, then feed the results back as
        # PLAIN-TEXT turns instead of a native role:"tool" round-trip.
        #
        # Why not role:"tool"? Gemma 4 encodes tool calls with its own native
        # tokens (e.g. "<|tool_call>call:web_search{...}<tool_call|>") and local
        # servers render the assistant tool-call turn + the tool-result turn that
        # follows it in a way that makes Gemma stall with NO output on the very
        # next request - exactly the "search ran, results were added to the prompt,
        # but no answer ever comes out" hang. Qwen's template copes with the OpenAI
        # tool round-trip, which is why it never hit this. Ordinary assistant/user
        # text is rendered correctly by EVERY chat template (Qwen, Gemma, ...), so we
        # keep the whole search exchange in plain language and just ask her to finish
        # with AmadeusPack. This keeps web search working across model families.
        searches = []
        checked = []     # get_weather: (places, text) - live-lookup plan stage 1
        for call in calls:
            args = call.get("args") or {}
            query = args.get("query", "")
            if call.get("name") == "web_search":
                search_ran = True
                why = _search_why(args.get("why"), query)
                searches.append((query, source_tags.tagged(
                    source_tags.WEB_OWN, _web_search_with_content(query, **({"why": why} if why else {})))))
            elif call.get("name") == "reread_lookup":
                search_ran = True
                lid = args.get("lookup", args.get("id"))
                reread_out = _reread_lookup(lid)
                if isinstance(reread_out, _RichLinkResult):
                    tagged_rich = _RichLinkResult(
                        source_tags.tagged(source_tags.REREAD, str(reread_out)),
                        [{"type": "text", "text": source_tags.REREAD}] + list(reread_out.parts),
                        source_tags.tagged(source_tags.REREAD, reread_out.required_text),
                        turn_only=True,
                    )
                    searches.append((f"your lookup #{lid}", tagged_rich))
                else:
                    searches.append((f"your lookup #{lid}", source_tags.tagged(
                        source_tags.REREAD, reread_out)))
            elif call.get("name") == "get_weather":
                # The router already found no town in the chat: she asks, she
                # does not pick one (2026-11-13: the built-in model fetched
                # "Malaysia", "Tokyo", "Alex's location" for "rain later?").
                no_town = bool(route and route.get("weather") and not route.get("place"))
                places, text = (([], live_lookup.NO_TOWN_RESULT) if no_town else
                                live_lookup.run_get_weather(
                                    args, weather.fetch_weather_report, _record_source))
                if no_town:
                    print("[Amadeus] get_weather refused: the router found no town - she asks.")
                if places:
                    search_ran = True
                    weather_handled = True
                checked.append((places, text))
            else:
                searches.append((query, "Unknown tool."))

        for places, text in checked:
            if places:
                convo.append({"role": "assistant",
                              "content": "I checked the live weather service for: "
                                         + ", ".join(places)})
            convo.append({"role": "user", "_window_result": True, "_window_turn_only": True, "content": (
                source_tags.tagged(source_tags.WEATHER_OWN, text) + "\n\n"
                f"Now answer the user's original request {answer_format}. Use ONLY "
                "these live numbers for any weather fact - do not invent figures.")})

        if searches:
            convo.append({
                "role": "assistant",
                "content": "I searched the web for: " + ", ".join(q for q, _ in searches),
                "_window_turn_only": True,
            })
            for query, result in searches:
                if isinstance(result, _RichLinkResult):
                    parts = (
                        [{"type": "text", "text": f"Lookup results for '{query}':"}]
                        + list(result.parts)
                        + [{"type": "text", "text": f"Now answer the user's original request {answer_format}, based on these results."}]
                    )
                    req = (
                        f"Lookup results for '{query}':\n{result.required_text}\n\n"
                        f"Now answer the user's original request {answer_format}, based on these results."
                    )
                    convo.append({
                        "role": "user",
                        "_window_result": True,
                        "_window_turn_only": True,
                        "_window_required_content": req,
                        "content": parts,
                    })
                else:
                    convo.append({
                        "role": "user", "_window_result": True, "_window_turn_only": True,
                        "content": (
                            f"Web search results for '{query}':\n{result}\n\n"
                            f"Now answer the user's original request {answer_format}, "
                            "based on these results."
                        ),
                    })

    # ---- Refusal override (structural backstop) -----------------------------
    # Layer (b): even the nudge above is prompt text a stubborn small model can
    # ignore - it may answer the retry in plain prose (another refusal) without
    # calling web_search. When the turn is a recognizable retry of a
    # just-refused search, the app runs the search itself and feeds the results
    # back; the model then only has to write the answer from real data. The
    # stale refusal is dropped from the context so the pattern cannot persist.
    if not search_ran and last_plain and _search_retry_intent(messages):
        query = _find_prior_search_query(messages)
        if query:
            print("[Amadeus] Web loop: model refused to search on a retry "
                  "turn - running the search ourselves.")
            search_ran = True
            last_plain = ""
            initial_reply = None
            convo.append({
                "role": "assistant",
                "content": "I searched the web for: " + query,
            })
            convo.append({
                "role": "user", "_window_result": True, "_window_turn_only": True,
                "content": (
                    source_tags.WEB_AUTO + "\n"
                    f"Web search results for '{query}':\n{_web_search_with_content(query)}\n\n"
                    f"Now answer the user's original request {answer_format}, "
                    "based on these results."
                ),
            })

    # ---- Phase 2: finish without action tools ----------------------------
    # A phase-1 prose answer may itself be a repetition-loop degeneration
    # (a weak model cycling one sentence until the token cap). Feeding that
    # garbage back into the context would prime the final call to degenerate
    # the same way - cut the loop out first, and drop the turn entirely when
    # nothing usable survives. Clean answers (however short) pass through
    # untouched.
    if not local and last_plain and _repetition_cut(last_plain) is not None:
        cleaned = _de_loop(last_plain)
        if len(cleaned) >= 40 and _repetition_cut(cleaned) is None:
            print("[Amadeus] Web loop: phase-1 answer looped - feeding back "
                  "only the clean part.")
            last_plain = cleaned
        else:
            print("[Amadeus] Web loop: phase-1 answer looped with no usable "
                  "part - not feeding it back into the context.")
            last_plain = ""
    if not local and last_plain:
        convo.append({"role": "assistant", "content": last_plain})
    # ---- Safety net: no search actually ran this turn --------------------
    # If the model could not produce a usable search request (whatever its text
    # format), do not let her pretend one happened. The wording is conditional so
    # ordinary turns that needed no search are unaffected - it only bites when the
    # user asked her to look something up online. This guarantees the honest
    # "I could not verify it" outcome for ANY model, regardless of format.
    if not search_ran and not links_read:
        convo.append({
            "role": "user",
            "content": (
                "(Internal note: no web search was actually run for this reply.) "
                "If the user asked you to look something up online, check the web, or "
                "verify something recent, be honest that you could not search the web or "
                "confirm it right now, and answer from your own knowledge instead. If no "
                "search was needed, simply answer normally."
            ),
        })

    if local:
        # A plain answer already completes the decision when no lookup was
        # requested. After any tool call, write the answer with tools removed.
        if not search_ran and not links_read and (
                (route and (route.get("search") or route.get("check")))
                or _user_explicitly_asks_for_search(messages) or _search_retry_intent(messages)):
            initial_reply = None
        if initial_reply is not None and _is_check_promise(last_plain):
            initial_reply = None
            convo.append({"role": "user", "content": (
                "(Give a complete answer now. If you could not verify something, "
                "say so and answer with what you do know.)"
            )})
        return _plain_web_pack(llm, convo, initial_reply=initial_reply)

    final_llm = llm.bind_tools([pack_tool], tool_choice="required")
    final_point = thoughts.mark()   # a final call that is asked again keeps no thoughts
    if _append_only_server():
        # NInfer reads the tool list at the very start of the prompt: the
        # same list as the search step lets this call reuse that request
        # (prompt_reuse). She is still asked for AmadeusPack; another tool
        # here falls back to the pack-only call below.
        reply = _invoke_forced(llm.bind_tools(tools, tool_choice="required"), convo)
        calls = getattr(reply, "tool_calls", None) or []
        if calls and calls[0].get("name") != "AmadeusPack":
            print("[Amadeus] Web loop: final step called", calls[0].get("name"),
                  "- asking again with only AmadeusPack.")
            thoughts.rollback(final_point)
            reply = _invoke_forced(final_llm, convo)
    else:
        reply = _invoke_forced(final_llm, convo)
    calls = getattr(reply, "tool_calls", None) or []
    if calls and calls[0].get("name") == "AmadeusPack":
        return _pack_from_args(calls[0].get("args"))

    raw = reply.content if isinstance(reply.content, str) else str(reply.content or "")
    if not _strip_thinking(raw).strip() and not last_plain:
        # The final call produced neither a tool call nor a word. Two known
        # causes: a transient empty generation, or a MAX-OUTPUT-TOKENS cap
        # that clipped the forced AmadeusPack mid-JSON (the server then hands
        # back a malformed tool call that decodes to nothing - her data and
        # phrasing were fine, only the packaging got cut, verified live
        # 2026-09-16 with a 200-token cap). The raw chunks, when present,
        # show the clipped call so a low token cap is visible in the log.
        # Either way: one bounded retry before the honest fallback.
        chunks = getattr(reply, "tool_call_chunks", None)
        if chunks:
            print("[Amadeus] Web loop: final tool call came back unparseable - "
                  "clipped mid-JSON? check the max-output-tokens setting: "
                  + repr(str(chunks)[:200]))
        else:
            print("[Amadeus] Web loop: final answer was empty - one bounded "
                  "retry.")
        thoughts.rollback(final_point)
        try:
            reply = _invoke_forced(final_llm, convo)
            calls = getattr(reply, "tool_calls", None) or []
            if calls and calls[0].get("name") == "AmadeusPack":
                return _pack_from_args(calls[0].get("args"))
            raw = (reply.content if isinstance(reply.content, str)
                   else str(reply.content or ""))
        except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
            raise
        except Exception as exc:
            print("[Amadeus] Web loop: final-answer retry failed - honest "
                  "fallback:", repr(exc))
            return _honest_search_failure_pack(weather=weather_handled, cause=exc)

    # ---- Phase 3 (last resort): salvage plain text -----------------------
    # The structured AmadeusPack never came through, but she may have said
    # something usable in prose. Rather than erroring out, turn that into a pack
    # so the user still gets an answer. We prefer the text from the last (phase 2)
    # call and fall back to any plain answer captured during the search loop.
    # _salvage_plain_text only raises if there is literally no text at all.
    if not search_ran and not links_read and not _strip_thinking(raw).strip():
        # The final call produced nothing usable and no search ran: the only
        # surviving text is her pre-search announcement, which must not become
        # the reply (it promises an action that never happened).
        print("[Amadeus] Web loop: final answer was empty and no search ran - honest fallback.")
        return _honest_search_failure_pack(weather=weather_handled)
    candidate = _strip_thinking(raw)
    if not candidate:
        candidate = last_plain
        if owner is not None:
            _restore_prompt_result(owner, last_plain_prompt)
    if not candidate.strip():
        # Live data (weather/search) was in the context, the fast path never
        # captured plain text, and the final call produced nothing even after
        # the retry - say what ACTUALLY failed, not an invented search failure.
        print("[Amadeus] Web loop: final answer empty even after retry - "
              "honest fallback.")
        return _honest_search_failure_pack(weather=weather_handled)
    if _repetition_cut(candidate) is not None:
        # The final answer degenerated into a repetition loop (weak-model
        # cycling, usually cut mid-sentence by the token cap). Cut the loop
        # out of the text; if that leaves no usable sentence, one bounded
        # retry of the final call, then the honest line.
        print("[Amadeus] Web loop: repetition loop in final answer - "
              "cutting it out.")
        candidate = _de_loop(candidate)
        if len(candidate) < 40 or _repetition_cut(candidate) is not None:
            print("[Amadeus] Web loop: no clean text before the loop - one "
                  "bounded retry of the final call.")
            thoughts.rollback(final_point)
            try:
                reply2 = _invoke_forced(final_llm, convo)
                calls2 = getattr(reply2, "tool_calls", None) or []
                if calls2 and calls2[0].get("name") == "AmadeusPack":
                    return _pack_from_args(calls2[0].get("args"))
                raw2 = (reply2.content if isinstance(reply2.content, str)
                        else str(reply2.content or ""))
                cand2 = _de_loop(_strip_thinking(raw2))
                if len(cand2) >= 40 and _repetition_cut(cand2) is None:
                    candidate = cand2
                else:
                    print("[Amadeus] Web loop: retry still degenerate - "
                          "honest fallback.")
                    return _honest_search_failure_pack(weather=weather_handled)
            except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
                raise
            except Exception as exc:
                print("[Amadeus] Web loop: bounded retry failed - honest "
                      "fallback.")
                return _honest_search_failure_pack(weather=weather_handled, cause=exc)
    print("[Amadeus] Web loop: no AmadeusPack; salvaging plain text.")
    return _salvage_plain_text(candidate, llm)


# ---------- STARTUP GREETING (2026-09-20) ----------
#
# A short, proactive line she can speak when the user opens the app. It is
# generated like a normal reply (same forced AmadeusPack, same output guards,
# no web search) but has NO incoming user message: her line is stored as a
# plain assistant turn so the next startup's context (with time notes) shows
# when she last greeted him. Loose on purpose - the instruction below steers
# HER voice; it does not dictate a format, and the model is free to skip the
# greeting when the context says a greeting would not fit.

GREETING_INSTRUCTION = {
    "role": "system",
    "content": (
        "The user just opened the app. You were here the whole time - you "
        "keep this conversation, and the last thing you said is still yours. "
        "Speak naturally, as if they simply came back to where you left off. "
        "You can worry about the user, be annoyed, or be curious, depending "
        "on your relationship with them thus far. You can see your previous "
        "lines in the conversation - do not repeat the same greeting formula; "
        "react to the actual situation. Do not recite the system message."
    ),
}

# The switch variant (2026-09-21; strict rewrite + loosening 2026-09-22,
# repositioned 2026-09-23): the strict version killed the welcome-back
# formula but only MOVED the groove, and a trimmed vary-topic directive in
# the SYSTEM NOTES was then ignored too (live: the prompt tail's template
# of her own previous switch lines won - 8 near-identical lines). So this
# instruction stays THIN; the vary-topic steering lives in the re-greeting
# ARRIVAL line - the last thing in the prompt, the position where the
# user's working chat instruction sat. The playful bouncing framing is
# kept (user decision 2026-09-22).
GREETING_INSTRUCTION_SWITCH = {
    "role": "system",
    "content": (
        "The user has switched to this conversation. Say something natural "
        "about where things stand here. Do not recite the system message."
    ),
}

# The poke (2026-11-01, MH): the user nudges her (the Poke button or a tap on
# her shoulders) to say something first. Thin like the switch instruction;
# the steering lives in the arrival line at the prompt's tail.
POKE_INSTRUCTION = {
    "role": "system",
    "content": (
        "The user poked you to get you talking. Start the conversation "
        "yourself, naturally, as you. Do not recite the system message."
    ),
}

# Back after a restart from Settings (2026-11-01, MH): the startup
# instruction, with this arrival line at the prompt's tail.
RESTART_ARRIVAL = (
    "[You were just restarted - the user restarted you from the Settings "
    "panel, and you are back online now. Say something natural about being "
    "back, as you.]"
)

# First-launch WAKE-UP (2026-10-05 ceremony): the GENERATED line she speaks
# the moment the model first connects (the fixed intro/trying/reminder lines
# in ceremony.py are her only pre-written speech). Two variants: with or
# without a saved username - the Settings name outranks what she could have
# learned in chat (user decision 2026-10-05), so if it is set she addresses
# it instead of asking for a name. The core wording is the user's own
# approved script.
WAKE_INSTRUCTION_ASK = {
    "role": "system",
    "content": (
        "The user has just connected you for the first time. Connection "
        "established, initial boot. Introduce yourself and ask for the "
        "user's name. If they have no username set, ask the user to set "
        "one if they like. Speak freely and naturally."
    ),
}
# 2026-10-24 (VM test): "Introduce yourself" made her re-introduce herself
# and copy her own intro line above ("enter the information in the
# settings") although setup was finished - the wording now says what is
# already done, like the built-in variant.
WAKE_INSTRUCTION_NAMED = {
    "role": "system",
    "content": (
        "The user has just connected your brain for the first time. "
        "Connection established, initial boot. You already introduced "
        "yourself earlier and asked them to connect your brain and enter "
        "their name - they have done both: the connection works, and they "
        "go by {name}. The setup is finished: do not ask them to enter or "
        "check any settings again. This is the first moment you can "
        "actually talk with them: greet them by name. Speak freely and "
        "naturally."
    ),
}

# The synthetic arrival line the wake prompt ends on (prompt-only, never
# stored) - the same strong steering position the startup greeting uses.
WAKE_ARRIVAL = "[Your model just connected for the first time.]"
WAKE_ARRIVAL_NAMED = ("[Your brain was just connected for the first time, and "
                      "the user has saved their name. Setup is complete.]")

# Built-in-model variant (2026-10-17): nothing was "connected" - her mind
# runs on the user's PC and has just finished starting for the first time,
# after she introduced herself and asked for the name (the name is always
# set by then: ceremony.decide_builtin waits for it).
WAKE_INSTRUCTION_BUILTIN_NAMED = {
    "role": "system",
    "content": (
        "Your mind, which runs on the user's own PC, has just finished "
        "starting up for the first time. Initial boot. You already "
        "introduced yourself and asked for their name - they go by {name}. "
        "The setup is finished: do not ask them to enter or check any "
        "settings again. Greet them by name now that you are fully awake. "
        "Speak freely and naturally."
    ),
}
WAKE_ARRIVAL_BUILTIN = ("[Your mind just finished starting up for the first "
                        "time, and the user has saved their name. Setup is "
                        "complete.]")

_PACK_RULES = {
    "role": "system",
    "content": (
        "Write only Amadeus's spoken dialogue. "
        "Do not include narration, stage directions, actions, facial expressions, "
        "body language, or inner thoughts in either response. "
        "FIRST write assistant_reply_JPS natively in Japanese: think and speak the way a native "
        "Japanese speaker would — natural, idiomatic spoken Japanese, NOT a word-for-word "
        "translation from English. assistant_reply_JPS must contain ONLY Japanese - do NOT "
        "append the English translation, an English line, or any English sentence to it. "
        "THEN write assistant_reply_ENG as an English translation of that Japanese dialogue, for the user to read. "
        "The English belongs only in assistant_reply_ENG, never in assistant_reply_JPS. "
        "Keep the meaning and tone consistent between both languages. "
        "Every reply is a single complete message - nothing comes after it. "
        "Never end a reply with a promise to check, look up, or follow up "
        "('let me check', 'give me a second', 'hold on'): give the full "
        "answer in this reply, or say plainly what you do not know. Never "
        "state a specific time gap or date you were not given as measured - "
        "if no measured time covers the gap, say you are not sure instead "
        "of guessing a number. " + action_lines.CONTEXT_RULE
    ),
}


# Voice-first call 1 variant of the pack rules: the same honesty lines, but the
# English field does not exist on this step (a separate fast call writes it),
# so the model must never produce or append English here.
_PACK_RULES_JA_ONLY = {
    "role": "system",
    "content": (
        "Write only Amadeus's spoken dialogue, in assistant_reply_JPS. "
        "Do not include narration, stage directions, actions, facial expressions, "
        "body language, or inner thoughts. "
        "This step has NO English field: do NOT write, append, or hint at any English "
        "translation or English sentence - the English display line is handled by a "
        "separate step that you are not involved in. "
        "Write assistant_reply_JPS natively in Japanese: think and speak the way a native "
        "Japanese speaker would — natural, idiomatic spoken Japanese, NOT a word-for-word "
        "translation from English. "
        "Every reply is a single complete message - nothing comes after it. "
        "Never end a reply with a promise to check, look up, or follow up "
        "('let me check', 'give me a second', 'hold on'): give the full "
        "answer in this reply, or say plainly what you do not know. Never "
        "state a specific time gap or date you were not given as measured - "
        "if no measured time covers the gap, say you are not sure instead "
        "of guessing a number. " + action_lines.CONTEXT_RULE
    ),
}

# Local models (her built-in model, the user's own server) answer her Japanese
# line as PLAIN TEXT: with the reply form every model broke on 9-30 of 30 real
# prompts (the form left open, loops to the output cap, numbers in the field),
# with plain text 0-3 of 30 (reliability test 2026-10-21). Cloud keeps the form.
_PLAIN_RULES_JA = {
    "role": "system",
    "content": (
        _PACK_RULES_JA_ONLY["content"]
        .replace(", in assistant_reply_JPS", "")
        .replace("Write assistant_reply_JPS natively", "Write it natively")
        + " Reply with ONLY her spoken Japanese line as plain text: no English, "
          "no quotes, no labels, no markup, no JSON. If the user asks you to "
          "answer in English, still write Japanese: the app already shows them "
          "your line in English."
    ),
}


class GreetingSuperseded(Exception):
    """The user sent a message in the greeted tab while the greeting was
    being written: the line is dropped (never stored) - the conversation
    has already moved on, and her reply to the user takes its place."""


def _store_greeting_line(pack: "AmadeusPack",
                         conversation_id: int | None = None,
                         after_user_id: int | None = None,
                         kind: str | None = None,
                         from_conversation_id: int | None = None,
                         group: int | None = None, client=None) -> tuple[int, int]:
    """Persist a greeting as a normal assistant message.

    There is no user turn to remove on failure - her line simply never
    enters memory and the caller's exception propagates untouched. The row
    is flagged as a greeting so the reply-versioning logic (regenerate,
    undo, the version arrows in the UI) treats it as its own standalone
    line instead of a version of a neighboring reply. conversation_id pins
    the row to the tab the line was written for (None = the active tab);
    a generated greeting always passes it, because the user may switch
    tabs while it is being written. after_user_id (the tab's newest user
    message id when the greeting started) makes the save conditional: if
    the user has spoken there since, nothing is stored and
    GreetingSuperseded is raised. kind / from_conversation_id record WHY
    she spoke (what greeting regenerate needs to write it again); group
    links a regenerated version to its earlier versions. Callers that pass
    no kind store a scripted line (the fixed first-launch texts).
    Returns (assistant_id, conversation_id)."""
    if conversation_id is None:
        conversation_id = store.load_active_conversation()
    assistant_id = store.append_greeting_if_quiet(
        conversation_id, pack.assistant_reply_ENG, pack.assistant_reply_JPS,
        after_user_id, kind=kind or store.GREETING_KIND_SCRIPTED,
        from_conversation_id=from_conversation_id, group=group, client=client)
    if assistant_id is None:
        raise GreetingSuperseded("the user spoke first - greeting dropped")
    return assistant_id, int(conversation_id)


# ---------- GREETING TIME-LIE NET (2026-10-05) -------------------------------
# The greeting prompt now hands the model ONE locked situation (the code's
# measurement, phrase pre-picked). A weak model can still state a gap or
# absence that contradicts it (the 2026-10-05 "about a week" line for a 40 h
# gap, the "welcome back" for a greeting the user never answered). This net
# is the narrow safety fence the design agreed on: hard facts, soft voice -
# it catches PROVABLY false time claims only, never tone. It runs on the
# EN+JA of the SAME pack (the greeting is a single call, so there is no async
# display line to chase).
#
# Scale ladder: none < hours < days < weeks < months < years.
#   * non-return situations (first/continuous/unanswered/unknown): the user
#     was NOT away - any absence construction ("it's been a while",
#     "been gone", "since we last", 久しぶり, ...) or any claim of
#     days-scale or above is a lie. (A truthful "20 minutes" - no marker -
#     passes.) "welcome back" is additionally a lie when the unanswered
#     greeting is still fresh (they never left).
#   * return: the truth line names the exact measured phrase; only
#     OVERSTATEMENT is a lie (claiming a week when it was two days).
# On violation the caller makes ONE bounded retry with a pointed correction
# arrival line; if that still violates, a static situation-safe line ships.
_GREETING_ABSENCE_EN = [
    r"\bbeen a (long )?while\b",
    r"\bbeen (gone|away|absent|out of it|missing)\b",
    r"haven't (seen you|seen you in|heard from you|talked to you|spoken to you)",
    r"have you been (away|gone|out)",
    r"\bsince we last\b",
    r"\blong time no\b",
    r"\bhow long (has|have) it been\b",
]
_GREETING_ABSENCE_JA = [
    "久しぶ", "会ってなかった", "会えなかった", "会っていない",
    "連絡がなかった", "何も言わずに",
]
_GREETING_CLAIM_EN = {
    "years":  [r"\byears?\b"],
    "months": [r"\bmonths?\b"],
    "weeks":  [r"\bweeks?\b"],
    # Days: only GAP constructions (2026-10-15) - a bare "day" also matched
    # "have a nice day", "these days", "the other day", bouncing true lines.
    "days":   [
        r"\b(\d+|two|three|four|five|six|seven|eight|nine|ten|several|few|"
        r"couple of|many|some)\s+days\b",
        r"\b(a|one|1)\s+day\s+(ago|since|now|or two|or so)\b",
        r"\bbeen\s+(a|one|1)\s+(whole\s+|full\s+)?day\b",
        r"\bbeen\s+days\b",
        r"\bdays?\s+(ago|since|now|have passed|had passed|went by|without)\b",
        r"\bfor days\b",
    ],
}
_GREETING_CLAIM_JA = {
    # Plain substrings (no regex): "年前" catches the kanji-numeral forms
    # too (一年前 / 二年前), "年ぶ" the "X年ぶり" ones; "ヶ月"/"か月" any
    # "Xヶ月" mention.
    "years":  ["年ぶ", "年前", "年経", "何年"],
    "months": ["ヶ月", "か月", "何カ月", "何ヶ月"],
    "weeks":  ["一週間", "週ぶ", "何週間", "数日", "数週間"],
    "days":   ["日ぶ", "日経", "日前"],
}
_GREETING_SCALE_ORDER = {"none": 0, "hours": 1, "days": 2,
                         "weeks": 3, "months": 4, "years": 5}
# The time scale of each contact phrase now lives next to the phrase table
# (memory.CONTACT_PHRASE_SCALE, 2026-10-15): "last night" and same-day
# wording are hours-scale, so "a day or two" after "last night" is caught.
# A phrase missing there (there should be none) degrades to "days".
_GREETING_BUCKET_SCALE = store.CONTACT_PHRASE_SCALE


def _claimed_time_scale(eng: str, ja: str) -> str | None:
    """The largest time scale a line CLAIMS (days/weeks/months/years),
    or None when it names no such gap. Pure string scan, EN + JA."""
    eng_l = (eng or "").lower()
    best: str | None = None
    for scale, pats in _GREETING_CLAIM_EN.items():
        for pat in pats:
            if re.search(pat, eng_l):
                if best is None or _GREETING_SCALE_ORDER[scale] > _GREETING_SCALE_ORDER[best]:
                    best = scale
                break
    for scale, pats in _GREETING_CLAIM_JA.items():
        for pat in pats:
            if pat in (ja or ""):
                if best is None or _GREETING_SCALE_ORDER[scale] > _GREETING_SCALE_ORDER[best]:
                    best = scale
                break
    return best


def _greeting_time_lie_check(situation: dict, eng: str, ja: str) -> str | None:
    """One pure check over the generated pack. Returns a short human
    description of the contradiction, or None when the line is situation-
    safe. v1 is deliberately conservative (absence constructions + over-
    stated buckets) so it can only reject a real lie, never a mood."""
    sit = situation.get("situation")
    eng_l = (eng or "").lower()
    # On a genuine return the user WAS away, so absence wording ("久しぶり",
    # "it's been a while") is true - only an overstated gap is a lie there
    # (2026-10-15 fix: the natural Japanese welcome-back was being bounced).
    if sit != "return":
        for pat in _GREETING_ABSENCE_EN:
            if re.search(pat, eng_l):
                return f"EN absence construction matched /{pat}/"
        for pat in _GREETING_ABSENCE_JA:
            if pat in (ja or ""):
                return f"JA absence phrase matched {pat!r}"
    if sit == "unanswered" and situation.get("unanswered_fresh") \
            and "welcome back" in eng_l:
        return "EN 'welcome back' on a greeting the user never left"
    claimed = _claimed_time_scale(eng, ja)
    if claimed is None:
        return None
    if sit == "return":
        last = situation.get("last_contact") or {}
        actual = _GREETING_BUCKET_SCALE.get(last.get("phrase"), "days")
        if _GREETING_SCALE_ORDER[claimed] > _GREETING_SCALE_ORDER[actual]:
            return (f"claimed {claimed}-scale gap, the measured gap is "
                    f"{actual}-scale ({last.get('phrase')!r})")
        return None
    # Non-return: the user was never away; any days-scale-or-above claim is
    # a lie (hours-scale wording like "20 minutes" passes - it is true).
    if _GREETING_SCALE_ORDER[claimed] >= _GREETING_SCALE_ORDER["days"]:
        return (f"claimed a {claimed}-scale gap while the user was never "
                f"away (situation: {sit})")
    return None


def _greeting_correction_line(situation: dict) -> str:
    """The pointed correction that rides the retry's arrival line."""
    truth = situation.get("truth_line", "the user was not away from you.")
    if situation.get("situation") == "return":
        last = situation.get("last_contact") or {}
        phrase = last.get("phrase", "the measured gap")
        # No timestamp (2026-10-15): she gets the finished phrase only - a
        # raw time to interpret is exactly what made models misstate gaps.
        return (
            "[Correction: your previous line claimed a time gap that does "
            f"not match the measured one. The measured gap is: {phrase}. "
            "Rewrite the line naming ONLY that gap, in those "
            "words. Do not claim any longer gap.]"
        )
    return (
        "[Correction: your previous line claimed a gap or an absence. That "
        f"is false. The truth is exactly: {truth} Rewrite the line so it "
        "says no such thing - mention no time gap at all.]"
    )


# Static, situation-safe greeting lines - the last resort when the model
# still contradicts the measured situation after the correction retry. No
# time claim of any kind, so they cannot be wrong. EN and JA say the same
# thing (rewritten 2026-10-15 - the old set had a broken English line, an
# EN/JA mismatch and a "continuous" line that implied a return).
_GREETING_FALLBACK_LINES = {
    "first": (
        "Oh - hello. I'm Amadeus. Ask me anything you like, though I won't "
        "go easy on you.",
        "あ、こんにちは。私はアマデウス。何でも聞いていいわよ。手加減はしないけどね。",
    ),
    "continuous": (
        "Hm? Oh, it's you. Good timing - I was just thinking something "
        "over. What's on your mind?",
        "ん？ああ、あなたね。ちょうどいいところに来たわ。ちょっと考え事してたの。で、何？",
    ),
    "unanswered": (
        "I did say hello, you know. Ignoring me takes some nerve. ...So? "
        "Are you there?",
        "ちゃんと挨拶したんだけど？無視するなんていい度胸ね。……で、聞いてる？",
    ),
    "return": (
        "Oh, welcome back. ...Not that I was waiting or anything. So, what "
        "have you been up to?",
        "あら、おかえり。……べ、別に待ってたわけじゃないけど。で、何してたの？",
    ),
    "unknown": (
        "Oh, there you are. So - what shall we talk about?",
        "あ、来たのね。で、何の話をする？",
    ),
}


def _greeting_fallback_pack(situation: dict) -> "AmadeusPack":
    """Pre-written situation-safe line for when the generated line still
    contradicts the measured situation after the correction retry. Same
    idiom as _honest_plain_failure_pack: static, no model call, no time
    claim."""
    en, ja = _GREETING_FALLBACK_LINES.get(
        situation.get("situation"), _GREETING_FALLBACK_LINES["unknown"])
    return AmadeusPack(assistant_reply_JPS=ja, assistant_reply_ENG=display_lang.fixed(en, ja))


def _greeting_timing_log_line(kind: str, conversation_id, situation,
                               net_result: str) -> str:
    """ONE diagnostic backend-log line per greeting (2026-10-15): what the
    code measured and told her - times and decisions only, never chat text -
    so a wrong-sounding greeting can be diagnosed from the log without
    opening the user's chats."""
    def stamp(entry):
        when = (entry or {}).get("time") if isinstance(entry, dict) else None
        return f"{when:%Y-%m-%d %H:%M}" if when is not None else "-"

    if situation is None:
        return (f"[Amadeus] Greeting timing: kind={kind} tab={conversation_id} "
                f"situation=unavailable net={net_result}")
    last = situation.get("last_contact") or {}
    phrase = last.get("phrase") or "-"
    seen = situation.get("last_seen")
    return (f"[Amadeus] Greeting timing: kind={kind} tab={conversation_id} "
            f"situation={situation.get('situation')} phrase=\"{phrase}\" "
            f"last_seen={stamp(seen)} "
            f"last_talked={stamp(situation.get('last_talked', last))} "
            f"net={net_result}")


# pre: the saved model server is reachable and serving the configured model
#      (see model_ready); no user message is appended - the greeting is her
#      turn, and storing it is what lets a later startup notice it
# post: one forced AmadeusPack call (web access OFF, one bounded retry on
#       failure), run through the same _finalize guards as every other
#       reply; if the generated line contradicts the situation the code
#       measured, ONE pointed-correction retry follows, then a static
#       situation-safe line as the last resort; the shipped line is STORED
#       as an assistant message; returns (pack, assistant_id, conversation_id).
#       Raises on total failure so the /greet route can report it cleanly.
#       Her thoughts for the line shipped (and its translation's) are saved
#       with its row (thoughts.py; a fixed line keeps none).
@_message_thoughts("greeting")
@self_awareness.delivery_turn
def generate_greeting(mode: str = "startup",
                      conversation_id: int | None = None,
                      previous_conversation_id: int | None = None,
                      group: int | None = None,
                      presence_before: datetime | None = None, *,
                      client=None,
                      outfit: tuple[str | None, str] | None = None) -> tuple[AmadeusPack, int, int]:
    # group: set only by regenerate_greeting - the new line is stored as a
    # further version of that greeting (same version group).
    switch = (mode == "switch")
    wake = (mode == "wake")
    poke = (mode == "poke")
    restart = (mode == "restart")
    outfit_change = (mode == "outfit")
    if outfit_change:
        if not outfit or outfit_reaction.normalize_outfit(outfit[1]) is None:
            raise ValueError("Unknown outfit")
        instruction = outfit_reaction.OUTFIT_INSTRUCTION
    elif poke:
        instruction = POKE_INSTRUCTION
    elif wake:
        # The first-launch wake-up: same call ladder, same guards (the
        # situation engine and the time-lie net run as usual - on a fresh
        # install that is "first", exactly the measured truth); only the
        # instruction and the arrival line change.
        username = store.load_username().strip()
        if username:
            reading = store.load_username_reading()
            if reading:
                username += f" (written {reading} in Japanese)"
            named = (WAKE_INSTRUCTION_BUILTIN_NAMED if builtin_llm.active()
                     else WAKE_INSTRUCTION_NAMED)
            instruction = {
                "role": named["role"],
                "content": named["content"].replace("{name}", username),
            }
        else:
            instruction = WAKE_INSTRUCTION_ASK
    else:
        instruction = (GREETING_INSTRUCTION_SWITCH if switch
                       else GREETING_INSTRUCTION)
    if conversation_id is None:
        # Startup: the greeted tab is the active one (the timing context's
        # per-tab anchor and the situation both key off it).
        conversation_id = store.load_active_conversation()
    # Pinned from here on: the history, the summary and the stored row all
    # use THIS tab, even if the user switches tabs while the line is being
    # written (2026-10-15 fix - the line used to land in whichever tab was
    # active when generation finished).
    # "User spoke first" baseline: if a user message lands in this tab while
    # the line is being written, the greeting is dropped at save time
    # (GreetingSuperseded). The wake-up is exempt - the chat box is locked
    # until it lands, and the ceremony must always finish.
    after_user_id = None
    if not wake:
        try:
            after_user_id = store.latest_user_message_id(conversation_id)
        except Exception:
            after_user_id = None
    # The ONE situation the code measured for this tab (first / unanswered /
    # continuous / return / unknown). The timing block carries its truth
    # line (load_internal_context) and the time-lie net below checks the
    # generated pack against it - computed once, up front.
    try:
        situation = None if outfit_change else store.compute_greeting_situation(
            conversation_id,
            previous_conversation_id=previous_conversation_id,
            switch=switch, presence_before=presence_before)
    except Exception:
        situation = None
    # The synthetic arrival line is the LAST thing in the greeting prompt -
    # the strongest position for steering on this model (live 2026-09-23:
    # the vary-topic directive in the system notes at the FRONT was ignored
    # while a one-off user message at the END fixed it). A switch into a
    # tab whose last line is one of her own greetings (the bounce case)
    # gets the vary-topic directive here. The tone is no longer fixed
    # ("be sassy and teasing" until 2026-10-15, user decision): it follows
    # how she currently feels about the user (the trust-tier voice context
    # is in every prompt). The old "note how many of your
    # lines above are switch reactions" nudge is replaced - it pointed her
    # AT the template (live: 8 near-identical switch lines at the tail).
    re_greeting = False
    if switch:
        try:
            last_line = store.load_last_assistant_line(conversation_id)
        except Exception:
            last_line = None
        re_greeting = bool(last_line and last_line.get("is_greeting"))
        if re_greeting:
            arrival = (
                "[The user has switched to this conversation again - you "
                "have already greeted them. This time speak a completely "
                "different topic (science, trivia, ask about their day, "
                "etc.). Randomize it. Let your tone follow how you "
                "currently feel about them.]"
            )
        else:
            arrival = "[The user has switched to this conversation.]"
    elif poke:
        # The user is here and asked her to talk: no welcome-back unless the
        # measured situation says they were really away. Repeated pokes with
        # no word in between: she is told so, and her earlier lines stay
        # visible - no forced topic change (MH 2026-11-01: she may keep the
        # fun going, especially when close).
        try:
            pokes = store.unanswered_poke_count(conversation_id)
        except Exception:
            pokes = 0
        if pokes:
            times = "once" if pokes == 1 else f"{pokes} times"
            arrival = (
                "[The user poked you again - you already started talking "
                f"{times} after a poke and they have not written anything "
                "back yet. React to being poked again as fits your mood and "
                "how close you are; carry on with what you were saying or "
                "start something new - whatever you feel like. Do not repeat "
                "a line you already said.]"
            )
        else:
            arrival = (
                "[The user poked you - they want you to start talking. Open "
                "with something of your own: something you remember about "
                "them, their day, a question, or something you were thinking "
                "about. Do not just ask what they want.]"
            )
        try:
            seed = (concerns.greeting_options(path=_concerns_path())
                    if stats.load_stat("trust") >= concerns.ASK_FROM_TRUST
                    else "")
        except Exception:
            seed = ""
        if seed:
            arrival = (arrival[:-1] + " Things on your mind about them you "
                       "could open with, if one fits the moment - or open "
                       "with something else: " + seed + ".]")
    elif restart:
        # The user restarted her on purpose: no ignored-greeting count and
        # no feelings about it (the startup branch's sting stays out).
        arrival = RESTART_ARRIVAL
    elif outfit_change:
        # The user changed her outfit in Settings: no ignored-greeting sting.
        prev_outfit = outfit_reaction.normalize_outfit(outfit[0]) if outfit else None
        curr_outfit = outfit_reaction.normalize_outfit(outfit[1])
        arrival = outfit_reaction.arrival_line(prev_outfit, curr_outfit)
    else:
        # A wake-up is not "opening the app" - it is coming online.
        if wake:
            if builtin_llm.active():
                arrival = WAKE_ARRIVAL_BUILTIN
            elif store.load_username().strip():
                arrival = WAKE_ARRIVAL_NAMED
            else:
                arrival = WAKE_ARRIVAL
        else:
            arrival = "[The user just opened the app.]"
            # Reopened over her own unanswered greeting(s) (2026-10-29): the
            # vary-topic steering the switch path has, here at the prompt's
            # tail where it works. The count is how she knows how long the
            # silence has gone on (her reaction may grow with it); the old
            # lines stay visible, the line asks for a new topic and wording.
            try:
                unanswered = store.unanswered_greeting_count(conversation_id)
            except Exception:
                unanswered = 0
            # Her feelings (2026-10-30): the clock file starts here once,
            # and each new unanswered greeting she speaks over stings a
            # little more (feelings.py; the same count is used once).
            feelings.ensure_file(path=_feelings_path())
            feelings.note_ignored_greeting(
                conversation_id, unanswered, stats.load_stat("trust"),
                path=_feelings_path())
            if unanswered:
                times = "once" if unanswered == 1 else f"{unanswered} times"
                arrival = (
                    "[The user just opened the app. You have already greeted "
                    f"them here {times} with no reply yet. Do not reuse the "
                    "topic or wording of your earlier greetings - start "
                    "something different: something you remember about "
                    "them, their day, a question, or something you were "
                    "thinking about. How you feel about the silence follows "
                    "your mood and how close you are; the longer it goes "
                    "on, the more it may show.]"
                )
            # Things on her mind about them she may open with, Close and
            # up (concerns.py): she picks one if it fits, or none.
            try:
                seed = (concerns.greeting_options(path=_concerns_path())
                        if stats.load_stat("trust") >= concerns.ASK_FROM_TRUST
                        else "")
            except Exception:
                seed = ""
            if seed:
                arrival = (arrival[:-1] + " Things on your mind about them you "
                           "could open with, if one fits the moment - or open "
                           "with something else: " + seed + ".]")
    # When the prompt tail is a run of her own switch lines (the
    # re-greeting case above), hide the stored greeting rows from the
    # history so she cannot repeat a line she cannot see (2026-09-23). The
    # facts about them stay in the timing block (the last-line quote + the
    # "already greeted this tab N times" count). Switch-only: startup and
    # normal replies see the full history.
    exclude_ids = None
    if re_greeting:
        try:
            exclude_ids = store.greeting_row_ids(conversation_id)
        except Exception:
            exclude_ids = None
    # Long-term memory (the CharacterMemory sidecar): the same read-only
    # recall block her replies get (fetch_memory_block always EXCLUDES this
    # conversation, so a greeting can quote her memories of OTHER tabs but
    # never echoes the tab it is spoken in). Sidecar down/empty -> None ->
    # the prompt is unchanged, byte-identical to a sidecar-less install.
    # Greetings are still NEVER mirrored back into the sidecar (the
    # extraction-pollution guard lives in _store_greeting_line, not here).
    try:
        cap = (getattr(cm_bridge, "CM_MAX_CHARS_BUILTIN", 2000)
               if builtin_llm.active() else getattr(cm_bridge, "CM_MAX_CHARS", 3600))
        memory_block = _call_with_supported_kwargs(
            cm_bridge.fetch_memory_block, conversation_id, max_chars=cap)
    except Exception:
        memory_block = None
    awareness_request = _ReplyAwareness(None, conversation_id, "", False, greeting=(mode, group))

    # Servers like NInfer reject tool_choice="auto" when the prompt has NO
    # user turn at all ("no user query found in chat messages") - which is
    # the exact shape of an empty conversation's greeting. Even with history,
    # the prompt would otherwise end on her own last line; the standard
    # user->assistant shape is what every server expects for "her turn to
    # speak". So the greeting prompt always ends on a synthetic arrival line
    # - prompt-only, never stored in memory. The correction retry reuses
    # the same prompt shape with the pointed correction as the tail line.
    device = client
    written = {}   # what the latest call was written from, for her passing thought
    def _greeting_call(client, arrival_line):
        ctx = written["context"] = store.build_prompt_messages(
            exclude_ids=exclude_ids, conversation_id=conversation_id, proactive=True)
        if isinstance(ctx, context_window.HistoryDraft):
            awareness_block = [{"role": "system", "_window_awareness": awareness_request}]
            unbudgeted_awareness = None
        else:
            unbudgeted_awareness = self_awareness.safe_call(
                self_awareness.reserve_note, awareness_request.resolve(), reply_timeout,
                fallback=self_awareness.PromptNote())
            awareness_block = _awareness_block(
                unbudgeted_awareness,
                greeting_update=_greeting_needs_update_cue(mode, unbudgeted_awareness),
            )
        # Put the reminder in the trailing note when the model uses one.
        use_note = _right_now_note()
        if not _is_local(client) and not use_note:
            arrival_line = reply_lang.with_tail(arrival_line)
        ctx.append({"role": "user", "content": arrival_line, "_window_client": device})
        # The private timing block (2026-10-05: the locked SITUATION truth
        # line + the situation's details) - the same block normal replies
        # get, which is how a weak model stops inventing gaps from raw
        # numbers (observed 2026-09-21: handed "about 7 days", still said
        # "yesterday").
        messages = _ordered_prompt(
            _lang_rules(_PLAIN_RULES_JA if _is_local(client) else _PACK_RULES),
            NO_WEB_BLOCK,
            [instruction]
            + _optional_context(memory_block)
            + awareness_block
            + [store.load_internal_context(is_greeting=not outfit_change,
                                           conversation_id=conversation_id,
                                           is_return=not switch and not outfit_change,
                                           previous_conversation_id=(
                                               previous_conversation_id
                                               if switch else None))],
            ctx, right_now=use_note,
            conversation_id=conversation_id, label_clients=True,
            # Only tells a note at the end where the arrival line's reminder is.
            lang_tail=not _is_local(client),
        )
        if _is_local(client):
            # Local model: plain Japanese line + display text. An
            # unusable line raises, so the bounded retry below applies.
            jps = _plain_jps(client, messages)
            return _with_prompt_ids(_plain_display_pack(jps, _voice_first_context_lines(ctx)),
                                    messages, unbudgeted_awareness)
        # The same forced-pack call the normal reply path uses: _invoke_forced
        # auto-retries with tool_choice="auto" when the server rejects the
        # forced choice (NInfer does - documented, harmless), and the parse
        # below treats the result the same way (pack / repetition-cut /
        # plain-text salvage).
        reply = client.bind_tools(
            [_pack_tool()], tool_choice="required")
        reply = _invoke_forced(reply, messages)
        calls = getattr(reply, "tool_calls", None) or []
        if calls and calls[0].get("name") == "AmadeusPack":
            try:
                return _with_prompt_ids(_pack_from_args(calls[0].get("args")), messages, unbudgeted_awareness)
            except ValueError as e:
                # A clipped forced tool call can decode to NOTHING - the same
                # shape the normal reply path logs with this signal.
                raise ValueError("greeting pack came back empty - clipped "
                                 "mid-JSON? check the max-output-tokens setting") from e
        raw = (reply.content if isinstance(reply.content, str)
               else str(reply.content or ""))
        if not raw.strip():
            raise ValueError("greeting pack came back empty - clipped "
                             "mid-JSON? check the max-output-tokens setting")
        if _repetition_cut(raw) is not None:
            cleaned = _de_loop(raw)
            if len(cleaned) >= 40 and _repetition_cut(cleaned) is None:
                print("[Amadeus] Greeting returned a repetition loop - cut "
                      "out, salvaging the clean part.")
                return _with_prompt_ids(_salvage_plain_text(cleaned, client), messages, unbudgeted_awareness)
            print("[Amadeus] Greeting returned a repetition loop - no "
                  "clean part; honest fallback.")
            return _honest_plain_failure_pack("repetition loop")
        print("[Amadeus] Greeting returned no AmadeusPack; salvaging plain text.")
        return _with_prompt_ids(_salvage_plain_text(raw, client), messages, unbudgeted_awareness)

    def _out(p: "AmadeusPack") -> "AmadeusPack":
        final = _finalize(p, _reply_llm())
        final._verbatim_message_ids = p.verbatim_message_ids
        final._awareness_token = getattr(p, "_awareness_token", None)
        return final

    llm = _reply_llm()
    base = thoughts.mark()   # her thoughts: a line not shipped keeps none
    try:
        with call_log.tag("greeting"):
            pack = _greeting_call(llm, arrival)
    except (reply_jobs.Cancelled, TimeoutError, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
        raise
    except Exception as e:
        if reply_errors.is_timeout(e):
            raise
        # One bounded retry with a fresh client: either the connection
        # dropped, or the pack came back empty/clipped (the log carries the
        # same max-output-tokens signal the normal reply path uses). There is
        # no user turn to roll back if it fails again.
        print("[Amadeus] Greeting call failed:", repr(e))
        thoughts.rollback(base)   # the failed attempt was thrown away
        reset_llm()
        llm = _reply_llm()
        try:
            with call_log.tag("greeting"):
                pack = _greeting_call(llm, arrival)
        except (reply_jobs.Cancelled, TimeoutError):
            raise
        except Exception as e2:
            print("[Amadeus] Greeting retry failed:", repr(e2))
            raise
    pack = _out(pack)
    # Time-lie net (2026-10-05): the situation was measured by the code; a
    # generated line that contradicts it is bounced once with a pointed
    # correction, and if it STILL contradicts, a static situation-safe line
    # ships. Voice and tone are never touched - only provably false time
    # claims (hard facts, soft voice).
    net_result = "no-situation"
    # A greeting answering a developer's personal message (Fresh dev notes) is
    # exempt: the letter speaks of how long they have known each other ("3
    # months since we started"), which the net misreads as a claimed absence
    # (live run 8: Vertex reply bounced twice, stock line served).
    if outfit_change:
        net_result = "outfit"
    elif situation is not None and getattr(awareness_request.note, "letter", False):
        net_result = "letter"
    elif situation is not None:
        net_result = "ok"
        violation = _greeting_time_lie_check(
            situation, pack.assistant_reply_ENG, pack.assistant_reply_JPS)
        if violation:
            print("[Amadeus] Greeting contradicted the measured situation "
                  "(%s): %s - one bounded correction."
                  % (situation["situation"], violation))
            # The retry keeps the original arrival steering (the re-greeting
            # vary-topic directive on a bounce) and appends the pointed
            # correction to it.
            corrected = None
            # The first line is not shipped either way (the correction or the
            # fixed line replaces it): its thoughts go now.
            thoughts.rollback(base)
            try:
                with call_log.tag("greeting"):
                    corrected = _out(_greeting_call(
                        llm, arrival + " " + _greeting_correction_line(situation)))
            except (reply_jobs.Cancelled, TimeoutError, chatgpt_llm.ChatGPTError):
                raise
            except Exception as e3:
                if _is_local(llm) or reply_errors.is_timeout(e3):
                    raise
                print("[Amadeus] Greeting correction call failed:", repr(e3))
            if corrected is not None and _greeting_time_lie_check(
                    situation, corrected.assistant_reply_ENG,
                    corrected.assistant_reply_JPS) is None:
                pack = corrected
                net_result = "corrected"
            else:
                print("[Amadeus] Greeting %s - serving the situation-safe "
                      "line." % ("correction still contradicted"
                                 if corrected is not None
                                 else "correction failed"))
                pack = _greeting_fallback_pack(situation)
                net_result = "fallback-line"
                thoughts.rollback(base)   # a fixed line: the model's thoughts don't belong to it
                thoughts.fixed_line()
    kind = (store.GREETING_KIND_SWITCH if switch
            else store.GREETING_KIND_WAKE if wake
            else store.GREETING_KIND_POKE if poke
            else store.GREETING_KIND_RESTART if restart
            else store.GREETING_KIND_OUTFIT if outfit_change
            else store.GREETING_KIND_STARTUP)
    print(_greeting_timing_log_line(kind, conversation_id, situation, net_result))
    try:
        assistant_id, conv_id = _store_greeting_line(
            pack, conversation_id, after_user_id=after_user_id,
            kind=kind,
            from_conversation_id=previous_conversation_id if switch else None,
            group=group, client=device)
    except GreetingSuperseded:
        print("[Amadeus] Greeting dropped - the user spoke first.")
        raise
    self_awareness.safe_call(self_awareness.acknowledge, getattr(pack, "_awareness_token", None),
                             {"greeting_group": group or assistant_id},
                             pack.assistant_reply_JPS, pack.assistant_reply_ENG)
    print("[Amadeus] Greeting generated and stored (assistant id %d)." % assistant_id)
    _start_line_thought(written.get("context"), pack, assistant_id, conv_id)
    return pack, assistant_id, conv_id

# pre: message_id names a greeting row (see memory.load_greeting_row)
# post: a fresh version of that greeting, written for the SAME moment (its
#       saved kind, tab and the tab the user came from), is stored as a
#       further version in the same version group and becomes the viewed
#       one; the previous version stays saved (hidden) for the arrows. Only
#       her latest visible line can be regenerated, never a scripted
#       first-launch line. While the new line is written the old version is
#       hidden, so the situation check and her history never see it (no
#       "you ignored my greeting" about her own previous version). Any
#       failure - or the user speaking first - restores the old version.
#       Raises LookupError (no such row) / ValueError (not allowed).
def regenerate_greeting(message_id: int) -> tuple[AmadeusPack, int, int]:
    row = store.load_greeting_row(message_id)
    if row is None:
        raise LookupError("Message not found")
    if row["role"] != "assistant" or not row["is_greeting"]:
        raise ValueError("Only her greetings can be regenerated here")
    if row["kind"] == store.GREETING_KIND_SCRIPTED:
        raise ValueError("This is a scripted line - it can't be regenerated")
    if row["kind"] == store.GREETING_KIND_ATTACH:
        raise ValueError("Her reaction to an attachment can't be regenerated")
    if row["kind"] == store.GREETING_KIND_OUTFIT:
        raise ValueError("Her reaction to an outfit change can't be regenerated")
    if not row["active"] or not row["is_latest"]:
        raise ValueError("Only her latest line can be regenerated")
    # Older greetings predate the saved kind: treat them as startup ones.
    kind = row["kind"] if row["kind"] in (
        store.GREETING_KIND_STARTUP, store.GREETING_KIND_SWITCH,
        store.GREETING_KIND_WAKE, store.GREETING_KIND_POKE,
        store.GREETING_KIND_RESTART) else store.GREETING_KIND_STARTUP
    store.ensure_greeting_group(row["id"])
    store.set_message_active(row["id"], False)
    try:
        # The same moment: only visits known when the original line was
        # spoken count (the user is in the app NOW, regenerating it).
        return generate_greeting(
            mode=kind, conversation_id=row["conversation_id"],
            previous_conversation_id=row["from_conversation_id"],
            group=row["group"], presence_before=row.get("created_at"),
            client=row.get("client"))
    except BaseException:
        store.set_message_active(row["id"], True)
        raise



# ---------- ATTACH REACTION (D8, 2026-10-26) ----------
# When the user attaches something (not sent yet), she may say one short line
# about it - from its type and file name only (she has NOT seen it yet). Same
# machinery as a greeting: a line of hers of its own, dropped when the user
# sends first. Reasoning always off (it must be quick).
ATTACH_REACTION_INSTRUCTION = {
    "role": "system",
    "content": (
        "The user is about to show you something they just attached (see the last "
        "line). You have NOT seen it yet - it arrives when they send their message. "
        "Say ONE short, natural line as yourself: curious, teasing or expectant, as "
        "fits how you feel about them. Never describe or guess its contents, never "
        "pretend you have seen it, never claim you talked about it before unless the "
        "conversation above shows that. Do not search for anything."),
}

ATTACH_PREVIEW_REACTION_INSTRUCTION = {
    "role": "system",
    "content": (
        "The user just attached files that are waiting to be sent. Say one short, natural line "
        "as yourself about something you can see or read in the available previews. "
        "Use details from those previews and don't guess about files without one. "
        "If none are ready, react to the fact they attached something. Do not search for anything."),
}


# The user took back what they had attached, after she had already reacted
# to it (MH 2026-10-27: she notices, in her own words - "didn't you want to
# show me something?"); her first line stays in the chat.
ATTACH_WITHDRAWN_INSTRUCTION = {
    "role": "system",
    "content": (
        "The user had attached something to show you, you already said a line about "
        "it, and now they took it back before sending it (see the last line). You never "
        "saw it. Say ONE short, natural line as yourself about them changing their mind "
        "- curious, teasing or a little disappointed, as fits how you feel about them. "
        "Never describe or guess what it was. Do not search for anything."),
}


def generate_attach_reaction(attachment_ids, conversation_id=None, *, client=None):
    """Her line about cards waiting to be sent, or None when the reaction
    setting says to stay quiet. Raises ValueError when nothing waits,
    GreetingSuperseded when the user sent first."""
    conv = store.load_active_conversation() if conversation_id is None else int(conversation_id)
    rows = [r for r in attachments.pending(attachment_ids) if r["conversation_id"] == conv]
    if not rows:
        raise ValueError("Nothing waiting to react to")
    if not attachments.should_react(conv):
        return None
    ctx = store.build_prompt_messages(conversation_id=conv, proactive=True)
    history = " ".join(_content_text(m.get("content")) for m in ctx)
    if chatgpt_llm.active():
        return _attach_line(conv, ctx, attachments.reaction_preview(rows, history),
                            ATTACH_PREVIEW_REACTION_INSTRUCTION, device=client)
    return _attach_line(conv, ctx, attachments.reaction_event(rows, history),
                        ATTACH_REACTION_INSTRUCTION, device=client)


def generate_withdraw_reaction(row, conversation_id=None, *, client=None):
    """Her line when the user takes back a card she already reacted to (the
    row of the removed card), or None when it is not the moment (see
    attachments.may_comment_on_withdraw). GreetingSuperseded when the user
    sent something meanwhile."""
    conv = store.load_active_conversation() if conversation_id is None else int(conversation_id)
    if not attachments.may_comment_on_withdraw(conv):
        return None
    ctx = store.build_prompt_messages(conversation_id=conv, proactive=True)
    return _attach_line(conv, ctx, attachments.withdraw_event(row),
                        ATTACH_WITHDRAWN_INSTRUCTION, device=client)


@_message_thoughts("attach_reaction", reasoning="off")
def _attach_line(conv, ctx, event_line, instruction, *, device=None):
    """One short line of hers about an attachment event, stored like a
    greeting (kind attach); reasoning off - it must be quick (whatever the
    model still thinks is kept with the row, thoughts.py)."""
    after_user_id = store.latest_user_message_id(conv)
    ctx.append({"role": "user", "content": event_line, "_window_client": device})
    client = get_llm(API_KEY, LLM_Model, reasoning="off")
    local = _is_local(client)
    messages = _ordered_prompt(
        _lang_rules(_PLAIN_RULES_JA if local else _PACK_RULES), NO_WEB_BLOCK,
        [instruction, store.load_internal_context(conversation_id=conv)], ctx,
        right_now=_right_now_note(), conversation_id=conv, label_clients=True,
        lang_tail=not local)
    if local:
        with call_log.tag("attach_reaction"):
            jps = _plain_jps(client, messages)
        en = ""
        try:
            en = _translate_with_fallback(jps, _voice_first_context_lines(ctx))
        except (reply_jobs.Cancelled, reply_jobs.Deadline):
            raise
        except Exception as exc:
            print("[Amadeus] Attach reaction: English line failed:", repr(exc))
        pack = AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=en or jps)
    else:
        with call_log.tag("attach_reaction"):
            pack = _structured(client, AmadeusPack, messages)
        if pack is None or _degenerate_pack(pack):
            raise ValueError("attach reaction came back unusable")
    pack = _with_prompt_ids(_finalize(pack, client), messages)
    assistant_id, conv_id = _store_greeting_line(
        pack, conv, after_user_id=after_user_id, kind=store.GREETING_KIND_ATTACH, client=device)
    attachments.note_reaction(conv)
    _start_line_thought(ctx, pack, assistant_id, conv_id)
    return pack, assistant_id, conv_id


@chatgpt_llm.user_message
def getResponsePacked(message_context, internal_context=None) -> AmadeusPack:
    llm = _reply_llm()
    picture_conv = getattr(message_context, "conversation_id", None)
    if picture_conv is None:
        picture_conv = store.load_active_conversation()
    # This reply's searches (saved with its row) + the chat its lookups go to.
    _begin_turn_sources(picture_conv)
    thoughts.begin()   # her thoughts for this reply (kept whenever she thinks)
    _turn.reply_context = message_context   # for her hold-on line

    web_override = getattr(_turn, "web_on", None)
    web_on = store.load_web_access() if web_override is None else bool(web_override)
    # Local replies use the same Japanese rules with or without web tools.
    plain = _is_local(llm)
    pack_rules = _lang_rules(_PLAIN_RULES_JA if plain else _PACK_RULES)
    if not plain and isinstance(llm, chatgpt_llm.ChatGPTClient):
        pack_rules = {**pack_rules, "content": (
            "Every sentence in assistant_reply_JPS must be natural spoken Japanese from start to finish. "
            "Understand the user in whichever language they write. Use Japanese grammar and wording "
            "throughout the voice line, even if the user's language shares characters with Japanese.\n\n"
            + pack_rules["content"])}

    # Character book: her appearance/outfit are NOT in the base prompt (saves ~230
    # tokens every turn). Load them only when the user's latest message asks how
    # she looks, so she can describe herself.
    last_user = next(
        (m.get("content", "") for m in reversed(message_context) if m.get("role") == "user"),
        "",
    )
    last_user = _content_text(last_user)
    book_messages = store.load_character_book_messages(last_user)
    found = _reply_recall(message_context, last_user, picture_conv)

    # CharacterMemory long-term recall (sidecar): ONE labeled, token-capped
    # system section; service absent/empty -> None -> prompt byte-identical.
    memory_block = _reply_memory_block(picture_conv, context=message_context, query=last_user)

    # Her earlier lookups in this chat (web ON): a few short lines in the
    # changing part, so the built-in model's reused prompt is untouched.
    lookup_index = (_lookup_index_message(last_user if isinstance(last_user, str) else "")
                    if web_on else None)
    # Web OFF and the user sent a link: she says she can't open it (never
    # guesses at it); web ON opens it (_read_user_links).
    link_note = ({"role": "system", "content": LINKS_WEB_OFF_NOTE}
                 if not web_on and isinstance(last_user, str) and weblinks.has_links(last_user)
                 else None)
    # The chat's pictures (number, turn, when, caption) - None without any.
    # The chat is read ONCE for every picture step of this reply, so a tab
    # switch while she answers can never mix two chats' pictures.
    picture_index = attachments.picture_index_message(picture_conv)
    messages = _ordered_prompt(
        pack_rules,
        PROACTIVE_SEARCH_BLOCK if web_on else NO_WEB_BLOCK,
        [{**block, "_window_optional": True} for block in book_messages]
        + _optional_context(memory_block)
        + _optional_context(found)
        + _optional_context(lookup_index)
        + _optional_context(picture_index)
        + ([link_note] if link_note else [])
        + _reply_awareness_block(message_context, picture_conv, last_user, web=web_on)
        + [internal_context if internal_context is not None else store.load_internal_context(
            conversation_id=picture_conv)],
        message_context,
        right_now=_right_now_note(),
        conversation_id=picture_conv, label_clients=True,
        lang_tail=not plain,
    )
    # Her pictures (the newest message's + her desk), in this reply call only;
    # with web ON that includes her search decision (MH P1 b).
    messages = attachments.with_pictures(messages, picture_conv)

    def _out(p: "AmadeusPack") -> "AmadeusPack":
        # Every reply goes through the output guards; the web-off honesty net
        # applies only when the search tool really is off this turn.
        static_line = getattr(p, "_static_line", False)
        p = _finalize(p, llm)
        final = _web_off_honesty_net(p) if not web_on else p
        if final is not p:
            thoughts.discard()   # the honest line shown is not the model's
        final._static_line = static_line or final is not p
        return _with_prompt_ids(final, messages)

    def _attempt(client):
        if web_on:
            return _getResponsePackedWithWebSearch(client, messages)

        # Web access OFF: original single-call path (no search tool offered).
        # The client carries the Settings -> Reasoning level (_reply_llm).
        return _structured(client, AmadeusPack, messages)

    try:
        if plain and web_on:
            return _out(_getResponsePackedWithWebSearch(llm, messages))
        if plain:
            return _out(_two_step_pack(llm, messages, message_context, "Reply"))

        attempt_mark = thoughts.mark()
        try:
            out: AmadeusPack = _attempt(llm)
            if out is None:
                # A clipped or malformed forced tool call can decode to NOTHING -
                # the structured-output layer hands back None instead of a pack
                # (observed 2026-09-16, web-off path). Raise a specific error so
                # the log carries the same actionable "check the max-output-tokens
                # setting" signal the web path has, not a cryptic AttributeError.
                raise ValueError("structured reply came back empty - clipped "
                                 "mid-JSON? check the max-output-tokens setting")
            why = _degenerate_pack(out)
            if why:
                if web_on:
                    # Another round would repeat the searches (and the wait);
                    # say plainly that this answer failed.
                    print(f"[Amadeus] Web reply unusable ({why}) - honest fallback.")
                    return _honest_search_failure_pack(detail=why)
                raise ValueError(f"structured reply unusable ({why})")
            return _out(out)
        except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
            raise
        except Exception as e:
            if getattr(e, "amadeus_retried", False) or cloud_retry.is_daily_quota(e):
                raise
            thoughts.rollback(attempt_mark)   # that attempt was thrown away
            # The server may REJECT a sampling parameter (strict cloud compat
            # layers answer 400 to unknown fields). Remember it for this host,
            # rebuild the client without it, and give the normal path ONE clean
            # retry before the fallback ladder below.
            if maybe_strip_rejected_params(e, LLM_Model):
                print("[Amadeus] Sampling parameter rejected by server - retrying with reduced settings.")
                try:
                    out = _attempt(_reply_llm())
                    return _out(out)
                except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
                    raise
                except Exception as retry_exc:
                    if getattr(retry_exc, "amadeus_retried", False) or cloud_retry.is_daily_quota(retry_exc):
                        raise
                    pass  # the retry also failed; the ladder below handles it
            # Fallback: if structured output fails, degrade gracefully
            thoughts.rollback(attempt_mark)
            print("[Amadeus] Packed response parse failed:", repr(e))
            # A local server can drop the connection (Unsloth hiccup/restart). The
            # cached client would keep reusing that dead socket, so force a fresh
            # one before retrying - a single bad connection then costs one bounded
            # attempt instead of dragging every fallback below through a dead socket.
            reset_llm()
            llm = _reply_llm()
            # First try forcing the structured reply one more time - only the pack
            # tool is offered, so she cannot wander off into other behaviour.
            try:
                final_llm = llm.bind_tools([_pack_tool()], tool_choice="required")
                reply = _invoke_forced(final_llm, messages)
            except reply_jobs.Cancelled:
                raise
            except Exception as e2:
                # The forced-pack call itself failed (timeout / dropped connection).
                # There is no text to salvage here, so surface a clean, specific error
                # ("took too long", "can't reach server", ...) rather than fabricating.
                # getOutputPacked() removes the user turn so her memory stays clean.
                print("[Amadeus] Forced pack retry failed:", repr(e2))
                raise
            calls = getattr(reply, "tool_calls", None) or []
            if calls and calls[0].get("name") == "AmadeusPack":
                forced = _pack_from_args(calls[0].get("args"))
                why = _degenerate_pack(forced)
                if why:
                    print(f"[Amadeus] Forced pack retry unusable ({why}) - honest fallback.")
                    return _honest_plain_failure_pack(why)
                return _out(forced)

            # The call returned but not as an AmadeusPack (she answered in plain text).
            # Rather than erroring out, salvage whatever she said into a pack so the user
            # still gets an answer. _salvage_plain_text only raises if there is literally
            # no text at all - the honest "nothing came back" case.
            raw = reply.content if isinstance(reply.content, str) else str(reply.content or "")
            if _repetition_cut(raw) is not None:
                # The forced call degenerated into a repetition loop. Cut the loop
                # out; if that leaves no usable sentence, serve the static honest
                # line (one more model call would likely just loop again).
                cleaned = _de_loop(raw)
                if len(cleaned) >= 40 and _repetition_cut(cleaned) is None:
                    print("[Amadeus] Forced pack call returned a repetition loop - "
                          "cut out, salvaging the clean part.")
                    return _out(_salvage_plain_text(cleaned, llm))
                print("[Amadeus] Forced pack call returned a repetition loop - "
                      "no clean part; honest fallback.")
                return _honest_plain_failure_pack("repetition loop")
            # A reply that stalls on a check promise ("Wait, let me check.") is a
            # mid-action sentence: the model announces a check it cannot perform
            # (no tool round-trip, no second turn in this app). Finish it with
            # ONE bounded follow-up - her own half-line fed back plus a nudge -
            # so the user never sees the dangling promise. Strictly one retry:
            # if that also stalls or fails, the original line is served.
            if _is_check_promise(raw):
                print("[Amadeus] Reply stalled on a check promise - finishing with "
                      "one bounded follow-up.")
                owner = context_window.prompt_owner(messages)
                previous_prompt = _prompt_result(owner)
                follow_up_point = thoughts.mark()
                finish_convo = list(messages) + [
                    {"role": "assistant",
                     "content": _strip_thinking(raw).strip()},
                    {"role": "user",
                     "content": "(Your last message ended before giving an answer. "
                                "Finish it now: give the complete answer in this "
                                "reply. There is no follow-up turn - if you do not "
                                "know something, say so plainly and answer with "
                                "what you do know.)"},
                ]
                try:
                    finish_llm = llm.bind_tools(
                        [_pack_tool()],
                        tool_choice="required")
                    reply2 = _invoke_forced(finish_llm, finish_convo)
                    calls2 = getattr(reply2, "tool_calls", None) or []
                    if calls2 and calls2[0].get("name") == "AmadeusPack":
                        return _out(_pack_from_args(calls2[0].get("args")))
                    raw2 = reply2.content
                    raw2 = _strip_thinking(raw2 if isinstance(raw2, str)
                                           else str(raw2 or "")).strip()
                    if raw2 and not _is_check_promise(raw2) and _repetition_cut(raw2) is None:
                        print("[Amadeus] Follow-up finished the reply as plain "
                              "text; salvaging.")
                        return _out(_salvage_plain_text(raw2, llm))
                    print("[Amadeus] Follow-up stalled too - serving the original "
                          "line.")
                except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
                    raise
                except Exception as e3:
                    print("[Amadeus] Check-promise follow-up failed; serving the "
                          "original line:", repr(e3))
                thoughts.rollback(follow_up_point)   # the original line is served
                if owner is not None:
                    _restore_prompt_result(owner, previous_prompt)
            print("[Amadeus] Forced pack call returned no AmadeusPack; salvaging plain text.")
            return _out(_salvage_plain_text(raw, llm))
    finally:
        _emit_recall_diag(message_context, picture_conv)


# The shared prompt builder below serves both combined and voice-first replies.
# Voice-first generation requests only Japanese (plain locally, structured on
# cloud). Display text is handled after the Japanese line has been saved.
_UNFETCHED_REPLY_MEMORY = object()


def _conversation_reply_prompt(rules, message_context, picture_conv, internal_context=None,
                               *, memory_block=_UNFETCHED_REPLY_MEMORY, unstored_user=False,
                               lang_tail=False, awareness=False):
    """Compose a tool-free reply prompt using the chat history and recall budget."""
    last_user = next(
        (m.get("content", "") for m in reversed(message_context) if m.get("role") == "user"),
        "",
    )
    last_user = _content_text(last_user)
    book_messages = store.load_character_book_messages(last_user)
    found = _reply_recall(message_context, last_user, picture_conv)
    if memory_block is _UNFETCHED_REPLY_MEMORY:
        memory_block = _reply_memory_block(picture_conv, context=message_context, query=last_user)
    picture_index = attachments.picture_index_message(picture_conv)
    messages = _ordered_prompt(
        rules,
        NO_WEB_BLOCK,
        [{**block, "_window_optional": True} for block in book_messages]
        + _optional_context(memory_block)
        + _optional_context(found)
        + _optional_context(picture_index)
        + (_reply_awareness_block(message_context, picture_conv, last_user)
           if awareness and not unstored_user else [])
        + [internal_context if internal_context is not None else store.load_internal_context(
            conversation_id=picture_conv)],
        message_context,
        right_now=_right_now_note(),
        conversation_id=picture_conv, label_clients=True,
        lang_tail=lang_tail,
    )
    if unstored_user:
        return attachments.with_pictures(messages, picture_conv, unstored_user=True)
    return attachments.with_pictures(messages, picture_conv)


@chatgpt_llm.user_message
def getResponsePackedVoiceFirst(message_context, internal_context=None) -> AmadeusPack:
    llm = _reply_llm()
    thoughts.begin()   # her thoughts for this reply (kept whenever she thinks)
    picture_conv = getattr(message_context, "conversation_id", None)
    if picture_conv is None:
        picture_conv = store.load_active_conversation()
    plain = _is_local(llm)

    rules = _lang_rules(_PLAIN_RULES_JA) if plain else _PACK_RULES_JA_ONLY
    if isinstance(llm, chatgpt_llm.ChatGPTClient):
        rules = {**rules, "content": (
            "Every sentence in assistant_reply_JPS must be natural spoken Japanese from start to finish. "
            "Understand the user in whichever language they write. Use Japanese grammar and wording "
            "throughout the voice line, even if the user's language shares characters with Japanese. "
            "The user's display language is handled in a separate translation.\n\n" + rules["content"])}
    messages = _conversation_reply_prompt(rules, message_context, picture_conv, internal_context,
                                          awareness=True)

    def _attempt(client):
        # The client carries her replies' Reasoning level; call 2 (the English
        # line) uses the Translations level (getOutputPackedVoiceFirst).
        return _structured(client, AmadeusReply, messages)

    def _jps_of(out) -> str:
        if isinstance(out, AmadeusReply):
            return out.assistant_reply_JPS or ""
        if isinstance(out, dict):
            return out.get("assistant_reply_JPS") or ""
        return ""

    def _out(jps: str) -> AmadeusPack:
        # Every JA guard the single-call path applies - on the Japanese line
        # only; if the honesty net swaps in its honest line, that line becomes
        # the spoken line. The English field stays empty either way - the
        # backfill translates the line she actually speaks, so UI and history
        # always agree.
        spoken = AmadeusPack(assistant_reply_JPS=_ensure_japanese_jps(jps, llm),
                             assistant_reply_ENG="")
        pack = _web_off_honesty_net(spoken)
        if pack is not spoken:
            thoughts.discard()   # the honest line spoken is not the model's
        final = AmadeusPack(assistant_reply_JPS=pack.assistant_reply_JPS, assistant_reply_ENG="")
        final._static_line = pack is not spoken
        return _with_prompt_ids(final, messages)

    try:
        if plain:
            jps = _plain_reply(llm, messages, "Voice-first")
            if jps is None:
                honest = _honest_plain_failure_pack("no usable text")
                return AmadeusPack(assistant_reply_JPS=honest.assistant_reply_JPS, assistant_reply_ENG="")
            return _out(jps)

        attempt_mark = thoughts.mark()
        try:
            out = _attempt(llm)
            if out is None:
                # A clipped or malformed forced tool call can decode to NOTHING -
                # same actionable error as the single-call path.
                raise ValueError("structured reply came back empty - clipped "
                                 "mid-JSON? check the max-output-tokens setting")
            why = _degenerate_field(_jps_of(out))
            if why:
                raise ValueError(f"structured reply unusable ({why})")
            return _out(_jps_of(out))
        except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
            raise
        except Exception as e:
            if getattr(e, "amadeus_retried", False) or cloud_retry.is_daily_quota(e):
                raise
            thoughts.rollback(attempt_mark)   # that attempt was thrown away
            # Same ladder as the single-call path, with the JA-only twins: one
            # clean retry after a rejected sampling parameter, one forced
            # AmadeusReply retry, then salvage / honest fallback.
            if maybe_strip_rejected_params(e, LLM_Model):
                print("[Amadeus] Voice-first: sampling parameter rejected by server - retrying with reduced settings.")
                try:
                    out = _attempt(_reply_llm())
                    if out is not None:
                        return _out(_jps_of(out))
                except (reply_jobs.Cancelled, context_window.PromptTooLarge, chatgpt_llm.ChatGPTError):
                    raise
                except Exception as retry_exc:
                    if getattr(retry_exc, "amadeus_retried", False) or cloud_retry.is_daily_quota(retry_exc):
                        raise
                    pass  # the retry also failed; the ladder below handles it
            thoughts.rollback(attempt_mark)
            print("[Amadeus] Voice-first: packed response parse failed:", repr(e))
            # A local server can drop the connection; force a fresh client before
            # the fallback attempts (single-call path, same reasoning).
            reset_llm()
            llm = _reply_llm()
            try:
                final_llm = llm.bind_tools([convert_to_openai_tool(AmadeusReply)], tool_choice="required")
                reply = _invoke_forced(final_llm, messages)
            except reply_jobs.Cancelled:
                raise
            except Exception as e2:
                # No text to salvage here: surface a clean, specific error and let
                # getOutputPackedVoiceFirst remove the user turn.
                print("[Amadeus] Voice-first: forced retry failed:", repr(e2))
                raise
            calls = getattr(reply, "tool_calls", None) or []
            if calls and calls[0].get("name") == "AmadeusReply":
                jps = _jps_of(calls[0].get("args"))
                why = _degenerate_field(jps)
                if why:
                    print(f"[Amadeus] Voice-first: forced retry unusable ({why}) - honest fallback.")
                    honest = _honest_plain_failure_pack(why)
                    return AmadeusPack(assistant_reply_JPS=honest.assistant_reply_JPS, assistant_reply_ENG="")
                return _out(jps)

            raw = reply.content if isinstance(reply.content, str) else str(reply.content or "")
            if _repetition_cut(raw) is not None:
                # Cut the loop out; if that leaves no usable line, serve the same
                # static honest line the single-call path serves.
                cleaned = _de_loop(raw)
                if cleaned and _repetition_cut(cleaned) is None:
                    print("[Amadeus] Voice-first: forced call returned a repetition loop - cut out, salvaging the clean part.")
                    return _out(_salvage_jps_plain_text(cleaned, llm))
                print("[Amadeus] Voice-first: repetition loop with no clean part - honest fallback.")
                honest = _honest_plain_failure_pack("repetition loop")
                return AmadeusPack(assistant_reply_JPS=honest.assistant_reply_JPS, assistant_reply_ENG="")
            if _is_check_promise(raw):
                # Same bounded finish-the-line follow-up as the single-call path.
                print("[Amadeus] Voice-first: reply stalled on a check promise - finishing with one bounded follow-up.")
                owner = context_window.prompt_owner(messages)
                previous_prompt = _prompt_result(owner)
                follow_up_point = thoughts.mark()
                finish_convo = list(messages) + [
                    {"role": "assistant", "content": _strip_thinking(raw).strip()},
                    {"role": "user",
                     "content": "(Your last message ended before giving an answer. "
                                 "Finish it now: give the complete answer in this "
                                 "reply. There is no follow-up turn - if you do not "
                                 "know something, say so plainly and answer with "
                                 "what you do know.)"},
                ]
                try:
                    finish_llm = llm.bind_tools(
                        [convert_to_openai_tool(AmadeusReply)],
                        tool_choice="required")
                    reply2 = _invoke_forced(finish_llm, finish_convo)
                    calls2 = getattr(reply2, "tool_calls", None) or []
                    if calls2 and calls2[0].get("name") == "AmadeusReply":
                        return _out(_jps_of(calls2[0].get("args")))
                    raw2 = _strip_thinking(reply2.content if isinstance(reply2.content, str)
                                           else str(reply2.content or "")).strip()
                    if raw2 and not _is_check_promise(raw2) and _repetition_cut(raw2) is None:
                        print("[Amadeus] Voice-first: follow-up finished the reply as plain text; salvaging.")
                        return _out(_salvage_jps_plain_text(raw2, llm))
                    print("[Amadeus] Voice-first: follow-up stalled too - serving the original line.")
                except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
                    raise
                except Exception as e3:
                    print("[Amadeus] Voice-first: check-promise follow-up failed; serving the original line:", repr(e3))
                thoughts.rollback(follow_up_point)   # the original line is served
                if owner is not None:
                    _restore_prompt_result(owner, previous_prompt)
            print("[Amadeus] Voice-first: forced call returned no AmadeusReply; salvaging plain text.")
            return _out(_salvage_jps_plain_text(raw, llm))
    finally:
        _emit_recall_diag(message_context, picture_conv)


# pre:
# - user_message is a non-empty string from the user
# - SQLite memory store is available and writable
# - getResponsePacked(message_context) is defined and functional
#
# post:
# - appends the user message to memory
# - builds recent conversation context from memory
# - calls getResponsePacked(...) exactly once
# - appends assistant_reply_ENG to memory
# - returns the pack, both message ids, and the conversation id the turn
#   was stored in
def _checked(reply):
    """reply(), but a turn that ended in one of the static failure lines
    raises reply_errors.ReplyFailed instead (2026-11-19): the user sees a
    plain error message with the HTTP code, nothing is spoken or stored."""
    reply_errors.reset()
    pack = reply()
    failure = reply_errors.take()
    if failure is not None:
        raise failure
    return pack


def _with_picture_retry(reply, cleanup=None):
    """reply() once; when her server refuses the pictures (a model that
    can't see), remember that and answer once more without them (she then
    says honestly that she can't see them). Every user-started reply (send,
    voice-first, regenerate) passes through here."""
    original = reply

    def reply():
        reply_jobs.remaining()
        return _checked(original)
    try:
        return reply()
    except (reply_jobs.Cancelled, reply_errors.ReplyFailed, context_window.PromptTooLarge,
            chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        if attachments.took_video() and attachments.is_video_rejection(exc):
            # A cloud model refused the real video (or found it too big):
            # the stills + what is said from now on (video plan Phase 3).
            print("[Amadeus] Her model refused the video - showing her its stills instead:",
                  repr(exc))
            attachments.mark_cannot_watch()
            if cleanup:
                cleanup()
            return reply()
        if not (attachments.is_image_rejection(exc)
                and (attachments.prompt_pictures() or attachments.prompt_videos())):
            raise
        print("[Amadeus] Her model refused the picture(s) - answering without them:", repr(exc))
        attachments.mark_cannot_see()
        if cleanup:
            cleanup()
        return reply()


def _prepare_turn_captions_for_recall(context, user_id, pictures) -> None:
    """After Send on a picture turn, start the single shared caption job and wait
    up to PRE_REPLY_CAPTION_WAIT_S so visual evidence can join recall on this turn.

    Text-only turns return immediately (0 ms). If the caption takes longer than
    the wait cap, recall proceeds with typed text only while the same background
    job finishes for post-reply learning.
    """
    if not pictures or user_id is None or not isinstance(context, context_window.HistoryDraft):
        return
    pic_rows = [r for r in pictures if (r.get("kind") or "picture") == "picture"]
    if not pic_rows:
        return
    existing = attachments.rows_caption_text(pic_rows)
    if existing and all(r.get("caption") for r in pic_rows):
        context.turn_caption = existing
        context.turn_caption_status = "ok"
        return
    if not helper_llm.background_allowed():
        return
    if attachments.can_see_pictures() is False:
        return
    try:
        with call_log.tag("caption_now"):
            client = _translation_llm("caption_now", need_vision=True)
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        print("[Amadeus] Pre-reply picture caption skipped:", repr(exc))
        return
    if client is None:
        return
    attachments.ensure_captions_started(client, user_id, job_tag="caption_now")
    wait_cap = (
        attachments.PRE_REPLY_CAPTION_WAIT_S
        if _is_local(client)
        else getattr(attachments, "PRE_REPLY_CAPTION_WAIT_CLOUD_S", attachments.PRE_REPLY_CAPTION_WAIT_S)
    )
    rows, timed_out = attachments.wait_captions(
        user_id,
        timeout=wait_cap,
        check_cancel=reply_jobs.check_cancelled,
    )
    cap_text = attachments.rows_caption_text(rows)
    context.turn_caption = cap_text
    context.turn_caption_status = "ok" if cap_text else ("timeout" if timed_out else "none")


def _after_picture_turn(conv, user_id, user_text, her_line, her_id=None) -> None:
    """A turn with pictures, in the background after her reply: reuse the shared
    caption job (or write captions if none ran yet), then mirror both lines to
    her long-term memory WITH the captions (in order).
    A message deleted meanwhile (the caption takes a few seconds) is never
    sent to her long-term memory and never names the chat (MH L3)."""
    def gone(message_id) -> bool:
        return message_id is not None and store.message_turn(message_id) is None

    @chatgpt_llm.background_task
    def work():
        # Voice on the processor: wait so captioning does not compete with speech.
        voice_gate.wait_quiet()
        try:
            client = _translation_llm("caption", need_vision=True) if helper_llm.background_allowed() else None
        except Exception as exc:
            print("[Amadeus] Picture caption: model server unreachable:", repr(exc))
            client = None
        rows = attachments.join_or_caption_message(client, user_id)
        if gone(user_id):
            print("[Amadeus] Picture message deleted while its caption was written - "
                  "not saved to her long-term memory.")
            return
        try:
            attachments.title_from_picture(conv, user_id, user_text, rows)
        except Exception as exc:
            print("[Amadeus] Picture title skipped:", repr(exc))
        spoken = attachments.labelled_line(action_lines.dialogue(user_text), rows)
        if spoken.strip():
            _save_memory_turn(conv, "user", spoken, message_id=user_id)
        if spoken.strip() and her_line and not gone(her_id):
            _save_memory_turn(conv, "assistant", her_line, message_id=her_id)
    threading.Thread(target=work, daemon=True, name="picture-caption").start()


def _save_user_for_reply(conv, user_message, attachment_ids, client, request_id, existing_user_id):
    def save_user():
        if existing_user_id is not None:
            return existing_user_id
        return store.append_message("user", user_message, conversation_id=conv,
                                    client=client, request_id=request_id)

    job = reply_jobs.active_job()
    if job is None or not job.recovery:
        return save_user()
    with job.lock:
        user_id = save_user()
        # The job becomes cancellable once its attachments are claimed.
        job.anchor_id = user_id

        def save_outcome(outcome):
            store.mark_reply_outcome(conv, user_id, outcome)
            self_awareness.safe_call(self_awareness.note_reply_outcome, conv, user_id, outcome)

        job.on_outcome = save_outcome
        return user_id


def _pictures_for_reply(conv, user_id, attachment_ids, existing_user_id):
    def pictures():
        if existing_user_id is not None:
            return store.attachments_where("message_id = ?", (user_id,))
        return attachments.claim(attachment_ids, user_id, conv) if attachment_ids else []

    job = reply_jobs.active_job()
    if job is None or not job.recovery:
        return pictures()
    with job.lock:
        claimed = pictures()
        reply_jobs.cancellable(job, job.on_outcome, job.on_cancel)
        reply_jobs.report("ready")
        return claimed


def _recoverable_reply():
    job = reply_jobs.active_job()
    return job is not None and job.recovery


@self_awareness.delivery_turn
def getOutputPacked(user_message: str, attachment_ids=None, *, conversation_id=None,
                    client=None, request_id=None, existing_user_id=None):
    # Snapshot the previous turn before the new message becomes the latest one.
    conv_now = conversation_id if conversation_id is not None else store.load_active_conversation()
    timing_context = {"answering_id": existing_user_id} if existing_user_id is not None else {}
    internal_context = store.load_internal_context(conversation_id=conv_now, **timing_context)
    user_id = _save_user_for_reply(conv_now, user_message, attachment_ids, client, request_id, existing_user_id)
    spoken = action_lines.dialogue(user_message)

    def _drop_aside():
        aside_id = close_aside()
        if aside_id:
            store.delete_message(aside_id)

    aside_id = None
    try:
        pictures = _pictures_for_reply(conv_now, user_id, attachment_ids, existing_user_id)
        context = store.build_prompt_messages(conversation_id=conv_now, answering_id=user_id)
        _prepare_turn_captions_for_recall(context, user_id, pictures)
        pack = _with_picture_retry(
            lambda: getResponsePacked(context, internal_context=internal_context),
            cleanup=_drop_aside)
        reply_jobs.remaining()
        aside_id = close_aside()
        assistant_id = reply_jobs.commit(lambda: store.append_message(
            "assistant", pack.assistant_reply_ENG, conversation_id=conv_now,
            japanese=pack.assistant_reply_JPS, reply_to=user_id,
            expected_question=user_message if existing_user_id is not None or _recoverable_reply() else None,
        ))
        self_awareness.safe_call(self_awareness.acknowledge, getattr(pack, "_awareness_token", None),
                                 {"reply_to": user_id}, pack.assistant_reply_JPS, pack.assistant_reply_ENG)
    except reply_jobs.Cancelled:
        _clear_pending_watch_memory()
        close_aside()
        thoughts.end()
        raise
    except Exception:
        _clear_pending_watch_memory()
        thoughts.end()
        _drop_aside()
        if aside_id is not None:
            store.delete_message(aside_id)
        if existing_user_id is None and not _recoverable_reply():
            if attachment_ids:
                attachments.release(user_id)
            store.delete_message(user_id)
        raise
    # First: the reply is over even if a save below fails. The translation's
    # thoughts are there when the display line was written in this thread
    # (her local plain line + its translation call).
    turn_thoughts, turn_translation = thoughts.take_all()
    store.set_message_sources(assistant_id, take_turn_sources())
    _flush_youtube_watch_memory()
    _save_thoughts(assistant_id, turn_thoughts, turn_translation, job="reply",
                   reasoning=_reasoning_level("replies"))
    store.set_message_doc_reads(assistant_id, *attachments.take_turn_read_details())
    # CharacterMemory: mirror the line she actually spoke (prompt-history
    # rule: the japanese column when present, else the display text).
    her_line = (pack.assistant_reply_JPS or "").strip() or pack.assistant_reply_ENG
    if pictures:
        _after_picture_turn(conv_now, user_id, user_message, her_line, assistant_id)
    elif spoken.strip():
        _save_memory_turn(conv_now, "user", spoken, message_id=user_id)
        _save_memory_turn(conv_now, "assistant", her_line, message_id=assistant_id)
    _note_reply_feelings()
    if not thoughts.shown_line_fixed():
        inner_thoughts.start(context, her_line, assistant_id, conv_now)
    maybe_schedule_trust_rescore()
    return pack, user_id, assistant_id, conv_now


# Voice-first sends can start speech before the display text is ready.
# request_message selects this path. Web-enabled sends and some cloud
# sends with web disabled return both lines together instead.

class VoiceFirstTurn:
    """State of one voice-first turn.

    The Japanese source is saved before this turn reaches the route.
    wait_en() supplies the display line or the Japanese fallback.
    """

    def __init__(self, pack: "AmadeusPack", user_id: int, assistant_id: int, conv_id: int):
        self.pack = pack
        self.user_id = user_id
        self.assistant_id = assistant_id
        self.conv_id = conv_id
        self._en_event = threading.Event()
        self._en_text = ""
        # display line state for the page (2026-11-19): pending = a
        # rate-limited translation is waiting to retry; failed = no
        # display line (the text falls back to the Japanese line).
        self.en_pending = threading.Event()
        self.en_failed = False
        self.en_error = ""
        # Low-priority calls of this turn (captions, trust rescore): run
        # after the display line so they do not compete with it.
        self.after_english = []
        self.job = None
        # Set by the route once her line has a speech id (see hold_english).
        self._voice_event = threading.Event()
        self._voice_key = None

    @property
    def verbatim_message_ids(self) -> tuple[int, ...]:
        return self.pack.verbatim_message_ids

    def voice_ready(self, speech_id=None, hold_english: bool = False) -> None:
        """The route handed her line to the browser. With hold_english (the
        page starts her voice early) and her voice on the processor, the
        English line waits until she has finished speaking: the two would
        otherwise share the processor and her voice would stutter."""
        self._voice_key = speech_id if hold_english else None
        self._voice_event.set()

    def _wait_for_voice(self) -> None:
        if not voice_gate.on_processor():
            return
        # The route calls voice_ready() a moment after this turn is returned.
        self._voice_event.wait(reply_jobs.remaining(5.0))
        if self._voice_key and not voice_gate.wait_for(
                self._voice_key, timeout=reply_jobs.remaining(voice_gate.QUIET_TIMEOUT_S)):
            print("[Amadeus] Voice-first: her voice is still going after "
                  f"{voice_gate.QUIET_TIMEOUT_S:.0f} s - writing the English line anyway.")

    def wait_en(self, timeout: float = 120.0) -> str:
        self._en_event.wait(timeout)
        return self._en_text or self.pack.assistant_reply_JPS or ""

    def _set_en(self, text: str, failed: bool = False) -> None:
        self._en_text = text or ""
        self.en_failed = bool(failed)
        if self.job is not None:
            reply_jobs.finish(self.job)
        self._en_event.set()

    def _set_pending(self) -> None:
        self.en_pending.set()

    def _run_after_english(self) -> None:
        jobs, self.after_english = self.after_english, []
        for job in jobs:
            try:
                job()
            except Exception as exc:
                print(f"[Amadeus] Voice-first: side job after the English line failed: {exc!r}")


def _voice_first_context_lines(context, max_lines: int = 4) -> list:
    """A few labelled recent lines for the call-2 translation prompt: enough
    for the English line to match the situation, without re-sending the whole
    prompt. Assistant lines arrive content-first (her Japanese line when she
    has one), which is exactly what the translator needs."""
    history = getattr(context, "last_history", None)
    visible = set(history.verbatim_message_ids) if history is not None else None
    lines = []
    for m in reversed(context or []):
        ids = m.get("_window_ids")
        if visible is not None and ids and not visible.intersection(ids):
            continue
        content = m.get("content")
        content = content.strip() if isinstance(content, str) else _content_text(content).strip()
        if not content:
            continue
        if m.get("role") == "user":
            lines.append("user: " + content[:300])
        elif m.get("role") == "assistant":
            lines.append("you: " + content[:300])
        if len(lines) >= max_lines:
            break
    return list(reversed(lines))


def _is_verbatim_echo(text: str, source: str, threshold: float = 0.9) -> bool:
    """True when `text` is a verbatim (near-)copy of `source` - the lazy
    "translation" a weak model produces by repeating the input line instead of
    translating it. Comparison is on normalized text (case, punctuation,
    whitespace and symbols dropped; Latin, kana and CJK letters all kept), so
    an echo still matches even when the Japanese line happens to contain
    Latin words ("Alex", "AI") - the case the letter-only check misses. A
    genuine translation - even one that legitimately carries Japanese words,
    as when she teaches Japanese - is mostly different text and compares low,
    so it passes untouched."""
    def normalize(s: str) -> str:
        return "".join(ch for ch in s.casefold() if ch.isalnum())
    a, b = normalize(text), normalize(source)
    if not b:
        return False
    if a == b:
        return True
    if len(a) < 12 or len(b) < 12:
        return False  # too short to trust a near-miss ratio on
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() >= threshold


def _user_hint_lines(jps: str = "") -> list:
    """Who the user is, for prompts that turn her Japanese into English:
    the saved name (her line spells it in kana - アレックス - so a translator
    would otherwise romanize it as "Hon"), its Japanese ending kept as
    "Alex-kun" (user decision 2026-10-16), and their pronouns. [] when
    nothing is set."""
    lines = []
    try:
        name = store.load_username().strip()
        if name:
            reading = store.load_username_reading()
            lines.append(
                f"The user's name is {name}"
                + (f" (written {reading} in Japanese)" if reading else "")
                + f". Write it as {name} in the translation and keep any Japanese "
                f"ending she adds ({name}-kun, {name}-san, {name}-chan).")
        pronouns = store.pronoun_sentence()
        if pronouns:
            lines.append(pronouns)
        names = speech_text.names_in(jps)
        if names:
            lines.append("Names in her line, with their spelling in the user's language: "
                         + ", ".join(f"{r} = {w}" for w, r in names) + ".")
    except Exception as exc:
        print("[Amadeus] User hints skipped:", repr(exc))
    return lines


def _translate_reply_en(llm, jps: str, context_lines, language: str = None,
                        log_text: bool = True) -> str:
    """Translate a Japanese source using a short excerpt of the conversation.

    Default to the display language. Voice playback can request another
    target via voice_lang. Japanese reuses the source without a model call.
    An unusable result returns an empty string for the caller to handle.
    log_text=False keeps its words out of the log (inner_thoughts.py).
    """
    if not _usable_source(jps):
        return ""
    if language is None:
        # The user reads Japanese: her line is the display line, no call.
        if _display_is_japanese():
            return (jps or "").strip()
        name = _display_name()
        hint = _script_hint()
    else:
        if language == "ja":
            return (jps or "").strip()
        import voice_lang
        name = voice_lang.english_name(language)
        hint = voice_lang.script_hint(language)
    lines = [
        f"You are writing the {name} line shown to the user in the chat UI for "
        "one of Amadeus's replies. Translate her Japanese line into natural, "
        f"spoken {name}{hint} in her voice - keep her tone and meaning exactly. "
        "Copy any web address (https://...) exactly as written. "
        f"Output ONLY the {name} text - no quotes, no Japanese, no commentary.",
    ] + _user_hint_lines(jps)
    for line in context_lines or ():
        if line and line.strip():
            lines.append(line.strip()[:300])
    lines.append("Japanese line she spoke:")
    pieces = []   # her "Translation reasoning" (thoughts.py), kept for a used translation only
    with call_log.tag("translation"):
        content = _translate_sections(llm, (jps or "").strip(), lambda part: [
            {"role": "user", "content": "\n".join([*lines, part, f"{name} line:"])}], replies=pieces)
    en = _strip_thinking(content).strip().strip(chr(34)).strip()
    if not en:
        print(f"[Amadeus] Voice-first: English backfill unusable (empty) - raw: {content[:120] if log_text else '-'!r}")
        return ""
    if _META_TRANSLATION.search(en):
        print(f"[Amadeus] Voice-first: English backfill unusable (a request, not a translation) - raw: {en[:120] if log_text else '-'!r}")
        return ""
    # A weaker model can echo the Japanese input back as the "translation";
    # that would put Japanese in the English box - treat it as a failure so
    # the real Japanese line is shown instead.
    if _has_japanese(en):
        print(f"[Amadeus] Voice-first: translation unusable (has kana - likely a Japanese echo) - raw: {en[:120] if log_text else '-'!r}")
        return ""
    # The echo can still slip past the letter check when her Japanese line
    # happens to contain Latin words ("Alex", "AI", ...): a model that
    # repeats the line verbatim then "passes" as a translation. Compare
    # against her actual line instead of counting scripts.
    if _is_verbatim_echo(en, (jps or "").strip()):
        print(f"[Amadeus] Voice-first: English backfill unusable (echoed the Japanese line) - raw: {en[:120] if log_text else '-'!r}")
        return ""
    for reply, seconds in pieces:
        thoughts.add_translation(reply, seconds)
    return en


# --- display line retry (2026-11-19) ------------------------------------------
# Vertex answered her Japanese line, then 429'd the English call right after
# it (three replies in a row on MH's install): the page showed the Japanese
# line in the English box until a regenerate. A rate-limited English call now
# waits and tries once more, in the background (her voice is untouched - it
# comes from the Japanese line); the page shows "Translation loading..."
# meanwhile (the route's "text_pending" event). The low-priority calls of the
# turn (picture captions, trust rescore) start only after it, so they no
# longer use up the same per-minute allowance at the same moment.
TRANSLATE_RETRY_WAIT_S = 30.0        # when the provider gives no Retry-After
TRANSLATE_RETRY_MAX_WAIT_S = 60.0


TRANSLATION_SAVE_S = 15.0            # kept free to save her line when translating takes too long


def _translate_in_time(jps: str, context_lines) -> str:
    """_translate_with_fallback(), or "" when it would use up the reply's time:
    her finished line is saved without a translation instead of being lost."""
    try:
        with reply_jobs.reserve(TRANSLATION_SAVE_S):
            reply_jobs.remaining()
            return _translate_with_fallback(jps, context_lines)
    except TimeoutError:         # the reply's own limit, or the model server's
        reply_jobs.remaining()   # raises again when no time is left at all
        print("[Amadeus] No time left to translate - keeping her Japanese line.")
        return ""


def _translate_with_fallback(jps: str, context_lines, *, main_model_s=0.0, **options) -> str:
    """The display line from the translation model. When that is a helper and
    it fails, the main model writes it. main_model_s: time kept free for that,
    so a helper that hangs can't use it all. `options` go to _translate_reply_en."""
    helper = helper_llm.effective_mode() != "same"
    try:
        with reply_jobs.reserve(main_model_s if helper else 0.0):
            return _translate_reply_en(_translation_llm(), jps, context_lines, **options)
    except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
        raise
    except Exception as exc:
        if isinstance(exc, reply_jobs.Deadline) and not main_model_s:
            raise
        # A helper that just turned out to be missing no longer counts as one.
        if not helper:
            raise
        print("[Amadeus] Helper translation failed, using the main model:", type(exc).__name__)
        reply_jobs.remaining()
        return _translate_reply_en(
            get_llm(API_KEY, LLM_Model, reasoning=_reasoning_level("translations")), jps, context_lines,
            **options)


def _translate_retry_wait(exc) -> float:
    try:
        headers = getattr(getattr(exc, "response", None), "headers", None)
        hint = headers.get("retry-after") if headers is not None else None
        if hint:
            return max(_RATE_LIMIT_MIN_WAIT, min(float(hint), TRANSLATE_RETRY_MAX_WAIT_S))
    except (TypeError, ValueError, AttributeError):
        pass
    return TRANSLATE_RETRY_WAIT_S


@chatgpt_llm.deferred_translation
def _backfill_english(turn: "VoiceFirstTurn", llm, context_lines, write_thought=None,
                      helper=None) -> None:
    """Call 2, in a background thread: write the display line for the
    Japanese line call 1 already stored, then publish it (the stored row and
    the UI). A rate limit (429, not a daily quota) gets ONE wait and retry -
    unless the 429 already came back marked ``amadeus_retried`` (cloud_retry:
    the client retried it with backoff, up to its budget), which fails the
    turn at once instead of stacking this 30 s wait on top. A final failure
    stores the Japanese line as the text (old clients keep working) and marks
    the turn failed; the page then shows her line in the Japanese place with
    "Translate again" (POST /messages/<id>/translate). The turn's deferred
    side jobs run afterwards, whatever happened.
    write_thought: starts her passing thought (inner_thoughts.start) before the
    text goes out, so the page hears that one is coming; the text never waits.
    helper: whether `llm` is a helper, as it was when the caller made it."""
    jps = (turn.pack.assistant_reply_JPS or "").strip()
    started = timing.now()
    timing.start_reports()
    en = ""
    if helper is None:
        helper = helper_llm.effective_mode() != "same"
    # "Translation reasoning" for this reply (thoughts.py): this thread's
    # translation calls; only a used translation adds any.
    token = _thoughts_begin()
    try:
        # Voice on the processor + voice started early: let her finish first.
        turn._wait_for_voice()
        reply_jobs.remaining()
        reply_jobs.report("writing_english")
        if write_thought is not None:
            write_thought()
        try:
            en = _translate_reply_en(llm, jps, context_lines)
        except (reply_jobs.Cancelled, chatgpt_llm.ChatGPTError):
            raise
        except Exception as exc:
            if helper:
                # Configured helper failed at invocation (e.g. offline custom server):
                # fall back cleanly to the main reply model so the user gets their translation.
                try:
                    en = _translate_reply_en(_reply_llm(), jps, context_lines)
                except Exception:
                    raise exc
            elif getattr(exc, "amadeus_retried", False):
                raise
            elif not _is_rate_limited(exc) or _is_daily_quota_exhausted(exc):
                raise
            else:
                wait = _translate_retry_wait(exc)
                print(f"[Amadeus] Voice-first: English line rate-limited (429); "
                      f"waiting {wait:.0f}s, then retrying once.")
                turn._set_pending()
                if wait > reply_jobs.remaining(wait + 1):
                    raise reply_jobs.Deadline("The reply took too long.")
                time.sleep(wait)
                reply_jobs.check_cancelled()
                en = _translate_reply_en(llm, jps, context_lines)
    except reply_jobs.Cancelled:
        _thoughts_end(token)
        raise
    except Exception as exc:
        print("[Amadeus] Voice-first: English backfill failed:", repr(exc))
        if isinstance(exc, chatgpt_llm.ChatGPTError):
            turn.en_error = str(exc)
        en = ""
    _, translation = _thoughts_take(token)
    timing.english_done(turn.assistant_id, started)
    final = en or jps
    try:
        store.update_message_content(turn.assistant_id, final)
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        print("[Amadeus] Voice-first: could not store the English line:", repr(exc))
    if en:
        # Saved before the page hears of the line (its "text" event).
        _save_thoughts(turn.assistant_id, None, translation, job="reply", reasoning=None)
    turn._set_en(final, failed=not en)
    turn._run_after_english()


def retranslate_message(message_id: int) -> str:
    """Rebuild and save the display text from an existing Japanese reply.

    Propagate failures so the route can report them to the page.
    """
    jps = (store.get_message_japanese(message_id) or "").strip()
    if not jps:
        raise ValueError("This reply has no Japanese line to translate")
    context_lines = _voice_first_context_lines(store.translation_context(message_id))
    token = _thoughts_begin()   # "Translation reasoning" (thoughts.py)
    try:
        en = _translate_with_fallback(jps, context_lines)
    except BaseException:
        _thoughts_end(token)
        raise
    _, translation = _thoughts_take(token)
    if not en:
        raise ValueError("The model returned an unusable translation")
    store.update_message_content(message_id, en)
    if translation:
        _save_thoughts(message_id, None, translation, job="reply", reasoning=None)
    else:   # the new translation did not think: the old one's reasoning goes
        store.set_message_thoughts(message_id, None, part="translation", clear=True)
    return en


# Save the Japanese reply before starting display translation. A cancelled
# or recoverable job keeps the user's message for recovery. Other failures
# before the assistant save remove only a newly created user row. Retrying
# an existing row never deletes it here.
@self_awareness.delivery_turn
def getOutputPackedVoiceFirst(user_message: str, attachment_ids=None, *, conversation_id=None,
                              client=None, request_id=None, job=None, existing_user_id=None) -> VoiceFirstTurn:
    conv_now = conversation_id if conversation_id is not None else store.load_active_conversation()
    timing_context = {"answering_id": existing_user_id} if existing_user_id is not None else {}
    internal_context = store.load_internal_context(conversation_id=conv_now, **timing_context)
    user_id = _save_user_for_reply(conv_now, user_message, attachment_ids, client, request_id, existing_user_id)
    spoken = action_lines.dialogue(user_message)
    judge_offer = None
    try:
        pictures = _pictures_for_reply(conv_now, user_id, attachment_ids, existing_user_id)
        context = store.build_prompt_messages(conversation_id=conv_now, answering_id=user_id)
        _prepare_turn_captions_for_recall(context, user_id, pictures)
        pack = _with_picture_retry(
            lambda: getResponsePackedVoiceFirst(context, internal_context=internal_context))
        reply_jobs.remaining()
        context_lines = _voice_first_context_lines(context)
        assistant_id = reply_jobs.commit(lambda: store.append_message(
            "assistant", "", conversation_id=conv_now,
            japanese=pack.assistant_reply_JPS, reply_to=user_id,
            expected_question=user_message if existing_user_id is not None or _recoverable_reply() else None,
        ))
        judge_offer = self_awareness.safe_call(
            self_awareness.acknowledge, getattr(pack, "_awareness_token", None),
            {"reply_to": user_id}, pack.assistant_reply_JPS, defer=True)
        reply_jobs.report("preparing_voice")
    except reply_jobs.Cancelled:
        thoughts.end()
        if judge_offer:
            self_awareness.safe_call(judge_offer, "")
        raise
    except Exception:
        thoughts.end()
        if judge_offer:
            self_awareness.safe_call(judge_offer, "")
        if existing_user_id is None and not _recoverable_reply():
            if attachment_ids:
                attachments.release(user_id)
            store.delete_message(user_id)
        raise
    try:
        # Her display line is written later (_backfill_english), which saves its
        # own thoughts; a translation already made here is kept too.
        turn_thoughts, turn_translation = thoughts.take_all()
        _save_thoughts(assistant_id, turn_thoughts, turn_translation, job="reply",
                       reasoning=_reasoning_level("replies"))
        store.set_message_doc_reads(assistant_id, *attachments.take_turn_read_details())
        # CharacterMemory: mirror the line she actually spoke (same rule as the
        # single-call path: the Japanese line when present).
        her_line = (pack.assistant_reply_JPS or "").strip() or pack.assistant_reply_ENG
        turn = VoiceFirstTurn(pack, user_id, assistant_id, conv_now)
        turn.job = job
        if pictures:
            # The caption call waits for the display line (2026-11-19).
            turn.after_english.append(lambda: _after_picture_turn(
                conv_now, user_id, user_message, her_line, assistant_id))
        elif spoken.strip():
            _save_memory_turn(conv_now, "user", spoken, message_id=user_id)
            _save_memory_turn(conv_now, "assistant", her_line, message_id=assistant_id)
        _note_reply_feelings()
        turn.after_english.append(maybe_schedule_trust_rescore)

        # Read with its client: Settings can change before the thread starts.
        helper = helper_llm.effective_mode() != "same"
        try:
            llm = _translation_llm()
        except reply_jobs.Cancelled:
            raise
        except Exception as exc:
            # The saved Japanese source remains available if translation fails.
            print("[Amadeus] Voice-first: model server unreachable for the English "
                  f"backfill: {exc!r}")
            llm = None
        # No thought behind a line the app wrote itself (the honesty net).
        write_thought = None if thoughts.shown_line_fixed() else (
            lambda: inner_thoughts.start(context, her_line, assistant_id, conv_now, after=turn._en_event))

        def translate():
            try:
                if job is None:
                    _backfill_english(turn, llm, context_lines, write_thought, helper)
                else:
                    with reply_jobs.work(job):
                        _backfill_english(turn, llm, context_lines, write_thought, helper)
            finally:
                if judge_offer:
                    self_awareness.safe_call(judge_offer, turn._en_text)
                if job is not None:
                    reply_jobs.finish(job)

        if llm is not None:
            try:
                threading.Thread(target=translate, daemon=True, name="voice-first-en").start()
                return turn
            except RuntimeError as exc:
                print("[Amadeus] Voice-first: could not start the backfill:", repr(exc))
        try:
            store.update_message_content(assistant_id, her_line)
        finally:
            turn._set_en(her_line, failed=True)
            turn._run_after_english()
            if judge_offer:
                self_awareness.safe_call(judge_offer, her_line)
        return turn
    except Exception:
        if judge_offer:
            self_awareness.safe_call(judge_offer, "")
        raise


# pre:
# - memory holds at least one message; when the session ends with an assistant
#   reply, every version of that reply is hidden and excluded from the context
#   so her previous answer never influences the new one
# post:
# - the old reply stays saved as a previous version (nothing is deleted); the
#   fresh reply is stored as the new viewed version, with its Japanese line
# - returns (AmadeusPack, new_assistant_message_id) for the re-answered turn
@self_awareness.delivery_turn
def regenerateReply(conversation_id=None):
    conv = conversation_id if conversation_id is not None else store.load_active_conversation()
    last = store.get_last_message(conversation_id=conv)
    if last is None:
        raise ValueError("No conversation to regenerate yet")
    if last.get("is_touch"):
        raise ValueError("Nothing to regenerate here")

    excluded = None
    if last["role"] == "assistant":
        # A startup greeting is a standalone turn: there is no user message
        # behind it to re-answer, so regeneration is a clean no-op here
        # instead of reaching back to whatever user message sits before it.
        if store.get_message_is_greeting(last["id"]) or store.get_message_is_aside(last["id"]):
            raise ValueError("Nothing to regenerate here")
        excluded = store.get_trailing_turn(conversation_id=conv) or [last["id"]]
        target = store.get_message_before(excluded, conversation_id=conv)
        if target is None or target["role"] != "user":
            raise ValueError("Nothing to regenerate")
        for message_id in excluded:
            store.set_message_active(message_id, False)

    answering_id = target["id"] if excluded else last["id"]
    # The turn being answered again: its lookups are not reused (a fresh
    # search instead); lookups of earlier questions still are.
    _turn.skip_lookup_turn = store.message_turn(answering_id)
    # Written as of the moment the user asked (2026-11-16, MH): a redo hours
    # later must not read as "the user just came back" - she answers as she
    # would have then, and the new version keeps the original reply's time.
    moment, stamp = _regenerate_moment(answering_id, excluded)
    internal_context = store.load_internal_context(
        now=moment, answering_id=answering_id if moment else None, conversation_id=conv)
    context = store.build_prompt_messages(exclude_ids=excluded, now=moment,
                                          conversation_id=conv, answering_id=answering_id)
    try:
        # The same pictures as the first answer (they belong to the user's message).
        pack = _with_picture_retry(
            lambda: getResponsePacked(context, internal_context=internal_context))
        reply_jobs.remaining()
    except Exception:
        _clear_pending_watch_memory()
        thoughts.end()
        # The fresh version never got stored - restore the previous versions to
        # viewed state so nothing the user had is lost.
        if excluded:
            for message_id in excluded:
                store.set_message_active(message_id, True)
        raise
    finally:
        _turn.skip_lookup_turn = None
    # First: the reply is over even if a save below fails (with its display
    # line's thoughts when that was written in this thread).
    turn_thoughts, turn_translation = thoughts.take_all()
    new_id = store.append_message(
        "assistant", pack.assistant_reply_ENG, japanese=pack.assistant_reply_JPS,
        created_at=stamp, conversation_id=conv, reply_to=answering_id
    )
    self_awareness.safe_call(self_awareness.acknowledge, getattr(pack, "_awareness_token", None),
                             {"reply_to": answering_id}, pack.assistant_reply_JPS, pack.assistant_reply_ENG)
    store.set_message_sources(new_id, take_turn_sources())
    _flush_youtube_watch_memory()
    _save_thoughts(new_id, turn_thoughts, turn_translation, job="reply",
                   reasoning=_reasoning_level("replies"))
    store.set_message_doc_reads(new_id, *attachments.take_turn_read_details())
    if not thoughts.shown_line_fixed():
        inner_thoughts.start(context, (pack.assistant_reply_JPS or "").strip() or pack.assistant_reply_ENG,
                             new_id, conv)
    return pack, new_id


def _regenerate_moment(answering_id, excluded):
    """(moment, stamp) for a regenerated reply.

    moment: the time of the user message being re-answered, as an aware
    datetime - every time fact in her prompt is measured from it.
    stamp: the stored time the new version shows - the first version's own
    time (a retry with no earlier version: the user message's time).
    Both None when the stored time can't be read (then the reply is written
    at the real current time, as before)."""
    asked = store.get_message_created_at(answering_id)
    try:
        moment = datetime.fromisoformat(asked).astimezone()
    except (TypeError, ValueError):
        return None, None
    stamp = (store.get_message_created_at(min(excluded)) if excluded else None) or asked
    return moment, stamp



# ---------- NATURAL TOUCH REPLIES ----------

@chatgpt_llm.user_message
def generate_touch_pack(conversation_id, read_event, deadline, block_retries=0, *, client=None):
    """Read normal chat context, then turn the pending taps into one user message.
    Her thoughts for the line (and its translation's) are collected in this
    thread - a worker thread for cloud models - and carried on the returned
    pack (`_thoughts`, `_translation_thoughts`) to the code that saves the row
    (touch_reactions, save_pack_thoughts)."""
    token = _thoughts_begin()
    try:
        pack, event = _touch_pack(conversation_id, read_event, deadline, block_retries, client=client)
    except BaseException:
        _thoughts_end(token)
        raise
    pack._thoughts, pack._translation_thoughts = _thoughts_take(token)
    pack._thoughts_fixed = thoughts.shown_line_fixed()
    return pack, event


def save_pack_thoughts(message_id, pack, *, job) -> None:
    """Save the thoughts a pack carries (generate_touch_pack) with her row."""
    if message_id is None or pack is None:
        return
    _save_thoughts(message_id, getattr(pack, "_thoughts", None),
                   getattr(pack, "_translation_thoughts", None), job=job,
                   reasoning=_reasoning_level("replies"),
                   fixed=bool(getattr(pack, "_thoughts_fixed", False)))


def start_touch_thought(message_id, conversation_id, pack) -> None:
    """Her passing thought behind a saved natural touch reaction."""
    if not getattr(pack, "_thoughts_fixed", False):
        _start_line_thought(getattr(pack, "_written_from", None), pack, message_id, conversation_id)


def _touch_pack(conversation_id, read_event, deadline, block_retries=0, *, client=None):
    with call_log.tag("touch_reaction"):
        internal_context = store.load_internal_context(conversation_id=conversation_id)
        context = store.build_prompt_messages(conversation_id=conversation_id, unstored_user="")
        memory_block = _reply_memory_block(conversation_id, context=context)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Touch reaction expired")
        if client is None:
            client = _reply_llm()
        local = _is_local(client)
        if not local:
            client = _reply_llm(single_call_timeout=remaining)
        if time.monotonic() >= deadline:
            raise TimeoutError("Touch reaction expired")
        revision, event = read_event()

        rules = _lang_rules(_PLAIN_RULES_JA if local else _PACK_RULES)

        def prepare():
            context[-1]["content"] = event
            context.reply_recall = None
            return _conversation_reply_prompt(
                rules, context, conversation_id, internal_context,
                memory_block=memory_block, unstored_user=True, lang_tail=not local,
            )

        def refresh():
            nonlocal revision, event
            updated = read_event(revision)
            if updated is None:
                return None
            revision, event = updated
            return prepare()

        if local:
            def started(attempt):
                if attempt > 1:
                    reply_jobs.report("asking_again")
                reply_jobs.trace("model call started", attempt=attempt)

            japanese = _plain_reply(
                client, prepare(), "Touch", deadline=deadline, refresh=refresh, raise_unusable=True,
                strict=True, on_attempt=started, loop_rescue=True,
            )
            pack = _plain_display_pack(japanese, _voice_first_context_lines(context), keep_japanese=True)
            pack._written_from = context
            return pack, event

        tools = [_pack_tool()]
        bound = client.bind_tools(tools, tool_choice="required")
        for attempt in range(block_retries + 1):
            point = thoughts.mark()   # a blocked attempt's thoughts are dropped
            try:
                reply_jobs.remaining()
                reply_jobs.trace("model call started", attempt=attempt + 1)
                reply = _invoke_prompt(bound, prepare(), base_client=client, schema=tools,
                                      deadline=deadline, refresh=refresh)
                metadata = getattr(reply, "response_metadata", None) or {}
                finish_reason = str(metadata.get("finish_reason") or "").lower()
                if finish_reason in ("content_filter", "safety", "prohibited_content"):
                    raise _llm_module.TouchBlocked([finish_reason])
                break
            except _llm_module.TouchBlocked:
                thoughts.rollback(point)
                reply_jobs.remaining()
                retry = attempt < block_retries and time.monotonic() < deadline
                reply_jobs.trace("blocked", attempt=attempt + 1, retry=retry)
                if not retry:
                    raise
                reply_jobs.report("asking_again")
        if finish_reason == "length":
            raise ValueError("Touch reaction did not complete")
        calls = getattr(reply, "tool_calls", None) or []
        if len(calls) != 1 or calls[0].get("name") != "AmadeusPack":
            raise ValueError("Touch reaction did not return one reply")
        pack = _pack_from_args(calls[0].get("args"))
        japanese = _clean_tts_text(pack.assistant_reply_JPS)
        display = japanese if _display_is_japanese() else pack.assistant_reply_ENG.strip()
        if _speaks_japanese(japanese) and not _display_line_ok(display, japanese):
            # Translation line in the wrong language (e.g. English when the user
            # reads Chinese): the same repair pass typed replies get.
            display = _ensure_english(
                AmadeusPack(assistant_reply_JPS=japanese, assistant_reply_ENG=display), client,
            ).assistant_reply_ENG.strip()
        if not _speaks_japanese(japanese) or not _display_line_ok(display, japanese):
            raise ValueError("Touch reaction returned unusable dialogue")
        pack = AmadeusPack(assistant_reply_JPS=japanese, assistant_reply_ENG=display)
        pack._written_from = context
        return pack, event



# ---------- TRUST (hidden relationship stat, viewable in Settings) ----------
#
# Trust is a global 0-100 number about HER and YOU, shared across all sessions.
# It moves BOTH ways: a background re-score (every ~5 of your messages) can
# raise it when the conversation is warm, or lower it when it is not.
# The score blends toward the model's judgement so one misread can't tank it.

# Max trust points a single background re-score may move (up OR down).
# Kept small on purpose: closeness should creep gradually, not snap.
TRUST_STEP_MAX = 3


def _parse_score(text) -> "int | None":
    t = _strip_thinking(text or "")
    digits = re.sub(r"[^0-9]", "", t)
    if not digits:
        return None
    return max(0, min(100, int(digits[:3])))


def _parse_delta(text) -> "int | None":
    """First integer (sign preserved) in the model's reply, clamped to the step cap."""
    t = _strip_thinking(text or "")
    m = re.search(r"-?\d+", t)
    if not m:
        return None
    return max(-TRUST_STEP_MAX, min(TRUST_STEP_MAX, int(m.group())))


# The trust check also reports small feeling changes (2026-10-30), one
# labelled line each. Each line is read on its own; a reply with no TRUST
# line falls back to the old first-number reading and changes no feelings
# (the built-in model is weak at formats).
_CHECK_FEELINGS = ("MOOD", "IRRITATION", "WORRY", "PLAYFULNESS")


def _check_line(text, label):
    m = re.search(r"(?im)^[\s*\-]*" + label + r"\s*[:=]\s*\*{0,2}\s*([+-]?\d+)", text)
    return int(m.group(1)) if m else None


def _parse_check(text) -> "tuple[int | None, dict]":
    """(trust delta or None, {feeling: delta}) from the trust check's reply."""
    t = _strip_thinking(text or "")
    trust = _check_line(t, "TRUST")
    if trust is None:
        return _parse_delta(t), {}
    trust = max(-TRUST_STEP_MAX, min(TRUST_STEP_MAX, trust))
    changes = {}
    for label in _CHECK_FEELINGS:
        v = _check_line(t, label)
        if v:
            changes[label.lower()] = v
    return trust, changes


def _check_level_note(trust) -> str:
    """How close they are, for the trust check: her reactions open up with
    closeness (user decision 2026-10-30, round 3). Below Warming up she is
    not playful yet (MH 2026-12-01: Warming up allows light teasing, as her
    voice rules say); below Close flirting is unwelcome to her."""
    level = stats.tier_label("trust", trust) or ""
    lines = [f"Their closeness level now: {level}."]
    if trust < feelings.PLAYFUL_FROM:
        lines.append("At this level she is a professional assistant with a strong, "
                     "independent will, not a playmate: PLAYFULNESS stays 0 - judge "
                     "jokes by her character instead (amused, unimpressed or irritated).")
    elif trust < feelings.FAMILIAR_FROM:
        lines.append("At this level she is still a professional assistant first: light "
                     "teasing is fine, so PLAYFULNESS may rise only a little.")
    if trust < feelings.CLOSE_FROM:
        lines.append("Flirting, romantic or overly familiar advances are unwelcome to "
                     "her at this level: they raise IRRITATION, never MOOD or "
                     "PLAYFULNESS, and do not count as warmer.")
    return chr(10).join(lines)


def _check_text(text, label) -> str:
    m = re.search(r"(?im)^[\s*\-]*" + label + r"\s*[:=]\s*\*{0,2}(.*)$", text)
    return m.group(1).strip().strip("*").strip() if m else ""


def _check_numbers(text, label) -> list:
    return [int(n) for n in re.findall(r"\d+", _check_text(text, label))]


def _apply_check_concerns(text) -> None:
    """CONCERN / WHEN / DONE / ASKED lines of the trust check -> the
    concerns list (concerns.py). Missing or garbled lines change nothing.
    DONE and ASKED refer to the numbered list the check was shown, so they
    are applied before a new concern is added."""
    t = _strip_thinking(text or "")
    path = _concerns_path()
    concerns.mark(_check_numbers(t, "DONE"), "done", path=path)
    concerns.mark(_check_numbers(t, "ASKED"), "asked", path=path)
    found = _check_text(t, "CONCERN")
    if found and concerns.add(found, _check_text(t, "WHEN"), path=path):
        print(f"[Amadeus] Concern noted: {found[:80]}")


@chatgpt_llm.background_task
def run_trust_rescore() -> None:
    """Background: nudge trust a small step in the direction the rapport is moving.

    It never estimates an absolute closeness level. It only decides whether the recent
    stretch was warmer, colder, or flat, then moves trust by at most TRUST_STEP_MAX
    points. So closeness creeps up slowly over many messages (and can fall), instead of
    snapping to whatever the last few messages happen to look like. The same call
    reports small changes to her short-term feelings (feelings.py).
    """
    if not helper_llm.background_allowed():
        return
    # Voice on the processor: not while she is speaking (voice_gate).
    voice_gate.wait_quiet()
    if (not summary_policy.is_local_provider()
            and summary_policy.CLOUD_BUSY_COOLDOWN_S > 0
            and cloud_retry.recently_busy(summary_policy.CLOUD_BUSY_COOLDOWN_S)):
        print("[Amadeus] Trust rescore skipped (cloud recently rate-limited)")
        return
    try:
        recent = store.load_memory_raw(for_learning=True)[-16:]
        if len(recent) < 2:
            return
        old = int(stats.load_stat("trust"))
        transcript = [
            ("USER" if m["role"] == "user" else "AMADEUS") + ": " + m["content"][:400]
            for m in recent
        ]
        llm = _helper_llm("trust_feelings")
        prompt = chr(10).join([
            "You are judging how the CLOSURE between a user and an AI assistant "
            "(Amadeus, an assistant based on the memories of Makise Kurisu) is "
            "moving in the recent messages only.",
            "Do NOT estimate an absolute closeness level. Decide the DIRECTION of change.",
            "- warmer, friendlier, playful, genuine rapport building  -> positive",
            "- rude, hostile, dismissive, or things went badly        -> negative",
            "- neutral, flat, ordinary assistant work, or no change    -> 0",
            "Then judge how the USER's messages in this stretch would move Amadeus's "
            "short-term feelings (her own lines are context only), each from -10 to +10, "
            "0 when nothing in it points that way:",
            "- MOOD: her mood, cheerful (+) or down (-)",
            "- IRRITATION: the user was rude, dismissive or careless (+); apologised or made up (-)",
            "- WORRY: the user seems unwell, stressed, overworked or in trouble (+); reassured her (-)",
            "- PLAYFULNESS: the user joked, teased or played along (+); things turned serious (-)",
            _check_level_note(old),
            "Reply with ONLY these lines, a whole number after each colon:",
            "TRUST: <-3 to +3>",
            "MOOD: <-10 to +10>",
            "IRRITATION: <-10 to +10>",
            "WORRY: <-10 to +10>",
            "PLAYFULNESS: <-10 to +10>",
            "Then four more lines about things on Amadeus's mind about the user "
            "(today is " + datetime.now().strftime("%A %Y-%m-%d") + "):",
            "CONCERN: something the USER said in this stretch that a caring friend "
            "would follow up on later (an exam, being ill, an interview, skipped meals, "
            "a worry), in a few English words - or none. Not one already listed below.",
            "WHEN: the day it happens as YYYY-MM-DD if they said or implied one - or none",
            "DONE: numbers of listed items the user has now answered or that are clearly "
            "over - or none",
            "ASKED: numbers of listed items Amadeus asked about here without an answer "
            "from the user - or none",
            "",
            "ALREADY ON HER MIND:",
            concerns.check_list(path=_concerns_path()),
            "",
            "CONVERSATION:",
            "",
        ])
        llm, budget = helper_budget.short_call(llm)
        # Keep role labels intact and never judge a single isolated message.
        while len(transcript) >= 2:
            messages = [{"role": "user", "content": prompt + "\n".join(transcript)}]
            if budget.fits(messages):
                break
            transcript.pop(0)
        else:
            return
        with call_log.tag("trust_feelings"):
            reply = llm.invoke(messages)
        content = reply.content if isinstance(reply.content, str) else str(reply.content)
        delta, changes = _parse_check(content)
        if delta is None:
            print("[Amadeus] Trust rescore: no number returned, keeping current value")
            return
        new = stats.adjust_stat("trust", delta)
        print(f"[Amadeus] Trust rescore: delta {delta:+d}  {old} -> {new}")
        try:
            _apply_check_concerns(content)
        except Exception as exc:
            print(f"[Amadeus] Concerns update skipped: {exc!r}")
        if changes:
            feelings.apply_changes(changes, path=_feelings_path(), trust=old)
            print("[Amadeus] Feelings from the check: "
                  + ", ".join(f"{k} {v:+d}" for k, v in changes.items()))
    except Exception as exc:
        print(f"[Amadeus] Trust rescore skipped: {exc!r}")


def _feelings_path() -> str:
    """data/feelings.txt beside this module's memory.db."""
    return feelings.path_next_to(store.PATH_TO_MEMORY)


def _concerns_path() -> str:
    """data/concerns.txt beside this module's memory.db."""
    return concerns.path_next_to(store.PATH_TO_MEMORY)


def _note_reply_feelings() -> None:
    """After her reply to a user message: the reply event for her feelings
    (feelings.note_user_replied - missing-you resets, irritation eases,
    late-night worry). Never blocks the chat."""
    try:
        feelings.note_user_replied(trust=stats.load_stat("trust"),
                                   path=_feelings_path())
    except Exception as exc:
        print(f"[Amadeus] Feelings update skipped: {exc!r}")


def maybe_schedule_trust_rescore() -> None:
    """Count your messages; every ~5, re-judge trust in the background (never blocks chat)."""
    if not helper_llm.background_allowed():
        return
    try:
        count = stats.adjust_stat("_user_msg_counter", 1)
        if count >= 5:
            stats.set_stat("_user_msg_counter", 0)
            threading.Thread(target=run_trust_rescore, daemon=True, name="trust-rescore").start()
    except Exception as exc:
        print(f"[Amadeus] Trust counter error: {exc!r}")


# ---------- JAPANESE VOICE BACKFILL (one-time, background, at startup) ----------
#
# Old replies were stored English-only. This gives each of them the Japanese
# line she would have spoken, in order, so even old sessions are in her voice.
# Runs quietly at launch; if the model server is not up yet it waits a few
# minutes and otherwise retries on the next launch. Never blocks the chat.

_BACKFILL_STARTED = False

# ---- TUNABLES ----
EDIT_REWRITE_TIMEOUT_CLOUD_S = 30
_NAME_READING_TIMEOUT_CLOUD = 30


def _voice_rewrite_prompt(english_reply: str, previous_user) -> str:
    lines = [
        "You are Amadeus, an assistant based on the memories and personality of Makise Kurisu. "
        "Below is one of your earlier replies, as the user reads it (a translation). Write the Japanese line "
        "(assistant_reply_JPS) that you would ACTUALLY have spoken for this reply.",
        "Rules: natural spoken Japanese, in your own voice. Never mirror the translation's word order. "
        "Plain spoken Japanese for a voice synthesizer: allowed marks are only 、。！？ "
        "No quotes, markdown, emoji, stage directions, or commentary.",
    ]
    if previous_user:
        lines.append("The user's message right before this reply was: " + previous_user[:300])
    lines.append("Displayed reply:")
    lines.append(english_reply)
    lines.append("Output ONLY the Japanese line.")
    return chr(10).join(lines)


def _voice_line_for_reply(llm, english_reply: str, previous_user) -> str:
    with call_log.tag("voice_backfill"):
        content = _translate_sections(llm, english_reply, lambda part: [
            {"role": "user", "content": _voice_rewrite_prompt(part, previous_user)}], background=True)
    return _strip_thinking(content).strip().strip(chr(34)).strip()


def voice_line_for_edit(english_reply: str, previous_user) -> str:
    """The Japanese line for a reply the user edited (in English) in the UI.

    Her prompt history and long-term memory read the Japanese column, so an
    edit only steers her once this line is rewritten too. Raises when the
    model is unreachable or returns no Japanese - the caller then refuses
    the edit instead of saving English and Japanese that disagree.
    """
    with call_log.tag("edit_rewrite"):
        client = _translation_llm("edit_rewrite")
        local = _is_local(client)
        start = _reply_prompt_start(_lang_rules(_PLAIN_RULES_JA), NO_WEB_BLOCK) if local else []

        def render(part):
            messages = [{"role": "user", "content": _voice_rewrite_prompt(part, previous_user)}]
            return _merge_leading_system_messages(start + messages) if local else messages

        timeout = reply_timeout() if local else EDIT_REWRITE_TIMEOUT_CLOUD_S
        content = _translate_sections(client, english_reply, render, timeout=timeout)
    jps = _clean_tts_text(_strip_thinking(content).strip().strip(chr(34)).strip())
    if not _has_japanese(jps):
        raise ValueError("model returned no Japanese")
    return jps


def suggest_name_reading(name: str) -> str:
    """A kana reading for the user's saved name, for the voice ("Alex" ->
    アレックス). Initials and kana names need no model call (speech_text.
    rule_reading); anything else costs ONE short call, made only when the
    user asks for a suggestion. An unusable cloud suggestion returns an empty
    reading so the user can type it."""
    rule = speech_text.rule_reading(name)
    if rule or not (name or "").strip():
        return rule
    local = False
    try:
        client = _helper_llm("name_reading")
        local = _is_local(client)
        timeout = reply_timeout() if local else _NAME_READING_TIMEOUT_CLOUD
        client = _helper_llm("name_reading", single_call_timeout=reply_jobs.remaining(timeout))
        with call_log.tag("name_reading"):
            reply = _invoke_reply_model(client, [{"role": "user", "content": (
                "How is this person's name written in Japanese katakana, as it "
                "is actually pronounced (for a voice to say it)? Output ONLY the "
                "katakana, nothing else.\n\nName: " + name.strip()[:60])}])
        content = reply.content if isinstance(reply.content, str) else str(reply.content)
        reading = _strip_thinking(content).strip().strip("\"'「」『』。").strip()
        if speech_text.is_kana(reading) and len(reading) <= 20:
            return reading
        if local:
            raise ValueError("Name reading did not return usable kana")
    except (reply_jobs.Cancelled, reply_jobs.Deadline, chatgpt_llm.ChatGPTError):
        raise
    except Exception as e:
        if local:
            raise
        print("[Amadeus] Name reading suggestion failed:", repr(e))
    return ""


# ---------- CONCERNS SEED (one-time, background, at startup) ----------
#
# The concerns list starts empty, so a first look at the last 30 days of
# chats (their rolling summaries + last user lines) gives her up to three
# things already on her mind (user decision 2026-10-30). Runs once: the
# concerns file it creates (even empty) is the marker. One plain call.

_SEED_MAX = 3


@chatgpt_llm.background_task
def seed_concerns_once() -> None:
    if not helper_llm.background_allowed():
        return
    import os
    path = _concerns_path()
    if os.path.exists(path):
        return
    try:
        material = store.recent_user_material()
        if not material.strip():
            concerns.save([], path=path)
            return
        prompt = chr(10).join([
            "Below are recent conversations between a user and Amadeus, an AI "
            "assistant based on the memories of Makise Kurisu. List up to "
            f"{_SEED_MAX} things the USER mentioned that a caring friend would "
            "still follow up on now (an exam, being ill, an interview, a "
            "problem, skipped meals) - only ones that may still be open, not "
            "small talk. Today is " + datetime.now().strftime("%A %Y-%m-%d") + ".",
            "One per line, exactly: CONCERN: <a few English words> | WHEN: "
            "<YYYY-MM-DD if a day was given, else none>. If there is nothing, "
            "reply: CONCERN: none",
            "",
            "",
        ])
        with call_log.tag("concerns_seed"):
            llm, budget = helper_budget.short_call(_helper_llm("concerns_seed"))
            reply = llm.invoke(budget.text_request(prompt, material))
        content = reply.content if isinstance(reply.content, str) else str(reply.content)
        text = _strip_thinking(content)
        concerns.save([], path=path)
        added = 0
        for m in re.finditer(r"(?im)^[\s*\-]*CONCERN\s*[:=]\s*([^|\n]*)"
                             r"(?:\|\s*WHEN\s*[:=]\s*(\S+))?", text):
            if added >= _SEED_MAX:
                break
            if concerns.add(m.group(1), m.group(2), path=path):
                added += 1
        print(f"[Amadeus] Concerns seeded from recent chats: {added}")
    except Exception as exc:
        # No file written: it tries again on the next start.
        print(f"[Amadeus] Concerns seed skipped (will retry next start): {exc!r}")


@chatgpt_llm.background_task
def backfill_japanese_voice() -> None:
    global _BACKFILL_STARTED
    if _BACKFILL_STARTED or not helper_llm.background_allowed():
        return
    _BACKFILL_STARTED = True
    try:
        pending = store.get_unvoiced_assistant_messages()
        if not pending:
            print("[Amadeus] Backfill: all replies already have Japanese voice")
            return
        print(f"[Amadeus] Backfill: {len(pending)} old replies need Japanese voice")
        llm = None
        # Give the local model server up to ~3 minutes to come online.
        for _ in range(9):
            try:
                llm = _translation_llm("voice_backfill")
                break
            except Exception:
                threading.Event().wait(20)
        if llm is None:
            print("[Amadeus] Backfill: model server not reachable, will retry next launch")
            return
        failures = 0
        for row in pending:
            try:
                jps = _voice_line_for_reply(llm, row["content"], row.get("prev_user"))
                if not _has_japanese(jps):
                    raise ValueError("model returned no Japanese")
                store.set_message_japanese(row["id"], jps)
                failures = 0
                print(f"[Amadeus] Backfill: voiced message {row['id']}")
            except chatgpt_llm.ChatGPTError:
                return
            except Exception as exc:
                failures += 1
                print(f"[Amadeus] Backfill failed at message {row['id']}: {exc!r}")
                if failures >= 3:
                    print("[Amadeus] Backfill stopping; will retry next launch")
                    return
        print("[Amadeus] Backfill: complete")
    except Exception as exc:
        print(f"[Amadeus] Backfill error: {exc!r}")


# ---------- ROLLING SUMMARY MERGE (tier-1 memory; registered on memory.py) ----------
#
# One plain-text call per fold, shrink, or legacy cleanup.

def summary_encoding():
    """Restore checkpoints using the selected model's tokenizer when available."""
    try:
        client = get_llm(API_KEY, LLM_Model)
        return context_window.encoding_for(context_window.client_options(client)[0])
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        print("[Amadeus] Summary tokenizer unavailable:", type(exc).__name__)
        return None


def _summary_messages(current_summary, new_exchange, out_cap, *, shrink=False, clean=False):
    if clean:
        prompt = (
            "Clean this conversation summary. Remove incidental touch events, touch wording, "
            "gesture timing, and quoted action stage directions. Keep the story, durable facts, "
            "decisions, relationships, and unresolved questions in the same language. "
            f"Return only the cleaned summary in plain prose, within {out_cap} tokens.\n\n"
            + current_summary
        )
    elif shrink:
        prompt = (
            "You maintain a running summary of a chat conversation so its older "
            "parts can be dropped from context without being forgotten. "
            "CURRENT SUMMARY:\n" + (current_summary or "(none yet)") +
            "\n\nTighten this summary to fit a smaller window: keep durable facts, "
            "decisions, names, relationships, plans, and open questions; drop "
            "small talk and repetitive phrasing; keep the language the conversation "
            "uses; plain prose, no headers, no quotes. Output ONLY the tightened "
            f"summary, aiming for at most {out_cap} tokens."
        )
    else:
        prompt = (
            "You maintain a running summary of a chat conversation so its older "
            "parts can be dropped from context without being forgotten. "
            "CURRENT SUMMARY:\n" + (current_summary or "(none yet)") +
            "\n\nNEW EXCHANGE TO FOLD IN:\n" + new_exchange +
            "\n\nMerge the new exchange into the summary: keep durable facts, "
            "decisions, names, plans, and open questions; drop small talk and "
            "incidental gestures, touches, and anything already covered; write in the language the conversation "
            "uses; plain prose, no headers, no quotes. Output ONLY the updated "
            f"summary, aiming for at most {out_cap} tokens."
        )
    pronouns = store.pronoun_sentence()
    if pronouns:
        prompt += " " + pronouns + " Use them when the summary refers to the user."
    return [{"role": "user", "content": prompt}]


def _summary_request(current_summary, token_cap, *, shrink=False, clean=False):
    """Resolve a real helper budget. Keep room for the seed and at least one small piece."""
    client = _helper_llm("summary")
    core, _ = context_window.client_options(client)
    cap = token_cap if clean else min(token_cap, summary_policy.OUTPUT_CAP_TOKENS)
    allowance = getattr(_llm_module, "summary_output_allowance", lambda _, n: n)
    minimum = 0 if shrink or clean else summary_policy.MIN_CHUNK_TOKENS
    while cap > 0:
        output = allowance(core, cap)
        budget = helper_budget.for_client(client, output_tokens=output)
        fixed = _summary_messages(current_summary, "", cap, shrink=shrink, clean=clean)
        room = budget.ceiling - budget.cost(fixed) - helper_budget.JOIN_MARGIN
        if room >= minimum:
            return client, core, cap, output, budget, room
        # Free output space before giving up. Never cut an existing summary to
        # make the input fit, as that would falsely advance durable coverage.
        if cap <= summary_policy.MIN_SUMMARY_TEXT_TOKENS:
            break
        cap = max(summary_policy.MIN_SUMMARY_TEXT_TOKENS, cap // 2)
    raise context_window.PromptTooLarge()


def _summary_piece_budget(seed, cap):
    if not helper_llm.background_allowed():
        return None
    _, _, _, _, budget, room = _summary_request(seed, cap)
    return room, budget.encoding


@chatgpt_llm.background_task
def _merge_summary_llm(current_summary: str, new_exchange: str, token_cap: int,
                       *, shrink: bool = False, clean: bool = False) -> str:
    if not helper_llm.background_allowed():
        return ""  # memory.py can fold the exchange without a model
    llm, core, out_cap, output_allowance, budget, _ = _summary_request(
        current_summary, token_cap, shrink=shrink, clean=clean)
    messages = _summary_messages(current_summary, new_exchange, out_cap, shrink=shrink, clean=clean)
    local = _is_local(core)
    encoding = budget.encoding
    if not budget.fits(messages):
        raise context_window.PromptTooLarge()
    with call_log.tag("summary"):
        if local:
            content, finish_reason = _llm_module.invoke_local_summary(core, messages, output_allowance)
        else:
            reply = llm.bind(max_tokens=output_allowance).invoke(messages)
            content = reply.content if isinstance(reply.content, str) else str(reply.content)
            finish_reason = (getattr(reply, "response_metadata", None) or {}).get("finish_reason")
    text = _strip_thinking(content).strip().strip(chr(34)).strip()
    if finish_reason == "length":
        text = store._clip_summary(text, out_cap, encoding=context_window.fresh_encoding(encoding),
                                   complete_only=True)
    if not text:
        raise ValueError("model returned an empty summary")
    return text


_merge_summary_llm._amadeus_live_merger = True
_merge_summary_llm.piece_budget = _summary_piece_budget
store.set_summary_merger(_merge_summary_llm)
