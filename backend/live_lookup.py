"""Live lookups she runs herself (live-lookup plan, stage 1 - MH 2026-11-13).

2026-11-09: "Is it going to rain in <town> later?" slipped past the app's
weather word list, and weather was not one of her tools - so she gave a
thunderstorm forecast from nothing. Now:
- get_weather is a tool next to web_search: when the automatic weather path
  misses, she can still fetch the live data herself (the same Open-Meteo
  report, the same "Live weather" chip);
- a note at the START of the reply tells her nothing has been looked up yet
  this turn (the old "no web search was run" note only came after she had
  already answered).

The automatic weather path in chat.py stays as it is (fast; small models need
it) - this tool is the second chance. Every wording lives in TUNABLES; chat.py
only wires it in. The note goes into the part of the prompt that changes every
turn (the RIGHT NOW note, or after the newest message), never into the fixed
blocks, so the cloud prompt cache keeps working.
"""

import re

# =============================================================================
# TUNABLES
# =============================================================================

PLACES_MAX = 3      # places in one get_weather call ("both?" -> two towns)

GET_WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": (
            "Get LIVE weather and air quality (now, today and tomorrow, with the chance of "
            "rain) for a town or city, from a live weather service. Use it for ANY question "
            "about weather, rain, temperature, forecast, humidity or air quality - never "
            "answer those from your own knowledge. You may also use it when the user just "
            "mentions the weather where they are, to make your reply concrete. Take the place "
            "from the user's saved home town or the conversation when it is clear; when it is "
            "not clear, do not call this - ask the user which town."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "place": {"type": "string", "description": (
                    "The town or city name, e.g. \"Osaka\" or \"Springfield, Illinois\". "
                    "Several places: separate them with \";\".")},
            },
            "required": ["place"],
        },
    },
}

# The weather sentence of her web rules (fixed text: cache-safe).
WEATHER_RULE = (
    "WEATHER and AIR QUALITY: use the get_weather tool (never web_search) - take the town from "
    "the user's saved home town or the conversation when it is clear, ask which town when it "
    "is not, never guess one. When the user just mentions the weather where they are (not a "
    "question - \"it's so hot today\"), you may check it to make your reply concrete, if it "
    "adds something; a passing remark does not need a lookup. Never state a forecast, a "
    "chance of rain or a live figure you did not look up in this reply. ")

# Her note at the start of the reply (this turn only).
TURN_NOTE = (
    "[Lookups this turn: nothing has been looked up yet in this reply. Any live fact - "
    "weather, rain, a forecast, news, prices, scores - needs a lookup first (get_weather or "
    "web_search) before you state it. Never say you checked, looked up or have live data "
    "unless you ran the lookup in this reply.]")

# Her one retry after she stated weather without looking it up (chat._weather_retry).
RETRY_NOTE = (
    "[Check: your draft reply stated live weather (a forecast, a chance of rain or a "
    "temperature) but nothing was looked up. Run get_weather now for the town from the "
    "conversation; if the town is not clear, ask which town instead. Do not state any "
    "weather you did not look up.]")

# A place the weather service did not find ("KL"): her second chance.
NOT_FOUND_MARK = "could not find that place"   # in weather.NOT_FOUND_LINE
NOT_FOUND_NOTE = (
    "(If you know the full name of this place - an abbreviation or nickname written out, "
    "e.g. KL -> Kuala Lumpur - run get_weather again with that name now. If you do not, "
    "ask the user which town they mean. Do not describe its weather from memory.)")

NO_TOWN_RESULT = ("Nothing was looked up: no town is known from this conversation yet. "
                  "Ask the user which town or city they mean - do not pick one yourself.")

NO_PLACE_RESULT = ("No place was given, so nothing was looked up. Ask the user which town "
                   "they mean - do not guess.")

# =============================================================================


def places_of(args) -> list:
    """The places of one get_weather call (at most PLACES_MAX, no repeats)."""
    raw = str((args or {}).get("place") or (args or {}).get("query") or "")
    places = [p.strip(" \t\"'") for p in re.split(r"[;\n]", raw)]
    return list(dict.fromkeys(p for p in places if p))[:PLACES_MAX]


def weather_source(place: str, report: str) -> dict:
    """The source entry for one weather fetch (the "Live weather" chip).
    A failed fetch is still recorded - the user sees the web was used - with
    status "not_found" / "down", so the chip says what went wrong
    (MH 2026-11-16: the chip helps troubleshooting)."""
    text = report or ""
    if NOT_FOUND_MARK in text:
        status = "not_found"
    elif "could not be reached" in text:
        status = "down"
    else:
        status = "ok"
    return {"kind": "weather", "place": place, "url": "https://open-meteo.com/",
            "status": status}


def run_get_weather(args, fetch, record) -> tuple:
    """(the places, the text she reads). fetch(place) -> report text;
    record(entry) notes the source (the "Live weather" chip). Never raises."""
    places = places_of(args)
    if not places:
        return [], NO_PLACE_RESULT
    reports = []
    for place in places:
        try:
            report = fetch(place)
        except Exception as exc:
            print(f"[Amadeus] get_weather failed for '{place}': {exc!r}")
            report = "The live weather service could not be reached just now."
        record(weather_source(place, report))
        if NOT_FOUND_MARK in report:
            report += "\n" + NOT_FOUND_NOTE
        reports.append(f"Live weather data for '{place}':\n{report}")
    print("[Amadeus] get_weather (her own call): " + "; ".join(places))
    return places, ("(Fetched from the Open-Meteo service just now, times in each place's "
                    "local time.)\n" + "\n\n".join(reports))


def _before_tail(content: str, note: str, tail: str) -> str:
    """`content` + `note`, kept before the language reminder `tail` when the
    content ends with it (the reminder stays the last line of the prompt)."""
    end = "\n\n" + tail
    if tail and content.endswith(end):
        return content[:-len(end)] + "\n\n" + note + end
    return content + "\n\n" + note


def add_note_text(message, note, tail=None):
    """Keep the final language reminder and optional versions in sync."""
    if tail is None:
        import reply_lang
        tail = reply_lang.tail_line()
    out = {**message, "content": _before_tail(message["content"], note, tail)}
    if "_window_bases" in message:
        out["_window_bases"] = tuple(_before_tail(text, note, tail)
                                     for text in message["_window_bases"])
    return out


def add_turn_note(convo, right_now_label: str, note: str = None, tail: str = None) -> list:
    """The prompt with a note (TURN_NOTE by default) added for this turn:
    into the RIGHT NOW note when the prompt ends with one, else at the end
    of the newest user message (both are the part that changes every turn).
    The display-language reminder (reply_lang.tail_line, or `tail`) stays
    last: the note goes in before it (2026-12-12: after it, self-awareness
    placement no longer found the reminder)."""
    note = note or TURN_NOTE
    out = list(convo)
    if not out:
        return out
    if tail is None:
        try:
            import reply_lang
            tail = reply_lang.tail_line()
        except Exception:
            tail = ""
    last = out[-1]
    content = last.get("content")
    if last.get("role") == "system" and isinstance(content, str) \
            and content.startswith(right_now_label):
        out[-1] = add_note_text(last, note, tail)
        return out
    for i in range(len(out) - 1, -1, -1):
        if out[i].get("role") != "user":
            continue

        def with_note(content):
            if isinstance(content, list):
                return content + [{"type": "text", "text": note}]
            return _before_tail(str(content or ""), note, tail).strip()

        updated = {**out[i], "content": with_note(out[i].get("content"))}
        if "_window_required_content" in updated:
            updated["_window_required_content"] = with_note(updated["_window_required_content"])
        out[i] = updated
        return out
    return out
