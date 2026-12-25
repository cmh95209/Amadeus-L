# -*- coding: utf-8 -*-
"""Her built-in model's context size, picked in Settings: what is offered and
saved, how llama-server is started with it, and the way back when it is too big."""
import struct
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

for _p in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import gguf_info  # noqa: E402
from test_builtin_server import _ServerBase  # noqa: E402
from test_ceremony import _FreshAppTests  # noqa: E402

TIER = 16384   # test_builtin_llm._config


def gguf(context=None, before=(), after=()):
    """A GGUF header: (key, type, packed value) entries around the context size."""
    def text(value):
        return struct.pack("<Q", len(value)) + value
    entries = [(b"general.architecture", 8, text(b"gemma4")),
               (b"general.tags", 9, struct.pack("<IQ", 8, 2) + text(b"a") + text(b"b")),
               (b"gemma4.layers", 9, struct.pack("<IQ", 7, 3) + b"\0\1\0"),
               (b"general.scale", 6, struct.pack("<f", 1.5)), *before]
    if context is not None:
        entries.append((b"gemma4.context_length", 4, struct.pack("<I", context)))
    entries += after
    return (b"GGUF" + struct.pack("<IQQ", 3, 0, len(entries))
            + b"".join(text(k) + struct.pack("<I", kind) + value for k, kind, value in entries))


class HeaderTests(_ServerBase):
    def read(self, data):
        path = self.models / "own.gguf"
        path.write_bytes(data)
        gguf_info._cache.clear()
        return gguf_info.context_length(path)

    def test_context_length(self):
        self.assertEqual(self.read(gguf(262144)), 262144)
        self.assertEqual(self.read(gguf()), 0)

    def test_damaged_or_other_files_never_raise(self):
        good = gguf(262144)
        for data in (b"", b"x", b"GGUF", *(good[:n] for n in range(4, len(good), 7)),
                     b"GGUF" + struct.pack("<IQQ", 3, 0, 2 ** 63) + b"\xff" * 64):
            self.assertEqual(self.read(data), 0)
        self.assertEqual(gguf_info.context_length(self.models / "gone.gguf"), 0)

    def test_a_crafted_file_is_given_up_quickly(self):
        many = gguf_info.MAX_WORDS + 1
        words = (b"general.words", 9, struct.pack("<IQ", 8, many) + bytes(8 * many))
        self.assertEqual(self.read(gguf(262144, before=(words,))), 0)

    def test_two_files_at_once(self):
        files = []
        for n in range(2):
            files.append(self.models / f"m{n}.gguf")
            files[n].write_bytes(gguf(20000 + n))
        def read(n):
            return {gguf_info.context_length(files[(n + i) % 2]) - (n + i) % 2 for i in range(300)}
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(set().union(*pool.map(read, range(8))), {20000})


class ChoiceTests(_ServerBase):
    def setUp(self):
        super().setUp()
        self.model = Path(self.b.selected_file())

    def test_offered_sizes_stop_at_the_models_maximum(self):
        self.assertEqual(self.b.context_sizes(str(self.model)), list(self.b.CONTEXT_SIZES))
        self.model.write_bytes(gguf(128000))
        self.assertEqual(self.b.context_sizes(str(self.model)), [16384, 24576, 32768, 49152, 65536, 98304, 128000])
        self.b.save_chosen_context(262144)
        self.assertEqual(self.b.context_for(str(self.model)), 128000)

    def test_the_size_in_force_is_always_listed(self):
        self.b.save_chosen_context(40960)   # another model's maximum
        self.model.write_bytes(gguf(262144))
        self.assertIn(40960, self.b.context_sizes(str(self.model)))
        self.model.write_bytes(gguf(8192))
        gguf_info._cache.clear()
        self.assertEqual(self.b.context_sizes(str(self.model)), [8192])

    def test_choice_survives_an_update_and_automatic_clears_it(self):
        self.b.save_chosen_context(65536)
        # An update writes local_llm.json anew.
        self.cfg_path.write_text(self.cfg_path.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual((self.b.chosen_context(), self.b.context_window()), (65536, 65536))
        self.assertNotIn("65536", self.cfg_path.read_text(encoding="utf-8"))
        self.b.save_chosen_context(0)
        self.assertEqual((self.b.chosen_context(), self.b.context_window()), (0, TIER))

    def test_unusable_values_are_refused_or_ignored(self):
        for size in (1, 8192, 2 ** 30, -5):
            with self.subTest(size=size), self.assertRaises(ValueError):
                self.b.save_chosen_context(size)
        Path(self.b._context_path()).write_text("many", encoding="utf-8")
        self.assertEqual(self.b.chosen_context(), 0)

    def test_automatic_prompt_cap_follows_a_bigger_size(self):
        cfg = {**self.b.load_config(), "history_default": 2000}
        self.b.save_config(cfg)
        automatic = self.b.total_budget_info()[1]
        self.assertLess(automatic, TIER)
        self.b.save_chosen_context(65536)
        self.assertEqual(self.b.total_budget_info(), (None, 65536))
        self.assertEqual(self.b.history_default(), 65536 - 6000 - 4096)
        self.b.save_total_budget(20000)   # a typed cap still wins
        self.assertEqual(self.b.total_budget_info()[0], 20000)

    def test_command(self):
        cfg = self.b.load_config()
        usual = self.s.server_command(cfg, str(self.model))
        self.assertIn("-ngl", usual)
        bigger = self.s.server_command({**cfg, "context": 131072, "fit_layers": True}, str(self.model))
        self.assertNotIn("-ngl", bigger)   # llama-server fits the layers itself
        self.assertEqual(bigger[bigger.index("-c") + 1], "131072")
        self.assertFalse(self.s.vision_on_card({**cfg, "fit_layers": True}, (0, 99))[0])


class LoadTests(_ServerBase):
    def setUp(self):
        super().setUp()
        self.starts = []

    def use(self, works):
        """A stand-in llama-server that starts only when works(context, vision, safe)."""
        def command(cfg, _model, safe=False, vision=True, vision_on_card=None, vision_path=None):
            start = cfg["context"], bool(vision and vision_path), safe
            self.starts.append((*start, bool(cfg.get("fit_layers"))))
            return [sys.executable, str(self.fake), str(self.port), "0", "-1" if works(*start) else "1"]
        patcher = patch.object(self.s, "server_command", side_effect=command)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_vision(self):
        (self.models / "gemma-4-12B-it-qat-mmproj-F16.gguf").write_bytes(b"x")

    def test_automatic_starts_as_before(self):
        self.use(lambda *_: True)
        self.s.load()
        self.assertEqual(self.wait_for("loaded")["context_window"], TIER)
        self.assertEqual(self.starts, [(TIER, False, False, False)])

    def test_picked_size_is_used(self):
        self.b.save_chosen_context(65536)
        self.use(lambda *_: True)
        self.s.load()
        state = self.wait_for("loaded")
        self.assertEqual((state["context_window"], state["context_note"]), (65536, ""))
        self.assertEqual(self.starts, [(65536, False, False, True)])
        self.assertEqual(self.b.context_window(), 65536)

    def test_too_big_goes_back_to_automatic_and_stays_there(self):
        self.add_vision()
        self.b.save_chosen_context(262144)
        self.use(lambda context, *_: context <= TIER)
        self.s.load()
        state = self.wait_for("loaded")
        self.assertEqual((state["context_window"], state["context_note"], state["pictures"]), (TIER, "too_big", True))
        self.assertEqual(self.b.chosen_context(), 0)
        self.s.load()
        self.assertEqual(self.wait_for("loaded")["context_note"], "")
        self.assertEqual(self.starts[-1][0], TIER)

    def test_a_broken_vision_file_does_not_cost_the_size(self):
        self.add_vision()
        self.b.save_chosen_context(65536)
        self.use(lambda _context, vision, _safe: not vision)
        self.s.load()
        state = self.wait_for("loaded", timeout=40)
        self.assertEqual((state["context_window"], state["context_note"], state["pictures"]), (65536, "", False))
        self.assertEqual(self.b.chosen_context(), 65536)

    def test_a_broken_vision_file_on_a_card_that_needs_safe_defaults(self):
        self.add_vision()
        self.b.save_chosen_context(65536)
        self.use(lambda _context, vision, safe: safe and not vision)
        self.s.load()
        state = self.wait_for("loaded", timeout=60)
        self.assertEqual((state["context_window"], state["context_note"]), (65536, ""))
        self.assertEqual(self.b.chosen_context(), 65536)

    def test_a_size_that_never_gets_ready_goes_back_to_automatic(self):
        self.b.save_chosen_context(262144)
        def command(cfg, _model, **_):
            self.starts.append(cfg["context"])
            return [sys.executable, str(self.fake), str(self.port),
                    "0" if cfg["context"] == TIER else "600", "-1"]
        with patch.object(self.s, "server_command", side_effect=command), \
                patch.object(self.s, "LOAD_TIMEOUT_S", 5):
            self.s.load()
            state = self.wait_for("loaded", timeout=40)
        self.assertEqual(self.starts, [262144, TIER])
        self.assertEqual((state["context_window"], state["context_note"], state["context_asked"]),
                         (TIER, "too_big", 0))
        self.assertEqual(self.b.chosen_context(), 0)

    def test_a_model_that_never_starts_keeps_the_choice(self):
        self.b.save_chosen_context(65536)
        self.use(lambda *_: False)
        self.s.load()
        self.wait_for("failed", timeout=40)
        self.assertEqual(self.b.chosen_context(), 65536)

    def test_a_size_picked_meanwhile_is_kept(self):
        self.b.save_chosen_context(262144)
        self.s._forget_context(65536)
        self.assertEqual(self.b.chosen_context(), 262144)


class RouteTests(_FreshAppTests):
    def test_context_route(self):
        from test_builtin_llm import _config
        client = self.api.application.test_client()
        builtin_llm = self.api.builtin_llm
        if builtin_llm.load_config() is None:
            self.assertEqual(client.post("/builtinModel/context", json={"size": 65536}).status_code, 409)
            builtin_llm.save_config(_config(Path(self.tmp if hasattr(self, "tmp") else ".").resolve()))
        self.assertEqual(client.post("/builtinModel/context", json={"size": 65536}).get_json()["choice"], 65536)
        info = client.get("/builtinModel").get_json()
        self.assertEqual((info["context_choice"], info["context_next"], info["context_auto"]), (65536, 65536, TIER))
        self.assertIn(262144, info["context_sizes"])
        for bad in (None, "65536", True, 5, 1.5):
            self.assertEqual(client.post("/builtinModel/context", json={"size": bad}).status_code, 400)
        self.assertEqual(client.post("/builtinModel/context", json={"size": 0}).get_json()["choice"], 0)


del _ServerBase, _FreshAppTests   # not collected here again

if __name__ == "__main__":
    unittest.main()
