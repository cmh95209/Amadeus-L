"""Local engine and model facts. Never derive an engine from a port or a GGUF name."""
import json
import re
from pathlib import PureWindowsPath

# TUNABLES
PROPS_TTL = 60
ENGINES = ("basalt", "strata")
# How a chat template lets a request switch thinking off. Comments don't count.
_OFF_SWITCH = re.compile(r"enable_thinking|disable_(?:reasoning|thinking)|no_think|['\"](?:none|off|disabled)['\"]")
_COMMENT = re.compile(r"\{#.*?#\}", re.S)
_MUSE = re.compile(r"(?i)(?:^|[/_. -])muse[_. -]*glimmer(?:$|[/_. -]|\d)")


def engine_of(props, *, builtin=False):
    if builtin:
        return "llama.cpp"
    props = props or {}
    if isinstance(props.get("basalt"), dict):
        return "basalt"
    name = str(props.get("build_info") or "").lower().partition(" ")[0]
    return name if name in (*ENGINES, "ninfer") else ""


def muse(model, props=None):
    props = props or {}
    template = props.get("chat_template")
    # Aliases may bear no resemblance to the file. Never expose a path or template to Settings.
    return (any(_MUSE.search(str(s or "")) for s in
                (model, props.get("model_alias"), PureWindowsPath(str(props.get("model_path") or "")).name))
            or isinstance(template, str) and "reasoning_effort_map" in template
            and "<atem:function_calls>" in template)


def always_thinks(model, props, *, engine="", listed=None):
    """True for a model that has thinking levels and no way to switch thinking
    off. Its template decides. The listing Settings read from the template
    stands in for it, and a name is the last guess."""
    template = (props or {}).get("chat_template")
    if isinstance(template, str) and template.strip():
        template = _COMMENT.sub("", template)
        return "reasoning_effort" in template and not _OFF_SWITCH.search(template)
    return bool(listed and listed.get("minimum")) or engine == "basalt" and muse(model, props)


def accepted_levels(props):
    """The levels llama.cpp says this template takes. [] = it does not say."""
    caps = (props or {}).get("chat_template_caps")
    caps = caps if isinstance(caps, dict) else {}
    rejected = caps.get("reasoning_effort_rejected")
    if not caps.get("reasoning_effort_levels") or not isinstance(rejected, list):
        return []
    # Levels that render alike are listed once, so only a refusal rules one out.
    return [v for v in ("low", "medium", "high", "xhigh") if v not in rejected]


def positive(value):
    return value if type(value) is int and value > 0 else None


def catalog(rows):
    """Only project known fields. Keep aliases selectable and sleeping models usable."""
    facts = {}
    if not isinstance(rows, list):
        return facts
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        engine = row.get("owned_by")
        if engine not in ENGINES:
            continue
        name = row["id"]

        def section(key):
            return row[key] if isinstance(row.get(key), dict) else {}

        arch = section("architecture")
        outputs = arch.get("output_modalities")
        if isinstance(outputs, list) and outputs and "text" not in outputs:
            continue
        inputs = arch.get("input_modalities")
        tiers = section("reasoning").get("supported_efforts")
        status = section("status").get("value")
        facts[name] = {
            "engine": engine,
            "context": positive(row.get("context_length")) or positive(section("meta").get("n_ctx")),
            "output": positive(section("limit").get("output")),
            "state": status if status in ("loaded", "starting", "failed", "unloaded", "ready") else "",
            "media": [v for v in ("image", "video") if isinstance(inputs, list) and v in inputs],
            "levels": [v for v in ("none", "low", "medium", "high", "xhigh")
                       if isinstance(tiers, list) and v in tiers],
            "minimum": always_thinks(name, None, engine=engine),   # Settings asks the template next
        }
    return facts


def builtin_capabilities(state):
    """The launcher is authoritative for a loaded GGUF, including projector fallbacks."""
    return {
        "engine": "llama.cpp",
        "context": positive(state.get("context_window")) if state.get("state") in ("loading", "loaded") else None,
        "media": ["image"] if state.get("state") == "loaded" and state.get("pictures") else [],
        "identity": (state.get("file"), state.get("since")),
    }


def trusted_listing(props, listed):
    """A listing stands in for properties that are locked or were never read.
    Another program now on the same address answers for itself."""
    if listed and (props is None or props.get("locked") or engine_of(props) == listed["engine"]):
        return listed
    return None


def profile(model, props, *, builtin=False, listed=None):
    """Built-in always uses launcher limits, tokenizer and llama.cpp wire controls."""
    engine = engine_of(props, builtin=builtin)
    listed = trusted_listing(props, listed)
    if not engine and listed:
        engine = listed["engine"]
    caps = (props or {}).get("chat_template_caps")
    levels = listed["levels"] if listed else accepted_levels(props)
    return {
        "engine": engine,
        # NInfer keeps its own controls.
        "minimum": engine != "ninfer" and always_thinks(model, props, engine=engine, listed=listed),
        "effort": not (isinstance(caps, dict) and caps.get("supports_reasoning_effort") is False),
        "levels": levels,
        "tokenize": engine != "strata",
        # Other models never write these frames: their text is left alone.
        "frames": not builtin and muse(model, props),
    }


# Muse Glimmer's message frames. Prose discussing them remains ordinary dialogue.
_ADDRESS = r"(?:<\|start\|>\s*)?(?:assistant\s+)?to=([^\s<]{1,128})\s*"
_HEADER = re.compile(_ADDRESS + r"<\|message\|>")
_CUT_HEADER = re.compile(_ADDRESS + r"\Z")
# A real call holds a tag or JSON. Also a tag cut off before its ">". A call
# that was never closed ends where the next message does.
_ATEM = re.compile(r"<atem:function_calls\b[^>]*(?:\Z|>(?=\s*(?:[<{\[]|\Z))(?:"
                   r"(?:(?!<atem:function_calls\b).)*?</atem:function_calls\s*>"
                   r"|.*?(?=<\|(?:start|eom|eot)\|>|to=[^\s<]{1,128}\s*<\|message\|>|\Z)))", re.S)
# A header, one without an address (for the user), or the end of a message.
_BOUNDARY = re.compile(_HEADER.pattern + r"|(<\|start\|>\s*assistant\s*<\|message\|>)|<\|(?:start|eom|eot)\|>")
_FRAME_START = re.compile(r"\s*<\|(?:start|message|eom|eot)\|>")
# The text ends inside the next header: "<|eom|>assis", "<|eot|>assistant to=se".
_CUT_NEXT = re.compile(r"<\|(?:start|eom|eot)\|>(?:a|as|ass|assi|assis|assist|assista|assistan|assistant|t|to"
                       r"|(?:assistant\s+)?to=[^\s<]*|assistant\s+to?)?\s*\Z")
_FENCE = re.compile(r"\s*```(?:json)?\s*\n(.*)\n\s*```\s*", re.S | re.I)
_END_MARKERS = ("<|eot|>", "<|eom|>")
_CONTROLS = ("<|start|>", "<|message|>", *_END_MARKERS, "<atem:function_calls>")


def _whole_json(text):
    fenced = _FENCE.fullmatch(text)
    text = fenced[1] if fenced else text
    if not text.lstrip().startswith(("{", "[")):
        return False
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True


def visible_text(text):
    """What Muse Glimmer says to the user (callers check profile "frames"). The
    end of a message closes it, and only a complete user header opens the next
    one. A reply without framing is returned as it is, including one that
    quotes a marker."""
    if not isinstance(text, str) or ("<|" not in text and "<atem:" not in text) or _whole_json(text):
        return text
    ended = text.rstrip()
    while ended.endswith(_END_MARKERS):
        text = ended = ended[:-7].rstrip()
    if _whole_json(text):
        return text
    for header in _BOUNDARY.finditer(text):
        # Data for the user, quoted markers included.
        if (header[1] == "user" or header[2]) and _whole_json(text[header.end():]):
            return _spoken(text[:header.start()]) + text[header.end():]
    return _spoken(text)


def _spoken(text):
    framed = False
    suffix = "<" + text.rpartition("<")[2]
    if "<" in text and len(suffix) > 1 and any(
            control.startswith(suffix) and control != suffix for control in _CONTROLS):
        text = text.rpartition("<")[0]
        # Cut inside "to=self<|message|>": the address is not dialogue either.
        header = _CUT_HEADER.search(text) if "<|message|>".startswith(suffix) else None
        if header:
            text, framed = text[:header.start()], True
    if not (framed or _FRAME_START.match(text) or _HEADER.search(text)
            or _ATEM.search(text) or _CUT_NEXT.search(text)):
        return text
    text = _ATEM.sub("", text)
    chunks = []
    visible = True
    start = 0
    for boundary in _BOUNDARY.finditer(text):
        if visible:
            chunks.append(text[start:boundary.start()])
        visible = boundary[1] == "user" or boundary[2] is not None
        start = boundary.end()
    if visible:
        chunks.append(text[start:])
    # A framed reply cut at the first character of its next marker.
    return "".join(chunks).replace("<|message|>", "").removesuffix("<")
