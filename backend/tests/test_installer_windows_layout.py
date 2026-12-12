"""Run Windows installer helpers without installing anything or using the network."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from installer_powershell import definitions

_INSTALLER = Path(__file__).resolve().parents[2] / "scripts" / "install_windows.ps1"
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None
_EXTRACT = r"""
param($Installer, $Out)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$names = @('Test-InstallDirOk', 'Get-DefaultInstallDir', 'Test-SamePath', 'Get-InstallLayout', 'Get-EnvPath', 'Get-EnvSelector',
    'Resolve-Exe', 'Refresh-Path', 'Get-CheckoutToolPaths', 'Initialize-ProjectGit',
    'Env-Python', 'Ensure-Env', 'Invoke-CondaCreate', 'Invoke-PipInEnv', 'Get-ToolTail',
    'Get-EnvMoves', 'Read-RuntimePath', 'Find-LegacyEnvPath', 'Find-EnvPathIn', 'Get-SpaceItem',
    'Get-InstallDrive', 'Measure-InstallSpace', 'Get-VoiceSpace', 'Assert-InstallSpace',
    'Save-RuntimePaths', 'Start-InstallScratch', 'Stop-InstallRun', 'Clear-InstallScratchDirectory', 'Find-CorruptPackageDirs',
    'Get-MoveSpace', 'Get-TreeManifest', 'Copy-VerifiedTree', 'Test-PathUnder', 'Assert-OrdinaryPath',
    'Set-AtomicBytes', 'New-RuntimeMove', 'Save-MoveJournal', 'Assert-MovePaths', 'Remove-MoveDirectory',
    'Get-RuntimeLinkRecords', 'Test-RuntimeLinkRecord', 'Test-RecordedRuntimeLink', 'Test-RuntimeLinkMove', 'Set-RuntimeLink',
    'Complete-RuntimeMove', 'Repair-MoveJournal', 'Invoke-RuntimeMove', 'Restore-MoveFiles',
    'Get-MemoryVenvPaths', 'Get-ActiveMemoryVenvPaths', 'Get-MemoryVenvHome',
    'Update-PrefixFile', 'Invoke-RuntimeRepair', 'Update-PythonPrefix',
    'Get-InstallHistoryDirectory', 'Start-InstallHistory', 'Complete-InstallHistory', 'Mark-RepairHistory',
    'Test-MovedPart', 'Test-AppSmoke', 'Test-MemorySmoke', 'Test-VoiceSmoke', 'Test-CleanupStartup',
    'Test-UnsharedLegacyEnv', 'Get-InstallCondaCandidates',
    'Get-EnvPrefix', 'Get-ToolDir', 'Get-HfHome', 'Get-SavedMigrateAnswer', 'Save-MigrateAnswer', 'Get-OutsideEnv',
    'Get-OutsideParts', 'Confirm-MoveToolsIn', 'Use-OutsideTools', 'Read-Answer', 'Get-ToolMoves', 'Get-CondaMove', 'Show-InstallSummary', 'Measure-TreeGb',
    'Test-ExternalCleanupPath', 'Get-LegacyInstallEvidence', 'Get-LegacyCondaRoots', 'Get-LegacyWingetFfmpeg',
    'Show-SavedCache', 'Test-EmbedModelFolder', 'Test-CondaEnvsEmpty', 'Get-ProjectRevision',
    'Get-ProjectUpdateDecision', 'Test-ProjectUpdateBeforeMigration', 'Test-RewrittenHistory',
    'Select-AppLanguage', 'Invoke-LlmChoice', 'Update-KeptChoice', 'Confirm-NewDefaults', 'Offer-StartAmadeus')
$defs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $names -contains $n.Name }, $true)
if (@($defs).Count -ne $names.Count) { throw 'Installer helpers missing' }
$variables = @('$InstallGb', '$DiskDisplayScale', '$TempCleanupAttempts', '$TempCleanupRetrySeconds',
    '$InstallHistoryLimit', '$InstallHistoryItems', '$InstallHistoryPattern',
    '$VoiceModules', '$GpuProbe', '$PythonPrefixProbe', '$AppSmokeProbe', '$MemorySmokeProbe')
$setup = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $variables -contains $n.Left.Extent.Text }, $true)
if (@($setup).Count -ne $variables.Count) { throw 'Installer setup assignments missing' }
$helpers = @($setup | ForEach-Object { $_.Extent.Text }) + @($defs | ForEach-Object { $_.Extent.Text })
Set-Content -LiteralPath $Out -Value ($helpers -join "`n") -Encoding utf8
"""
_LOAD_HELPERS = r"""
param($Installer, $Fixture, $FixturePython)
$ErrorActionPreference = 'Stop'
. (Join-Path $Fixture 'defs.ps1')
function Log($message, $color) { }
function Write-LogOnly($message) { }
function Get-InstallerPython { $FixturePython }
$RuntimeRepairHelper = Join-Path (Split-Path -Parent $Installer) 'runtime_repair.py'
$script:Layout = Get-InstallLayout (Join-Path $Fixture 'Chosen folder') $Fixture
$env:USERPROFILE = $Fixture
$Utf8NoBom = New-Object Text.UTF8Encoding $false
$proj = Join-Path $Fixture 'Amadeus-Project'
$EnvApp = 'amadeus-test'; $EnvCm = 'amadeus-cm-test'; $EnvVoice = 'GPTSoVits-test'
$EnvNames = @{ app = $EnvApp; cm = $EnvCm; voice = $EnvVoice }
$memoryPaths = @(Get-MemoryVenvPaths $proj)
$runtimeMemoryVenv = Join-Path $Layout.Envs "$EnvCm-venv"
$legacyEvidence = @{ CondaRoots = @() }
$legacyEnvPaths = @()
$legacyProtectedTools = @()
$savedSuffix = ""
$voiceBuild = 'cpu'
$MoveJournal = Join-Path $Layout.Runtime '.move-journal'
$MoveBackups = Join-Path $Layout.Runtime '.move-backups'
$ToolsDir = $Layout.Tools
$LegacyCondaDir = Join-Path $Layout.LegacyTools 'miniconda3'
$DefaultCondaDir = Join-Path $Fixture 'miniconda3'
$InstallDir = Join-Path $Fixture 'Chosen folder'
$MigrateAnswerFile = 'migrate_tools.txt'
$script:KeepOutside = $false
$script:OutsideEnvs = @{}
$script:OutsideToolDirs = @{}
$script:KeptToolRoots = @()
$script:OutsideHfHome = $null
"""


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell not available")
class WindowsInstallLayoutTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="amadeus_install_layout_")
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)

    def run_helpers(self, body, expected_code=0):
        runner = self.tmp / "run.ps1"
        (self.tmp / "defs.ps1").write_bytes(definitions(_EXTRACT, _INSTALLER.read_bytes()))
        runner.write_text(_LOAD_HELPERS + "\n" + body, encoding="utf-8-sig")
        env = {name: value for name, value in os.environ.items() if name.upper() != "PSMODULEPATH"}
        result = subprocess.run(
            [_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner),
             str(_INSTALLER), str(self.tmp), sys.executable],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
            timeout=60, env=env,
        )
        self.assertEqual(result.returncode, expected_code, result.stderr + result.stdout)
        self.assertTrue(result.stdout.strip(), result.stderr or "PowerShell fixture emitted no JSON")
        return json.loads(result.stdout)

    def test_default_folder_leaves_a_user_folder_miniconda_cannot_use(self):
        found = self.run_helpers(r"""
$plain = Join-Path $Fixture 'plain'
$odd = Join-Path $Fixture ('M' + [char]0xFC + 'ller')
$kept = Join-Path $Fixture ('K' + [char]0xF6 + 'nig')
New-Item -ItemType Directory -Force -Path (Join-Path $kept 'Amadeus\Amadeus-Project') | Out-Null
@{ Plain = (Get-DefaultInstallDir $plain 'C:'); PlainWant = (Join-Path $plain 'Amadeus');
   Odd = (Get-DefaultInstallDir $odd 'D:'); NoDrive = (Get-DefaultInstallDir $odd $null);
   Kept = ((Get-DefaultInstallDir $kept 'C:') -eq (Join-Path $kept 'Amadeus')) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found["Plain"], found["PlainWant"])
        self.assertEqual(found["Odd"], "D:\\Amadeus")
        self.assertEqual(found["NoDrive"], "C:\\Amadeus")
        self.assertTrue(found["Kept"])        # she already lives in that user folder: updates stay there

    def test_dated_install_history_records_interrupted_run_and_keeps_ten_copies(self):
        found = self.run_helpers(r"""
$proj = Join-Path $InstallDir 'Amadeus-Project'
$LogPath = Join-Path $InstallDir 'install_log.txt'
$InstallerVersion = 'v3.3.1'
function Get-Date { [datetime]'2026-11-30T09:03:12' }
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
[IO.File]::WriteAllText($LogPath, "Amadeus install (installer v3.3.0) started 11/30/2026 09:03:12`n")
Get-LegacyInstallEvidence $proj | Out-Null
Start-InstallHistory
[IO.File]::AppendAllText($LogPath, "pre-checkout failure`n")
Complete-InstallHistory 'failed'
New-Item -ItemType Directory -Force -Path (Join-Path $proj '.git') | Out-Null
Start-InstallHistory
[IO.File]::AppendAllText($LogPath, "interrupted log`n")
foreach ($run in 1..11) {
    Start-InstallHistory
    if ($run -eq 1) { Mark-RepairHistory }
    [IO.File]::AppendAllText($LogPath, "Amadeus install (installer v3.3.1) started 11/30/2026 09:03:12`n")
    [IO.File]::AppendAllText($LogPath, "Removed: pip cache (1 MB, path)`nLeft to remove: Git (needs approval)`n")
    if ($run -eq 11) {
        [IO.File]::AppendAllText($LogPath, "Removed: legacy installer settings (a)`nRemoved: legacy installer settings (b)`n")
        foreach ($item in 'c1', 'c2', 'c3', 'c4', 'c5', 'Git') { [IO.File]::AppendAllText($LogPath, "Removed: $item (x)`n") }
    }
    [IO.File]::AppendAllText($LogPath, "run $run`n")
    Complete-InstallHistory 'success'
}
Get-LegacyInstallEvidence $proj | Out-Null
$folder = Get-InstallHistoryDirectory
@{ Entries = [string[]]@(Get-Content -LiteralPath (Join-Path $folder 'install-history.txt'));
   Copies = @(Get-ChildItem -LiteralPath $folder -Filter 'install_log_*.txt' | ForEach-Object Name);
   LegacyCopies = @(Get-ChildItem -LiteralPath $InstallDir -Filter 'install_log_legacy_*.txt').Count;
   Latest = [IO.File]::ReadAllText((Join-Path $proj 'logs\install_log.txt'));
   Canonical = [IO.File]::ReadAllText($LogPath);
   Staged = (Test-Path -LiteralPath (Join-Path $InstallDir 'downloads\.install-history')) } | ConvertTo-Json -Compress
""")
        self.assertEqual(len(found["Entries"]), 13)
        self.assertEqual(len({line.split(" | ", 1)[0] for line in found["Entries"]}), 13)
        for line, status in zip(found["Entries"], ("fresh | failed", "update | interrupted", "repair | success")):
            self.assertIn(f"v3.3.1 | {status} |", line)
        self.assertIn("Removed: pip cache, Left to remove: Git", found["Entries"][-1])
        # Repeats are dropped BEFORE the 8-item cap (rz8: a repeated "settings" line pushed out "Removed: Git"),
        # and what the cap leaves out is counted.
        self.assertTrue(found["Entries"][-1].endswith(
            "Removed: legacy installer settings, Removed: c1, Removed: c2, Removed: c3, Removed: c4, Removed: c5, "
            "and 1 more (see the log)"), found["Entries"][-1])
        self.assertEqual(len(found["Copies"]), 10)
        self.assertEqual(found["LegacyCopies"], 1)
        for name in found["Copies"]:
            self.assertRegex(name, r"^install_log_\d{4}-\d{2}-\d{2}_\d{6}\.txt$")
        self.assertEqual(found["Latest"], found["Canonical"])
        self.assertTrue(found["Latest"].endswith("run 11\n"))
        self.assertFalse(found["Staged"])

    def test_layout_uses_the_resolved_default_and_places_scratch_in_both_layouts(self):
        found = self.run_helpers(r"""
$defaultLayout = Get-InstallLayout (Join-Path $Fixture 'other\..\amadeus\') $Fixture
@{ Default = $defaultLayout; Chosen = $Layout } | ConvertTo-Json -Compress
""")
        for label, folder in (("Default", "amadeus"), ("Chosen", "Chosen folder")):
            with self.subTest(layout=label):
                root = self.tmp / folder
                layout = found[label]
                self.assertEqual(Path(layout["Runtime"]), root / "runtime")
                self.assertEqual(Path(layout["Envs"]), root / "runtime" / "envs")
                self.assertEqual(Path(layout["Conda"]), root / "runtime" / "miniconda3")
                self.assertEqual(Path(layout["Tools"]), root / "runtime" / "tools")
                self.assertEqual(Path(layout["HfHome"]), root / "runtime" / "cache" / "huggingface")
                scratch = Path(layout["Scratch"])
                self.assertEqual(scratch.parent, root / "downloads")
                self.assertRegex(scratch.name, r"^\.am[0-9a-f]{6}$")
                self.assertEqual(Path(layout["Temp"]), scratch / "temp")
                self.assertEqual(Path(layout["Cache"]), scratch / "cache")

    def test_storage_summary_counts_inside_and_reports_retained_miniconda_and_shared_tools(self):
        found = self.run_helpers(r"""
$InstallDir = Join-Path $Fixture 'Amadeus'
$Layout = Get-InstallLayout $InstallDir $Fixture
$proj = Join-Path $InstallDir 'Amadeus-Project'
$ToolsDir = $Layout.Tools
$ModelsDir = Join-Path $InstallDir 'models'
$EmbedCacheFolder = 'hub\embedder'
$condaHome = $Layout.Conda
$TierTable = '{"models":{}}' | ConvertFrom-Json
function Get-HfHome { return $Layout.HfHome }
function Test-ToolPart($base, $part) { return $part -eq 'ffmpeg' }
function Log($message, $color) { $message }
function Measure-TreeGb($path, $exclude) {
    if ($path -eq $Layout.Conda) { return 0.5 }
    if ($path -eq $DefaultCondaDir) { return 1.0 }
    if ($path -eq $Layout.LegacyTools) { return 2.0 }
    if ($path -eq $ffmpeg) { return 0.7 }
    return 0
}
$condaScripts = Join-Path $DefaultCondaDir 'Scripts'
New-Item -ItemType Directory -Path $condaScripts, $Layout.LegacyTools -Force | Out-Null
New-Item -ItemType File -Path (Join-Path $condaScripts 'conda.exe') | Out-Null
$default = @(Show-InstallSummary $proj $null $null $null $false)
$script:KeepOutside = $true
$script:KeptToolRoots = @($Layout.LegacyTools)
$condaHome = $DefaultCondaDir
$active = @(Show-InstallSummary $proj $null $null $null $true)
$condaHome = $Layout.Conda
$updated = @(Show-InstallSummary $proj $null $null $null $true)
$ffmpeg = Join-Path $Fixture 'Gyan.FFmpeg_Test'
New-Item -ItemType Directory -Path $ffmpeg | Out-Null
[IO.File]::WriteAllText((Join-Path $ffmpeg 'ffmpeg.exe'), 'retained')
$pip = Join-Path $Fixture 'pip cache'
$embed = Join-Path $Fixture 'HF\hub\model'
$locks = Join-Path $Fixture 'HF\hub\.locks\model'
$pkgs = Join-Path $DefaultCondaDir 'pkgs'
foreach ($folder in @($pip, $embed, $locks, $pkgs)) {
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    [IO.File]::WriteAllText((Join-Path $folder 'keep'), 'keep')
}
$retained = @(Show-InstallSummary $proj $null $null $null $true @() @($ffmpeg) $embed)
$cachesKept = @(@($pip, $embed, $locks, $pkgs) | Where-Object { Test-Path (Join-Path $_ 'keep') }).Count
@{ Default = $default; Active = $active; Updated = $updated; Retained = $retained;
   CachesKept = $cachesKept; FfmpegKept = (Test-Path -LiteralPath (Join-Path $ffmpeg 'ffmpeg.exe'));
   Preserved = (Test-Path -LiteralPath (Join-Path $DefaultCondaDir 'Scripts\conda.exe')) } |
    ConvertTo-Json -Compress
""")
        default = "\n".join(found["Default"])
        self.assertRegex(default, r"Amadeus uses about 2[.,]3 GB in .*\\Amadeus\.")
        self.assertNotIn("GB is outside it", default)
        self.assertNotIn("Legacy cleanup freed", default)
        for case in ("Active", "Updated"):
            with self.subTest(case=case):
                outside = next(line for line in found[case] if "GB is outside it" in line)
                self.assertRegex(outside, r"About 3[.,]0 GB is outside it: ")
                self.assertRegex(outside, r"miniconda3 \(1[.,]0 GB\)")
                self.assertEqual(outside.count("miniconda3"), 1)
                self.assertRegex(outside, r"\.amadeus-tools \(2[.,]0 GB\)")
                self.assertIn("Your tools stay in your user folder. To move them into Amadeus's folder and free 3",
                              "\n".join(found[case]))
                self.assertIn("run Update Amadeus.bat and answer Y.", "\n".join(found[case]))
        retained = "\n".join(found["Retained"])
        self.assertRegex(retained, r"Gyan\.FFmpeg_Test \(0[.,]7 GB\)")
        self.assertNotIn("winget uninstall --id Gyan.FFmpeg", retained)
        self.assertNotIn("Windows Settings > Apps", retained)
        self.assertNotIn("download cache", retained)
        model = next(line for line in found["Retained"] if "Older copy of her memory model" in line)
        self.assertIn(" GB at ", model)
        self.assertEqual(found["CachesKept"], 4)
        self.assertTrue(found["Preserved"])
        self.assertTrue(found["FfmpegKept"])

    def test_legacy_proof_reads_both_log_locations_and_survives_a_rerun(self):
        found = self.run_helpers(r"""
$logs = Join-Path $proj 'logs'
New-Item -ItemType Directory -Path $InstallDir, $logs -Force | Out-Null
$custom = Join-Path $Fixture 'Custom Miniconda'
$old = Join-Path $InstallDir 'install_log.txt'
$older = Join-Path $logs 'install_log_2025.txt'
[IO.File]::WriteAllText($old, "12:00:00  Installed Miniconda.`n12:00:01  Using conda: $DefaultCondaDir\Scripts\conda.exe")
[IO.File]::WriteAllText($older, "  Installing Miniconda into $custom ...`n  Using conda: $custom\Scripts\conda.exe`n  Installing Miniconda into $Fixture\Unfinished ...")
$first = Get-LegacyInstallEvidence $proj
[IO.File]::WriteAllText($old, "12:00:00  Installing Miniconda into $($Layout.Conda) ...")
$again = Get-LegacyInstallEvidence $proj
@{ First = $first; Again = $again } | ConvertTo-Json -Compress -Depth 4
""")
        for key in ("First", "Again"):
            self.assertCountEqual(found[key]["CondaRoots"], [
                str(self.tmp / "miniconda3"), str(self.tmp / "Custom Miniconda"),
            ])

    def test_legacy_anaconda_download_proves_only_a_local_log_and_home_prefix(self):
        found = self.run_helpers(r"""
New-Item -ItemType Directory -Path $InstallDir | Out-Null
$old = Join-Path $InstallDir 'install_log_legacy_00112233445566778899aabbccddeeff.txt'
$header = 'Amadeus install (installer v4.13) started 11/29/2026 07:55:00'
$download = '07:55:20  Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)...'
[IO.File]::WriteAllLines($old, @($header, $download, "07:57:00  Using conda: $DefaultCondaDir\Scripts\conda.exe"))
$own = Get-LegacyInstallEvidence $proj
[IO.File]::AppendAllText($old, "07:59:00  Install log also copied to: $Fixture\Other install\Amadeus-Project\logs\install_log.txt`n")
$copied = Get-LegacyInstallEvidence $proj
[IO.File]::WriteAllLines($old, @($header, $download, "07:57:00  Using conda: $Fixture\Other Conda\Scripts\conda.exe"))
$otherPrefix = Get-LegacyInstallEvidence $proj
@{ Own = $own.CondaRoots; Copied = $copied.CondaRoots; OtherPrefix = $otherPrefix.CondaRoots } | ConvertTo-Json -Compress
""")
        self.assertEqual(found["Own"], [str(self.tmp / "miniconda3")])
        self.assertEqual(found["Copied"], [])
        self.assertEqual(found["OtherPrefix"], [])

    def test_half_finished_v30_keeps_checkout_git_across_the_lfs_refresh_then_moves_it(self):
        source = _INSTALLER.read_text(encoding="utf-8-sig")
        run = source.split("$hasCheckout = Test-Path", 1)[1]
        self.assertIn("$migratePreviousInstall = $existingInstall -or $legacyEvidence.PreviousRun", run)
        self.assertIn("$moves += @(Get-EnvMoves $candidates)", run)
        self.assertIn("--legacy-conda-roots $InstallDir $env:USERPROFILE", run)
        self.assertIn("if ($migratePreviousInstall) {\n        $moves += @(Get-ToolMoves $recordedTools)", run)
        self.assertLess(run.index("Assert-InstallSpace @($InstallDir)"), run.index("Initialize-ProjectGit $checkoutPaths"))
        self.assertLess(run.index("Initialize-ProjectGit $checkoutPaths"), run.index("Ensure-Clone $ForkUrl $proj"))
        self.assertLess(run.index("Ensure-Clone $ForkUrl $proj"), run.index("if (Invoke-RuntimeMove $move)"))
        found = self.run_helpers(r"""
$proj = Join-Path $InstallDir 'Amadeus-Project'
$env:AMADEUS_SHARED_TOOLS = ''
$preferOwnDevTools = $false
$ExcludedToolRoots = @($Layout.LegacyTools)
$legacyGit = Join-Path $Layout.LegacyTools 'git\cmd\git.exe'
$legacyNode = Join-Path $Layout.LegacyTools 'node\node.exe'
$GitDir = Join-Path $ToolsDir 'git'; $LfsDir = Join-Path $ToolsDir 'git-lfs'
$newGit = Join-Path $GitDir 'cmd\git.exe'
$newLfs = Join-Path $LfsDir 'git-lfs.exe'
$incomplete = Join-Path $Layout.LegacyTools 'ffmpeg'
$trace = New-Object 'System.Collections.Generic.List[string]'
$InitialPath = "$(Split-Path $legacyGit -Parent)\;$(Split-Path $legacyNode -Parent)"
New-Item -ItemType Directory -Force -Path $InstallDir, (Split-Path $legacyGit), (Split-Path $legacyNode), $incomplete | Out-Null
[IO.File]::WriteAllText($legacyGit, 'old Git')
[IO.File]::WriteAllText($legacyNode, 'old Node')
[IO.File]::WriteAllLines((Join-Path $InstallDir 'install_log.txt'), @(
    'Amadeus install (installer v4.13) started 11/29/2026 07:55:00',
    "07:56:00  Git ready: $(Split-Path (Split-Path $legacyGit))",
    '07:56:10  Installing Miniconda for this user ... (can take a few minutes)',
    '07:57:00  Installed Miniconda.', "07:57:01  Using conda: $DefaultCondaDir\Scripts\conda.exe",
    "07:57:30  Node.js ready: $(Split-Path $legacyNode)"))
$legacyEvidence = Get-LegacyInstallEvidence $proj
$ToolMarkers = [ordered]@{ git = 'git\cmd\git.exe'; node = 'node\node.exe'; ffmpeg = 'ffmpeg\bin\ffmpeg.exe' }
function Test-ToolPart($base, $part) { Test-Path (Join-Path $base $ToolMarkers[$part]) -PathType Leaf }
function Test-VersionCommand($exe, $argument) { Test-Path $exe -PathType Leaf }
function Test-MovedPart($move, $repairMemory) { Test-ToolPart $ToolsDir $move.Part }
function Get-Command($Name, $CommandType, $ErrorAction) {
    foreach ($dir in ($env:Path -split ';')) {
        if (-not $dir) { continue }
        $candidate = Join-Path $dir ($Name + '.exe')
        if ($candidate -in @($legacyGit, $newGit, $legacyNode, (Join-Path $ToolsDir 'node\node.exe')) -and
            (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return [pscustomobject]@{ Source = $candidate }
        }
    }
}
function Resolve-Exe($name) { if (Get-Command $name) { return 'Invoke-FixtureGit' }; return $name }
function Invoke-FixtureGit {
    $here = if ((Get-Command git).Source -eq $legacyGit) { 'legacy' } else { 'runtime' }
    $lfsReady = (Test-Path -LiteralPath $newLfs) -and ($env:Path -split ';' -contains $LfsDir)
    $trace.Add("$here/$($args -join ' ')/$lfsReady")
    $global:LASTEXITCODE = if ($lfsReady) { 0 } else { 1 }
}
function Install-PortableZip($label, $url, $bytes, $sha, $inner, $destination) {
    if ($destination -ne $LfsDir) { throw "Unexpected download: $label" }
    $trace.Add('unpack LFS')
    New-Item -ItemType Directory -Force -Path $destination | Out-Null
    [IO.File]::WriteAllText($newLfs, 'LFS')
}
function Invoke-Tool($label, $exe, $arguments) { & $exe @arguments }
function Die($reason) { throw $reason }
Refresh-Path
$isolated = -not (Get-Command git) -and -not (Get-Command node)
if (-not $legacyEvidence.PreviousRun -or (Test-Path $proj)) { throw 'Expected a pre-clone install' }
$moves = @(Get-ToolMoves $null)
Initialize-ProjectGit @(Get-CheckoutToolPaths $moves)
$trace.Add('checkout complete')
foreach ($move in $moves) { if (-not (Invoke-RuntimeMove $move)) { throw "Move failed: $($move.Part)" } }
Refresh-Path
& (Resolve-Exe 'git') lfs version
$links = @(Get-RuntimeLinkRecords)
$node = (Get-Command node).Source
foreach ($link in $links) { [IO.Directory]::Delete($link.From, $false) }
@{ Trace = @($trace.ToArray()); Isolated = $isolated; Node = $node; Parts = @($moves.Part); Links = $links.Count;
   IncompleteKept = (Test-Path $incomplete) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found["Trace"], ["legacy/lfs version/False", "unpack LFS", "legacy/lfs version/True",
                                          "checkout complete", "runtime/lfs version/True"])
        self.assertTrue(found["Isolated"] and found["IncompleteKept"])
        self.assertCountEqual(found["Parts"], ["git", "node"])
        self.assertEqual(found["Links"], 2)
        self.assertEqual(Path(found["Node"]), self.tmp / "Chosen folder/runtime/tools/node/node.exe")

    def test_same_named_envs_follow_the_date_plan_even_without_a_runtime_record(self):
        found = self.run_helpers(r"""
$userConda = Join-Path $Fixture 'Anaconda'
$recent = Join-Path $userConda "envs\$EnvApp"
$predating = Join-Path (Join-Path $Fixture 'User Conda') "envs\$EnvApp"
$otherCopy = Join-Path $Fixture "Another install\runtime\envs\$EnvApp"
$secondRecent = Join-Path $LegacyCondaDir "envs\$EnvApp"
foreach ($path in @($recent, $predating, $otherCopy, $secondRecent)) {
    New-Item -ItemType Directory -Force -Path (Join-Path $path 'conda-meta') | Out-Null
    [IO.File]::WriteAllText((Join-Path $path 'python.exe'), 'python')
}
$legacyEnvPaths = @($recent, $otherCopy)
$unrecorded = Find-LegacyEnvPath $EnvApp $null
$oldRecord = Find-LegacyEnvPath $EnvApp $predating
$otherRecord = Find-LegacyEnvPath $EnvApp $otherCopy
$legacyEnvPaths += $secondRecent
$ambiguous = Find-LegacyEnvPath $EnvApp $predating
$recorded = Find-LegacyEnvPath $EnvApp $secondRecent
@{ Unrecorded = $unrecorded; OldRecord = $oldRecord; OtherRecord = $otherRecord;
   Ambiguous = $ambiguous; Recorded = $recorded } | ConvertTo-Json -Compress
""")
        recent = str(self.tmp / "Anaconda" / "envs" / "amadeus-test")
        self.assertEqual(found, {
            "Unrecorded": recent, "OldRecord": recent, "OtherRecord": recent, "Ambiguous": None,
            "Recorded": str(self.tmp / ".amadeus-tools" / "miniconda3" / "envs" / "amadeus-test"),
        })

    def test_memory_venv_uses_the_launcher_record_with_legacy_fallback(self):
        found = self.run_helpers(r"""
$runtimeVenv = Join-Path $Layout.Envs "$EnvCm-venv"
$record = Join-Path $proj '.runtime\cm_venv.txt'
$legacyScripts = Join-Path $memoryPaths[0] 'Scripts'
New-Item -ItemType Directory -Force -Path $legacyScripts, (Split-Path $record -Parent) | Out-Null
[IO.File]::WriteAllText((Join-Path $legacyScripts 'python.exe'), '')
[IO.File]::WriteAllText($memoryPaths[1], '')
$legacy = @(Get-ActiveMemoryVenvPaths $proj)
[IO.File]::WriteAllText($record, $runtimeVenv)
$stale = @(Get-ActiveMemoryVenvPaths $proj)
$runtimeScripts = Join-Path $runtimeVenv 'Scripts'
New-Item -ItemType Directory -Force -Path $runtimeScripts | Out-Null
[IO.File]::WriteAllText((Join-Path $runtimeScripts 'python.exe'), '')
@{ Legacy = $legacy; Stale = $stale; Runtime = @(Get-ActiveMemoryVenvPaths $proj) } | ConvertTo-Json -Compress
""")
        project = self.tmp / "Amadeus-Project"
        legacy = [str(project / "memory_sidecar" / "venv"), str(project / "memory_sidecar" / ".venv_installed")]
        self.assertEqual(found["Legacy"], legacy)
        self.assertEqual(found["Stale"], legacy)
        self.assertEqual(found["Runtime"], [
            str(self.tmp / "Chosen folder" / "runtime" / "envs" / "amadeus-cm-test-venv"),
            str(project / ".runtime" / "cm_venv.txt"),
        ])

    def test_external_env_move_leaves_a_junction_and_second_run_is_a_noop(self):
        found = self.run_helpers(r"""
$old = Join-Path $DefaultCondaDir "envs\$EnvVoice"
New-Item -ItemType Directory -Force -Path (Join-Path $old 'conda-meta') | Out-Null
[IO.File]::WriteAllText((Join-Path $old 'python.exe'), '')
[IO.File]::WriteAllText((Join-Path $old 'conda-meta\history'), '')
Save-RuntimePaths $proj $null $null (Join-Path $old 'python.exe') $null $null $null ''
function Test-EnvWorks($path) { return (Test-Path -LiteralPath (Join-Path $path 'python.exe')) }
function Test-MovedPart($move, $repairMemory) { return $true }
$before = @(Get-EnvSelector $EnvVoice)
$legacyEnvPaths = @($old)
$moves = @(Get-EnvMoves @())
New-Item -ItemType Directory -Force -Path $Layout.Runtime | Out-Null
$ok = Invoke-RuntimeMove $moves[0]
$again = @(Get-EnvMoves @())
$new = $moves[0].To
$recordedJunction = Test-RecordedRuntimeLink $old $new
$savedSuffix = '-test'
$discovered = Find-LegacyEnvPath $EnvVoice $old
$oldPythonWorks = Test-Path -LiteralPath (Join-Path $old 'python.exe')
$linkType = (Get-Item -LiteralPath $old -Force).LinkType
$recursiveRefused = $false
try { Remove-MoveDirectory $old } catch { $recursiveRefused = $true }
[IO.Directory]::Delete($old, $false)
@{ Prefix = $before; Mode = $moves[0].Mode; Ok = $ok; LinkType = $linkType;
   Recorded = $recordedJunction; OldPythonWorks = $oldPythonWorks; Rediscovered = $discovered;
   RecursiveRefused = $recursiveRefused; OldGone = (-not (Test-Path -LiteralPath $old));
   TargetKept = (Test-Path -LiteralPath (Join-Path $new 'python.exe'));
   Python = (Env-Python $EnvVoice); Again = $again.Count; Journal = (Test-Path -LiteralPath $MoveJournal) } |
    ConvertTo-Json -Compress
""")
        new = self.tmp / "Chosen folder" / "runtime" / "envs" / "GPTSoVits-test"
        self.assertEqual(found["Prefix"], ["-p", str(new)])
        self.assertEqual(found["Mode"], "rename")
        self.assertTrue(found["Ok"])
        self.assertEqual(found["LinkType"], "Junction")
        self.assertTrue(found["Recorded"])
        self.assertTrue(found["OldPythonWorks"])
        self.assertIsNone(found["Rediscovered"])
        self.assertTrue(found["RecursiveRefused"])
        self.assertTrue(found["OldGone"])
        self.assertTrue(found["TargetKept"])
        self.assertEqual(Path(found["Python"]), new / "python.exe")
        self.assertEqual(found["Again"], 0)
        self.assertFalse(found["Journal"])

    def test_project_update_preflight_keeps_old_runtime_when_code_is_skipped(self):
        source = _INSTALLER.read_text(encoding="utf-8").split("\nif ($HardwareCheckOnly) {", 1)[1]
        gate = source.index("if (-not (Test-ProjectUpdateBeforeMigration $proj $updateRevision -AllowRepair))")
        self.assertLess(gate, source.index("\n    Repair-MoveJournal"))
        self.assertLess(gate, source.index("\n    $moves = @()"))
        self.assertLess(gate, source.index("\n    Save-RuntimePaths $proj $amPy"))
        committed = source.index("Invoke-InstallState @('commit', $InstallDir)")
        self.assertLess(source.index("if (-not (Test-CleanupStartup))"), committed)
        self.assertLess(committed, source.index("\n    Invoke-OutsideCleanup\n"))
        self.assertLess(committed, source.index("\n    $llmReady = Install-LocalLlm"))
        checkout = source.index('Step 3 "Downloading the Amadeus project"')
        self.assertLess(source.index("Get-InstallSpace $proj"), checkout)
        self.assertLess(source.index("Assert-InstallSpace @($InstallDir) $space"), checkout)
        self.assertLess(checkout, source.index("if (Invoke-RuntimeMove $move)"))
        self.assertLess(source.index("exit 1", checkout), source.index("if (Invoke-RuntimeMove $move)"))
        self.assertIn("$decision = Get-ProjectUpdateDecision $proj $revision", source)
        for scenario in ("other-branch", "dirty", "diverged", "main", "launcher", "legacy", "pinned"):
            with self.subTest(scenario=scenario):
                found = self.run_helpers(f"$scenario = '{scenario}'\n" + r"""
$EnvApp = "amadeus-$scenario"
$EnvNames.app = $EnvApp
$proj = Join-Path $InstallDir ('Project-' + $scenario)
$old = Join-Path $InstallDir "legacy-envs\$EnvApp"
$new = Join-Path $Layout.Envs $EnvApp
$oldPython = Join-Path $old 'python.exe'
$newPython = Join-Path $new 'python.exe'
New-Item -ItemType Directory -Force -Path (Join-Path $proj '.git'), $old, $Layout.Runtime | Out-Null
[IO.File]::WriteAllText($oldPython, 'legacy python')
Save-RuntimePaths $proj $oldPython $null $null $null $null $null ''
$Branch = if ($scenario -eq 'launcher') { 'release/test' } else { 'main' }
$LegacyBranch = 'feature/character-memory-spike'
$FromLauncher = $scenario -eq 'launcher'
$script:notes = @()
function Step($n, $title) { }
function Log($message, $color) { $script:notes += $message }
function Copy-InstallLogToProject($project) { }
function Resolve-Exe($name) { 'Invoke-FakeGit' }
function Invoke-FakeGit {
    $global:LASTEXITCODE = 0
    switch ($args[2]) {
        'rev-parse' {
            if ($scenario -eq 'other-branch') { 'release/old' }
            elseif ($scenario -eq 'legacy') { $LegacyBranch }
            elseif ($scenario -eq 'pinned') { 'HEAD' }
            else { 'main' }
        }
        'describe' { 'v3.3.0' }
        'status' { if ($scenario -eq 'dirty') { ' M backend/main.py' } else { ' M backend/data/personality.txt' } }
        'merge-base' { if ($args[3] -eq '--is-ancestor' -and $scenario -eq 'diverged') { $global:LASTEXITCODE = 1 } }
        'log' { if ($scenario -eq 'diverged') { 'Someone Else' } }
        default { throw 'Unexpected Git command' }
    }
}
function Test-MovedPart($move, $repairMemory) { return $true }
$target = if ($FromLauncher) { 'FETCH_HEAD' } else { 'fork/main' }
$allowed = Test-ProjectUpdateBeforeMigration $proj $target
$migrated = $false
if ($allowed) {
    $migrated = Invoke-RuntimeMove (New-RuntimeMove 'app' $old $new)
}
$record = Read-RuntimePath $proj 'app_python.txt'
$expectedPython = if ($allowed) { $newPython } else { $oldPython }
@{ Allowed = $allowed; Moved = $migrated; OldExists = (Test-Path -LiteralPath $old);
   NewExists = (Test-Path -LiteralPath $newPython -PathType Leaf);
   RecordMatches = ($record -eq $expectedPython); Notes = $notes } | ConvertTo-Json -Compress
""")
                allowed = scenario in ("main", "launcher", "legacy", "pinned")
                self.assertEqual(found["Allowed"], allowed)
                self.assertEqual(found["Moved"], allowed, found["Notes"])
                self.assertEqual(found["OldExists"], not allowed)
                self.assertEqual(found["NewExists"], allowed)
                self.assertTrue(found["RecordMatches"])
                self.assertEqual(any("program files stay" in line for line in found["Notes"]), not allowed)

    def test_failed_app_and_voice_smoke_restore_the_original_env(self):
        found = self.run_helpers(r"""
function Test-AppSmoke($python, $proj, $prefix) {
    $script:appStarted = Test-Path -LiteralPath $python
    return $false
}
function Test-VoiceSmoke($python, $build, $prefix) {
    $script:voiceStarted = (Test-Path -LiteralPath $python) -and $build -eq 'cuda'
    return $false
}
$voiceBuild = 'cuda'
$oldApp = Join-Path $Fixture "old\$EnvApp"
$oldVoice = Join-Path $Fixture "old\$EnvVoice"
$newApp = Join-Path $Layout.Envs $EnvApp
$newVoice = Join-Path $Layout.Envs $EnvVoice
New-Item -ItemType Directory -Force -Path $oldApp, $oldVoice, $Layout.Runtime | Out-Null
[IO.File]::WriteAllText((Join-Path $oldApp 'python.exe'), 'app fixture')
[IO.File]::WriteAllText((Join-Path $oldVoice 'python.exe'), 'voice fixture')
$app = Invoke-RuntimeMove (New-RuntimeMove 'app' $oldApp $newApp)
$voice = Invoke-RuntimeMove (New-RuntimeMove 'voice' $oldVoice $newVoice)
@{ App = $app; Voice = $voice; AppStarted = $appStarted; VoiceStarted = $voiceStarted;
   AppRestored = (Test-Path -LiteralPath (Join-Path $oldApp 'python.exe'));
   VoiceRestored = (Test-Path -LiteralPath (Join-Path $oldVoice 'python.exe'));
   Links = @(Get-RuntimeLinkRecords).Count;
   Targets = @(Get-ChildItem -LiteralPath $Layout.Envs).Count;
   Journal = (Test-Path -LiteralPath $MoveJournal) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found, {
            "App": False, "Voice": False, "AppStarted": True, "VoiceStarted": True,
            "AppRestored": True, "VoiceRestored": True, "Targets": 0, "Journal": False, "Links": 0,
        })

    def test_update_uses_the_fetched_commit_even_if_merge_reports_success(self):
        source = _INSTALLER.read_text(encoding="utf-8")
        start = source.index('    if ($existingInstall -or (Test-Complete')
        end = source.index('    } else {\n        Ensure-Clone $ForkUrl', start)
        checkout = source[start:end] + "    }\n"
        start_file = _INSTALLER.parents[1] / "start_windows.bat"
        self.assertIn("Trying to start Amadeus from this folder.", start_file.read_text(encoding="utf-8"))
        for scenario in ("matching", "mismatch", "unreadable", "checkout-failed"):
            with self.subTest(scenario=scenario):
                fixture = f"$scenario = '{scenario}'\n" + r"""
$existingInstall = $true
$updateTarget = 'fork/main'
$updateRevision = 'a' * 40
New-Item -ItemType Directory -Force -Path (Join-Path $proj '.git') | Out-Null
$old = Join-Path $Fixture 'old tools'
New-Item -ItemType Directory -Force -Path $old | Out-Null
$script:notes = @()
$script:copiedLog = $false
function Log($message, $color) { $script:notes += $message }
function Copy-InstallLogToProject($project) { $script:copiedLog = $true }
function Show-Result {
    $result = @{ Notes = $notes; OldTools = (Test-Path -LiteralPath $old);
        MergeTarget = $script:mergeTarget; CopiedLog = $script:copiedLog }
    [Console]::WriteLine(($result | ConvertTo-Json -Compress))
}
function Resolve-Exe($name) { 'git' }
function Get-ProjectUpdateDecision { @{ Action = 'fast-forward' } }
function Move-ToRewrittenHistory { return $false }
function Test-DownloadFailure($text) { return $false }
$DownloadFailedText = 'download failed'
function git {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'lfs') {
        if (($args -join ' ') -ne 'lfs install --local') { throw 'Unexpected Git LFS command.' }
        return
    }
    if ($args[0] -eq 'merge') {
        $script:mergeTarget = $args[2]
        if ($scenario -eq 'checkout-failed') { $global:LASTEXITCODE = 1 }
        return
    }
    if ($scenario -eq 'unreadable') { $global:LASTEXITCODE = 1; return }
    if ($scenario -eq 'mismatch') { return ('b' * 40) }
    return $updateRevision
}
"""
                ok = scenario == "matching"
                body = fixture + "try {\n" + checkout + "} finally { Show-Result }\n"
                found = self.run_helpers(body, expected_code=0 if ok else 1)
                output = "\n".join(found["Notes"])
                self.assertEqual(found["MergeTarget"], "a" * 40)
                self.assertTrue(found["OldTools"])
                self.assertEqual(found["CopiedLog"], not ok)
                self.assertEqual("Updated to the latest version." in output, ok)
                self.assertEqual("The update did not apply" in output, not ok)

    def check_legacy_tools(self, switch, shared):
        found = self.run_helpers("$scenario = '" + switch + "'\n" + r"""
$env:AMADEUS_SHARED_TOOLS = ''
$ToolMarkers = [ordered]@{ node = 'node.exe' }
function Test-ToolPart($base, $part) {
    return (Test-Path -LiteralPath (Join-Path $base "$part\node.exe"))
}
function Test-MovedPart($move, $repairMemory) { return $true }
function Get-CondaVersion($exe) {
    if (Test-Path -LiteralPath $exe) { return '25.1' }
}
$source = Join-Path $Layout.LegacyTools 'node'
$condaScripts = Join-Path $LegacyCondaDir 'Scripts'
New-Item -ItemType Directory -Force -Path $Layout.Runtime, $source, $condaScripts | Out-Null
[IO.File]::WriteAllText((Join-Path $source 'node.exe'), 'original')
[IO.File]::WriteAllText((Join-Path $condaScripts 'conda.exe'), '')
if ($scenario -eq 'marker') { New-Item -ItemType File -Path (Join-Path $Layout.LegacyTools '.shared') | Out-Null }
if ($scenario -eq 'env') { $env:AMADEUS_SHARED_TOOLS = '1' }
$move = Get-ToolMoves $null
$space = Get-MoveSpace $move
$ok = Invoke-RuntimeMove $move
$legacyEvidence.CondaRoots = @($LegacyCondaDir)
$condaMove = Get-CondaMove
@{ Mode = $move.Mode; Ok = $ok; Old = (Test-Path -LiteralPath $source);
   Linked = (Test-RecordedRuntimeLink $source $move.To);
   New = [IO.File]::ReadAllText((Join-Path $move.To 'node.exe'));
   OldContent = if (Test-Path -LiteralPath $source) {
       [IO.File]::ReadAllText((Join-Path $source 'node.exe'))
   } else { $null };
   CopyBytes = if ($space) { $space.Gb * 1GB } else { 0 };
   CondaMove = [bool]$condaMove; CondaExists = (Test-Path -LiteralPath $LegacyCondaDir);
   Again = @(Get-ToolMoves $null).Count; Journal = (Test-Path -LiteralPath $MoveJournal) } |
    ConvertTo-Json -Compress
""")
        self.assertTrue(found["Ok"])
        self.assertEqual(found["Mode"], "shared" if shared else "rename")
        self.assertTrue(found["Old"])
        self.assertEqual(found["Linked"], not shared)
        self.assertEqual(found["OldContent"], "original")
        self.assertEqual(found["New"], "original")
        self.assertEqual(found["CopyBytes"], len("original") if shared else 0)
        self.assertEqual(found["CondaMove"], not shared)
        self.assertTrue(found["CondaExists"])
        self.assertEqual(found["Again"], 0)
        self.assertFalse(found["Journal"])

    def test_old_shared_marker_no_longer_changes_the_move(self):
        # The developer switch is gone (MH 2026-12-01): the Y/N question decides, for every copy alike.
        self.check_legacy_tools("marker", shared=False)

    def test_old_shared_env_var_no_longer_changes_the_move(self):
        self.check_legacy_tools("env", shared=False)

    def test_without_shared_switch_legacy_tools_are_moved(self):
        self.check_legacy_tools("none", shared=False)

    def test_dated_legacy_tool_is_not_a_move_source(self):
        found = self.run_helpers(r"""
$source = Join-Path $Layout.LegacyTools 'node'
New-Item -ItemType Directory -Force -Path $source | Out-Null
function Test-ToolPart($root, $part) { return $root -eq $Layout.LegacyTools -and $part -eq 'node' }
$ToolMarkers = [ordered]@{ node = 'node.exe' }
$legacyProtectedTools = @($source)
@{ Moves = @(Get-ToolMoves $null).Count; Exists = [IO.Directory]::Exists($source) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found, {"Moves": 0, "Exists": True})

    def test_legacy_tool_and_conda_junctions_keep_old_paths_and_are_skipped_by_another_install(self):
        found = self.run_helpers(r"""
$env:AMADEUS_SHARED_TOOLS = ''
$ToolMarkers = [ordered]@{ node = 'fixture'; git = 'fixture'; 'git-lfs' = 'fixture'; ffmpeg = 'fixture'; speech = 'fixture' }
function Test-ToolPart($base, $part) { Test-Path -LiteralPath (Join-Path $base "$part\fixture") }
function Test-MovedPart($move, $repairMemory) { return ($move.Part -ne 'git' -or $gitReady) }
function Get-CondaVersion($exe) { if (Test-Path -LiteralPath $exe) { return '25.1' } }
foreach ($part in $ToolMarkers.Keys) {
    $folder = Join-Path $Layout.LegacyTools $part
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    [IO.File]::WriteAllText((Join-Path $folder 'fixture'), $part)
}
$npmPath = Join-Path $Layout.LegacyTools 'node\npm.cmd'
[IO.File]::WriteAllText($npmPath, 'npm')
$condaScripts = Join-Path $LegacyCondaDir 'Scripts'
New-Item -ItemType Directory -Force -Path $Layout.Runtime, $condaScripts | Out-Null
[IO.File]::WriteAllText((Join-Path $condaScripts 'conda.exe'), 'conda')
$moves = @(Get-ToolMoves $null)
$gitMove = $moves | Where-Object Part -eq 'git'
$gitReady = $false
$failed = -not (Invoke-RuntimeMove $gitMove) -and -not (Test-RecordedRuntimeLink $gitMove.From $gitMove.To) -and
    (Test-Path -LiteralPath (Join-Path $gitMove.From 'fixture'))
$gitReady = $true
foreach ($move in $moves) {
    if ($move.Part -eq 'node') { $move.Mode = 'copy' }
    if (-not (Invoke-RuntimeMove $move)) { throw "Could not move $($move.Part)" }
}
$legacyEvidence.CondaRoots = @($LegacyCondaDir)
$condaMove = Get-CondaMove
if (-not $condaMove -or -not (Invoke-RuntimeMove $condaMove)) { throw 'Could not move legacy Conda' }
$links = @(Get-RuntimeLinkRecords)
$verified = @($links | Where-Object { Test-RecordedRuntimeLink $_.From $_.To }).Count
$oldNpm = [IO.File]::ReadAllText($npmPath)
$oldConda = [IO.File]::ReadAllText((Join-Path $condaScripts 'conda.exe'))
$owned = Test-UnsharedLegacyEnv $LegacyCondaDir
$secondDir = Join-Path $Fixture 'Second install'
$InstallDir = $secondDir
$Layout = Get-InstallLayout $secondDir $Fixture
$proj = Join-Path $secondDir 'Amadeus-Project'
$ToolsDir = $Layout.Tools
$replanned = @(Get-ToolMoves $null).Count
$condaReplanned = [bool](Get-CondaMove)
foreach ($link in $links) { [IO.Directory]::Delete($link.From, $false) }
@{ FailureRestored = $failed; Recorded = $verified; OldNpm = $oldNpm; OldConda = $oldConda;
   CondaOwned = $owned; ToolsReplanned = $replanned; CondaReplanned = $condaReplanned;
   TargetsKept = @($links | Where-Object { Test-Path -LiteralPath $_.To }).Count } | ConvertTo-Json -Compress
""")
        self.assertEqual(found, {
            "FailureRestored": True, "Recorded": 6, "OldNpm": "npm", "OldConda": "conda",
            "CondaOwned": False, "ToolsReplanned": 0, "CondaReplanned": False, "TargetsKept": 6,
        })

    def test_conda_base_with_foreign_env_is_kept(self):
        found = self.run_helpers(r"""
$env:AMADEUS_SHARED_TOOLS = ''
function Get-CondaVersion($exe) {}
$condaScripts = Join-Path $LegacyCondaDir 'Scripts'
$foreignEnv = Join-Path $LegacyCondaDir 'envs\GPTSoVits-other'
New-Item -ItemType Directory -Force -Path $condaScripts | Out-Null
[IO.File]::WriteAllText((Join-Path $condaScripts 'conda.exe'), '')
$predating = [bool](Get-CondaMove)
$legacyEvidence.CondaRoots = @($LegacyCondaDir)
$empty = Get-CondaMove
New-Item -ItemType Directory -Force -Path $foreignEnv | Out-Null
$foreign = Get-CondaMove
@{ Empty = $empty.From; Predating = $predating; Foreign = [bool]$foreign;
   EnvExists = (Test-Path -LiteralPath $foreignEnv) } | ConvertTo-Json -Compress
""")
        self.assertEqual(Path(found["Empty"]), self.tmp / ".amadeus-tools" / "miniconda3")
        self.assertFalse(found["Predating"])
        self.assertFalse(found["Foreign"])
        self.assertTrue(found["EnvExists"])

    def test_user_profile_conda_is_preserved_even_when_the_log_names_it(self):
        found = self.run_helpers(r"""
$env:AMADEUS_SHARED_TOOLS = ''
function Get-CondaVersion($exe) {}
$legacyEvidence.CondaRoots = @($DefaultCondaDir)
$conda = Join-Path $DefaultCondaDir 'Scripts\conda.exe'
$probe = Join-Path $DefaultCondaDir 'envs\.conda_envs_dir_test'
New-Item -ItemType Directory -Force -Path (Split-Path $conda), (Split-Path $probe) | Out-Null
[IO.File]::WriteAllText($conda, 'conda')
[IO.File]::WriteAllText($probe, '')
$move = Get-CondaMove
function Get-CondaCandidates { $conda; Join-Path $Layout.Conda 'Scripts\conda.exe' }
$preferOwnConda = $true
@{ Empty = (Test-CondaEnvsEmpty $DefaultCondaDir); Move = [bool]$move;
   Preserved = [IO.File]::ReadAllText($conda); Candidates = @(Get-InstallCondaCandidates) } |
    ConvertTo-Json -Compress
""")
        self.assertEqual(found, {
            "Empty": True, "Move": False, "Preserved": "conda",
            "Candidates": [str(self.tmp / "Chosen folder" / "runtime" / "miniconda3" / "Scripts" / "conda.exe")],
        })

    def test_create_and_pip_fallback_use_the_prefix(self):
        found = self.run_helpers(r"""
$conda = 'fake-conda'
function Invoke-Tool($label, $exe, $arguments, $log) {
    $script:calls += ,@($arguments)
    $global:LASTEXITCODE = 0
}
$script:calls = @()
$null = Invoke-CondaCreate 'amadeus-test' '3.10'
Invoke-PipInEnv 'amadeus-test' @('install', 'Flask')
@{ Calls = $script:calls } | ConvertTo-Json -Compress
""")
        prefix = str(self.tmp / "Chosen folder" / "runtime" / "envs" / "amadeus-test")
        self.assertEqual(found["Calls"], [
            ["create", "-p", prefix, "python=3.10", "-y"],
            ["run", "-p", prefix, "pip", "install", "--progress-bar", "raw", "Flask"],
        ])

    def test_space_combines_drives_adds_headroom_and_skips_working_pytorch(self):
        found = self.run_helpers(r"""
$fresh = @(Get-VoiceSpace 'C:\envs\GPTSoVits' 'D:\Amadeus\downloads\cache' 'cuda' $false $false $InstallGb)
$ready = @(Get-VoiceSpace 'C:\envs\GPTSoVits' 'D:\Amadeus\downloads\cache' 'cuda' $true $true $InstallGb)
$cpu = @(Get-VoiceSpace 'D:\Amadeus\runtime\envs' 'D:\Amadeus\downloads\cache' 'cpu' $false $false $InstallGb)
@{ Split = @(Measure-InstallSpace @('D:\Amadeus', 'C:\Users\Jo') $fresh $InstallGb.Headroom);
   Combined = @(Measure-InstallSpace @('D:\Amadeus', 'd:\Home') $cpu $InstallGb.Headroom);
   Ready = @(Measure-InstallSpace @('D:\Amadeus', 'C:\Users\Jo') $ready $InstallGb.Headroom) } |
   ConvertTo-Json -Compress
""")
        self.assertEqual([row["Drive"] for row in found["Split"]], ["D:", "C:"])
        self.assertAlmostEqual(found["Split"][0]["Gb"], 2.86)
        self.assertAlmostEqual(found["Split"][1]["Gb"], 6.6)
        self.assertEqual(len(found["Combined"]), 1)
        self.assertAlmostEqual(found["Combined"][0]["Gb"], 2.09)
        self.assertEqual([row["Gb"] for row in found["Ready"]], [0, 0])

    def test_space_message_for_a_drive_with_no_extra_space_needed(self):
        found = self.run_helpers(r"""
function Log($message, $color) { $message }
function Get-FreeDiskGb($path) { return 55.3 }
$empty = @(Assert-InstallSpace @('E:\Amadeus') @())
$mixed = @(Assert-InstallSpace @('E:\Amadeus') @(Get-SpaceItem 'C:\model' 1))
@{ Empty = $empty; Mixed = $mixed } | ConvertTo-Json -Compress
""")
        self.assertEqual(len(found["Empty"]), 1)
        self.assertRegex(found["Empty"][0], r"No extra space needed on E: \(free: 55[.,]3 GB\)\.")
        self.assertEqual(found["Mixed"][0], found["Empty"][0])
        self.assertRegex(found["Mixed"][1], r"Amadeus needs about 1[.,]1 GB on C: \(free: 55[.,]3 GB\)\.")

    def test_runtime_records_utf8_with_no_bom_or_newline(self):
        found = self.run_helpers(r"""
$root = Join-Path $Fixture 'José'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$conda = Join-Path $root 'conda.exe'
$app = Join-Path $root 'app.exe'
$voice = Join-Path $root 'voice.exe'
$cm = Join-Path $root 'memory.exe'
foreach ($p in @($conda, $app, $voice, $cm)) { [IO.File]::WriteAllText($p, '') }
$tools = Join-Path $root 'tools'
$hf = Join-Path $root 'huggingface'
Save-RuntimePaths $Fixture $app $conda $voice $cm $tools $hf 'v3.3.1'
@{ Ok = $true } | ConvertTo-Json -Compress
""")
        self.assertTrue(found["Ok"])
        runtime = self.tmp / ".runtime"
        root = self.tmp / "Jos\u00e9"
        for name, path in {
            "conda_exe": root / "conda.exe",
            "voice_python": root / "voice.exe",
            "cm_python": root / "memory.exe",
            "tools_dir": root / "tools",
            "hf_home": root / "huggingface",
            "version": "v3.3.1",
        }.items():
            with self.subTest(record=name):
                self.assertEqual((runtime / f"{name}.txt").read_bytes(), str(path).encode("utf-8"))

    def test_failed_memory_move_restores_source_and_venv_config(self):
        found = self.run_helpers(r"""
$old = Join-Path $Fixture "old\$EnvCm"
$new = Join-Path $Layout.Envs $EnvCm
$cfg = Join-Path $memoryPaths[0] 'pyvenv.cfg'
New-Item -ItemType Directory -Force -Path $Layout.Runtime, $old, $memoryPaths[0] | Out-Null
[IO.File]::WriteAllText($cfg, "home = $old`nexecutable = $old\python.exe`n")
[IO.File]::WriteAllText((Join-Path $old 'python.exe'), 'original')
function Test-MemorySmoke($venv, $base) {
    $script:sawRepair = $venv -eq $memoryPaths[0] -and $base -eq $new -and
        [IO.File]::ReadAllText($cfg).Contains("home = $new")
    return $false
}
$ok = Invoke-RuntimeMove (New-RuntimeMove 'cm' $old $new)
@{ Ok = $ok; SawRepair = $sawRepair; Old = [IO.File]::ReadAllText((Join-Path $old 'python.exe'));
   Home = (Get-MemoryVenvHome $memoryPaths[0]); Destination = (Test-Path -LiteralPath $new);
   Journal = (Test-Path -LiteralPath $MoveJournal) } | ConvertTo-Json -Compress
""")
        self.assertFalse(found["Ok"])
        self.assertTrue(found["SawRepair"])
        self.assertEqual(found["Old"], "original")
        self.assertEqual(Path(found["Home"]), self.tmp / "old" / "amadeus-cm-test")
        self.assertFalse(found["Destination"])
        self.assertFalse(found["Journal"])

    def test_interrupted_rename_is_undone_and_verified_copy_is_finished(self):
        found = self.run_helpers(r"""
$old = Join-Path $Fixture "legacy\$EnvVoice"
$new = Join-Path $Layout.Envs $EnvVoice
New-Item -ItemType Directory -Force -Path $Layout.Envs, $old | Out-Null
[IO.File]::WriteAllText((Join-Path $old 'python.exe'), 'original')
$move = New-RuntimeMove 'voice' $old $new
Save-MoveJournal $move 'moving'
[IO.Directory]::Move($old, $new)
Repair-MoveJournal
$rolledBack = (Test-Path -LiteralPath $old) -and -not (Test-Path -LiteralPath $new)
$move = New-RuntimeMove 'voice' $old $new 'copy'
$gb = (Get-MoveSpace $move).Gb
$stage = $new + '.amadeus-moving'
Copy-VerifiedTree $stage @(Get-TreeManifest $old)
[IO.Directory]::Move($stage, $new)
$move | Add-Member -NotePropertyName Validated -NotePropertyValue $true
Save-MoveJournal $move 'committed'
Repair-MoveJournal
# Replay a commit interrupted after writing the link. The alias must stay in place.
Save-MoveJournal $move 'committed'
Repair-MoveJournal
@{ RolledBack = $rolledBack; CopyBytes = ($gb * 1GB); Old = (Test-RecordedRuntimeLink $old $new);
   Retired = (Test-Path -LiteralPath ($old + '.amadeus-moved'));
   New = [IO.File]::ReadAllText((Join-Path $new 'python.exe'));
   Journal = (Test-Path -LiteralPath $MoveJournal) } | ConvertTo-Json -Compress
""")
        self.assertTrue(found["RolledBack"])
        self.assertEqual(found["CopyBytes"], len("original"))
        self.assertTrue(found["Old"])
        self.assertFalse(found["Retired"])
        self.assertEqual(found["New"], "original")
        self.assertFalse(found["Journal"])

    def test_link_creation_failure_restores_the_original_environment(self):
        found = self.run_helpers(r"""
$old = Join-Path $DefaultCondaDir "envs\$EnvApp"
$new = Join-Path $Layout.Envs $EnvApp
New-Item -ItemType Directory -Force -Path $old, $Layout.Runtime | Out-Null
[IO.File]::WriteAllText((Join-Path $old 'python.exe'), 'original')
function Test-MovedPart { return $true }
function Set-RuntimeLink { throw 'junctions unavailable' }
$failed = $false
try { Invoke-RuntimeMove (New-RuntimeMove 'app' $old $new 'copy') | Out-Null }
catch { $failed = $_.Exception.Message -eq 'junctions unavailable' }
@{ Failed = $failed; Old = [IO.File]::ReadAllText((Join-Path $old 'python.exe'));
   Junction = (Test-RecordedRuntimeLink $old $new); Target = (Test-Path -LiteralPath $new);
   Journal = (Test-Path -LiteralPath $MoveJournal) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found, {
            "Failed": True, "Old": "original", "Junction": False, "Target": False, "Journal": False,
        })

    def test_moving_voice_repairs_pth_and_embedded_launcher_shebang(self):
        found = self.run_helpers(r"""
$old = Join-Path $Fixture "old\$EnvVoice"
$new = Join-Path $Layout.Envs $EnvVoice
New-Item -ItemType Directory -Force -Path $Layout.Runtime, (Join-Path $old 'Scripts'), (Join-Path $old 'Lib\site-packages') | Out-Null
$pth = 'Lib\site-packages\editable.pth'
$entry = 'Scripts\torchrun.exe'
[IO.File]::WriteAllText((Join-Path $old $pth), "$old\src")
[IO.File]::WriteAllText((Join-Path $old $entry), ("MZ#!$old\python.exe`nPK" + [char]3 + [char]4))
function Test-MovedPart($move, $repairMemory) { return $true }
$ok = Invoke-RuntimeMove (New-RuntimeMove 'voice' $old $new)
@{ Ok = $ok; New = $new; ModulePath = [IO.File]::ReadAllText((Join-Path $new $pth));
   EntryPoint = [IO.File]::ReadAllText((Join-Path $new $entry)) } | ConvertTo-Json -Compress
""")
        self.assertTrue(found["Ok"])
        self.assertEqual(found["ModulePath"], found["New"] + r"\src")
        self.assertIn(f'#!"{found["New"]}\\python.exe"\nPK', found["EntryPoint"])

    def test_from_launcher_preserves_saved_choices_without_read_host(self):
        found = self.run_helpers(r"""
$FromLauncher = $true
$LlmChoiceFile = Join-Path $Fixture 'llm_choice.json'
[IO.File]::WriteAllText($LlmChoiceFile, '{"mode":"chatgpt","chosen":"before"}')
function Step($number, $name) {}
function Read-Host { throw 'Automatic update reached a prompt' }
function Get-DefaultsToOffer { throw 'Automatic update checked interactive defaults' }
Select-AppLanguage
$llm = Invoke-LlmChoice @{}
$replace = Confirm-NewDefaults $proj
Offer-StartAmadeus $proj
@{ Mode = $llm.mode; Kept = $llm.kept; Replace = $replace;
   Saved = ([IO.File]::ReadAllText($LlmChoiceFile) | ConvertFrom-Json).chosen } | ConvertTo-Json -Compress
""")
        self.assertEqual(found["Mode"], "chatgpt")
        self.assertTrue(found["Kept"])
        self.assertFalse(found["Replace"])
        self.assertEqual(found["Saved"], "before")

    def test_scratch_is_removed_and_original_cache_environment_is_restored(self):
        found = self.run_helpers(r"""
$env:PIP_CACHE_DIR = Join-Path $Fixture 'existing pip'
$env:CONDA_PKGS_DIRS = Join-Path $Fixture 'existing conda pkgs'
$downloads = Split-Path $Layout.Scratch -Parent
$userFolders = @((Join-Path $downloads 'temp'), (Join-Path $downloads 'cache'),
    (Join-Path $downloads '.amuser1'))
foreach ($folder in $userFolders) {
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    [IO.File]::WriteAllText((Join-Path $folder 'keep'), 'user')
}
Clear-InstallScratchDirectory $userFolders[2] 1
Start-InstallScratch $Layout
$values = @($env:TEMP, $env:TMP, $env:TMPDIR, $env:PIP_CACHE_DIR, $env:UV_CACHE_DIR, $env:npm_config_cache, $env:CONDA_PKGS_DIRS)
Stop-InstallRun
@{ During = $values; Scratch = $Layout.Scratch;
   UserFolders = @($userFolders | Where-Object { Test-Path (Join-Path $_ 'keep') }).Count;
   RestoredPip = $env:PIP_CACHE_DIR; RestoredConda = $env:CONDA_PKGS_DIRS;
   TempExists = (Test-Path -LiteralPath $Layout.Temp); CacheExists = (Test-Path -LiteralPath $Layout.Cache) } |
   ConvertTo-Json -Compress
""")
        scratch = Path(found["Scratch"])
        self.assertEqual(scratch.parent, self.tmp / "Chosen folder" / "downloads")
        self.assertEqual(found["UserFolders"], 3)
        self.assertEqual(found["During"], [
            *[str(scratch / "temp")] * 3,
            str(scratch / "cache" / "pip"),
            str(scratch / "cache" / "uv"),
            str(scratch / "cache" / "npm"),
            str(self.tmp / "existing conda pkgs"),
        ])
        self.assertEqual(found["RestoredPip"], str(self.tmp / "existing pip"))
        self.assertEqual(found["RestoredConda"], str(self.tmp / "existing conda pkgs"))
        self.assertFalse(found["TempExists"])
        self.assertFalse(found["CacheExists"])

    def test_temp_cleanup_retries_a_locked_directory_before_warning(self):
        for locked in (False, True):
            with self.subTest(locked=locked):
                found = self.run_helpers(f"$staysLocked = ${str(locked).lower()}\n" + r"""
$TempCleanupAttempts = 3
$TempCleanupRetrySeconds = 7
$script:attempts = 0
$script:delays = @()
$script:notes = @()
function Start-Sleep($Seconds) { $script:delays += $Seconds }
function Log($message, $color) { if ($color -eq 'Yellow') { $script:notes += $message } }
function Remove-Item($LiteralPath, [switch]$Recurse, [switch]$Force, $ErrorAction) {
    if ($LiteralPath -eq $Layout.Scratch) {
        $script:attempts++
        if ($staysLocked -or $script:attempts -eq 1) { throw 'File is still in use' }
    }
    Microsoft.PowerShell.Management\Remove-Item @PSBoundParameters
}
Start-InstallScratch $Layout
Stop-InstallRun
@{ Attempts = $attempts; Delays = $delays; Notes = $notes;
   TempExists = (Test-Path -LiteralPath $Layout.Temp); CacheExists = (Test-Path -LiteralPath $Layout.Cache) } |
   ConvertTo-Json -Compress
""")
                self.assertEqual(found["Attempts"], 3 if locked else 2)
                self.assertEqual(found["Delays"], [7, 7] if locked else [7])
                self.assertEqual(found["TempExists"], locked)
                self.assertEqual(found["CacheExists"], locked)
                if locked:
                    self.assertEqual(len(found["Notes"]), 1)
                    self.assertIn("Could not clear temporary files", found["Notes"][0])
                else:
                    self.assertEqual(found["Notes"], [])

    def test_conda_repair_matches_only_the_redirected_package_folder(self):
        found = self.run_helpers(r"""
$cache = Join-Path $Layout.Cache 'conda-pkgs'
$mine = Join-Path $cache 'pip-test'
$other = Join-Path $Fixture 'miniconda3\pkgs\pip-test'
$log = @("The package located at $mine appears to be corrupted",
    "The package located at $other appears to be corrupted")
@{ Scratch = $Layout.Scratch; Match = @(Find-CorruptPackageDirs $log $cache) } | ConvertTo-Json -Compress
""")
        scratch = Path(found["Scratch"])
        self.assertEqual(scratch.parent, self.tmp / "Chosen folder" / "downloads")
        self.assertRegex(scratch.name, r"^\.am[0-9a-f]{6}$")
        self.assertEqual(found["Match"], [str(scratch / "cache" / "conda-pkgs" / "pip-test")])


def test_mingit_download_address_matches_the_published_release_tag():
    # Git for Windows publishes MinGit 2.56.0.2 under the tag v2.56.0.windows.2 (a typo here = HTTP 404 for everyone).
    script = (Path(__file__).resolve().parents[2] / "scripts" / "install_windows.ps1").read_text(encoding="utf-8")
    urls = re.findall(r"https://github\.com/git-for-windows/git/releases/download/([^/\"]+)/(MinGit-[^\"]+\.zip)", script)
    assert urls, "the MinGit download address was not found"
    for tag, name in urls:
        version = re.fullmatch(r"MinGit-(\d+\.\d+\.\d+)(?:\.(\d+))?-64-bit\.zip", name)
        assert version, name
        assert tag == f"v{version[1]}.windows.{version[2] or 1}", (tag, name)


_UNDEFINED_CALLS = r"""
param($File)
$ast = [System.Management.Automation.Language.Parser]::ParseFile($File, [ref]$null, [ref]$null)
$defined = @{}
$ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true) |
    ForEach-Object { $defined[$_.Name] = 1 }
$ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.CommandAst] }, $true) | ForEach-Object {
    $name = $_.GetCommandName()
    if ($name -and $name -match '^[A-Za-z]+-[A-Za-z]+$' -and -not $defined[$name] -and
        -not (Get-Command $name -ErrorAction SilentlyContinue)) { "{0}:{1}" -f $_.Extent.StartLineNumber, $name }
} | Sort-Object -Unique
"""


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell needed")
def test_installer_calls_only_functions_it_defines(tmp_path):
    # An update once died at its first step because a removed helper was still called.
    script = tmp_path / "undefined_calls.ps1"
    script.write_text(_UNDEFINED_CALLS, encoding="utf-8")
    result = subprocess.run([_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                             "-File", str(_INSTALLER)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "", "calls to undefined functions:\n" + result.stdout


def test_conda_never_lists_her_envs_outside_the_install():
    # A fresh-style install once wrote ~\.conda\environments.txt (outside her folder).
    text = _INSTALLER.read_text(encoding="utf-8")
    assert '\n    $env:CONDA_REGISTER_ENVS = "false"\n' in text
    assert 'if ($script:UpdateTransaction) { $env:CONDA_REGISTER_ENVS' not in text


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell not available")
class WindowsMoveToolsQuestionTests(unittest.TestCase):
    """MH 2026-12-01: an update that finds her tools outside asks Y/N; N updates her in place, nothing moved."""
    setUp = WindowsInstallLayoutTests.setUp
    run_helpers = WindowsInstallLayoutTests.run_helpers

    def ask(self, saved, typed, from_launcher):
        return self.run_helpers("$saved = '" + saved + "'; $typed = '" + typed + "'; $FromLauncher = $"
                                + ("true" if from_launcher else "false") + "\n" + r"""
New-Item -ItemType Directory -Force -Path (Join-Path $proj '.runtime') | Out-Null
if ($saved) { [IO.File]::WriteAllText((Join-Path $proj '.runtime\migrate_tools.txt'), $saved) }
function Read-Host($prompt) { $script:asked = $prompt; return $typed }
$script:asked = $null
$yes = Confirm-MoveToolsIn @('app', 'node')
@{ Yes = $yes; Asked = $script:asked; Saved = [IO.File]::ReadAllText((Join-Path $proj '.runtime\migrate_tools.txt')) } |
    ConvertTo-Json -Compress
""")

    def test_the_question_its_default_and_the_remembered_answer(self):
        first = self.ask("", "", False)
        self.assertEqual(first["Asked"], "Move her tools into the Amadeus folder? (Y/N, Enter = Y)")
        self.assertTrue(first["Yes"])
        self.assertEqual(first["Saved"], "yes")
        no = self.ask("", "n", False)
        self.assertFalse(no["Yes"])
        self.assertEqual(no["Saved"], "no")
        again = self.ask("no", "", False)
        self.assertEqual(again["Asked"], "Move her tools into the Amadeus folder? (Y/N, Enter = N)")
        self.assertFalse(again["Yes"])

    def test_an_in_app_update_never_asks_and_defaults_to_no(self):
        for saved, expected in (("", False), ("no", False), ("yes", True)):
            with self.subTest(saved=saved):
                found = self.ask(saved, "Y", True)
                self.assertIsNone(found["Asked"])
                self.assertEqual(found["Yes"], expected)

    def test_no_keeps_working_parts_outside_and_puts_broken_ones_inside(self):
        found = self.run_helpers(r"""
$ToolMarkers = [ordered]@{ node = 'node.exe'; ffmpeg = 'bin\ffmpeg.exe' }
function Test-ToolPart($base, $part) { return (Test-Path -LiteralPath (Join-Path (Join-Path $base $part) $ToolMarkers[$part])) }
function Test-EnvWorks($path) { return (Test-Path -LiteralPath (Join-Path $path 'python.exe')) }
$old = Join-Path $Fixture 'miniconda3'
$candidates = @(Join-Path $old 'Scripts\conda.exe')
foreach ($name in @($EnvApp, $EnvVoice)) { New-Item -ItemType Directory -Force -Path (Join-Path $old "envs\$name") | Out-Null }
[IO.File]::WriteAllText((Join-Path $old "envs\$EnvApp\python.exe"), '')       # works
# the voice env has no python.exe: broken, so it is set up inside her folder
$node = Join-Path $Layout.LegacyTools 'node'
New-Item -ItemType Directory -Force -Path $node | Out-Null
[IO.File]::WriteAllText((Join-Path $node 'node.exe'), '')
$hub = Join-Path $Fixture '.cache\huggingface\hub\models--Qwen--Qwen3-Embedding-0.6B'
$moves = @((New-RuntimeMove 'node' $node (Join-Path $ToolsDir 'node')),
           (New-RuntimeMove 'embed' $hub (Join-Path $Layout.HfHome 'hub\models--Qwen--Qwen3-Embedding-0.6B') 'shared'))
$parts = Get-OutsideParts $moves
Use-OutsideTools $moves
@{ Parts = $parts; Keep = $script:KeepOutside; App = (Get-EnvPrefix $EnvApp); Voice = (Get-EnvPrefix $EnvVoice);
   Selector = (Get-EnvSelector $EnvApp); Node = (Get-ToolDir 'node'); Ffmpeg = (Get-ToolDir 'ffmpeg');
   Hf = (Get-HfHome); Roots = $script:KeptToolRoots; Runtime = $Layout.Runtime; Legacy = $Layout.LegacyTools } |
    ConvertTo-Json -Compress
""")
        self.assertTrue(found["Keep"])
        self.assertEqual(sorted(found["Parts"]), ["app", "embed", "node"])
        self.assertEqual(found["App"], str(self.tmp / "miniconda3" / "envs" / "amadeus-test"))
        self.assertEqual(found["Selector"], ["-p", found["App"]])
        self.assertTrue(found["Voice"].startswith(found["Runtime"]))
        self.assertEqual(found["Node"], str(Path(found["Legacy"]) / "node"))
        self.assertTrue(found["Ffmpeg"].startswith(found["Runtime"]))
        self.assertEqual(found["Hf"], str(self.tmp / ".cache" / "huggingface"))
        self.assertEqual(found["Roots"] if isinstance(found["Roots"], list) else [found["Roots"]], [found["Legacy"]])

    def test_her_own_working_env_inside_makes_an_old_copy_outside_a_leftover(self):
        # MH 2026-12-02: after a fresh install's "N", an in-app update (which answers N) must not switch her to the
        # earlier Amadeus's envs, and a later run must not call them "her tools".
        found = self.run_helpers(r"""
function Test-EnvWorks($path) { return (Test-Path -LiteralPath (Join-Path $path 'python.exe')) }
$old = Join-Path $Fixture 'miniconda3'
$candidates = @(Join-Path $old 'Scripts\conda.exe')
foreach ($name in @($EnvApp, $EnvCm, $EnvVoice)) {
    foreach ($root in @((Join-Path $old 'envs'), $Layout.Envs)) {
        New-Item -ItemType Directory -Force -Path (Join-Path $root $name) | Out-Null
        [IO.File]::WriteAllText((Join-Path (Join-Path $root $name) 'python.exe'), '')
    }
}
Remove-Item -LiteralPath (Join-Path $Layout.Envs "$EnvVoice\python.exe")     # her own voice env is broken
$parts = Get-OutsideParts @()
Use-OutsideTools @()
@{ Parts = @($parts); App = (Get-EnvPrefix $EnvApp); Voice = (Get-EnvPrefix $EnvVoice); Runtime = $Layout.Runtime } |
    ConvertTo-Json -Compress
""")
        self.assertEqual(found["Parts"] if isinstance(found["Parts"], list) else [found["Parts"]], ["voice"])
        self.assertTrue(found["App"].startswith(found["Runtime"]))
        self.assertEqual(found["Voice"], str(self.tmp / "miniconda3" / "envs" / "GPTSoVits-test"))

    def test_leftovers_go_only_after_a_yes_and_an_in_app_update_never_removes_them(self):
        text = _INSTALLER.read_text(encoding="utf-8")
        main = text[text.index("$outsideParts = @(Get-OutsideParts $moves)"):text.index('Read-Host "Press Enter to begin"')]
        self.assertIn("$script:RemoveAgreed = -not $keep", main)
        self.assertIn('else { $script:RemoveAgreed = (Get-SavedMigrateAnswer) -eq "yes" }', main)
        self.assertNotIn('-eq "no"', main)       # a saved "N" with nothing of hers outside keeps nothing
        cleanup = text[text.index("function Invoke-OutsideCleanup"):text.index("function Show-InstallSummary")]
        self.assertIn("} elseif (-not $script:RemoveAgreed) {", cleanup)
        ask = text[text.index("function Confirm-RemoveOldLeftovers"):text.index("function Use-OutsideTools")]
        self.assertIn("if ($FromLauncher) {", ask)
        self.assertIn("return $false", ask[:ask.index("Log \"\"")])
        self.assertIn("Remove them?", ask)

    def test_startup_check_accepts_kept_envs_and_tools_only_after_no(self):
        # Sandbox v3.4.0 test: every "N" update failed Test-CleanupStartup (inside-only paths) and rolled back.
        found = self.run_helpers(r"""
$ToolMarkers = [ordered]@{ git = @('git\cmd\git.exe'); 'git-lfs' = @('git-lfs\git-lfs.exe'); node = @('node\node.exe')
    ffmpeg = @('ffmpeg\bin\ffmpeg.exe', 'ffmpeg\bin\ffprobe.exe'); speech = @() }
function Test-ToolPart($base, $part) {
    foreach ($marker in $ToolMarkers[$part]) { if (-not (Test-Path -LiteralPath (Join-Path $base $marker))) { return $false } }
    return $true
}
function Test-EnvWorks($path) { return (Test-Path -LiteralPath (Join-Path $path 'python.exe')) }
function Test-VersionCommand($exe, $argument) { $script:versions += $exe; return $true }
function Test-SpeechFiles($dir) { return $true }
function Write-LogOnly($m) { $script:why += $m }
function Test-AppSmoke($python, $proj, $prefix) { $script:appPrefix = $prefix; return $true }
function Test-MemorySmoke($venv, $base) { return $true }
function Test-VoiceSmoke($python, $build, $prefix) { return $true }
$old = Join-Path $Fixture 'miniconda3'
$candidates = @(Join-Path $old 'Scripts\conda.exe')
foreach ($name in @($EnvApp, $EnvCm, $EnvVoice)) {
    New-Item -ItemType Directory -Force -Path (Join-Path $old "envs\$name") | Out-Null
    [IO.File]::WriteAllText((Join-Path $old "envs\$name\python.exe"), '')
}
$legacy = $Layout.LegacyTools
foreach ($marker in @('git\cmd\git.exe', 'git-lfs\git-lfs.exe', 'node\node.exe', 'node\npm.cmd')) {
    $file = Join-Path $legacy $marker
    New-Item -ItemType Directory -Force -Path (Split-Path $file -Parent) | Out-Null
    [IO.File]::WriteAllText($file, '')
}
# v2.1.1-v3.3.0 FFmpeg came from winget and is only on PATH, never among her tools (Sandbox x2), reached through
# winget's symbolic links in WinGet\Links (Sandbox y2). Creating real links needs admin rights, so Get-Item
# reports the link here.
$winget = Join-Path $Fixture 'WinGet\Packages\Gyan.FFmpeg\ffmpeg-7\bin'
$links = Join-Path $Fixture 'WinGet\Links'
New-Item -ItemType Directory -Force -Path $winget, $links | Out-Null
foreach ($name in @('ffmpeg.exe', 'ffprobe.exe')) {
    [IO.File]::WriteAllText((Join-Path $winget $name), '')
    [IO.File]::WriteAllText((Join-Path $links $name), '')
}
function Get-Item {
    [CmdletBinding()] param([string]$LiteralPath, [switch]$Force)
    if ((Split-Path $LiteralPath -Parent) -eq $links) {
        return [pscustomobject]@{ LinkType = 'SymbolicLink'; Target = @(Join-Path $winget (Split-Path $LiteralPath -Leaf)) }
    }
    Microsoft.PowerShell.Management\Get-Item @PSBoundParameters
}
$env:Path = $links + ';' + $env:Path
$moves = @(foreach ($part in @('git', 'git-lfs', 'node')) {
    New-RuntimeMove $part (Join-Path $legacy $part) (Join-Path $ToolsDir $part) })
$appReady = $true; $memoryReady = $true; $voiceReady = $true; $embedReady = $true; $frontendReady = $true
$MoveJournal = Join-Path $Fixture 'no-journal'
$activeMemoryVenv = Join-Path $InstallDir 'Amadeus-Project\memory_sidecar\venv'
$conda = Join-Path $old 'Scripts\conda.exe'
$SpeechDir = Join-Path $Fixture 'speech'
Use-OutsideTools $moves
$amPy = Join-Path (Get-EnvPrefix $EnvApp) 'python.exe'
$cmPy = Join-Path (Get-EnvPrefix $EnvCm) 'python.exe'
$voicePy = Join-Path (Get-EnvPrefix $EnvVoice) 'python.exe'
$script:versions = @()
$no = Test-CleanupStartup
$checked = @($script:versions | ForEach-Object { $_ })
$script:KeepOutside = $false; $script:OutsideEnvs = @{}; $script:OutsideToolDirs = @{}
$yes = Test-CleanupStartup
@{ No = $no; Yes = $yes; AppPrefix = $script:appPrefix; Checked = $checked; Winget = $winget; Why = $script:why } | ConvertTo-Json -Compress
""")
        self.assertTrue(found["No"], found)
        self.assertFalse(found["Yes"])        # "Y" still needs everything inside her folder
        self.assertEqual(found["AppPrefix"], str(self.tmp / "miniconda3" / "envs" / "amadeus-test"))
        self.assertIn(str(Path(found["Winget"]) / "ffmpeg.exe"), found["Checked"])

    def test_no_runs_only_the_junk_and_cache_cleanup(self):
        text = _INSTALLER.read_text(encoding="utf-8")
        invocation = text[text.index("function Invoke-OutsideCleanup"):text.index("function Show-InstallSummary")]
        self.assertIn("$arguments += '--keep-outside'", invocation)
        self.assertIn("-not $script:KeepOutside -and (Test-CleanupStartup)", invocation)
        main = text[text.index("    if ($migratePreviousInstall) {\n        $outsideParts"):]
        self.assertLess(main.index("Use-OutsideTools $moves"), main.index('Read-Host "Press Enter to begin"'))
        self.assertIn("if ($migratePreviousInstall -and -not $script:KeepOutside) {\n        $condaMove", text)


def test_fresh_installs_set_up_her_own_tools_and_only_n_keeps_outside_ones():
    # MH 2026-12-02 (Sandbox FRESHDELY): a fresh install that reused an earlier Amadeus's Miniconda or winget FFmpeg
    # could not remove them after "Remove them?" Y.
    text = _INSTALLER.read_text(encoding="utf-8")
    for name in ("Conda", "Ffmpeg", "DevTools"):
        assert f"$preferOwn{name} = -not $script:KeepOutside" in text
    # A failed FFmpeg download stays a warning on a fresh install (nothing of the PC's was retired).
    assert "($preferOwnFfmpeg -and $migratePreviousInstall)) { throw }" in text
    mac = (_INSTALLER.parent / "install_macos.sh").read_text(encoding="utf-8")
    assert "PREFER_PRIVATE_MAC_TOOLS=1\nplan_install_layout" in mac.replace("\r\n", "\n")
    assert "if migrate_previous_install; then PREFER_PRIVATE_MAC_TOOLS=1; fi" not in mac


def test_default_folder_is_chosen_only_without_installdir_and_says_why():
    text = _INSTALLER.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert ("if (-not $InstallDir) {\n    $InstallDir = Get-DefaultInstallDir $env:USERPROFILE $env:SystemDrive"
            in text)
    notice = text[text.index("if ($script:PlainFolderMoved) {"):]
    assert "letters outside plain English" in notice[:400] and "-InstallDir" in notice[:400]
    assert text.index("Show-LongPathWarning $InstallDir") < text.index("if ($script:PlainFolderMoved) {")
