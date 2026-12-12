"""Shared test setup.

prompt_reuse asks a local server's /props whether it is NInfer. Tests must
not depend on whatever server happens to run on the developer's PC, so the
feature is off by default here; tests/test_prompt_reuse.py switches it on
with a stand-in /props answer.

voice_gate remembers every voice line a test hands out for 30 s. Left over,
those lines make the next test in the same process look "voice busy", so
background work that waits for quiet (summary clean-up) stalls. Each test
starts and ends with no voice lines pending.
"""
import pytest
import os

import prompt_reuse
import voice_gate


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
