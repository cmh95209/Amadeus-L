"""The Windows installer's early drive check (v3.4.0 tester report #1: a drive letter with no disk behind it)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

_INSTALLER = Path(__file__).resolve().parents[2] / "scripts" / "install_windows.ps1"
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None
_LOAD = r"""
param($Installer, $Fixture)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$names = @('Get-InstallDriveFacts', 'Test-InstallDriveWrite', 'Get-InstallDriveProblem', 'Stop-InstallDrive', 'Assert-InstallDrive')
$defs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $names -contains $n.Name }, $true)
if (@($defs).Count -ne $names.Count) { throw 'Drive check helpers missing' }
$setup = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    @('$DriveKindWords', '$DiscordHelpUrl') -contains $n.Left.Extent.Text }, $true)
. ([scriptblock]::Create((@($setup | ForEach-Object { $_.Extent.Text }) + @($defs | ForEach-Object { $_.Extent.Text })) -join "`n"))
$FromLauncher = $true
$env:SystemDrive = 'C:'
function Fake($name, $exists, $ready, $type) { [pscustomobject]@{ Name = $name; Exists = $exists; IsReady = $ready; DriveType = $type } }
"""


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell is needed")
class InstallDriveCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="amadeus-drive-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_ps(self, body):
        script = self.tmp / "run.ps1"
        script.write_text(_LOAD + body, encoding="utf-8-sig")
        return subprocess.run(
            [_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(_INSTALLER), str(self.tmp)],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )

    def lines(self, body):
        result = self.run_ps(body)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result.stdout.splitlines()

    def test_problems_for_each_kind_of_drive(self):
        out = self.lines(r"""
Write-Output ('notready=' + (Get-InstallDriveProblem (Fake 'D:' $true $false 'CDRom') $false $null))
Write-Output ('missing=' + (Get-InstallDriveProblem (Fake 'Q:' $false $false 'NoRootDirectory') $false $null))
Write-Output ('dvd=' + (Get-InstallDriveProblem (Fake 'E:' $true $true 'CDRom') $false $null))
Write-Output ('network=' + (Get-InstallDriveProblem (Fake 'Z:' $true $true 'Network') $false $null))
Write-Output ('ram=' + (Get-InstallDriveProblem (Fake 'R:' $true $true 'Ram') $false $null))
Write-Output ('networkupdate=' + (Get-InstallDriveProblem (Fake 'Z:' $true $true 'Network') $true $null))
Write-Output ('fixed=' + (Get-InstallDriveProblem (Fake 'D:' $true $true 'Fixed') $false $null))
Write-Output ('usb=' + (Get-InstallDriveProblem (Fake 'F:' $true $true 'Removable') $false ''))
Write-Output ('nowrite=' + (Get-InstallDriveProblem (Fake 'D:' $true $true 'Fixed') $false 'Access is denied.'))
""")
        found = dict(line.split("=", 1) for line in out if "=" in line)
        self.assertIn("Drive D: is not ready", found["notready"])
        self.assertIn("a CD/DVD drive", found["notready"])
        self.assertIn("Drive Q: does not exist", found["missing"])
        self.assertIn("can't be installed on a CD or DVD", found["dvd"])
        self.assertIn("Z: is a network drive", found["network"])
        self.assertIn("R: is a RAM drive", found["ram"])
        self.assertEqual(found["networkupdate"], "")      # she already runs from there: updates keep working
        self.assertEqual(found["fixed"], "")
        self.assertEqual(found["usb"], "")
        self.assertIn("could not save a small test file on drive D: (a hard drive): Access is denied.", found["nowrite"])

    def test_not_ready_drive_stops_with_one_plain_message(self):
        result = self.run_ps(r"""
function Get-InstallDriveFacts($dir) { Fake 'D:' $true $false 'CDRom' }
function Test-InstallDriveWrite($dir) { throw 'the write test must not run on a drive that is not ready' }
Assert-InstallDrive 'D:\Amadeus' $false
Write-Output 'went on'
""")
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertNotIn("went on", result.stdout)
        self.assertIn("INSTALL STOPPED: Drive D: is not ready", result.stdout)
        self.assertIn("-InstallDir C:\\Amadeus", result.stdout)
        self.assertIn("Need help? Ask on our Discord: https://discord.gg/", result.stdout)

    def test_working_drive_passes_and_leaves_no_test_file(self):
        out = self.lines(r"""
$dir = Join-Path $Fixture 'new\Amadeus'
$facts = Get-InstallDriveFacts $dir
Assert-InstallDrive $dir $false
if (Test-Path $dir) { throw 'the first check must write nothing' }
Assert-InstallDrive $dir $true
Write-Output ('type=' + $facts.DriveType + ';ready=' + $facts.IsReady)
Write-Output ('made=' + (Test-Path $dir))
Write-Output ('left=' + @(Get-ChildItem -LiteralPath $dir -Force).Count)
Write-Output ('unc=' + (Get-InstallDriveFacts '\\server\share\Amadeus').DriveType)
""")
        found = dict(line.split("=", 1) for line in out if "=" in line)
        self.assertEqual(found["type"], "Fixed;ready=True")
        self.assertEqual(found["made"], "True")
        self.assertEqual(found["left"], "0")
        self.assertEqual(found["unc"], "Network")

    def test_failed_write_test_removes_the_folder_it_made(self):
        out = self.lines(r"""
$dir = Join-Path $Fixture 'blocked\Amadeus'
function New-Item { throw 'Access is denied.' }
Write-Output ('why=' + (Test-InstallDriveWrite $dir))
Write-Output ('made=' + (Test-Path $dir))
""")
        found = dict(line.split("=", 1) for line in out if "=" in line)
        self.assertEqual(found["why"], "Access is denied.")
        self.assertEqual(found["made"], "False")

    def test_check_runs_before_the_first_write(self):
        text = _INSTALLER.read_text(encoding="utf-8-sig")
        early = text.index("\nAssert-InstallDrive $InstallDir $false")      # asks Windows only, writes nothing
        self.assertLess(text.index("$InstallDir = [IO.Path]::GetFullPath($InstallDir)"), early)
        self.assertLess(early, text.index("\n$LogPath    = Join-Path $InstallDir"))   # Join-Path fails on a missing drive
        check = text.index("\nAssert-InstallDrive $InstallDir $true")
        self.assertLess(text.index("\nif ($HardwareCheckOnly) {"), check)   # hardware check creates no folder
        self.assertLess(check, text.index("\n$Layout = Get-InstallLayout $InstallDir"))
        self.assertLess(check, text.index("$installLock = [IO.FileStream]::new("))


if __name__ == "__main__":
    unittest.main()
