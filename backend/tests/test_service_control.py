"""Service lifecycle tests use temporary request directories and fake processes."""
import io
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import launcher
import service_control as controls
import recall_activity
import decision_engine
import decision_server
import voice_engine


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("AMADEUS_LAUNCHER_DIR", str(tmp_path))
    monkeypatch.setenv("AMADEUS_LAUNCHER_VOICE_CONTROL", "1")
    monkeypatch.setenv("AMADEUS_SERVICE_CONTROL", "1")
    monkeypatch.setattr(voice_engine, "_DEFAULT_DATA_DIR", tmp_path)
    monkeypatch.setattr(voice_engine, "port_open", lambda p: False)
    monkeypatch.setattr(launcher, "say", lambda *a: None)
    monkeypatch.setattr(launcher, "note", lambda *a: None)
    return tmp_path


@pytest.mark.parametrize("dev", ["card", "processor"])
def test_batch_and_probe(dev, monkeypatch):
    cmd = decision_server.server_command(dev, 31001)
    for flag in ("-b", "-ub"):
        assert int(cmd[cmd.index(flag)+1]) == decision_server.CTX > 729

    def opener(req, timeout):
        assert len(json.loads(req.data)["state"].split()) > 512
        return io.BytesIO(b'{"answers":{"q":{"noul":1.0}}}')
    monkeypatch.setattr("urllib.request.urlopen", opener)
    assert decision_server._warm_up(31001)


def test_input_rejection_is_sanitized(monkeypatch):
    import urllib.error

    def fail(req, timeout):
        raise urllib.error.HTTPError("local", 400, "", {}, io.BytesIO(b"private physical batch"))
    monkeypatch.setattr("urllib.request.urlopen", fail)
    assert decision_engine._post("http://localhost", "secret", {}, 1, "test") is None
    assert decision_engine.last_failure() == "input"


def test_snapshot_and_fallback():
    recall_activity.record(23, "pick", .2, reason="input")
    before = recall_activity.snapshot()
    recall_activity.fallback(23, {"id": 9, "name": "private"}, .49, "note")
    item = recall_activity.snapshot()["recent"][0]
    assert item["candidate"] == 9 and item["fit"] == .49 and item["fallback"] == "note"
    assert "private" not in str(item) and "candidate" not in before["recent"][0]


def test_service_guards(runtime, monkeypatch):
    with pytest.raises(ValueError):
        controls.request("../other", "enable")
    with pytest.raises(ValueError):
        controls.request("voice", "remove")
    monkeypatch.delenv("AMADEUS_SERVICE_CONTROL")
    assert not controls.request("voice", "load")
    assert not list(runtime.iterdir())


def test_voice_session(runtime):
    assert controls.request("voice", "unload")
    assert voice_engine.startup_enabled() and not voice_engine.is_enabled()
    assert not controls.request("voice", "load")
    (runtime / voice_engine.STATUS_NAME).unlink()
    assert controls.request("voice", "load")
    assert voice_engine.startup_enabled() and voice_engine.is_enabled()


def test_status_keeps_diagnostics_private(runtime, monkeypatch):
    monkeypatch.setattr(decision_server, "status", lambda: {"state": "ready", "device": "card", "since": 0})
    recall_activity.record(123, "pick", .02, reason="input", candidate=7, fit=.49)
    info = controls.status({"parts": {"memory": "ready"}})
    assert info["decision"] == {"state": "ready", "device": "card", "check": "fallback"}
    assert "activity" not in info and "auto" not in info
    assert recall_activity.health(time.time() + 1) == "idle"
    recall_activity.record(124, "none", .01)
    assert recall_activity.health(0) == "ok"
    with pytest.raises(ValueError):
        controls.request("memory", "disable")


def test_decision_session(runtime, monkeypatch):
    calls = []
    monkeypatch.setattr(decision_server, "apply", calls.append)
    monkeypatch.setattr(decision_server, "installed", lambda: True)
    monkeypatch.setattr(decision_server, "load_choice", lambda: "processor")
    assert controls.request("decision", "unload")
    assert controls.request("decision", "load")
    assert calls == ["off", "processor"]


def test_memory_lifecycle(runtime, monkeypatch):
    assert not controls.request("memory", "load")
    (runtime / "memory.available").touch()
    child = SimpleNamespace(pid=42, poll=lambda: None)
    monkeypatch.setattr(launcher, "port_open", lambda p: False)
    assert controls.request("memory", "load")
    assert not controls.request("memory", "load")
    assert controls.restart()["reason"] == "busy"
    assert launcher.handle_memory_action(None, runtime, lambda: child) is child
    assert controls.memory_state(runtime, "offline") == "starting"
    monkeypatch.setattr(launcher, "port_open", lambda p: True)
    assert launcher.handle_memory_action(child, runtime, None) is child
    assert controls.request("memory", "unload")
    assert launcher.handle_memory_action(child, runtime, None) is child
    assert (runtime / "memory.stop.42").exists()
    assert controls.memory_state(runtime, "ready") == "stopping"
    child.poll = lambda: 0
    assert launcher.handle_memory_action(child, runtime, None) is None
    assert not (runtime / "memory.stop.42").exists()


def test_decision_launcher(monkeypatch):
    data = {"decision": {"device": "card", "state": "ready", "since": 1}}
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: io.BytesIO(
        json.dumps({"services": data}).encode()))
    assert "self-test passed" in launcher.decision_line()
    data["decision"]["check"] = "fallback"
    assert "fallback" in launcher.decision_line()
    data["decision"]["state"] = "loading"
    assert "starting" in launcher.decision_line()


def test_prime_queries_bounded_and_cached(monkeypatch):
    import meaning
    calls = []
    monkeypatch.setattr(meaning, "available", lambda: True)
    monkeypatch.setattr(meaning, "_recent_vecs", {})
    monkeypatch.setattr(meaning, "_embed", lambda ts, sec: calls.append((ts, sec)) or [[1], [2]])
    assert meaning.prime_queries([" A ", "B"], .2)
    assert meaning.prime_queries(["A", "B"], .2)
    assert calls == [(["A", "B"], .2)]
    assert not meaning.prime_queries(["C"], 0)


def test_builtin_session(runtime, monkeypatch):
    calls = []
    monkeypatch.setattr(controls.builtin_server, "load", lambda **kw: calls.append(kw))
    monkeypatch.setattr(controls.builtin_server, "unload", lambda: calls.append("unloaded"))
    assert controls.request("builtin", "load")
    assert controls.request("builtin", "unload")
    assert calls == [{"allow_helper": True}, "unloaded"]


def test_memory_foreign_listener(runtime, monkeypatch):
    (runtime / "memory.available").touch()
    monkeypatch.setattr(launcher, "port_open", lambda _: True)
    for action in ("load", "unload"):
        assert controls.request("memory", action)
        assert launcher.handle_memory_action(None, runtime, lambda: pytest.fail()) is None
        assert (runtime / "memory.failed").is_file()
