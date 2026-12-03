"""Shared test setup.

prompt_reuse asks a local server's /props whether it is NInfer. Tests must
not depend on whatever server happens to run on the developer's PC, so the
feature is off by default here; tests/test_prompt_reuse.py switches it on
with a stand-in /props answer.
"""
import pytest

import prompt_reuse


@pytest.fixture(autouse=True)
def _prompt_reuse_off(monkeypatch):
    monkeypatch.setattr(prompt_reuse, "ENABLED", False)
    prompt_reuse.forget()
    yield
    prompt_reuse.forget()
