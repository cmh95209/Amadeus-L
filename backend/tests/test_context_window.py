"""Budgeting, provider metadata, and total-cap migration without model calls."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import context_window as window
import memory as store


class _NoSummary:
    def batch_cutoff(self, targets, cutoff, headroom_cutoff):
        return cutoff

    def select(self, omitted, cap, encoding, budget, **planned):
        return ""


class AccountingTests(unittest.TestCase):
    def test_conservative_fallback_and_available_tokenizer(self):
        self.assertEqual(window.ASCII_CHARS_PER_TOKEN, 2)
        self.assertEqual(window.NON_ASCII_TOKENS_PER_CHAR, 2)
        for text, expected in (("birthday!", 5), ("誕生日", 6), ("生日 OK", 6),
                               ("café", 4), ("नमस्ते", 12), ("தமிழ்", 10)):
            with self.subTest(text=text):
                self.assertEqual(window.count_text(text), expected)
                self.assertEqual(window.message_cost({"content": text}),
                                 expected + window.MESSAGE_FRAMING)
        encoding = Mock()
        encoding.encode_ordinary.return_value = [1, 2]
        self.assertEqual(window.count_text("誕生日", encoding), 2)

    def test_output_reduces_model_and_user_limits(self):
        limits = window.ModelLimits(20_000, 11_000)
        self.assertEqual(window.input_ceiling(limits, 12_000, 4_000), 7600)
        self.assertEqual(window.input_ceiling(limits, 50_000, 4_000), 10_450)
        self.assertEqual(window.input_ceiling(window.ModelLimits(500), 10_000, 500), 0)
        base = type("Client", (), {"max_tokens": 4096})()
        self.assertEqual(window.reply_allowance(base, {"max_completion_tokens": 7000}), 7000)

    def _plan(self, prior, current, *, ceiling=5000, extra=(), schema=None):
        owner = window.HistoryDraft(7, [], _NoSummary())
        messages = [{"role": "system", "content": "instructions", "_window_owner": owner},
                    *prior, current, *extra]
        return window.plan_history(messages, owner, ceiling, schema=schema)

    def test_media_and_tool_growth_reduce_whole_exchange_suffix(self):
        prior = [{"role": "user", "content": "A" * 5300, "_window_exchange": 2, "_window_ids": (1,)},
                 {"role": "assistant", "content": "Earlier reply", "_window_exchange": 2,
                  "_window_ids": (2,)}]
        current = {"role": "user", "content": "What did I say?", "_window_ids": (3,)}
        self.assertEqual(self._plan(prior, current).verbatim_message_ids, (1, 2, 3))
        picture = {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + "A" * 60000}}
        with_media = {**current, "content": [{"type": "text", "text": current["content"]}, picture]}
        self.assertEqual(self._plan(prior, with_media).verbatim_message_ids, (1, 2, 3))
        results = {"role": "user", "content": "Search results " + "B" * 700, "_window_result": True}
        history = self._plan(prior, with_media, extra=[results], schema={"description": "X" * 400})
        self.assertEqual(history.verbatim_message_ids, (3,))
        self.assertIn(picture, history.messages[1]["content"])
        self.assertEqual(history.messages[-1]["content"], results["content"])
        self.assertNotIn("_window_result", history.messages[-1])

    def test_optional_material_is_removed_before_oversized_request_error(self):
        big = "x" * 2000
        current = {"role": "user", "content": "Question", "_window_ids": (3,)}
        optional = {"role": "user", "content": big, "_window_optional": True}
        results = {"role": "user", "content": big, "_window_result": True}
        history = self._plan([], current, ceiling=350, extra=[optional, results])
        self.assertEqual(history.verbatim_message_ids, (3,))
        self.assertIn(window.RESULT_TRUNCATED, history.messages[-1]["content"])
        with self.assertRaises(window.PromptTooLarge):
            self._plan([], {**current, "content": big}, ceiling=350)

    def test_desk_picture_survives_when_its_exchange_leaves_the_window(self):
        picture = {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA"}}
        old = {"role": "user", "content": [{"type": "text", "text": "old " * 1000}, picture],
               "_window_exchange": 1, "_window_ids": (1,), "_window_desk_parts": [picture],
               "_window_required_content": "old " * 1000}
        current = {"role": "user", "content": "Question", "_window_ids": (2,)}
        history = self._plan([old], current, ceiling=2400)
        self.assertEqual(history.verbatim_message_ids, (2,))
        self.assertEqual(history.messages[-1]["content"].count(picture), 1)


class ProviderTests(unittest.TestCase):
    endpoints = [
        {"tag": "first", "context_length": 32000, "max_prompt_tokens": 24000,
         "supported_parameters": ["tools"]},
        {"tag": "second/region", "context_length": 16000, "max_prompt_tokens": 12000},
    ]

    def test_published_limits_use_exact_ids(self):
        vertex = "https://us-central1-aiplatform.googleapis.com/v1/openapi"
        openai = "https://api.openai.com/v1"
        with patch.object(window.requests, "get") as get:
            self.assertEqual(window.resolve_limits(vertex, "google/gemini-3.8-flash"),
                             window.ModelLimits(1_048_576, 1_048_576))
            self.assertEqual(window.resolve_limits(vertex, "google/gemini-4-argon"),
                             window.ModelLimits(1_048_576))
            self.assertEqual(window.resolve_limits(openai, "gpt-4.1-2025-04-14").total, 1047576)
            self.assertEqual(window.resolve_limits(openai, "chat-latest").total, 400000)
            self.assertEqual(window.resolve_limits(openai, "anything", builtin_window=49152),
                             window.ModelLimits(49152))
            get.assert_not_called()

    def test_catalog_hit_matches_provider_ids_and_shares_the_cache(self):
        response = Mock()
        response.json.return_value = {"data": [
            {"id": "google/gemini-3.8-flash-made-up", "context_length": 200000,
             "top_provider": {"max_completion_tokens": 2000, "max_prompt_tokens": 120000}},
            {"id": "openai/gpt-next", "context_length": 16000,
             "top_provider": {"max_completion_tokens": 1000}},
            {"id": "vendor/custom-model", "context_length": 64000, "max_prompt_tokens": 32000},
        ]}
        vertex = "https://us-central1-aiplatform.googleapis.com/v1/openapi"
        gemini = "https://generativelanguage.googleapis.com/v1beta/openai"
        with patch.object(window, "_metadata", {}), patch.object(window.requests, "get",
                                                                return_value=response) as get:
            limits = window.resolve_limits(vertex, "gemini-3.8-flash-made-up", wait=True)
            self.assertEqual(limits, window.ModelLimits(200000, 120000, completion_limit=2000))
            self.assertEqual(window.resolve_limits(gemini, "google/gemini-3.8-flash-made-up"), limits)
            self.assertEqual(window.resolve_limits("https://proxy.example/v1", "vendor/custom-model"),
                             window.ModelLimits(64000, 32000))
            openai = window.resolve_limits("https://api.openai.com/v1", "gpt-next")
            self.assertEqual(openai, window.ModelLimits(16000, completion_limit=1000))
            self.assertEqual(window.input_ceiling(openai, 120000, 4000), 14250)
            get.assert_called_once_with(window.OPENROUTER_MODELS_URL,
                                        timeout=window.METADATA_TIMEOUT, allow_redirects=False)

    def test_catalog_miss_uses_the_custom_or_automatic_cloud_cap(self):
        response = Mock()
        response.json.return_value = {"data": [{"id": "vendor/model-other", "context_length": 8192}]}
        with patch.object(window, "_metadata", {}), patch.object(window.requests, "get",
                                                                return_value=response):
            limits = window.resolve_limits("https://proxy.example/v1", "vendor/model", wait=True)
        self.assertEqual(limits, window.UNKNOWN_LIMITS)
        self.assertEqual(limits.total_or(120000), 120000)
        self.assertEqual(limits.total_or(window.DEFAULT_TOTAL_CAP_CLOUD), 65536)
        ceiling = window.input_ceiling(limits, 120000, 4000)
        self.assertEqual(ceiling, 110200)
        self.assertEqual(window.input_ceiling(limits, window.DEFAULT_TOTAL_CAP_CLOUD, 4000), 58459)
        owner = window.HistoryDraft(1, [], None)
        messages = [{"role": "system", "content": "x" * 20000, "_window_owner": owner}]
        self.assertEqual(window.plan_history(messages, owner, ceiling).messages,
                         window.provider_messages(messages))

    def test_catalog_timeout_is_cached_as_unknown(self):
        with patch.object(window, "_metadata", {}), patch.object(
                window.requests, "get", side_effect=window.requests.Timeout) as get:
            self.assertEqual(window.resolve_limits("https://api.openai.com/v1", "gpt-next", wait=True),
                             window.UNKNOWN_LIMITS)
            self.assertEqual(window.resolve_limits("https://proxy.example/v1", "vendor/model"),
                             window.UNKNOWN_LIMITS)
            get.assert_called_once()

    def test_catalog_refresh_does_not_wait_on_the_reply_path(self):
        response = Mock()
        response.json.return_value = {"data": [{"id": "vendor/model", "context_length": 32000}]}
        release = window.threading.Event()

        def fetch(*args, **kwargs):
            if not release.wait(2):
                raise window.requests.Timeout()
            return response

        base = "https://proxy.example/v1"
        with patch.object(window, "_metadata", {}), patch.object(window.requests, "get", side_effect=fetch):
            self.assertEqual(window.resolve_limits(base, "vendor/model"), window.UNKNOWN_LIMITS)
            release.set()
            self.assertEqual(window.resolve_limits(base, "vendor/model", wait=True), window.ModelLimits(32000))

    def test_route_policy_change_and_metadata_cache(self):
        host = "https://openrouter.ai/api/v1"
        response = Mock()
        response.json.return_value = {"data": {"endpoints": self.endpoints}}
        with patch.object(window, "_metadata", {}), patch.object(window.requests, "get",
                                                                return_value=response) as get:
            all_routes = window.resolve_limits(host, "vendor/model", wait=True)
            self.assertEqual(all_routes, window.ModelLimits(16000, 12000))
            one_route = {"provider": {"only": ["first"]}}
            self.assertEqual(window.resolve_limits(host, "vendor/model", options=one_route, wait=True),
                             window.ModelLimits(32000, 24000))
            self.assertEqual(window.resolve_limits(host, "vendor/model", options=one_route),
                             window.ModelLimits(32000, 24000))
            self.assertEqual(get.call_count, 2)
        self.assertEqual(window.openrouter_limits(self.endpoints, {
            "order": ["first", "second"], "allow_fallbacks": False}), all_routes)
        self.assertEqual(window.openrouter_limits(self.endpoints, {
            "require_parameters": True}, ("tools",)), window.ModelLimits(32000, 24000))

    def test_missing_network_metadata_uses_fallback(self):
        with patch.object(window, "_metadata", {}), patch.object(
                window.requests, "get", side_effect=window.requests.ConnectionError):
            self.assertEqual(window.resolve_limits("https://openrouter.ai/api/v1",
                                                   "vendor/model", wait=True), window.UNKNOWN_LIMITS)

    def test_partial_openrouter_metadata_preserves_known_route_limits(self):
        limits = window.openrouter_limits([self.endpoints[0], {"tag": "unknown"}], {})
        self.assertEqual(limits, window.ModelLimits(32000, 24000, estimated=True))

    def test_custom_llama_cpp_uses_per_request_context(self):
        response = Mock()
        response.json.return_value = {"total_slots": 4, "default_generation_settings": {"n_ctx": 32768}}
        with patch.object(window, "_metadata", {}), patch.object(window.requests, "get",
                                                                return_value=response) as get:
            base = "http://127.0.0.1:1234/v1"
            with patch.dict(window.os.environ, {"AMADEUS_LLAMA_N_CTX": ""}):
                self.assertEqual(window.resolve_limits(base, "gemma", local=True, wait=True),
                                 window.ModelLimits(32768))
            self.assertEqual(get.call_args.args[0], "http://127.0.0.1:1234/props")
            self.assertEqual(window.resolve_limits(base, "gemma", local=True, options={"n_ctx": 49152}),
                             window.ModelLimits(49152))

    def test_unknown_local_context_leaves_the_size_to_the_prompt_cap(self):
        response = Mock()
        response.json.return_value = {"default_generation_settings": {}}
        with patch.object(window, "_metadata", {}), patch.dict(
                window.os.environ, {"AMADEUS_LLAMA_N_CTX": ""}), patch.object(
                window.requests, "get", return_value=response) as get:
            limits = window.resolve_limits("http://127.0.0.1:1234/v1", "gemma", local=True, wait=True)
            self.assertEqual(limits, window.LOCAL_UNKNOWN_LIMITS)
            automatic = window.automatic_cap(limits, local=True)
            self.assertEqual(automatic, 16384)
            # Room for her instructions (about 9,500 tokens before any chat).
            self.assertGreater(window.input_ceiling(limits, automatic, 4096), 11000)
            self.assertGreater(window.input_ceiling(limits, 120000, 4000), 100000)
            get.assert_called_once_with("http://127.0.0.1:1234/props",
                                        timeout=window.METADATA_TIMEOUT, allow_redirects=False)


class LocalTokenizerTests(unittest.TestCase):
    def setUp(self):
        counts = patch.object(window, "_token_counts", window.OrderedDict())
        counts.start()
        self.addCleanup(counts.stop)
        self.client = SimpleNamespace(openai_api_base="http://127.0.0.1:8091/v1",
                                      model_name="test", _amadeus_builtin=True)

    def test_16k_builtin_window_fits_japanese_welcome_and_caches_counts(self):
        fixed = "こんにちは" * 920
        owner = window.HistoryDraft(1, [], None)
        messages = [{"role": "system", "content": fixed, "_window_owner": owner}]
        ceiling = window.input_ceiling(window.ModelLimits(16384), 16384, 4096)
        self.assertGreater(window.byte_tokens(fixed), ceiling)
        response = Mock()
        response.json.return_value = {"tokens": [1] * 4600}
        with patch.object(window.requests, "post", return_value=response) as post:
            history = window.plan_history(messages, owner, ceiling,
                                          encoding=window.encoding_for(self.client), builtin=True)
            self.assertEqual(history.messages, [{"role": "system", "content": fixed}])
            self.assertEqual(window.count_text(fixed, window.encoding_for(self.client)), 4600)
        post.assert_called_once_with("http://127.0.0.1:8091/tokenize", json={"content": fixed},
                                    timeout=window.TOKENIZE_TIMEOUT, allow_redirects=False)

    def test_failure_falls_back_without_more_posts_for_this_plan(self):
        for failure in (window.requests.Timeout(), window.requests.HTTPError(), ValueError()):
            with self.subTest(failure=type(failure)), patch.object(
                    window.requests, "post", side_effect=failure) as post:
                encoding = window.encoding_for(self.client)
                self.assertEqual(window.count_text("誕生日", encoding), 6)
                self.assertEqual(window.count_text("hello", encoding), 3)
                post.assert_called_once()

    def test_only_verified_custom_server_gets_token_requests_and_media_cost_is_fixed(self):
        client = SimpleNamespace(openai_api_base="http://127.0.0.1:3000/path/v1/",
                                 model_name="Gemma")
        response = Mock()
        response.json.return_value = {"default_generation_settings": {"n_ctx": 16384}}
        tokens = Mock()
        tokens.json.return_value = {"tokens": [1, 2]}
        with patch.object(window, "_metadata", {}), patch.object(
                window.requests, "get", return_value=response), patch.object(
                window.requests, "post", return_value=tokens) as post:
            self.assertIsNone(window.encoding_for(client))
            window.resolve_limits(client.openai_api_base, client.model_name, local=True, wait=True)
            encoding = window.encoding_for(client)
            frame = window.RenderedVideoFrame("data:image/jpeg;base64,AA")
            message = {"content": [{"type": "text", "text": "frame"}, frame]}
            self.assertEqual(window.message_cost(message, encoding),
                             2 + 2 * window.MESSAGE_FRAMING + window.VIDEO_FRAME_TOKENS)
            post.assert_called_once_with("http://127.0.0.1:3000/path/tokenize",
                                         json={"content": "frame"}, timeout=window.TOKENIZE_TIMEOUT,
                                         allow_redirects=False)


class MigrationTests(unittest.TestCase):
    def test_custom_legacy_default_is_auto_and_other_values_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cap.txt"
            with patch.object(store, "PATH_TO_CONTEXT_BUDGET", str(path)):
                self.assertIsNone(store.load_context_budget())
                path.write_text("40000", encoding="utf-8")
                self.assertIsNone(store.load_context_budget())
                path.write_text("120000", encoding="utf-8")
                self.assertEqual(store.load_context_budget(), 120000)
                self.assertEqual(store.save_context_budget(40000), 40000)
                self.assertEqual(store.load_context_budget(), 40000)
                self.assertIsNone(store.save_context_budget(None))
                self.assertIsNone(store.load_context_budget())


class MemoryReserveAndOrderTests(unittest.TestCase):
    """Round 1: plan_history reserves room for memory, runs memory before search,
    passes exact verbatim_since + ids, and caches retries while rechecking changed windows."""

    def test_memory_reserve_runs_before_search_and_passes_verbatim_since(self):
        order = []
        seen = {}
        owner = window.HistoryDraft(16, [], _NoSummary())
        old_u = {"role": "user", "content": "A" * 2400, "_window_exchange": 1,
                 "_window_ids": (10,), "_window_created_at": 1700000100.0}
        old_a = {"role": "assistant", "content": "Reply", "_window_exchange": 1,
                 "_window_ids": (11,), "_window_created_at": 1700000110.0}
        cur_u = {"role": "user", "content": "When is my birthday?",
                 "_window_ids": (20,), "_window_created_at": 1700009000.0}

        def render_mem(ids, verbatim_since, wire, **kwargs):
            order.append("memory")
            seen["ids"] = ids
            seen["verbatim_since"] = verbatim_since
            return {"role": "system", "content": "LONG-TERM MEMORY: Summary first"}

        def render_search(ids, wire, **kwargs):
            order.append("search")
            return {"role": "system", "content": "FROM CHAT HISTORY: Earlier match"}

        note = {
            "role": "system",
            "content": "RIGHT NOW (use it freely):\n\nTIMING",
            "_window_memory": (len("RIGHT NOW (use it freely):\n\n"), render_mem),
            "_window_recall": (len("RIGHT NOW (use it freely):\n\n"), render_search),
        }
        fixed = {"role": "system", "content": "FIXED", "_window_owner": owner}
        # Without a memory slot, ceiling=1400 fits old_u/old_a (1227 <= ~1318).
        # The newest exchange must also win over the optional memory reserve.
        no_mem_note = {"role": "system", "content": "RIGHT NOW (use it freely):\n\nTIMING"}
        without_mem = window.plan_history([fixed, old_u, old_a, cur_u, no_mem_note], owner, ceiling=1400, builtin=True)
        self.assertEqual(without_mem.verbatim_message_ids, (10, 11, 20))

        history = window.plan_history([fixed, old_u, old_a, cur_u, note], owner, ceiling=1400, builtin=True)
        self.assertEqual(order, ["memory", "search"])
        self.assertEqual(seen["ids"], (10, 11, 20))
        self.assertEqual(seen["verbatim_since"], 1700000100.0)
        self.assertEqual(history.messages[0]["content"], "FIXED")
        note_text = history.messages[-1]["content"]
        self.assertIn("LONG-TERM MEMORY: Summary first", note_text)
        self.assertIn("FROM CHAT HISTORY: Earlier match", note_text)
        self.assertLess(note_text.index("LONG-TERM MEMORY"), note_text.index("FROM CHAT HISTORY"))
        self.assertLess(note_text.index("FROM CHAT HISTORY"), note_text.index("TIMING"))
        self.assertFalse(any(k.startswith("_window_") for m in history.messages for k in m))

    def test_empty_or_small_memory_returns_space_before_search(self):
        for block in ("", "small"):
            seen = []
            def memory(ids, since, wire, **kwargs):
                return {"content": block} if block else None

            def search(ids, wire, **kwargs):
                seen.append(ids)

            owner = window.HistoryDraft(16, [], None)
            lead = {"role": "system", "content": "a" * 1190}
            tail = {"role": "system", "content": "tail", "_window_memory": (0, memory),
                    "_window_recall": (0, search)}
            messages = [lead, {"role": "user", "content": "z" * 3000,
                               "_window_exchange": 1, "_window_ids": (1,)},
                        {"role": "user", "content": "b" * 240,
                         "_window_exchange": 2, "_window_ids": (2,)},
                        {"role": "assistant", "content": "c" * 210,
                         "_window_exchange": 3, "_window_ids": (3,)}, tail]
            result = window.plan_history(messages, owner, 1000)
            self.assertEqual(result.verbatim_message_ids, (2, 3))
            self.assertEqual(seen, [(2, 3)])
            self.assertLessEqual(window.REQUEST_FRAMING + sum(map(window.message_cost, result.messages)), 1000)

    def test_tight_summary_never_takes_newest_exchange(self):
        summary = Mock(visible=True, covers=1)
        summary.batch_cutoff.return_value = 2
        summary.select.side_effect = lambda omitted, cap, *a, **kw: "s" * cap
        owner = window.HistoryDraft(16, [], summary)
        messages = [{"role": "system", "content": "x" * 10100},
                    {"role": "user", "content": "earlier" * 300, "_window_exchange": 1, "_window_ids": (1,)},
                    {"role": "user", "content": "n" * 920, "_window_exchange": 2, "_window_ids": (2,)},
                    {"role": "assistant", "content": "a" * 250, "_window_exchange": 2, "_window_ids": (3,)},
                    {"role": "system", "content": "tail", "_window_memory": (0, Mock(return_value=None)),
                     "_window_recall": (0, Mock(return_value=None))}]
        result = window.plan_history(messages, owner, 5950, builtin=True)
        self.assertEqual(result.verbatim_message_ids, (2, 3))
        self.assertEqual(summary.select.call_args.args[0], [1])
        self.assertLessEqual(window.REQUEST_FRAMING + sum(map(window.message_cost, result.messages)), 5950)

    def test_legacy_history_only_migration_adds_old_allowance(self):
        self.assertEqual(window.migrate_total_cap(8192, history_only=True), 18288)


class _ShownSummary:
    """A summary already on screen; records every planner call."""
    visible = True

    def __init__(self):
        self.batches = []
        self.selects = []

    def batch_cutoff(self, targets, cutoff, headroom_cutoff):
        self.batches.append((cutoff, headroom_cutoff))
        return headroom_cutoff

    def select(self, omitted, cap, encoding, budget, **planned):
        self.selects.append((tuple(omitted), cap))
        return "SUMMARY: they talked about a trip and a new recipe."


class NoteTurnTests(unittest.TestCase):
    """A self-awareness note turn plans twice (plan_history `base`)."""

    def setUp(self):
        self.summary = _ShownSummary()
        self.owner = window.HistoryDraft(9, [], self.summary)
        self.messages = [{"role": "system", "content": "instructions", "_window_owner": self.owner}]
        for index in range(40):
            self.messages += [
                {"role": "user", "content": f"user line {index} " + "u" * 90,
                 "_window_exchange": index, "_window_ids": (2 * index + 1,)},
                {"role": "assistant", "content": f"reply line {index} " + "a" * 90,
                 "_window_exchange": index, "_window_ids": (2 * index + 2,)}]
        self.messages.append({"role": "user", "content": "And today?", "_window_ids": (99,)})
        self.ceiling = 2400

    def plan(self, **kwargs):
        return window.plan_history(self.messages, self.owner, self.ceiling, **kwargs)

    def total(self, history):
        return window.REQUEST_FRAMING + sum(window.message_cost(m) for m in history.messages)

    def test_awareness_reuses_reclaimed_room_at_tight_builtin_cap(self):
        # Reproduce the 7,800 total cap with an empty sidecar and a short note.
        self.owner.summary = None
        self.ceiling = 5950
        self.messages[0]["content"] = "x" * 9650
        self.messages.append({"role": "system", "content": "NOW",
                              "_window_memory": (0, Mock(return_value=None)),
                              "_window_recall": (0, Mock(return_value=None))})
        first = self.plan(builtin=True)
        self.assertGreaterEqual(self.ceiling - self.total(first), 87)
        self.assertGreater(len(first.verbatim_message_ids), 7)
        second = self.plan(builtin=True, base=first, extra=87)
        self.assertEqual(second.messages, first.messages)
        self.assertEqual(second.verbatim_message_ids, first.verbatim_message_ids)
        self.assertLessEqual(self.total(second) + 87, self.ceiling)

    def test_awareness_pays_actual_replay_cost_and_trims_only_one_exchange(self):
        import chat
        self.ceiling = 5950
        memory = Mock(return_value={"content": "memory " * 9})
        search = Mock(return_value={"content": "result " * 12})
        self.messages.append({"role": "system", "content": "NOW",
                              "_window_memory": (0, memory), "_window_recall": (0, search)})
        recorded, used = {}, set()
        first = window.plan_history(chat._with_renderers(self.messages, chat._recorder(recorded)),
                                    self.owner, self.ceiling)
        before = memory.call_count, search.call_count
        replay = chat._with_renderers(self.messages, chat._replayer(recorded, used))
        free = self.ceiling - self.total(first)
        for extra, skip in ((free, 0), (free + 1, 2)):
            used.clear()
            second = window.plan_history(replay, self.owner, self.ceiling, base=first, extra=extra)
            self.assertEqual(used, {"_window_memory", "_window_recall"})
            self.assertEqual(second.messages[0], first.messages[0])
            self.assertEqual(second.messages[-1], first.messages[-1])
            self.assertEqual(second.verbatim_message_ids, first.verbatim_message_ids[skip:])
            self.assertLessEqual(self.total(second) + extra, self.ceiling)
        self.assertEqual((memory.call_count, search.call_count), before)
        self.assertEqual(len(self.summary.selects), 1)

    def test_small_note_uses_the_headroom_margin_and_keeps_every_line(self):
        first = self.plan()
        self.assertIn("SUMMARY:", first.messages[0]["content"])
        free = self.ceiling - self.total(first)
        self.assertGreater(free, 40)
        second = self.plan(extra=free - 5, base=first)
        self.assertEqual(second.verbatim_message_ids, first.verbatim_message_ids)
        self.assertEqual(second.messages, first.messages)
        self.assertEqual((len(self.summary.batches), len(self.summary.selects)), (1, 1))

    def test_large_note_trims_oldest_lines_and_never_touches_the_summary(self):
        first = self.plan()
        free = self.ceiling - self.total(first)
        extra = free + 300
        second = self.plan(extra=extra, base=first)
        self.assertEqual(second.messages[0]["content"], first.messages[0]["content"])
        self.assertEqual(second.messages[0], first.messages[0])
        self.assertLess(len(second.verbatim_message_ids), len(first.verbatim_message_ids))
        self.assertEqual(second.verbatim_message_ids,
                         first.verbatim_message_ids[-len(second.verbatim_message_ids):])
        self.assertEqual(second.verbatim_message_ids[-1], 99)
        self.assertLessEqual(self.total(second) + extra, self.ceiling)
        # No second summary job or selection from the second pass.
        self.assertEqual((len(self.summary.batches), len(self.summary.selects)), (1, 1))

    def test_note_is_held_when_the_first_plan_dropped_optional_blocks_or_nothing_fits(self):
        optional = {"role": "system", "content": "o" * 6000, "_window_optional": True}
        self.messages.insert(1, optional)
        first = self.plan()
        self.assertTrue(first.plan[3])
        with self.assertRaises(window.PromptTooLarge):
            self.plan(extra=10, base=first)
        self.messages.remove(optional)
        first = self.plan()
        with self.assertRaises(window.PromptTooLarge):
            self.plan(extra=self.ceiling, base=first)
        with self.assertRaises(window.PromptTooLarge):
            self.plan(extra=10)
