"""Device metadata for a chat event and its response prompt."""

from uuid import UUID

# ---- TUNABLES ----
ALLOWED_DEVICES = ("desktop", "phone", "glasses")
LABEL_FORMAT = "(from: {device})"
MOBILE_HINT = "?1"
MOBILE_USER_AGENT_MARKERS = ("iphone", "ipod", "windows phone", "mobile")


def valid_device(value):
    return value if isinstance(value, str) and value in ALLOWED_DEVICES else None


def request_device(value, headers):
    if value is not None:
        return valid_device(value)
    if headers.get("Sec-CH-UA-Mobile") == MOBILE_HINT:
        return "phone"
    agent = headers.get("User-Agent", "").lower()
    return "phone" if any(marker in agent for marker in MOBILE_USER_AGENT_MARKERS) else None


def request_uuid(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = UUID(value)
    except ValueError:
        return None
    return str(parsed) if value.lower() == str(parsed) else None


def prompt_content(message):
    device = valid_device(message.get("_window_show_client"))
    content = message.get("content")
    if device is None or message.get("role") != "user":
        return content
    label = LABEL_FORMAT.format(device=device)
    if isinstance(content, list):
        return [{"type": "text", "text": label}, *content]
    return f"{label}\n{content}" if content else label
