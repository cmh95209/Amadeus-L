# -*- coding: utf-8 -*-
"""Offline checks for installer v4.13's speed + no-administrator changes
(2026-10-24), the launcher side:
  1. her memory's packages install with uv when it is there, and pip takes
     over when uv is missing or fails;
  2. the launcher finds Amadeus' own portable Node.js
     (%USERPROFILE%\\.amadeus-tools\\node\\npm.cmd) when none is on PATH.
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
SCRIPTS = BACKEND.parent / "scripts"


def _launcher():
    spec = importlib.util.spec_from_file_location("amadeus_launcher_speed_test", SCRIPTS / "launcher.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MemorySetupTests(unittest.TestCase):
    def setUp(self):
        self.l = _launcher()
        self.calls = []

    def _run(self, codes, uv_present, *, platform="win32"):
        codes = list(codes)

        def fake_run_tool(label, cmd, passthrough=False, *, extra_env=None):
            self.calls.append(cmd)
            return codes.pop(0)
        real_find = importlib.util.find_spec
        with patch.object(self.l, "run_tool", side_effect=fake_run_tool), \
             patch.object(self.l.sys, "platform", platform), \
             patch.object(self.l, "memory_env", return_value={}), \
             patch.object(self.l, "say", lambda *a, **k: None), \
             patch.object(self.l, "note", lambda *a, **k: None), \
             patch.object(self.l.importlib.util, "find_spec",
                          side_effect=lambda name: (object() if uv_present else None) if name == "uv" else real_find(name)):
            return self.l._pip_install_sidecar(venv=SCRIPTS / "test-venv")

    def test_uv_first(self):
        self.assertTrue(self._run([0], uv_present=True))
        self.assertEqual(self.calls[0][1:5], ["-m", "uv", "pip", "install"])
        self.assertEqual(len(self.calls), 1)

    def test_pip_when_uv_fails(self):
        self.assertTrue(self._run([1, 0], uv_present=True))
        self.assertIn("uv", self.calls[0])
        self.assertEqual(self.calls[1][1:4], ["-m", "pip", "install"])

    def test_pip_without_uv(self):
        self.assertTrue(self._run([0], uv_present=False))
        self.assertEqual(self.calls[0][1:4], ["-m", "pip", "install"])

    def test_linux_installs_cpu_torch_before_requirements(self):
        self.assertTrue(self._run([0, 0], uv_present=False, platform="linux"))
        self.assertEqual(
            (self.calls[0][-3:], self.calls[1][-2:]),
            (
                ["--index-url", "https://download.pytorch.org/whl/cpu", self.l.CM_CPU_TORCH],
                ["-r", str(self.l.CM_DIR / "requirements.txt")],
            ),
        )


class PortableNodeTests(unittest.TestCase):
    def test_finds_amadeus_own_node(self):
        l = _launcher()
        with tempfile.TemporaryDirectory() as home:
            npm = Path(home) / ".amadeus-tools" / "node" / "npm.cmd"
            npm.parent.mkdir(parents=True)
            npm.write_text("@echo off", encoding="utf-8")
            # Only the planted copy exists: a computer with its own Node.js
            # (GitHub's test machines have one in /usr/local/bin) must not win.
            real_exists = Path.exists
            with patch.object(l.shutil, "which", return_value=None), \
                 patch.object(l.Path, "home", return_value=Path(home)), \
                 patch.object(l.Path, "exists",
                              lambda p: str(p).startswith(home) and real_exists(p)):
                self.assertEqual(l.find_npm(), str(npm))


if __name__ == "__main__":
    unittest.main()
