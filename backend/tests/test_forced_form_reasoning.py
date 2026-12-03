"""A server that refuses a forced reply form while thinking is on (NInfer:
"a forced tool_choice cannot be combined with reasoning that the request
enables"): she keeps her form instead of a plain-text salvage."""
import unittest
from unittest.mock import patch

import chat
import context_window

REFUSAL = ("Error code: 400 - {'error': {'code': 'tool_choice_not_supported', "
           "'message': 'a forced tool_choice cannot be combined with reasoning "
           "that the request enables', 'param': 'tool_choice'}}")
OLD_REFUSAL = ("Error code: 400 - tool_choice='required' requires at least one "
               "tool call, which NInfer cannot guarantee")


class _Refused(Exception):
    status_code = 400


def _pack():
    return [{"name": "AmadeusPack",
             "args": {"assistant_reply_JPS": "うん", "assistant_reply_ENG": "Yes."}}]


class _Reply:
    def __init__(self, content="", tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls


class _Core:
    """The chat client under the binding: its own extra_body."""
    def __init__(self, extra_body):
        self.extra_body = extra_body


class _Bound:
    """A langchain binding stand-in: answers by the (merged) bound kwargs."""
    def __init__(self, answer, log, kwargs=None, core=None):
        self.answer = answer
        self.log = log
        self.kwargs = kwargs or {}
        self.bound = core or _Core({"chat_template_kwargs": {"enable_thinking": True},
                                    "thinking_budget_tokens": 1024})

    def bind(self, **kwargs):
        return _Bound(self.answer, self.log, {**self.kwargs, **kwargs}, self.bound)

    def invoke(self, convo):
        # What langchain sends: a bound extra_body REPLACES the client's.
        options = self.kwargs.get("extra_body") or self.bound.extra_body
        thinking = options.get("chat_template_kwargs", {}).get("enable_thinking")
        choice = self.kwargs.get("tool_choice", "required")
        self.log.append((choice, thinking, "thinking_budget_tokens" in options))
        return self.answer(choice, thinking)


def _server(plain_when_auto=True):
    """NInfer's rules: forced + thinking -> 400; otherwise a reply."""
    def answer(choice, thinking):
        if choice == "required" and thinking:
            raise _Refused(REFUSAL)
        if choice == "auto" and plain_when_auto:
            return _Reply(content="Plain words.")
        return _Reply(tool_calls=_pack())
    return answer


CONVO = [{"role": "user", "content": "hi"}]


class ForcedFormWithReasoningTests(unittest.TestCase):
    def test_detects_only_the_reasoning_refusal(self):
        self.assertTrue(chat._forced_refused_for_reasoning(_Refused(REFUSAL)))
        self.assertFalse(chat._forced_refused_for_reasoning(_Refused(OLD_REFUSAL)))
        self.assertFalse(chat._forced_refused_for_reasoning(_Refused("context overflow")))

    def test_thinking_first_keeps_form_when_she_uses_it(self):
        log = []
        out = chat._invoke_forced(_Bound(_server(plain_when_auto=False), log), CONVO)
        self.assertEqual(out.tool_calls[0]["name"], "AmadeusPack")
        self.assertEqual(log, [("required", True, True), ("auto", True, True)])

    def test_thinking_first_plain_text_gets_forced_form_without_thinking(self):
        log = []
        out = chat._invoke_forced(_Bound(_server(), log), CONVO)
        self.assertEqual(out.tool_calls[0]["name"], "AmadeusPack")
        # Last call: forced, thinking off, no budget field.
        self.assertEqual(log[-1], ("required", False, False))
        self.assertEqual(len(log), 3)

    def test_form_first_skips_the_thinking_attempt(self):
        log = []
        with patch.object(chat, "FORCED_FORM_WITH_REASONING", "form_first"):
            out = chat._invoke_forced(_Bound(_server(), log), CONVO)
        self.assertEqual(out.tool_calls[0]["name"], "AmadeusPack")
        self.assertEqual(log, [("required", True, True), ("required", False, False)])

    def test_failed_thinking_off_retry_keeps_plain_text(self):
        log = []

        def answer(choice, thinking):
            if choice == "required":
                raise _Refused(REFUSAL if thinking else "Error code: 400 - bad schema")
            return _Reply(content="Plain words.")
        out = chat._invoke_forced(_Bound(answer, log), CONVO)
        self.assertEqual(out.content, "Plain words.")

    def test_no_local_thinking_switch_stays_on_auto(self):
        log = []
        core = _Core({"reasoning_effort": "medium"})

        def answer(choice, thinking):
            if choice == "required":
                raise _Refused(REFUSAL)
            return _Reply(content="Plain words.")
        out = chat._invoke_forced(_Bound(answer, log, core=core), CONVO)
        self.assertEqual(out.content, "Plain words.")
        self.assertEqual([c for c, _t, _b in log], ["required", "auto"])

    def test_old_refusal_keeps_the_old_auto_retry(self):
        log = []

        def answer(choice, thinking):
            if choice == "required":
                raise _Refused(OLD_REFUSAL)
            return _Reply(content="Plain words.")
        out = chat._invoke_forced(_Bound(answer, log), CONVO)
        self.assertEqual(out.content, "Plain words.")
        self.assertEqual(len(log), 2)

    def test_real_client_binding_turns_thinking_off(self):
        from langchain_openai import ChatOpenAI
        client = ChatOpenAI(model="m", api_key="x", base_url="http://127.0.0.1:8081/v1",
                            extra_body={"chat_template_kwargs": {"enable_thinking": True},
                                        "thinking_budget_tokens": 1024, "top_k": 64})
        bound = client.bind_tools([{"type": "function", "function": {
            "name": "AmadeusPack", "parameters": {"type": "object", "properties": {}}}}],
            tool_choice="required")
        off = chat._without_thinking(bound)
        _core, options = context_window.client_options(off)
        self.assertFalse(options["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(options["top_k"], 64)
        self.assertEqual(options["tool_choice"], "required")
        payload = off.bound._get_request_payload([("user", "hi")], **off.kwargs)
        self.assertFalse(payload["extra_body"]["chat_template_kwargs"]["enable_thinking"])
        self.assertNotIn("thinking_budget_tokens", payload["extra_body"])


if __name__ == "__main__":
    unittest.main()
