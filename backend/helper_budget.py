"""Size a routine call against the model that will receive it, including bound options."""
import json
from dataclasses import dataclass

import context_window as window

# ---- TUNABLES ----
JOIN_MARGIN = 16  # tokenizer differences at the join between instructions and source text
SHORT_OUTPUT = 512  # fallback on small windows for classification and short notes


@dataclass(frozen=True)
class Budget:
    """Space for the messages only. Request framing, schema and output are reserved."""

    ceiling: int
    encoding: object = None

    def count(self, text):
        return window.count_text(text, self.encoding)

    def cost(self, messages):
        return sum(window.message_cost(m, self.encoding) for m in messages)

    def fits(self, messages):
        return self.cost(messages) <= self.ceiling

    def clip(self, text, tokens, *, tail=False):
        """Longest fitting prefix or suffix. A zero allowance always yields empty text."""
        if tokens <= 0:
            return ""
        if self.count(text) <= tokens:
            return text
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if self.count(text[-mid:] if tail else text[:mid]) <= tokens:
                low = mid
            else:
                high = mid - 1
        return text[len(text) - low:] if tail else text[:low]

    def pieces(self, text, tokens):
        """Lossless sections, preferring a nearby paragraph break."""
        while text:
            part = self.clip(text, tokens)
            if not part:
                raise window.PromptTooLarge()
            if len(part) < len(text):
                cut = part.rfind("\n", len(part) * 3 // 4)
                if cut >= 0 and self.count(part[:cut + 1]) <= tokens:
                    part = part[:cut + 1]
            yield part
            text = text[len(part):]

    def text_request(self, prefix, text, *, tail=False):
        """Fit optional source material while retaining all of the instructions."""
        messages = [{"role": "user", "content": prefix + text}]
        if self.fits(messages):
            return messages
        messages[0]["content"] = prefix
        room = self.ceiling - self.cost(messages) - JOIN_MARGIN
        kept = self.clip(text, room, tail=tail)
        if not kept.strip():
            raise window.PromptTooLarge()
        messages[0]["content"] += kept
        if not self.fits(messages):
            raise window.PromptTooLarge()
        return messages


def for_client(client, *, output_tokens=None, schema=None):
    """Resolve the helper itself, including local server metadata and tool bindings."""
    import llm

    core, _ = window._binding(client)
    # In-process adapters can expose only invoke(), with no endpoint or model metadata.
    remote = isinstance(getattr(core, "openai_api_base", None), str)
    options = window.client_options(client)[1] if remote else {}
    info = getattr(llm, "context_budget_info", None)
    if remote and info:
        configured, default, limits = info(client)
    else:
        configured, default, limits = None, window.DEFAULT_TOTAL_CAP_CLOUD, window.UNKNOWN_LIMITS
    allowance = window.reply_allowance(core, options, output_tokens=output_tokens)
    resolve = getattr(llm, "usable_prompt_cap", None)
    cap = resolve(configured, default, limits, allowance) if resolve else configured or default
    room = window.input_ceiling(limits, cap, allowance) - window.REQUEST_FRAMING
    encoding = window.encoding_for(core) if remote else None
    schema = schema or options.get("tools") or options.get("response_format")
    if schema:
        room -= window.count_text(json.dumps(schema, ensure_ascii=False), encoding) + window.MESSAGE_FRAMING
    return Budget(max(0, room), encoding)


def short_call(client):
    """Make room for short background jobs on servers whose default reply fills the window."""
    budget = for_client(client)
    if budget.ceiling < SHORT_OUTPUT * 2 and callable(getattr(client, "bind", None)):
        smaller = for_client(client, output_tokens=SHORT_OUTPUT)
        if smaller.ceiling > budget.ceiling:
            return client.bind(max_tokens=SHORT_OUTPUT), smaller
    return client, budget
