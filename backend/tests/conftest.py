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

import prompt_reuse
import voice_gate


@pytest.fixture(autouse=True)
def _prompt_reuse_off(monkeypatch):
    monkeypatch.setattr(prompt_reuse, "ENABLED", False)
    prompt_reuse.forget()
    yield
    prompt_reuse.forget()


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
