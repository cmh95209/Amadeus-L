"""What each cloud service is told so it reuses a prompt (prompt_cache.py)."""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.messages import AIMessage, convert_to_messages
from langchain_core.outputs import ChatGeneration, ChatResult

import call_log
import llm
import prompt_cache

OPENROUTER = "https://openrouter.ai/api/v1"
MARK = {"type": "ephemeral"}


def chat_of(*roles):
    return [{"role": role, "content": f"{role} {i}"} for i, role in enumerate(roles)]


REPLY = chat_of("system", "user", "assistant", "user", "assistant", "user", "user")
THOUGHT = chat_of("system", "user", "assistant", "user", "assistant", "user")


REPLY_MESSAGES = convert_to_messages(REPLY)


def marked(payload):
    return [i for i, m in enumerate(payload["messages"]) if "cache_control" in json.dumps(m)]


class PromptCacheTests(unittest.TestCase):
    def ask(self, base, model="m", messages=REPLY, job="reply", **more):
        payload = {"messages": copy.deepcopy(messages), **more}
        before = copy.deepcopy(payload)
        with call_log.tag(job):
            out = prompt_cache.prepare(payload, base, model)
        self.assertEqual(payload, before, "the caller's request was changed")
        return out

    def test_claude_and_listed_qwen_get_marks_on_what_stays(self):
        for model in ("anthropic/claude-sonnet-5.6", "anthropic/claude-opus-5.6:beta", "qwen/qwen3-max"):
            with self.subTest(model):
                out = self.ask(OPENROUTER, model)
                self.assertEqual(marked(out), [0, 3])     # never the two last: they change
                self.assertEqual(out["messages"][3]["content"],
                                 [{"type": "text", "text": "user 3", "cache_control": MARK}])
        self.assertEqual(marked(self.ask(OPENROUTER, "anthropic/claude-sonnet-5.6", THOUGHT, "inner_thought")), [0, 3])

    def test_other_models_get_no_marks(self):
        for model in ("google/gemini-4-argon", "openai/gpt-5.6", "deepseek/deepseek-v4", "qwen/qwen3.8-27b"):
            self.assertEqual(marked(self.ask(OPENROUTER, model)), [], model)

    def test_a_first_message_a_picture_and_a_tool_round(self):
        claude = "anthropic/claude-sonnet-5.6"
        self.assertEqual(marked(self.ask(OPENROUTER, claude, chat_of("system", "user", "user"))), [0])
        picture = copy.deepcopy(REPLY)
        picture[3]["content"] = [{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:x"}}]
        out = self.ask(OPENROUTER, claude, picture)["messages"][3]["content"]
        self.assertEqual((out[0]["cache_control"], "cache_control" in out[1]), (MARK, False))
        tools = REPLY + [{"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
                         {"role": "tool", "content": "r", "tool_call_id": "1"}]
        self.assertEqual(marked(self.ask(OPENROUTER, claude, tools)), [0, 3])

    def test_the_key_field_of_each_service(self):
        for base, field in ((OPENROUTER, "session_id"), ("https://api.openai.com/v1", "prompt_cache_key"),
                            ("https://api.mistral.ai/v1", "prompt_cache_key")):
            with self.subTest(base):
                out = self.ask(base, extra_body={"reasoning": {"effort": "low"}})["extra_body"]
                self.assertEqual(out["reasoning"], {"effort": "low"})
                self.assertRegex(out[field], r"^amadeus-[0-9a-f]{32}$")
                self.assertEqual(self.ask(base, messages=THOUGHT, job="inner_thought")["extra_body"][field], out[field])

    def test_everyone_else_and_helper_calls_are_left_alone(self):
        for base in ("https://api.deepseek.com", "https://api.x.ai/v1", "https://api.groq.com/openai/v1",
                     "http://127.0.0.1:8091/v1", "https://openrouter.ai.example.com/v1",
                     "https://generativelanguage.googleapis.com/v1beta/openai/"):
            self.assertEqual(self.ask(base, "anthropic/claude-sonnet-5.6"), {"messages": REPLY}, base)
        for job in ("translation", "summary", "caption", "settings_test", "other"):
            self.assertEqual(self.ask(OPENROUTER, "anthropic/claude-sonnet-5.6", job=job), {"messages": REPLY}, job)

    def test_trouble_never_stops_the_request(self):
        with patch.object(prompt_cache, "_mark", side_effect=RuntimeError("x")), patch("builtins.print"):
            self.assertEqual(self.ask(OPENROUTER, "anthropic/claude-sonnet-5.6"), {"messages": REPLY})

    def refusing(self, base, model, message, always=False, job="reply"):
        """A server that refuses the hints: what was sent, and what came of it."""
        sent = []

        class Refused(Exception):
            status_code = 400

        def generate(client, messages, **kwargs):
            body = client._get_request_payload(messages)
            hinted = any(name in json.dumps(body) for name in ("session_id", "prompt_cache_key", "cache_control"))
            sent.append(hinted)
            if hinted or always:
                raise Refused(message)
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])
        client = llm.get_llm_for(base, "k", model, reasoning="low")
        self.addCleanup(prompt_cache._refused.clear)
        with patch.object(llm.ChatOpenAI, "_generate", generate), patch("builtins.print"), call_log.tag(job):
            try:
                return sent, client.invoke(REPLY).content
            except Refused as exc:
                return sent, str(exc)

    def test_a_refused_hint_never_costs_her_reply(self):
        for base, model in ((OPENROUTER, "anthropic/claude-sonnet-5.6"), ("https://api.mistral.ai/v1", "mistral-large"),
                            ("https://api.openai.com/v1", "gpt-5.6")):
            for message in ("unknown field prompt_cache_key", "bad request"):
                with self.subTest(base, message=message):
                    prompt_cache._refused.clear()
                    self.assertEqual(self.refusing(base, model, message), ([True, False], "ok"))
                    self.assertEqual(self.refusing(base, model, message), ([False], "ok"))   # remembered

    def test_the_resend_has_only_the_time_that_is_left(self):
        import time
        import reply_jobs
        given = []

        class Refused(Exception):
            status_code = 400

        def generate(client, messages, **kwargs):
            given.append(kwargs["timeout"])
            if len(given) == 1:
                time.sleep(0.5)
                raise Refused("bad")
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])
        self.addCleanup(prompt_cache._refused.clear)
        for touch in (False, True):
            given.clear()
            prompt_cache._refused.clear()
            client = llm.get_llm_for(OPENROUTER, "k", "anthropic/claude-sonnet-5.6", reasoning="low",
                                     **({"single_call_timeout": 20} if touch else {}))
            with self.subTest(touch=touch), patch.object(llm.ChatOpenAI, "_generate", generate), \
                    patch("builtins.print"), call_log.tag("touch_reaction" if touch else "reply"), \
                    patch.object(reply_jobs, "remaining", self.clock(5)):
                self.assertEqual(client._generate(REPLY_MESSAGES).generations[0].message.content, "ok")
                self.assertEqual(len(given), 2)
                self.assertLess(given[1], given[0] - 0.4)

    @staticmethod
    def clock(seconds):
        import time
        end = time.monotonic() + seconds

        def remaining(limit=None):
            left = end - time.monotonic()
            return left if limit is None else min(limit, left)
        return remaining

    def test_another_kind_of_refusal_stays_and_the_hints_too(self):
        sent, result = self.refusing(OPENROUTER, "anthropic/claude-sonnet-5.6", "prompt is too long", always=True)
        self.assertEqual((sent[:2], result), ([True, False], "prompt is too long"))
        self.assertFalse(prompt_cache._refused)

    def test_the_real_client_sends_them(self):
        client = llm.get_llm_for(OPENROUTER, "k", "anthropic/claude-sonnet-5.6", reasoning="low")
        kept = copy.deepcopy(client.extra_body)
        with call_log.tag("reply"):
            payload = client._get_request_payload(REPLY)
        self.assertEqual(marked(payload), [0, 3])
        self.assertIn("session_id", payload["extra_body"])
        self.assertEqual(client.extra_body, kept)


if __name__ == "__main__":
    unittest.main()
