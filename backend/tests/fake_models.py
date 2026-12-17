"""Offline tool-call doubles for greetings, weather and web search."""

# TUNABLES: individual tests pass their own greeting, script or router response.


class FakeReply:
    def __init__(self, content="", tool_calls=None, tool_call_chunks=None):
        self.content = content
        self.tool_calls = tool_calls
        self.tool_call_chunks = tool_call_chunks


class FakeBound:
    """Stands in for a langchain bind_tools() result."""

    def __init__(self, handler, log, triage=None):
        self.handler = handler  # fn(convo) -> FakeReply (or raises)
        self.log = log          # one entry per invoke: the convo that was sent
        self.triage = triage    # canned answer for the web-triage router call

    def invoke(self, convo):
        self.log.append(list(convo))
        # The web-triage router call is answered with a canned tool call
        # (default: "no/no" - defer to the keyword routing), never with the
        # test's own handler. Tests opt in to an affirmative triage by
        # passing triage=... to FakeLLM.
        last = convo[-1] if convo else {}
        if (last.get("role") == "user"
                and isinstance(last.get("content"), str)
                and last["content"].startswith("Classify the user's latest")):
            return FakeReply(tool_calls=self.triage
                                        if self.triage is not None
                                        else triage_call())
        return self.handler(convo)

    def bind(self, **kwargs):
        return self  # the tool_choice downgrade is a no-op in the fake

    async def ainvoke(self, convo, **kwargs):
        return self.invoke(convo)


class FakeLLM:
    def __init__(self, handler, log, triage=None):
        self.handler = handler
        self.log = log
        self.last_tools = None
        self.triage = triage if triage is not None else triage_call()

    def bind_tools(self, tools, tool_choice=None):
        self.last_tools = [t.get("function", {}).get("name") for t in tools]
        return FakeBound(self.handler, self.log, self.triage)

    def invoke(self, messages):
        return self.handler(messages)


def pack_call(eng="ok", jps="\u3057\u3083\u3088"):
    return [{"name": "AmadeusPack",
             "args": {"assistant_reply_JPS": jps, "assistant_reply_ENG": eng}}]


def triage_call(weather="no", place="none", search="no", topic="none"):
    """A canned web_triage tool call (the router speaks yes/no/none)."""
    return [{"name": "WebTriagePack",
             "args": {"wants_weather": weather, "weather_place": place,
                      "wants_search": search, "search_topic": topic}}]


class _FakeBound:
    def __init__(self, handler):
        self._handler = handler

    def invoke(self, messages):
        return self._handler(messages)


class GreetingLLM:
    """Stands in for get_llm(): bind_tools(...).invoke(messages) - the exact
    surface generate_greeting() uses via _invoke_forced - records the prompt
    and answers with a canned AmadeusPack tool call (or raises per the
    attempt script)."""

    def __init__(self, script=None, eng="Welcome back.", jps="おかえり。"):
        self.script = list(script) if script else []
        self.eng = eng
        self.jps = jps
        self.calls = 0
        self.last_messages = None
        self.last_tool_choice = None
        self.last_tool_names = None

    def bind_tools(self, tools, tool_choice=None):
        self.last_tool_choice = tool_choice
        self.last_tool_names = [t.get("function", {}).get("name")
                                if isinstance(t, dict) else None
                                for t in tools]
        return _FakeBound(self._invoke)

    def _invoke(self, messages):
        self.calls += 1
        self.last_messages = messages
        if self.script:
            step = self.script.pop(0)
            if isinstance(step, Exception):
                raise step
            return step  # a FakeReply
        return FakeReply(tool_calls=pack_call(self.eng, self.jps))
