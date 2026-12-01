"""Linux and Mac updates set the web page's packages up again when they change (review finding M, 2026-12-01).

They used to skip `npm install` whenever node_modules existed, so a release that adds a web dependency, or a switch
to another Node.js, would have left the page with old packages.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_installer_macos_llm import _BASH, _posix

ROOT = Path(__file__).resolve().parents[2]


def step_nine(installer):
    text = (ROOT / "scripts" / installer).read_bytes().decode("utf-8").replace("\r\n", "\n")
    start = text.index("FRONTEND_STAMP=")
    block = text[start:text.index("\nfi\n", text.index("Web page ready.", start)) + 4]
    return "\n".join(line.rsplit("#", 1)[0] if line.lstrip().startswith("#") else line for line in block.split("\n"))


@unittest.skipUnless(_BASH, "bash is required")
class FrontendPackagesTests(unittest.TestCase):
    def run_step(self, installer, root):
        script = (f"set -u\nPROJ='{_posix(root)}'\nNODE_BIN_DIR='{_posix(root / 'nodebin')}'\n"
                  f"NPM='{_posix(root / 'npm.sh')}'\nFROM_LAUNCHER=0\nINSTALL_LOG=/dev/null\n"
                  "log() { printf '%s\\n' \"$*\"; }\ndie() { exit 9; }\n" + step_nine(installer))
        result = subprocess.run([_BASH, "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_npm_runs_again_when_packages_or_node_change(self):
        for installer in ("install_linux.sh", "install_macos.sh"):
            with self.subTest(installer=installer), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "frontend").mkdir()
                (root / "frontend/package.json").write_text('{"dependencies": {}}', encoding="utf-8")
                (root / "frontend/package-lock.json").write_text("{}", encoding="utf-8")
                (root / "nodebin").mkdir()
                node = root / "nodebin/node"
                node.write_text("#!/bin/sh\necho v24.0.0\n", encoding="utf-8", newline="\n")
                npm = root / "npm.sh"
                npm.write_text("#!/bin/sh\nmkdir -p node_modules\necho run >> ../npm-calls\n", encoding="utf-8",
                               newline="\n")
                for tool in (node, npm):
                    tool.chmod(0o755)
                calls = root / "npm-calls"

                def count():
                    return len(calls.read_text().split()) if calls.exists() else 0

                (root / "frontend/node_modules").mkdir()         # an install from before the stamp existed
                self.assertIn("Web page ready.", self.run_step(installer, root))
                self.assertEqual(count(), 1)
                self.assertIn("already prepared", self.run_step(installer, root))
                self.assertEqual(count(), 1)
                (root / "frontend/package.json").write_text('{"dependencies": {"new": "1"}}', encoding="utf-8")
                self.run_step(installer, root)
                self.assertEqual(count(), 2)
                node.write_text("#!/bin/sh\necho v26.0.0\n", encoding="utf-8", newline="\n")
                self.run_step(installer, root)
                self.assertEqual(count(), 3)
                self.assertIn("already prepared", self.run_step(installer, root))


if __name__ == "__main__":
    unittest.main()
