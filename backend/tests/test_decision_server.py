# -*- coding: utf-8 -*-
"""Offline checks for the decision model's server manager
(backend/decision_server.py). No real llama-server: Popen, /health, the
warm-up call, the card memory, the PC's memory and her built-in model's
state are all stand-ins.

Covers: the auto rule, not_installed, the card room check, a card start
that fails (-> processor), one crash restart then failed, switching the
choice while loading, a card judge pausing with her model (a processor
judge stays), the hook in builtin_server, and the command lines. Also: the
pause stops the card judge at once, nothing starts while the app exits, her
failed load resumes the judge, the RAM floor's slack, and two quick Saves.
"""
import sys
import threading
import time
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import decision_server as ds  # noqa: E402


class FakeProc:
    def __init__(self, cmd, behavior):
        self.cmd = cmd
        self.behavior = behavior      # ok | hang | die
        self.returncode = None
        self.pid = 999999
        self.stopped = False

    def poll(self):
        return self.returncode

    def die(self, code=1):
        if self.returncode is None:
            self.returncode = code

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.die(-9)


class World:
    """What the stand-ins answer."""
    def __init__(self):
        self.behavior = {"card": "ok", "processor": "ok"}
        self.procs = []
        self.her = "loaded"           # builtin_server state
        self.her_in_use = True
        self.memory = (4.0, 32.0)     # (used GB, total GB) of the card
        self.ram = 32.0

    def popen(self, cmd, **kwargs):
        dev = "card" if "99" in cmd[cmd.index("-ngl") + 1:cmd.index("-ngl") + 2] else "processor"
        proc = FakeProc(cmd, self.behavior[dev])
        proc.device = dev
        self.procs.append(proc)
        return proc

    def health(self, port):
        proc = self.procs[-1]
        if proc.returncode is not None:
            return 0
        if proc.behavior == "die":
            proc.die(1)
            return 0
        return 200 if proc.behavior == "ok" else 503


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = World()
    home = tmp_path / "decision_model"
    for rel in ("cpu/llama-server.exe", "vulkan/llama-server.exe", "model/d1-2B-Q8_0.gguf"):
        p = home / rel.replace("llama-server.exe", ds._exe_name())
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    monkeypatch.setenv("AMADEUS_DECISION_HOME", str(home))
    monkeypatch.delenv("AMADEUS_BUILTIN_OVERRIDE", raising=False)
    monkeypatch.setattr(ds, "setting_path", lambda: str(tmp_path / "decision_device.txt"))
    monkeypatch.setattr(ds, "LOG_FILE", tmp_path / "logs" / "decision.log")
    monkeypatch.setattr(ds.subprocess, "Popen", w.popen)
    monkeypatch.setattr(ds, "_kill_tree", lambda proc: proc.die(1))
    monkeypatch.setattr(ds, "_health", w.health)
    monkeypatch.setattr(ds, "_warm_up", lambda port: True)
    monkeypatch.setattr(ds, "_free_port", lambda: 8092)
    monkeypatch.setattr(ds.timing, "gpu_memory", lambda: w.memory)
    monkeypatch.setattr(ds, "_ram_gb", lambda: w.ram)
    monkeypatch.setattr(ds, "_her_state", lambda: w.her)
    monkeypatch.setattr(ds, "_her_model_in_use", lambda: w.her_in_use)
    monkeypatch.setattr(ds, "_builtin_config", lambda: {})
    for name, value in (("POLL_S", 0.01), ("WATCH_POLL_S", 0.02), ("HER_MODEL_WAIT_S", 3),
                        ("LOAD_TIMEOUT_S", 2)):
        monkeypatch.setattr(ds, name, value)
    ds._recommended = None
    ds._paused = False
    ds._started = False
    ds._shutting_down = False
    ds._state.update({"state": "off", "device": "", "note": "", "port": 0, "log": ""})
    yield w
    ds.stop()
    ds._recommended = None
    ds._paused = False
    ds._started = False
    ds._shutting_down = False


def wait_for(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def _is(state, device=None):
    def check():
        s = ds.status()
        return s["state"] == state and (device is None or s["device"] == device)
    return check


# ---------- the auto rule ----------

@pytest.mark.parametrize("total, want", [(32.0, "card"), (16.0, "card"), (15.99, "card"),
                                         (15.0, "processor"), (12.0, "processor")])
def test_auto_rule_by_card_size(world, total, want):
    assert ds.recommended(memory=(1.0, total), ram_gb=32.0, cfg={}) == want


def test_auto_rule_without_nvidia_smi(world, monkeypatch):
    monkeypatch.setattr(ds.timing, "gpu_memory", lambda: None)
    assert ds.recommended(ram_gb=32.0, cfg={"tier": "16-23"}) == "card"
    assert ds.recommended(ram_gb=32.0, cfg={"tier": "24-plus"}) == "card"
    assert ds.recommended(ram_gb=32.0, cfg={"tier": "12-15"}) == "processor"
    assert ds.recommended(ram_gb=32.0, cfg={}) == "processor"


def test_auto_rule_ram_floor(world):
    assert ds.recommended(memory=(1.0, 32.0), ram_gb=8.0, cfg={}) == "off"
    assert ds.recommended(memory=(1.0, 32.0), ram_gb=15.8, cfg={}) == "card"   # a 16 GB PC
    world.ram = 8.0
    ds.apply("auto")
    assert wait_for(_is("off"))
    assert "memory" in ds.status()["note"]
    assert world.procs == []
    # By hand the user can still pick the processor.
    ds.set_choice("processor")
    assert wait_for(_is("ready", "processor"))


@pytest.mark.parametrize("ram, want", [(15.8, "card"), (13.9, "card"), (13.5, "card"),
                                       (11.8, "off"), (13.4, "off")])
def test_ram_floor_slack(world, ram, want):
    """A "16 GB" laptop with 2 GB kept for built-in graphics reports about
    13.9 GB: still the 16 GB class. A real 12 GB PC (11.8 GB) is not."""
    assert ds.recommended(memory=(1.0, 32.0), ram_gb=ram, cfg={}) == want


def test_pretend_card_tier_wins(world, monkeypatch):
    import builtin_server
    monkeypatch.setattr(builtin_server, "override_config", lambda: {"tier": "12-15"})
    assert ds.recommended(memory=(1.0, 32.0), ram_gb=32.0, cfg={"tier": "12-15"}) == "processor"


# ---------- files, setting, status ----------

def test_not_installed_when_files_missing(world, tmp_path, monkeypatch):
    monkeypatch.setenv("AMADEUS_DECISION_HOME", str(tmp_path / "empty"))
    s = ds.status()
    assert s["state"] == "not_installed" and s["installed"] is False
    ds.apply("auto")
    assert wait_for(_is("not_installed"))
    assert world.procs == []


def test_status_keys_and_choice(world):
    s = ds.status()
    for key in ("state", "device", "note", "choice", "recommended", "installed", "since"):
        assert key in s
    assert s["choice"] == "auto" and s["recommended"] == "card"
    with pytest.raises(ValueError):
        ds.set_choice("gpu")
    ds.set_choice("off")
    assert wait_for(_is("off"))
    assert ds.load_choice() == "off"
    assert ds.url() is None


# ---------- starting ----------

def test_ready_on_card_and_url(world):
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    assert ds.url() == "http://127.0.0.1:8092"
    assert world.procs[-1].device == "card"


def test_card_room_check_falls_back_to_processor(world):
    world.memory = (30.0, 32.0)          # 2 GB free < 2.9 + 0.5
    ds.apply("card")
    assert wait_for(_is("ready", "processor"))
    assert "moved to the processor" in ds.status()["note"]
    assert [p.device for p in world.procs] == ["processor"]


def test_card_room_unmeasured_trusts_the_choice(world):
    world.memory = None
    ds.apply("card")
    assert wait_for(_is("ready", "card"))


def test_waits_while_her_model_loads(world):
    world.her = "loading"
    ds.apply("card")
    time.sleep(0.2)
    assert world.procs == [] and ds.status()["state"] == "loading"
    world.her = "loaded"
    assert wait_for(_is("ready", "card"))


def test_card_start_failure_falls_back_to_processor(world):
    world.behavior["card"] = "die"
    ds.apply("card")
    assert wait_for(_is("ready", "processor"))
    assert [p.device for p in world.procs] == ["card", "processor"]
    assert "graphics card start failed" in ds.status()["note"]


def test_processor_start_failure_is_failed(world):
    world.behavior["processor"] = "die"
    ds.apply("processor")
    assert wait_for(_is("failed", "processor"))
    assert "couldn't start" in ds.status()["note"]


def test_one_crash_restart_then_failed(world):
    ds.apply("processor")
    assert wait_for(_is("ready", "processor"))
    world.procs[-1].die(3)
    assert wait_for(lambda: len(world.procs) == 2 and ds.status()["state"] == "ready")
    world.procs[-1].die(3)
    assert wait_for(_is("failed"))
    assert len(world.procs) == 2
    assert "stopped twice" in ds.status()["note"]


def test_switch_choice_while_loading(world):
    world.behavior["processor"] = "hang"
    ds.apply("processor")
    assert wait_for(lambda: len(world.procs) == 1)
    assert ds.status()["state"] == "loading"
    ds.set_choice("card")
    assert wait_for(_is("ready", "card"))
    assert world.procs[0].returncode is not None      # the loading one was stopped
    assert ds.load_choice() == "card"


def test_two_quick_saves_end_consistent(world, monkeypatch):
    """Saving and applying are one step: the last saved choice is the one
    the newest worker runs."""
    ran = []
    monkeypatch.setattr(ds, "_run", lambda gen, choice, old: ran.append((gen, choice)))
    real_save = ds.save_choice

    def slow_save(choice):
        out = real_save(choice)
        if choice == "card":
            time.sleep(0.1)           # the gap where a second Save used to slip in
        return out
    monkeypatch.setattr(ds, "save_choice", slow_save)
    for _ in range(3):
        first = threading.Thread(target=ds.set_choice, args=("card",))
        second = threading.Thread(target=ds.set_choice, args=("processor",))
        first.start()
        time.sleep(0.02)              # the second Save comes while the first is saving
        second.start()
        for t in (first, second):
            t.join(5)
        newest = max(ran)
        assert newest[0] == ds._gen
        assert newest[1] == ds.load_choice()


def test_her_model_wait_follows_her_load_limit(world, monkeypatch):
    import builtin_server
    monkeypatch.setattr(ds, "HER_MODEL_WAIT_S", None)
    assert ds._her_model_wait_s() == builtin_server.LOAD_TIMEOUT_S
    monkeypatch.setattr(builtin_server, "LOAD_TIMEOUT_S", 1234)
    assert ds._her_model_wait_s() == 1234


def test_start_superseded_during_popen_stops_the_new_process(world, monkeypatch):
    """The start runs outside the lock: a newer choice that won meanwhile
    stops the process just started."""
    with ds._lock:
        gen = ds._gen
    real = world.popen

    def popen(cmd, **kwargs):
        with ds._lock:
            ds._gen += 1              # a newer choice wins while it starts
        return real(cmd, **kwargs)
    monkeypatch.setattr(ds.subprocess, "Popen", popen)
    assert ds._start(gen, "processor", "", False) is None
    assert world.procs[-1].returncode is not None
    assert ds._proc is None


# ---------- her built-in model ----------

def test_card_judge_pauses_with_her_model(world):
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    first = world.procs[-1]
    world.her = "unloaded"
    ds.her_model_changed("unloaded")
    assert wait_for(_is("off", "card"))
    assert ds.status()["note"] == ds.PAUSED_NOTE
    assert wait_for(lambda: first.returncode is not None)
    world.her = "loading"
    ds.her_model_changed("loading")
    time.sleep(0.1)
    assert len(world.procs) == 1          # waits for her model first
    world.her = "loaded"
    assert wait_for(_is("ready", "card"))
    assert len(world.procs) == 2


def test_pause_stops_the_card_judge_at_once(world):
    """No thread: the judge is gone when her_model_changed returns (her
    load() measures the card right after; at exit nothing waits for a
    thread)."""
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    first = world.procs[-1]
    world.her = "unloaded"
    ds.her_model_changed("unloaded")
    assert first.returncode is not None
    assert ds.status()["state"] == "off"


def test_her_failed_load_resumes_the_judge(world):
    """Her load() unloads first (pausing a card judge), then fails before
    starting (port taken): "failed" brings the judge back."""
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    world.her = "unloaded"
    ds.her_model_changed("unloaded")
    assert ds.status()["state"] == "off"
    world.her = "failed"
    ds.her_model_changed("failed")
    assert wait_for(_is("ready", "card"))
    assert len(world.procs) == 2


def test_nothing_starts_while_shutting_down(world):
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    first = world.procs[-1]
    ds._at_exit()
    assert first.returncode is not None and ds.status()["state"] == "off"
    ds.apply("card")
    ds.set_choice("processor")
    ds._paused = True
    ds.her_model_changed("loading")
    time.sleep(0.2)
    assert world.procs == [first] and ds.status()["state"] == "off"


def test_exit_during_a_start_stops_the_new_process(world, monkeypatch):
    """Quitting while Popen is starting the server: the exit waits for the
    start to be registered, then stops it (no server left behind)."""
    real = world.popen
    in_popen, release = threading.Event(), threading.Event()

    def popen(cmd, **kwargs):
        in_popen.set()
        release.wait(2)
        return real(cmd, **kwargs)
    monkeypatch.setattr(ds.subprocess, "Popen", popen)
    ds.apply("processor")
    assert in_popen.wait(2)
    exiting = threading.Thread(target=ds._at_exit)
    exiting.start()
    time.sleep(0.1)
    assert exiting.is_alive()            # waits for the start in progress
    release.set()
    exiting.join(3)
    assert not exiting.is_alive()
    assert world.procs and all(p.returncode is not None for p in world.procs)
    assert not ds._spawned


def test_exit_stops_the_old_process_handed_to_the_worker(world, monkeypatch):
    """A Save hands the old server to the worker to stop; quitting first
    still stops it."""
    ds.apply("processor")
    assert wait_for(_is("ready", "processor"))
    first = world.procs[-1]
    monkeypatch.setattr(ds, "_run", lambda gen, choice, old: None)   # the worker never runs
    ds.apply("card")
    assert first.returncode is None
    ds._at_exit()
    assert first.returncode is not None
    assert not ds._spawned


def test_start_at_launch_registers_the_exit_handler_last(world, monkeypatch):
    """Registered after her model's (atexit runs the last one first), so the
    judge is stopped before her unload runs."""
    registered = []
    monkeypatch.setattr(ds.atexit, "register", registered.append)
    monkeypatch.setattr(ds, "_exit_registered", False)
    ds.start_at_launch()
    ds.start_at_launch()
    assert registered == [ds._at_exit]


def test_processor_judge_keeps_running(world):
    ds.apply("processor")
    assert wait_for(_is("ready", "processor"))
    proc = world.procs[-1]
    world.her = "unloaded"
    ds.her_model_changed("unloaded")
    time.sleep(0.1)
    assert ds.status()["state"] == "ready" and proc.returncode is None


def test_unload_when_she_leaves_the_builtin_model_does_not_pause(world):
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    world.her_in_use = False
    world.her = "unloaded"
    ds.her_model_changed("unloaded")
    time.sleep(0.1)
    assert ds.status()["state"] == "ready"


def test_started_without_her_model_pauses_card_judge(world):
    world.her = "unloaded"
    ds.apply("card")
    assert wait_for(_is("off", "card"))
    assert ds.status()["note"] == ds.PAUSED_NOTE and world.procs == []
    world.her = "loaded"
    ds.her_model_changed("loading")
    assert wait_for(_is("ready", "card"))


def test_builtin_server_unload_and_load_tell_the_judge(world, monkeypatch):
    import builtin_server
    monkeypatch.setattr(builtin_server, "_proc", None)
    monkeypatch.setattr(builtin_server, "_forget_picture_check", lambda: None)
    ds.apply("card")
    assert wait_for(_is("ready", "card"))
    world.her = "unloaded"
    builtin_server.unload()
    assert wait_for(_is("off", "card"))
    world.her = "loaded"
    builtin_server._tell_decision_model("loading")
    assert wait_for(_is("ready", "card"))


def test_events_before_start_do_nothing(world):
    ds.her_model_changed("unloaded")
    ds.her_model_changed("loading")
    assert world.procs == [] and ds.status()["state"] == "off"


# ---------- command lines ----------

def test_command_lines(world, monkeypatch):
    monkeypatch.setattr(ds.os, "cpu_count", lambda: 16)
    card = ds.server_command("card", 8093)
    assert card[0].endswith(str(Path("vulkan") / ds._exe_name()))
    assert card[card.index("-m") + 1].endswith("d1-2B-Q8_0.gguf")
    for flag, value in (("--host", "127.0.0.1"), ("--port", "8093"), ("-c", "4096"),
                        ("-np", "1"), ("-ngl", "99")):
        assert card[card.index(flag) + 1] == value
    assert "-t" not in card
    cpu = ds.server_command("processor", 8092)
    assert cpu[0].endswith(str(Path("cpu") / ds._exe_name()))
    for flag, value in (("--device", "none"), ("-ngl", "0"), ("-t", "8"), ("-tb", "8"), ("-c", "4096"), ("-np", "1")):
        assert cpu[cpu.index(flag) + 1] == value
    monkeypatch.setattr(ds.os, "cpu_count", lambda: 2)
    cpu = ds.server_command("processor", 8092)
    assert cpu[cpu.index("-t") + 1] == "2"


def test_free_port_starts_at_8092():
    import socket
    port = ds._free_port()
    assert port >= ds.PORT_START >= 8092
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))   # it really is free
