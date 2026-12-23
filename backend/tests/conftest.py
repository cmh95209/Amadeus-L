"""Shared test setup.

prompt_reuse asks a local server's /props whether it is NInfer. Tests must
not depend on whatever server happens to run on the developer's PC, so the
feature is off by default here; tests/test_prompt_reuse.py switches it on
with a stand-in /props answer.

voice_gate remembers every voice line a test hands out for 30 s. Left over,
those lines make the next test in the same process look "voice busy", so
background work that waits for quiet (summary clean-up) stalls. Each test
starts and ends with no voice lines pending.

Tests with an unpatched store get a temporary self-awareness path.
"""
from pathlib import Path

import pytest
import os

import prompt_reuse
import voice_gate


@pytest.fixture(autouse=True)
def _isolate_self_awareness(monkeypatch, tmp_path):
    import self_awareness

    root = Path(__file__).resolve().parents[2]
    live_paths = {root / "backend" / "data", root / "data"}
    setting_path = self_awareness.setting_path

    def test_path():
        path = setting_path()
        return tmp_path / path.name if path.parent.resolve() in live_paths else path

    monkeypatch.setattr(self_awareness, "setting_path", test_path)
    # Tests that exercise the embedder hooks opt in with local doubles.
    monkeypatch.setattr(self_awareness, "question_vector", lambda _text: None)
    # The mention judge needs no examples now; a busy embedder never makes
    # a test's judge thread wait between attempts.
    monkeypatch.setattr(self_awareness, "JUDGE_DEFER_S", 0)
    # The meaning examples' disk copy never touches the real data folder.
    import meaning
    monkeypatch.setattr(meaning, "_disk_cache_path", lambda: str(tmp_path / meaning.DISK_CACHE_NAME))
    monkeypatch.setattr(self_awareness, "warm_examples", lambda: False)
    # Test copies never have the matcher: the cold-start version line would
    # ride on every reply. Tests of that line opt in.
    monkeypatch.setattr(self_awareness, "UNJUDGED_VERSION_LINE", False)
    # The checkout the tests run in may itself be a fresh/ branch (Fresh's
    # integration worktree): never read its private record. Tests of the
    # record pass their own root or override load.
    import dev_highlights
    real_load = dev_highlights.load
    monkeypatch.setattr(dev_highlights, "load", lambda root, warn: None
                        if Path(root) == self_awareness._ROOT else real_load(root, warn))


@pytest.fixture(autouse=True)
def _connection_choices_in_temp(monkeypatch, tmp_path):
    """Remembered setups and the helper choice never touch the real data folder."""
    import connection_memory
    import helper_llm

    root = Path(__file__).resolve().parents[2]
    live = {root / "backend" / "data", root / "data"}
    for module in (connection_memory, helper_llm):
        def test_path(real=module.setting_path):
            path = Path(real())
            return str(tmp_path / path.name if path.parent.resolve() in live else path)
        monkeypatch.setattr(module, "setting_path", test_path)
    helper_llm._missing.clear()
    yield
    helper_llm._missing.clear()


@pytest.fixture(autouse=True)
def _prompt_reuse_off(monkeypatch):
    monkeypatch.setattr(prompt_reuse, "ENABLED", False)
    prompt_reuse.forget()
    yield
    prompt_reuse.forget()


# On Windows, restoring os.environ with patch.dict can delete empty values
# from the native process environment while Python still reports them as "".
# Git then rejects the entire numbered configuration inherited by a child.
_EMPTY_GIT_VALUES = tuple(key for key, value in os.environ.items()
                          if key.startswith("GIT_CONFIG_VALUE_") and value == "")


if os.name == "nt" and _EMPTY_GIT_VALUES:
    import ctypes

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup():
        """Repair only inherited empty entries before fixtures start Git."""
        for key in _EMPTY_GIT_VALUES:
            if os.environ.get(key) == "":
                if not ctypes.windll.kernel32.SetEnvironmentVariableW(key, ""):
                    raise ctypes.WinError()


def _clear_voice_lines():
    with voice_gate._cond:
        voice_gate._expected.clear()
        voice_gate._active.clear()


@pytest.fixture(autouse=True)
def _no_voice_lines_pending():
    _clear_voice_lines()
    yield
    _clear_voice_lines()


@pytest.fixture(autouse=True)
def _token_ratios_in_temp(monkeypatch, tmp_path):
    """Learned cloud token ratios (token_calibration) go to a temp file, never
    the real data folder, and start empty in every test."""
    import token_calibration
    monkeypatch.setattr(token_calibration, "PATH", str(tmp_path / "token_ratios.json"))
    token_calibration.forget()
    yield
    token_calibration.forget()


@pytest.fixture(autouse=True)
def _no_thoughts_collection_left():
    """A test that calls her reply builder directly leaves its thoughts
    collection running in this thread; it must not leak into the next test
    (ChatGPT asks for a reasoning summary only while one runs)."""
    import thoughts
    yield
    thoughts.end()


@pytest.fixture(autouse=True)
def _no_passing_thoughts(request, monkeypatch):
    """Her passing thought is one more model call in a thread that outlives the
    line it belongs to: only its own tests have it on."""
    if request.module.__name__.rpartition(".")[2] == "test_inner_thoughts":
        return
    import inner_thoughts
    monkeypatch.setattr(inner_thoughts, "SHOW_DEFAULT", False)
