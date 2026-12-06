import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
for p in (str(BACKEND_DIR), str(PROJECT_ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import launcher
import restart_control
import voice_engine


class FakeProc:
    def __init__(self, alive: bool = True):
        self._alive = alive
        self.terminated = False

    def poll(self):
        return None if self._alive else 0


class VoiceEngineUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data"
        self.runtime_dir = self.root / ".runtime"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_enabled_defaults_true_and_persists(self):
        self.assertTrue(voice_engine.is_enabled(self.data_dir))
        voice_engine.set_enabled(False, self.data_dir)
        self.assertFalse(voice_engine.is_enabled(self.data_dir))
        voice_engine.set_enabled(True, self.data_dir)
        self.assertTrue(voice_engine.is_enabled(self.data_dir))

    def test_status_states(self):
        # Default enabled, port open -> running
        st = voice_engine.get_status(
            folder=self.runtime_dir, data_dir=self.data_dir, probe=lambda _p: True
        )
        self.assertEqual(st["state"], "running")
        self.assertTrue(st["enabled"])
        self.assertTrue(st["running"])

        # Disabled, port closed -> off
        voice_engine.set_enabled(False, self.data_dir)
        st = voice_engine.get_status(
            folder=self.runtime_dir, data_dir=self.data_dir, probe=lambda _p: False
        )
        self.assertEqual(st["state"], "off")
        self.assertFalse(st["enabled"])
        self.assertFalse(st["running"])

        # Enabled, port closed -> offline
        voice_engine.set_enabled(True, self.data_dir)
        st = voice_engine.get_status(
            folder=self.runtime_dir, data_dir=self.data_dir, probe=lambda _p: False
        )
        self.assertEqual(st["state"], "offline")

    def test_request_action_stop_and_busy_guard(self):
        res = voice_engine.request_action(
            "stop", folder=self.runtime_dir, data_dir=self.data_dir,
            probe=lambda _p: True, now=1000.0,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"]["state"], "stopping")
        self.assertFalse(voice_engine.is_enabled(self.data_dir))
        req = json.loads((self.runtime_dir / voice_engine.REQUEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(req["action"], "stop")

        # Second toggle while stopping is rejected as busy
        busy = voice_engine.request_action(
            "start", folder=self.runtime_dir, data_dir=self.data_dir,
            probe=lambda _p: False, now=1005.0,
        )
        self.assertFalse(busy["ok"])
        self.assertEqual(busy["reason"], "busy")

    def test_request_action_no_launcher(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AMADEUS_LAUNCHER_DIR", None)
            os.environ.pop("AMADEUS_LAUNCHER_VOICE_CONTROL", None)
            res = voice_engine.request_action("stop", data_dir=self.data_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["reason"], "no-launcher")
            # Preference unchanged when launcher isn't managing us
            self.assertTrue(voice_engine.is_enabled(self.data_dir))

    def test_launcher_handle_stop_and_start(self):
        status_path = self.runtime_dir / voice_engine.STATUS_NAME
        req_path = self.runtime_dir / voice_engine.REQUEST_NAME
        req_path.write_text(json.dumps({"action": "stop", "at": 1000.0}), encoding="utf-8")
        self.assertEqual(launcher.take_voice_engine_request(req_path), "stop")
        self.assertIsNone(launcher.take_voice_engine_request(req_path))

        terminated = []
        proc = FakeProc(alive=True)
        result = launcher.handle_voice_engine_request(
            "stop", proc, lambda: FakeProc(),
            status_path=status_path,
            terminate=lambda p: terminated.append(p),
            now=lambda: 1000.0,
        )
        self.assertIsNone(result)
        self.assertEqual(terminated, [proc])
        saved = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["state"], "off")

        # Now start it back up
        started_proc = FakeProc(alive=True)
        waited = []
        result = launcher.handle_voice_engine_request(
            "start", None, lambda: started_proc,
            status_path=status_path,
            wait=lambda name, port, p, timeout: waited.append((name, port, p)),
            terminate=lambda p: terminated.append(p),
            port_in_use=lambda _p: False,
            now=lambda: 2000.0,
        )
        self.assertIs(result, started_proc)
        self.assertEqual(waited, [("GPT-SoVITS", launcher.GPT_PORT, started_proc)])
        saved = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["state"], "running")

    def test_launcher_handle_start_failure_does_not_raise(self):
        status_path = self.runtime_dir / voice_engine.STATUS_NAME
        terminated = []
        bad_proc = FakeProc(alive=False)

        def fail_wait(*_a, **_kw):
            raise RuntimeError("boom")

        result = launcher.handle_voice_engine_request(
            "start", None, lambda: bad_proc,
            status_path=status_path,
            wait=fail_wait,
            terminate=lambda p: terminated.append(p),
            port_in_use=lambda _p: False,
            now=lambda: 3000.0,
        )
        self.assertIsNone(result)
        self.assertEqual(terminated, [bad_proc])
        saved = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["state"], "failed")

    def test_launcher_handle_start_spawn_error_and_port_conflict(self):
        status_path = self.runtime_dir / voice_engine.STATUS_NAME

        def fail_spawn():
            raise OSError("missing python")

        res = launcher.handle_voice_engine_request(
            "start", None, fail_spawn,
            status_path=status_path,
            port_in_use=lambda _p: False,
            now=lambda: 4000.0,
        )
        self.assertIsNone(res)
        saved = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["state"], "failed")

        # Port already in use by another program: refuse without spawning
        spawned = []
        res2 = launcher.handle_voice_engine_request(
            "start", None, lambda: (spawned.append(1), FakeProc())[1],
            status_path=status_path,
            port_in_use=lambda _p: True,
            now=lambda: 5000.0,
        )
        self.assertIsNone(res2)
        self.assertEqual(spawned, [])
        saved2 = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(saved2["state"], "failed")
        self.assertIn("9880", saved2["message"])

    def test_launcher_restart_skips_voice_when_disabled(self):
        status_path = self.runtime_dir / "restart_status.json"
        brain_proc = FakeProc(alive=True)
        started = []

        def start_brain():
            started.append("brain")
            return brain_proc

        parts = launcher.restart_services(
            {"brain": FakeProc(), "voice": None, "memory": None},
            {"brain": start_brain, "voice": None, "memory": None},
            status_path=status_path,
            wait=lambda *_a, **_kw: None,
            terminate=lambda _p: None,
            clear=lambda *_a: None,
            now=lambda: 100.0,
        )
        self.assertIs(parts["brain"], brain_proc)
        self.assertIsNone(parts["voice"])
        self.assertEqual(started, ["brain"])
        saved = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["parts"]["voice"], "disabled")
        self.assertEqual(saved["state"], "done")

    def test_restart_control_system_status_reports_disabled(self):
        voice_engine.set_enabled(False, self.data_dir)
        with patch.object(voice_engine, "_DEFAULT_DATA_DIR", self.data_dir):
            st = restart_control.system_status(
                folder=self.runtime_dir, probe=lambda _p: False
            )
        self.assertEqual(st["parts"]["voice"], "disabled")
        self.assertEqual(st["parts"]["memory"], "offline")


class VoiceEngineApiTests(unittest.TestCase):
    def setUp(self):
        import api
        self.api = api
        self.client = api.application.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data"
        self.runtime_dir = self.root / ".runtime"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_get_and_post_voice_engine_routes(self):
        env = {
            "AMADEUS_LAUNCHER_DIR": str(self.runtime_dir),
            "AMADEUS_LAUNCHER_VOICE_CONTROL": "1",
        }
        with patch.dict(os.environ, env, clear=False), \
             patch.object(voice_engine, "_DEFAULT_DATA_DIR", self.data_dir), \
             patch.object(voice_engine, "port_open", lambda _p=9880: True):
            r = self.client.get("/voice/engine")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json["enabled"])
            self.assertEqual(r.json["state"], "running")

            bad = self.client.post("/voice/engine", json={"enabled": "yes"})
            self.assertEqual(bad.status_code, 400)

            off = self.client.post("/voice/engine", json={"enabled": False})
            self.assertEqual(off.status_code, 200)
            self.assertFalse(off.json["enabled"])
            self.assertEqual(off.json["state"], "stopping")

    def test_speech_route_returns_503_when_voice_engine_disabled(self):
        voice_engine.set_enabled(False, self.data_dir)
        speech_id = "test-disabled-voice-1"
        with self.api._speech_requests_lock:
            self.api._speech_requests[speech_id] = (9999999999.0, "テスト", None)
        with patch.object(voice_engine, "_DEFAULT_DATA_DIR", self.data_dir):
            r = self.client.get(f"/speech/{speech_id}")
        self.assertEqual(r.status_code, 503)
        self.assertTrue(r.json["voice_disabled"])

    def test_register_speech_skips_voice_gate_when_muted_or_disabled(self):
        import voice_gate
        voice_gate._reset_for_tests()
        self.addCleanup(voice_gate._reset_for_tests)

        # Muted (expect_voice=False) does not register a voice_gate ticket
        with patch.object(voice_engine, "_DEFAULT_DATA_DIR", self.data_dir):
            self.api._register_speech("muted-1", "テスト", None, expect_voice=False)
            self.assertFalse(voice_gate.busy())

            # Voice engine disabled also skips voice_gate
            voice_engine.set_enabled(False, self.data_dir)
            self.api._register_speech("disabled-1", "テスト", None, expect_voice=True)
            self.assertFalse(voice_gate.busy())

    def test_speak_message_serves_saved_clip_when_disabled_and_503_when_missing(self):
        voice_engine.set_enabled(False, self.data_dir)
        gen_dir = self.root / "generated"
        gen_dir.mkdir(parents=True, exist_ok=True)
        (gen_dir / "voice_77.wav").write_bytes(b"RIFF....WAVE")

        with patch.object(voice_engine, "_DEFAULT_DATA_DIR", self.data_dir), \
             patch.object(self.api, "_GENERATED_DIR", gen_dir), \
             patch.object(self.api.memory, "get_message_voice", return_value=("テスト", None)), \
             patch.object(self.api.memory, "set_message_audio"):
            r_saved = self.client.post("/memory/77/speak")
            self.assertEqual(r_saved.status_code, 200)
            self.assertIn("audio_url", r_saved.json)

            r_missing = self.client.post("/memory/78/speak")
            self.assertEqual(r_missing.status_code, 503)
            self.assertTrue(r_missing.json["voice_disabled"])


if __name__ == "__main__":
    unittest.main()
