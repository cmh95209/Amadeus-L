"""Translate Amadeus levels at send time, after per-call overrides and tool retries."""
from local_server_caps import ENGINES

# TUNABLES
MINIMUM_BUDGET = 128
SMALL_OUTPUT = 1024   # below this, minimum thinking gets its own room
LEVELS = ("low", "medium", "high", "xhigh")   # weakest first
BUDGET_FIELDS = ("thinking_budget_tokens", "thinking_budget", "reasoning_budget_tokens")


def supported(level, levels):
    """The closest effort the model lists, weaker before stronger. None = none of them."""
    if not levels or level in levels:
        return level
    wanted = LEVELS.index(level) if level in LEVELS else 0
    listed = [name for name in LEVELS if name in levels]
    weaker = [name for name in listed if LEVELS.index(name) < wanted]
    return weaker[-1] if weaker else listed[0] if listed else None


def adapt(extra, level, profile):
    engine = profile["engine"]
    if engine == "ninfer" and "thinking_budget_tokens" in extra:
        result = dict(extra)
        result.setdefault("thinking_budget", result.pop("thinking_budget_tokens"))
        return result
    if engine not in ENGINES and not profile.get("minimum"):
        return extra
    switch = extra.get("chat_template_kwargs")
    if not isinstance(switch, dict) or "enable_thinking" not in switch:
        return extra
    enabled = switch["enable_thinking"]
    if engine not in ENGINES:
        # llama.cpp hands these to the template, which has no on/off switch.
        result = dict(extra)
        controls = {k: v for k, v in switch.items() if k != "enable_thinking"}
        effort = supported(level if enabled else "low", profile.get("levels"))
        if effort:
            controls["reasoning_effort"] = effort
        result["chat_template_kwargs"] = controls
        if not enabled:
            result["thinking_budget_tokens"] = MINIMUM_BUDGET
        return result
    if not enabled and not profile["minimum"]:
        return extra
    result = dict(extra)
    budget = result.pop("thinking_budget_tokens", None) if enabled else MINIMUM_BUDGET
    if budget:
        result["reasoning_budget_tokens"] = budget
    effort = supported(level if enabled else "low", profile.get("levels"))
    if profile["effort"] and effort:
        # Strata's Ling dialect lets enable_thinking override an explicit effort.
        remaining = {k: v for k, v in switch.items() if k != "enable_thinking"}
        if remaining:
            result["chat_template_kwargs"] = remaining
        else:
            result.pop("chat_template_kwargs")
        result["reasoning_effort"] = effort
    return result
