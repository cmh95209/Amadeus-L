"""Low review findings MH approved on 2026-12-01: #11c (Conda terms records in the platform config folders),
#17 (a 32-bit Node.js under Program Files (x86)) and #7 (a warning for a long install folder path)."""
from datetime import timedelta
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import pytest

from test_installer_cleanup import cleanup, pc  # noqa: F401  (pc is a fixture)

ROOT = Path(__file__).resolve().parents[2]
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None


@pytest.mark.parametrize("platform", ["windows", "macos"])
def test_conda_terms_records_in_the_platform_config_folder_go_with_their_empty_folders(pc, monkeypatch, platform):
    monkeypatch.setattr(cleanup, "WINDOWS", platform == "windows")
    monkeypatch.setattr(cleanup, "MACOS", platform == "macos")
    local = pc.home / "AppData/Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    tos = (local / "conda/conda/tos" if platform == "windows" else pc.home / "Library/Application Support/conda/tos")
    record = tos / "abc123" / "1770000000.json"
    record.parent.mkdir(parents=True)
    (tos / "empty-from-before").mkdir()
    record.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cleanup, "conda_tos_record", lambda path, folder, arrived: folder == tos)
    cleanup.retire_conda_settings(pc.home, [], pc.event_time - timedelta(days=1))
    assert not tos.exists() and tos.parent.is_dir()


def test_a_folder_with_another_file_keeps_it(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    local = pc.home / "AppData/Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    tos = local / "conda/conda/tos"
    (tos / "abc").mkdir(parents=True)
    (tos / "abc/notes.txt").write_text("the user's", encoding="utf-8")
    cleanup.retire_conda_settings(pc.home, [], pc.event_time)
    assert (tos / "abc/notes.txt").is_file()


@pytest.mark.parametrize("installed", ["x86", "x64", "both"])
def test_node_msi_without_a_folder_maps_to_where_node_really_is(pc, monkeypatch, installed):
    x64, x86 = pc.home / "Program Files", pc.home / "Program Files (x86)"
    monkeypatch.setenv("ProgramW6432", str(x64))
    monkeypatch.setenv("ProgramFiles", str(x64))
    monkeypatch.setenv("ProgramFiles(x86)", str(x86))
    for parent in ({"x86": [x86], "x64": [x64], "both": [x64, x86]}[installed]):
        (parent / "nodejs").mkdir(parents=True)
        (parent / "nodejs/node.exe").touch()
    key = "{4F69AE96-1DB2-4864-BFC5-13D73F54F2F1}"
    entry = cleanup.Registration(key, "machine", "", "Node.js", "", "18.0.0", "", f"MsiExec.exe /I{key}",
                                 "OpenJS Foundation")
    expected = x86 / "nodejs" if installed == "x86" else x64 / "nodejs"
    assert cleanup.registration_prefix(entry, "win-node") == expected


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell not available")
class LongPathWarningTests(unittest.TestCase):
    def test_a_long_install_folder_gets_a_warning(self):
        with tempfile.TemporaryDirectory() as folder:
            runner = Path(folder) / "run.ps1"
            runner.write_text(r"""
param($Installer)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$def = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $n.Name -eq 'Show-LongPathWarning' }, $true) | Select-Object -First 1
$depth = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $n.Left.Extent.Text -eq '$DeepestRuntimePath' }, $true) | Select-Object -First 1
. ([scriptblock]::Create($depth.Extent.Text + "`n" + $def.Extent.Text))
$script:said = @()
function Log($message, $color) { $script:said += $message }
$EnvSuffix = ''
$short = Show-LongPathWarning 'C:\Users\Kurisu\Amadeus'
$long = Show-LongPathWarning ('D:\' + ('Projects\' * 6) + 'Amadeus')
@{ Short = $short; Long = $long; Said = $script:said } | ConvertTo-Json -Compress
""", encoding="utf-8-sig")
            result = subprocess.run([_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner),
                                     str(ROOT / "scripts/install_windows.ps1")], capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=60, stdin=subprocess.DEVNULL)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            found = json.loads(result.stdout)
            self.assertFalse(found["Short"])
            self.assertTrue(found["Long"])
            said = found["Said"] if isinstance(found["Said"], str) else found["Said"][0]
            self.assertIn("Windows stops at 260 characters", said)
            self.assertIn("-InstallDir C:\\Amadeus", said)


@pytest.mark.parametrize("name", ["install_windows.ps1", "install_linux.sh", "install_macos.sh"])
def test_failed_page_download_is_retried_once_then_stops_without_its_tools(name):
    # Sandbox v3.4.0 (w1): one network drop during npm install left no vite, yet the install said "ALL DONE" and
    # she could not start. Now: one retry; still no page tools -> an honest stop, not "Continuing".
    text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
    step = text[text.index("trying once more"):]
    step = step[:step.index("parts could not be downloaded") + 200]
    assert "often harmless" not in text
    assert ("vite.cmd" if name.endswith(".ps1") else "node_modules/.bin/vite") in step
    assert ("Die " if name.endswith(".ps1") else "die ") in step
