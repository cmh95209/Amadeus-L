"""Two installer behaviours MH approved on 2026-12-01.

1. A fresh install that finds an earlier, deleted Amadeus's leftovers asks before removing them (Enter = Y, no answer
   or an update from the app = N).
2. An update that fails because a download failed (Git LFS "[404] Object does not exist on the server", no network)
   says so: "diverged" is only for real local changes.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_installer_macos_llm import _BASH

ROOT = Path(__file__).resolve().parents[2]
INSTALLERS = (ROOT / "scripts/install_linux.sh", ROOT / "scripts/install_macos.sh")
WINDOWS = ROOT / "scripts/install_windows.ps1"
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None
QUESTION = "Old Amadeus tools from an earlier install were found in your user folder. Remove them? (Y/N, Enter = Y)"
DOWNLOAD_TEXT = "A download failed: check your internet connection and run the update again (nothing was changed)."
# From a real WSL round (test-results\wsl-340\r2\lfs-smudge-error.log).
LFS_404 = ("Error downloading object: backend/assets/reaction_audio/kurisu_arm_1_en.wav (a1f4c82): Smudge error: "
           "Error downloading backend/assets/reaction_audio/kurisu_arm_1_en.wav (a1f4c829): [a1f4c829] Object does not "
           "exist on the server: [404] Object does not exist on the server\n"
           "error: external filter 'git-lfs filter-process' failed\n")
NETWORK = "fatal: unable to access 'https://github.com/x/y/': Could not resolve host: github.com\n"
LOCAL = "fatal: Not possible to fast-forward, aborting.\n"


def text(path):
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def block(source, start, end):
    return source.split(start, 1)[1].split(end, 1)[0]


def function(source, name):
    start = source.index(name + "() {")
    return source[start:source.index("\n}\n", start) + 3]


@unittest.skipUnless(_BASH, "bash is required")
class UnixMessagesTests(unittest.TestCase):
    def bash(self, script, stdin=None):
        result = subprocess.run([_BASH, "-c", script], input=stdin, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_fresh_install_question_answers(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                code = function(text(installer), "ask_remove_old_leftovers")
                self.assertIn(f'read -r -p "{QUESTION}: " a', code)
                out = self.bash("log() { :; }\n" + code + r"""
for answer in "" y n x; do
    FROM_LAUNCHER=0
    if [ "$answer" = x ]; then ask_remove_old_leftovers </dev/null; else ask_remove_old_leftovers <<<"$answer"; fi
    printf '%s=%s;' "${answer:-enter}" "$?"
done
FROM_LAUNCHER=1; ask_remove_old_leftovers <<<"y"; printf 'app=%s;' "$?"
""")
                # Enter and y remove; n, a closed input and an update from the app keep them.
                self.assertEqual(out, "enter=0;y=0;n=1;x=1;app=1;")

    def test_download_failures_are_told_apart_from_local_changes(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name), tempfile.TemporaryDirectory() as folder:
                source = text(installer)
                helpers = block(source, "# >>> PROJECT UPDATE FUNCTIONS\n", "# <<< PROJECT UPDATE FUNCTIONS")
                self.assertIn(f'DOWNLOAD_FAILED_TEXT="{DOWNLOAD_TEXT}"', helpers)
                errors = []
                for name, content in (("lfs", LFS_404), ("network", NETWORK), ("local", LOCAL)):
                    path = Path(folder) / name
                    path.write_text(content, encoding="utf-8")
                    errors.append(path.as_posix().replace("C:", "/c").replace("c:", "/c"))
                code = function(helpers, "download_failed")
                out = self.bash(code + "".join(
                    f'download_failed "{path}" && printf yes, || printf no,\n' for path in errors))
                self.assertEqual(out, "yes,yes,no,")
                # Both update paths check the error before saying "diverged".
                update = source[source.index('update_git_errors="$TMP/project-update-git.err"'):]
                update = update[:update.index("restore_personal\n    head_revision")]
                self.assertEqual(update.count("project_download_failed"), 2)
                self.assertLess(update.index("if download_failed"), update.index("has diverged"))


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell not available")
class WindowsMessagesTests(unittest.TestCase):
    def run_ps(self, body):
        with tempfile.TemporaryDirectory() as folder:
            runner = Path(folder) / "run.ps1"
            runner.write_text(r"""
param($Installer)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$names = @('Confirm-RemoveOldLeftovers', 'Test-DownloadFailure')
$defs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $names -contains $n.Name }, $true)
. ([scriptblock]::Create((@($defs | ForEach-Object { $_.Extent.Text })) -join "`n"))
function Log($message, $color) { }
""" + body, encoding="utf-8-sig")
            result = subprocess.run([_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner),
                                     str(WINDOWS)], capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                                    stdin=subprocess.DEVNULL)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            return json.loads(result.stdout)

    def test_fresh_install_question_answers(self):
        found = self.run_ps(r"""
$results = @{}
foreach ($case in @('enter', 'y', 'n', 'none', 'app')) {
    $FromLauncher = $case -eq 'app'
    $script:typed = @{ enter = ''; y = 'y'; n = 'N'; none = $null; app = 'y' }[$case]
    $script:asked = $null
    function Read-Host($prompt) { $script:asked = $prompt; return $script:typed }
    $results[$case] = Confirm-RemoveOldLeftovers
}
$results.Prompt = $script:asked
$results | ConvertTo-Json -Compress
""")
        self.assertEqual({key: found[key] for key in ("enter", "y", "n", "none", "app")},
                         {"enter": True, "y": True, "n": False, "none": False, "app": False})

    def test_download_failures_are_told_apart_from_local_changes(self):
        found = self.run_ps("$lfs = @'\n" + LFS_404 + "'@\n$net = @'\n" + NETWORK + "'@\n$local = @'\n" + LOCAL + "'@\n"
                            + "@{ Lfs = (Test-DownloadFailure $lfs); Net = (Test-DownloadFailure $net);"
                              " Local = (Test-DownloadFailure $local) } | ConvertTo-Json -Compress\n")
        self.assertEqual(found, {"Lfs": True, "Net": True, "Local": False})
        source = text(WINDOWS)
        self.assertIn(f'$DownloadFailedText = "{DOWNLOAD_TEXT}"', source)
        self.assertIn(f'$a = Read-Host "{QUESTION}"', source)
        self.assertIn("elseif (Test-DownloadFailure $script:ProjectGitErrors) { Log (\"  \" + $DownloadFailedText)", source)
        self.assertIn("if ($LASTEXITCODE -ne 0 -or -not (Confirm-RemoveOldLeftovers)) { $arguments += '--receipts-only' }",
                      source)


if __name__ == "__main__":
    unittest.main()
