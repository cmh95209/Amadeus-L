"""Run Windows installer helpers without installing anything or using the network."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

_INSTALLER = Path(__file__).resolve().parents[2] / "scripts" / "install_windows.ps1"
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None
_LOAD_HELPERS = r"""
param($Installer, $Fixture)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$names = @('Test-InstallDirOk', 'Test-SamePath', 'Get-InstallLayout', 'Get-EnvPath', 'Get-EnvSelector',
    'Env-Python', 'Ensure-Env', 'Invoke-CondaCreate', 'Invoke-PipInEnv', 'Get-ToolTail',
    'Get-EnvMoves', 'Read-RuntimePath', 'Find-LegacyEnvPath', 'Find-EnvPathIn', 'Get-SpaceItem',
    'Get-InstallDrive', 'Measure-InstallSpace', 'Get-VoiceSpace', 'Assert-InstallSpace',
    'Save-RuntimePaths', 'Start-InstallScratch', 'Stop-InstallRun', 'Clear-InstallScratchDirectory', 'Find-CorruptPackageDirs',
    'Get-MoveSpace', 'Get-TreeManifest', 'Copy-VerifiedTree', 'Test-PathUnder', 'Assert-OrdinaryPath',
    'Set-AtomicBytes', 'New-RuntimeMove', 'Save-MoveJournal', 'Assert-MovePaths', 'Remove-MoveDirectory',
    'Complete-RuntimeMove', 'Repair-MoveJournal', 'Invoke-RuntimeMove', 'Restore-MoveFiles',
    'Get-MemoryVenvPaths', 'Get-ActiveMemoryVenvPaths', 'Get-MemoryVenvHome',
    'Update-PrefixFile', 'Quote-PythonShebang', 'Update-PythonPrefix',
    'Test-MovedPart', 'Test-ReplacedEnvSource', 'Save-ReplacedEnv', 'Remove-ReplacedEnv',
    'Test-SharedAmadeusTools', 'Get-ToolMoves', 'Get-CondaMove', 'Show-InstallSummary', 'Measure-TreeGb',
    'Test-ExternalCleanupPath', 'Get-LegacyInstallEvidence', 'Get-LegacyCondaRoots', 'Get-LegacyWingetFfmpeg',
    'Invoke-LegacyCleanupStep', 'Remove-LegacyEmbedCache', 'Test-EmbedModelFolder', 'Clear-LegacyCondaCache',
    'Clear-LegacyPipCache', 'Test-CondaEnvsEmpty', 'Test-LegacyMinicondaRemoved', 'Wait-LegacyMinicondaUninstall',
    'Remove-LegacyMiniconda', 'Remove-LegacyWingetFfmpeg',
    'Invoke-LegacyCleanup',
    'Get-ProjectUpdateDecision', 'Test-ProjectUpdateBeforeMigration', 'Test-RewrittenHistory',
    'Select-AppLanguage', 'Invoke-LlmChoice', 'Update-KeptChoice', 'Confirm-NewDefaults', 'Offer-StartAmadeus')
$defs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $names -contains $n.Name }, $true)
if (@($defs).Count -ne $names.Count) { throw 'Installer helpers missing' }
$variables = @('$InstallGb', '$DiskDisplayScale', '$WingetNoApplicationsFound',
    '$MinicondaUninstallTimeoutSeconds', '$MinicondaUninstallPollMilliseconds', '$TempCleanupAttempts', '$TempCleanupRetrySeconds')
$setup = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $variables -contains $n.Left.Extent.Text }, $true)
if (@($setup).Count -ne $variables.Count) { throw 'Installer setup assignments missing' }
$helpers = @($setup | ForEach-Object { $_.Extent.Text }) + @($defs | ForEach-Object { $_.Extent.Text })
. ([scriptblock]::Create($helpers -join "`n"))
function Log($message, $color) { }
function Write-LogOnly($message) { }
$script:Layout = Get-InstallLayout (Join-Path $Fixture 'Chosen folder') $Fixture
$env:USERPROFILE = $Fixture
$Utf8NoBom = New-Object Text.UTF8Encoding $false
$proj = Join-Path $Fixture 'Amadeus-Project'
$EnvApp = 'amadeus-test'; $EnvCm = 'amadeus-cm-test'; $EnvVoice = 'GPTSoVits-test'
$EnvNames = @{ app = $EnvApp; cm = $EnvCm; voice = $EnvVoice }
$memoryPaths = @(Get-MemoryVenvPaths $proj)
$MoveJournal = Join-Path $Layout.Runtime '.move-journal'
$MoveBackups = Join-Path $Layout.Runtime '.move-backups'
$ToolsDir = $Layout.Tools
$LegacyCondaDir = Join-Path $Layout.LegacyTools 'miniconda3'
$DefaultCondaDir = Join-Path $Fixture 'miniconda3'
$InstallDir = Join-Path $Fixture 'Chosen folder'
"""


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell not available")
class WindowsInstallLayoutTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="amadeus_install_layout_")
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)

    def run_helpers(self, body):
        runner = self.tmp / "run.ps1"
        runner.write_text(_LOAD_HELPERS + "\n" + body, encoding="utf-8-sig")
        env = {name: value for name, value in os.environ.items() if name.upper() != "PSMODULEPATH"}
        result = subprocess.run(
            [_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner),
             str(_INSTALLER), str(self.tmp)],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
            timeout=60, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return json.loads(result.stdout)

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
                self.assertEqual(Path(layout["Temp"]), root / "downloads" / "temp")
                self.assertEqual(Path(layout["Cache"]), root / "downloads" / "cache")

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
$env:AMADEUS_SHARED_TOOLS = '0'
$default = @(Show-InstallSummary $proj $null $null $null $false @() @() 0.0)
New-Item -ItemType File -Path (Join-Path $Layout.LegacyTools '.shared') | Out-Null
$condaHome = $DefaultCondaDir
$active = @(Show-InstallSummary $proj $null $null $null $true)
$condaHome = $Layout.Conda
$updated = @(Show-InstallSummary $proj $null $null $null $true)
$ffmpeg = Join-Path $Fixture 'Gyan.FFmpeg_Test'
New-Item -ItemType Directory -Path $ffmpeg | Out-Null
[IO.File]::WriteAllText((Join-Path $ffmpeg 'ffmpeg.exe'), 'retained')
$retained = @(Show-InstallSummary $proj $null $null $null $true @() @($ffmpeg) 1.25)
@{ Default = $default; Active = $active; Updated = $updated; Retained = $retained;
   Preserved = (Test-Path -LiteralPath (Join-Path $DefaultCondaDir 'Scripts\conda.exe')) } |
    ConvertTo-Json -Compress
""")
        default = "\n".join(found["Default"])
        self.assertRegex(default, r"Amadeus uses about 2[.,]3 GB in .*\\Amadeus\.")
        self.assertNotIn("GB is outside it", default)
        self.assertNotIn("Legacy cleanup freed", default)
        for case in ("Active", "Updated"):
            with self.subTest(case=case):
                output = "\n".join(found[case])
                outside = next(line for line in found[case] if "GB is outside it" in line)
                self.assertRegex(outside, r"About 3[.,]0 GB is outside it: ")
                self.assertRegex(outside, r"miniconda3 \(1[.,]0 GB\)")
                self.assertEqual(outside.count("miniconda3"), 1)
                self.assertRegex(outside, r"\.amadeus-tools \(2[.,]0 GB\)")
                self.assertIn("Windows Settings > Apps", output)
        retained = "\n".join(found["Retained"])
        self.assertRegex(retained, r"Gyan\.FFmpeg_Test \(0[.,]7 GB\)")
        self.assertIn("Gyan FFmpeg, you can uninstall it from Windows Settings > Apps", retained)
        self.assertRegex(retained, r"Legacy cleanup freed about 1[.,]25 GB")
        self.assertTrue(found["Preserved"])

    def test_legacy_proof_reads_both_log_locations_and_survives_a_rerun(self):
        found = self.run_helpers(r"""
$logs = Join-Path $proj 'logs'
New-Item -ItemType Directory -Path $InstallDir, $logs -Force | Out-Null
$custom = Join-Path $Fixture 'Custom Miniconda'
$old = Join-Path $InstallDir 'install_log.txt'
$older = Join-Path $logs 'install_log_2025.txt'
[IO.File]::WriteAllText($old, "12:00:00  Installed Miniconda.`n12:00:01  Installed FFmpeg.")
[IO.File]::WriteAllText($older, "  Installing Miniconda into $custom ...")
$first = Get-LegacyInstallEvidence $proj
[IO.File]::WriteAllText($old, "12:00:00  Installing Miniconda into $($Layout.Conda) ...")
$again = Get-LegacyInstallEvidence $proj
@{ First = $first; Again = $again } | ConvertTo-Json -Compress -Depth 4
""")
        for key in ("First", "Again"):
            self.assertTrue(found[key]["Ffmpeg"])
            self.assertCountEqual(found[key]["CondaRoots"], [
                str(self.tmp / "miniconda3"), str(self.tmp / "Custom Miniconda"),
            ])

    def test_cleanup_requires_proof_for_programs_and_never_touches_shared_tools(self):
        for state in ("unproven", "busy", "became-busy", "owned", "shared-env", "shared-file"):
            with self.subTest(state=state):
                found = self.run_helpers(f"$state = '{state}'\n" + r"""
$env:AMADEUS_SHARED_TOOLS = '0'
$InstallDir = Join-Path $Fixture ('install-' + $state)
$Layout = Get-InstallLayout $InstallDir $Fixture
$ToolsDir = $Layout.Tools
$proj = Join-Path $InstallDir 'Amadeus-Project'
$env:LOCALAPPDATA = Join-Path $Fixture ('local-' + $state)
$root = Join-Path $Fixture ('Miniconda-' + $state)
$pkgs = Join-Path $root 'pkgs'
$pip = Join-Path $env:LOCALAPPDATA 'pip\cache'
$wingetDir = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages\Gyan.FFmpeg_Test'
$ffBin = Join-Path $ToolsDir 'ffmpeg\bin'
New-Item -ItemType Directory -Force -Path (Join-Path $root 'Scripts'), (Join-Path $root 'envs'),
    $pkgs, $pip, $wingetDir, $ffBin, $Layout.LegacyTools | Out-Null
[IO.File]::WriteAllText((Join-Path $root 'Scripts\conda.exe'), 'old conda')
[IO.File]::WriteAllText((Join-Path $root 'Uninstall-Miniconda3.exe'), 'old uninstaller')
[IO.File]::WriteAllText((Join-Path $wingetDir 'ffmpeg.exe'), 'old ffmpeg')
if ($state -eq 'busy') { [IO.File]::WriteAllText((Join-Path $root 'envs\.foreign'), 'keep') }
if ($state -eq 'shared-env') { $env:AMADEUS_SHARED_TOOLS = '1' }
if ($state -eq 'shared-file') { [IO.File]::WriteAllText((Join-Path $Layout.LegacyTools '.shared'), '') }
$script:ops = @()
$script:notes = @()
function Log($message, $color) { if ($color -eq 'Yellow') { $script:notes += $message } }
function Get-CondaVersion($exe) { if (Test-Path -LiteralPath $exe) { return [version]'25.1' } }
function Install-MinicondaDirect($dest, $color) {
    $script:ops += 'own conda'
    New-Item -ItemType Directory -Force -Path (Join-Path $dest 'Scripts') | Out-Null
    [IO.File]::WriteAllText((Join-Path $dest 'Scripts\conda.exe'), 'own conda')
    if ($state -eq 'became-busy') { [IO.File]::WriteAllText((Join-Path $root 'envs\.foreign'), 'keep') }
    return $true
}
function Get-WingetExe { 'winget-stub' }
function Test-WingetMinicondaTarget($uninstaller) { return $state -eq 'owned' }
function Invoke-Tool($label, $exe, $arguments, [switch]$LogOnly) {
    if ($arguments[0] -eq 'clean' -and $env:CONDA_PKGS_DIRS -eq $pkgs) { $script:ops += ($arguments -join ' ') }
    elseif ($arguments[-1] -eq 'purge' -and $arguments[-3] -eq $pip) { $script:ops += 'pip cache purge' }
    elseif ($arguments[0] -eq 'list' -and $arguments[2] -eq 'Gyan.FFmpeg') { $script:ops += 'list ffmpeg' }
    elseif ($arguments[0] -eq 'uninstall' -and $arguments[2] -eq 'Gyan.FFmpeg') {
        $script:ops += 'uninstall ffmpeg'
        Remove-Item -LiteralPath $wingetDir -Recurse
    } elseif ($arguments[2] -in @('Anaconda.Miniconda3', 'ContinuumAnalytics.Miniconda3')) {
        $script:ops += $arguments[2]
        $global:LASTEXITCODE = $WingetNoApplicationsFound
        return
    } else { throw 'Unexpected tool call' }
    $global:LASTEXITCODE = 0
}
function Start-Process($FilePath, $ArgumentList, $WindowStyle, [switch]$Wait, [switch]$PassThru) {
    $own = Join-Path $Layout.Conda 'Scripts\conda.exe'
    if ($FilePath -ne (Join-Path $root 'Uninstall-Miniconda3.exe') -or $ArgumentList -ne '/S' -or
        (Read-RuntimePath $proj 'conda_exe.txt') -ne $own) { throw 'Unsafe uninstall' }
    $script:ops += 'uninstall conda'
    Remove-Item -LiteralPath $root -Recurse
    return @{ ExitCode = 0 }
}
function Test-ToolPart($base, $part) { return $false }
function Install-OwnFfmpeg($dir) { $script:ops += 'own ffmpeg' }
function Refresh-Path { }
function Resolve-Exe($name) { Join-Path $ffBin $name }
function Test-VersionCommand($exe, $argument) { return $argument -eq '-version' }
Save-RuntimePaths $proj $null $null $null $null $ToolsDir $null ''
$evidence = @{ CondaRoots = @(); Ffmpeg = $false }
if ($state -ne 'unproven') { $evidence = @{ CondaRoots = @($root); Ffmpeg = $true } }
$freed = Invoke-LegacyCleanup $proj $null @($root) @(Get-LegacyWingetFfmpeg) $evidence 'app-python' ($state -ne 'unproven')
@{ Ops = $ops; Notes = $notes; Conda = (Test-Path -LiteralPath $root); Ffmpeg = (Test-Path -LiteralPath $wingetDir) } |
    ConvertTo-Json -Compress
""")
                expected = {
                    "unproven": ["clean --all -y"],
                    "busy": ["clean --all -y", "pip cache purge", "own ffmpeg", "list ffmpeg", "uninstall ffmpeg"],
                    "became-busy": ["clean --all -y", "pip cache purge", "own conda", "own ffmpeg", "list ffmpeg", "uninstall ffmpeg"],
                    "owned": ["clean --all -y", "pip cache purge", "own conda", "Anaconda.Miniconda3",
                              "ContinuumAnalytics.Miniconda3", "uninstall conda", "own ffmpeg", "list ffmpeg", "uninstall ffmpeg"],
                    "shared-env": [], "shared-file": [],
                }[state]
                self.assertEqual(found["Ops"], expected)
                self.assertEqual(found["Conda"], state != "owned")
                self.assertEqual(found["Ffmpeg"], state not in ("busy", "became-busy", "owned"))
                if state == "busy":
                    self.assertIn("still contains", "\n".join(found["Notes"]))
                if state == "became-busy":
                    self.assertIn("now in use", "\n".join(found["Notes"]))

    def test_embedder_cleanup_requires_a_matching_copy_and_leaves_other_models(self):
        found = self.run_helpers(r"""
$env:AMADEUS_SHARED_TOOLS = '0'
$EmbedCacheFolder = 'hub\models--Qwen--Qwen3-Embedding-0.6B'
function Get-HfHome { return $Layout.HfHome }
$homeDir = Join-Path $Fixture '.cache\huggingface'
$source = Join-Path $homeDir $EmbedCacheFolder
$target = Join-Path $Layout.HfHome $EmbedCacheFolder
$lock = Join-Path $homeDir 'hub\.locks\models--Qwen--Qwen3-Embedding-0.6B'
$other = Join-Path $homeDir 'hub\models--other'
$sourceSnap = Join-Path $source 'snapshots\abc'
$targetSnap = Join-Path $target 'snapshots\abc'
New-Item -ItemType Directory -Path $sourceSnap, $targetSnap, $lock, $other -Force | Out-Null
foreach ($name in @('model.safetensors', 'config.json', 'tokenizer.json')) {
    [IO.File]::WriteAllText((Join-Path $sourceSnap $name), 'complete')
    [IO.File]::WriteAllText((Join-Path $targetSnap $name), 'complete')
}
$model = Join-Path $targetSnap 'model.safetensors'
[IO.File]::WriteAllText($model, 'different')
$null = Remove-LegacyEmbedCache $source
$kept = Test-Path -LiteralPath $source
[IO.File]::WriteAllText($model, 'complete')
$freed = Remove-LegacyEmbedCache $source
@{ KeptWhenDifferent = $kept; Source = (Test-Path -LiteralPath $source);
   Lock = (Test-Path -LiteralPath $lock); Other = (Test-Path -LiteralPath $other); Freed = $freed } |
   ConvertTo-Json -Compress
""")
        self.assertTrue(found["KeptWhenDifferent"])
        self.assertFalse(found["Source"])
        self.assertFalse(found["Lock"])
        self.assertTrue(found["Other"])
        self.assertGreater(found["Freed"], 0)

    def test_winget_ffmpeg_only_deletes_the_exact_unlisted_folder(self):
        for state in ("unlisted", "similar-name", "listed", "lookup-failed", "broken-runtime", "shared"):
            with self.subTest(state=state):
                found = self.run_helpers(f"$state = '{state}'\n" + r"""
$env:AMADEUS_SHARED_TOOLS = if ($state -eq 'shared') { '1' } else { '0' }
$env:LOCALAPPDATA = Join-Path $Fixture $state
$packages = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
$orphan = Join-Path $packages 'Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe'
$similar = $orphan + '_other'
$ffBin = Join-Path $ToolsDir 'ffmpeg\bin'
New-Item -ItemType Directory -Path $similar, $ffBin -Force | Out-Null
if ($state -ne 'similar-name') {
    New-Item -ItemType Directory -Path $orphan | Out-Null
    [IO.File]::WriteAllText((Join-Path $orphan 'ffmpeg.exe'), 'old ffmpeg')
}
[IO.File]::WriteAllText((Join-Path $similar 'ffmpeg.exe'), 'keep')
$script:calls = @()
function Get-WingetExe { 'winget-stub' }
function Test-ToolPart($base, $part) { return $true }
function Refresh-Path { }
function Resolve-Exe($name) { Join-Path $ffBin $name }
function Test-VersionCommand($exe, $argument) { return $state -ne 'broken-runtime' }
function Invoke-Tool($label, $exe, $arguments, [switch]$LogOnly) {
    if ($arguments[2] -ne 'Gyan.FFmpeg' -or $arguments[3] -ne '-e') { throw 'Expected an exact ID query' }
    $script:calls += $arguments[0]
    $global:LASTEXITCODE = if ($state -eq 'lookup-failed') { 1 }
        elseif ($state -eq 'listed' -and $arguments[0] -eq 'list') { 0 }
        else { -1978335212 }
}
Save-RuntimePaths $proj $null $null $null $null $ToolsDir $null ''
$freed = Invoke-LegacyCleanup $proj $null @() @(Get-LegacyWingetFfmpeg) @{ Ffmpeg = $true } $null $false
@{ Calls = $calls; Kept = (Test-Path -LiteralPath $orphan); Similar = (Test-Path -LiteralPath $similar);
   Freed = ($freed -gt 0) } | ConvertTo-Json -Compress
""")
                self.assertTrue(found["Similar"])
                self.assertEqual(found["Kept"], state not in ("unlisted", "similar-name"))
                self.assertEqual(found["Freed"], state == "unlisted")
                expected_calls = [] if state in ("broken-runtime", "shared") else ["list"]
                if state == "listed":
                    expected_calls.append("uninstall")
                self.assertEqual(found["Calls"], expected_calls)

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

    def test_recorded_legacy_env_moves_automatically_and_second_run_is_a_noop(self):
        found = self.run_helpers(r"""
$old = Join-Path $Fixture "some conda\envs\$EnvVoice"
New-Item -ItemType Directory -Force -Path (Join-Path $old 'conda-meta') | Out-Null
[IO.File]::WriteAllText((Join-Path $old 'python.exe'), '')
[IO.File]::WriteAllText((Join-Path $old 'conda-meta\history'), '')
Save-RuntimePaths $proj $null $null (Join-Path $old 'python.exe') $null $null $null ''
function Test-EnvWorks($path) { return (Test-Path -LiteralPath (Join-Path $path 'python.exe')) }
function Test-MovedPart($move, $repairMemory) { return $true }
$before = @(Get-EnvSelector $EnvVoice)
$moves = @(Get-EnvMoves @())
New-Item -ItemType Directory -Force -Path $Layout.Runtime | Out-Null
$ok = Invoke-RuntimeMove $moves[0]
$again = @(Get-EnvMoves @())
@{ Prefix = $before; Mode = $moves[0].Mode; Ok = $ok; Old = (Test-Path -LiteralPath $old);
   Python = (Env-Python $EnvVoice); Again = $again.Count; Journal = (Test-Path -LiteralPath $MoveJournal) } |
    ConvertTo-Json -Compress
""")
        new = self.tmp / "Chosen folder" / "runtime" / "envs" / "GPTSoVits-test"
        self.assertEqual(found["Prefix"], ["-p", str(new)])
        self.assertEqual(found["Mode"], "rename")
        self.assertTrue(found["Ok"])
        self.assertFalse(found["Old"])
        self.assertEqual(Path(found["Python"]), new / "python.exe")
        self.assertEqual(found["Again"], 0)
        self.assertFalse(found["Journal"])

    def test_project_update_preflight_keeps_old_runtime_when_code_is_skipped(self):
        source = _INSTALLER.read_text(encoding="utf-8").split("\nif ($HardwareCheckOnly) {", 1)[1]
        gate = source.index("if (-not (Test-ProjectUpdateBeforeMigration $proj $updateTarget))")
        self.assertLess(gate, source.index("\n    Repair-MoveJournal"))
        self.assertLess(gate, source.index("\n    $moves = @()"))
        self.assertLess(gate, source.index("\n    Save-RuntimePaths $proj $amPy"))
        self.assertLess(gate, source.index("\n                $freedGb += Invoke-LegacyCleanup"))
        self.assertIn("$decision = Get-ProjectUpdateDecision $proj $target", source)
        for scenario in ("other-branch", "dirty", "diverged", "main", "launcher", "legacy", "pinned"):
            with self.subTest(scenario=scenario):
                found = self.run_helpers(f"$scenario = '{scenario}'\n" + r"""
$EnvApp = "amadeus-$scenario"
$EnvNames.app = $EnvApp
$proj = Join-Path $InstallDir ('Project-' + $scenario)
$old = Join-Path $Fixture "legacy-$scenario\$EnvApp"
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

    def test_old_env_moves_and_broken_env_is_retired_only_after_rebuild(self):
        found = self.run_helpers(r"""
$base = Join-Path $Fixture 'miniconda3'
$oldApp = Join-Path $base "envs\$EnvApp"
$oldVoice = Join-Path $base "envs\$EnvVoice"
$newApp = Join-Path $Layout.Envs $EnvApp
$newVoice = Join-Path $Layout.Envs $EnvVoice
New-Item -ItemType Directory -Force -Path $Layout.Runtime, (Join-Path $base 'Scripts'),
    (Join-Path $oldApp 'conda-meta'), (Join-Path $oldVoice 'conda-meta') | Out-Null
[IO.File]::WriteAllText((Join-Path $base 'Scripts\conda.exe'), '')
[IO.File]::WriteAllText((Join-Path $oldApp 'conda-meta\history'), '')
[IO.File]::WriteAllText((Join-Path $oldVoice 'conda-meta\history'), '')
[IO.File]::WriteAllText((Join-Path $oldApp 'python.exe'), 'working')
[IO.File]::WriteAllText((Join-Path $oldVoice 'python.exe'), 'broken')
function Test-PythonPrefix($python, $prefix) {
    return ((Split-Path $python -Parent) -eq $prefix -and [IO.File]::ReadAllText($python) -eq 'working')
}
function Test-EnvWorks($path) { return (Test-Path -LiteralPath (Join-Path $path 'python.exe')) }
function Test-AppSmoke($python, $project) { return $false }
function Get-TorchStatus($python, $build) { return @{ Ready = $false } }
function Test-PythonModules($python, $modules) { return ([IO.File]::ReadAllText($python) -eq 'voice-ready') }
function Invoke-CondaCreate($name, $py) {
    $target = Join-Path $Layout.Envs $name
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    [IO.File]::WriteAllText((Join-Path $target 'python.exe'), 'working')
    $global:LASTEXITCODE = 0
}
$appMoved = Invoke-RuntimeMove (New-RuntimeMove 'app' $oldApp $newApp)
$move = New-RuntimeMove 'voice' $oldVoice $newVoice
$voiceMoved = Invoke-RuntimeMove $move
$rolledBack = (Test-Path -LiteralPath $oldVoice) -and -not (Test-Path -LiteralPath $newVoice)
Save-ReplacedEnv $move
Ensure-Env $EnvVoice
$voicePython = Env-Python $EnvVoice
Remove-ReplacedEnv voice (Test-PythonModules $voicePython @())
$keptBeforeSmoke = Test-Path -LiteralPath $oldVoice
[IO.File]::WriteAllText($voicePython, 'voice-ready')
Remove-ReplacedEnv voice (Test-PythonModules $voicePython @())
@{ AppMoved = $appMoved; AppReady = (Test-AppSmoke (Join-Path $newApp 'python.exe') $proj);
    AppSource = (Test-Path -LiteralPath $oldApp); VoiceMoved = $voiceMoved; RolledBack = $rolledBack;
    KeptBeforeSmoke = $keptBeforeSmoke; VoiceSource = (Test-Path -LiteralPath $oldVoice);
    CondaBase = (Test-Path -LiteralPath (Join-Path $base 'Scripts\conda.exe')) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found, {
            "AppMoved": True, "AppReady": False, "AppSource": False,
            "VoiceMoved": False, "RolledBack": True, "KeptBeforeSmoke": True,
            "VoiceSource": False, "CondaBase": True,
        })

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
$condaMove = Get-CondaMove $false
if ($scenario -eq 'marker') {
    [IO.Directory]::Move($source, ($source + '.amadeus-moved'))
    Save-MoveJournal (New-RuntimeMove 'node' $source $move.To 'copy') 'committed'
    Repair-MoveJournal
}
@{ Mode = $move.Mode; Ok = $ok; Old = (Test-Path -LiteralPath $source);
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
        self.assertEqual(found["Old"], shared)
        self.assertEqual(found["OldContent"], "original" if shared else None)
        self.assertEqual(found["New"], "original")
        self.assertEqual(found["CopyBytes"], len("original") if shared else 0)
        self.assertEqual(found["CondaMove"], not shared)
        self.assertTrue(found["CondaExists"])
        self.assertEqual(found["Again"], 0)
        self.assertFalse(found["Journal"])

    def test_shared_marker_copies_legacy_tools_and_keeps_the_base(self):
        self.check_legacy_tools("marker", shared=True)

    def test_shared_env_var_copies_legacy_tools_and_keeps_the_base(self):
        self.check_legacy_tools("env", shared=True)

    def test_without_shared_switch_legacy_tools_are_moved(self):
        self.check_legacy_tools("none", shared=False)

    def test_conda_base_with_foreign_env_is_kept(self):
        found = self.run_helpers(r"""
$env:AMADEUS_SHARED_TOOLS = ''
function Get-CondaVersion($exe) {}
$condaScripts = Join-Path $LegacyCondaDir 'Scripts'
$foreignEnv = Join-Path $LegacyCondaDir 'envs\GPTSoVits-other'
New-Item -ItemType Directory -Force -Path $condaScripts | Out-Null
[IO.File]::WriteAllText((Join-Path $condaScripts 'conda.exe'), '')
$empty = Get-CondaMove $false
New-Item -ItemType Directory -Force -Path $foreignEnv | Out-Null
$foreign = Get-CondaMove $false
@{ Empty = $empty.From; Foreign = [bool]$foreign;
   EnvExists = (Test-Path -LiteralPath $foreignEnv) } | ConvertTo-Json -Compress
""")
        self.assertEqual(Path(found["Empty"]), self.tmp / ".amadeus-tools" / "miniconda3")
        self.assertFalse(found["Foreign"])
        self.assertTrue(found["EnvExists"])

    def test_owned_default_conda_with_probe_file_is_copied_then_uninstalled(self):
        found = self.run_helpers(r"""
$env:AMADEUS_SHARED_TOOLS = '0'
$scripts = Join-Path $DefaultCondaDir 'Scripts'
$envs = Join-Path $DefaultCondaDir 'envs'
$probe = Join-Path $envs '.conda_envs_dir_test'
$oldExe = Join-Path $scripts 'conda.exe'
$own = Join-Path $Layout.Conda 'Scripts\conda.exe'
$uninstaller = Join-Path $DefaultCondaDir 'Uninstall-Miniconda3.exe'
New-Item -ItemType Directory -Path $scripts, $envs, $Layout.Runtime -Force | Out-Null
[IO.File]::WriteAllText($oldExe, 'original base')
[IO.File]::WriteAllText($uninstaller, 'original uninstaller')
[IO.File]::WriteAllBytes($probe, [byte[]]@())
Save-RuntimePaths $proj $null $oldExe $null $null $null $null ''
function Get-CondaVersion($exe) { if (Test-Path -LiteralPath $exe) { return '25.1' } }
function Test-MovedPart($move, $repairMemory) {
    return ([IO.File]::ReadAllText($own) -eq 'original base')
}
function Install-MinicondaDirect { throw 'The old base should be reused' }
function Get-WingetExe { }
function Start-Process($FilePath, $ArgumentList, $WindowStyle, [switch]$Wait, [switch]$PassThru) {
    if ($FilePath -ne $uninstaller -or $ArgumentList -ne '/S' -or (Read-RuntimePath $proj 'conda_exe.txt') -ne $own) {
        throw 'The old base must be uninstalled after recording the runtime copy'
    }
    [IO.Directory]::Delete($DefaultCondaDir, $true)
    return @{ ExitCode = 0 }
}
$legacyEvidence = @{ CondaRoots = @($DefaultCondaDir) }
$unproven = [bool](Get-CondaMove @())
$env:AMADEUS_SHARED_TOOLS = '1'
$shared = [bool](Get-CondaMove $legacyEvidence.CondaRoots)
$env:AMADEUS_SHARED_TOOLS = '0'
$foreign = Join-Path $envs 'other-file.txt'
[IO.File]::WriteAllText($foreign, 'keep')
$fileKept = -not (Test-CondaEnvsEmpty $DefaultCondaDir) -and -not (Get-CondaMove $legacyEvidence.CondaRoots)
[IO.File]::Delete($foreign)
[IO.File]::WriteAllText($probe, 'not a zero-byte probe')
$nonemptyProbeKept = -not (Test-CondaEnvsEmpty $DefaultCondaDir) -and -not (Get-CondaMove $legacyEvidence.CondaRoots)
[IO.File]::WriteAllBytes($probe, [byte[]]@())
$move = Get-CondaMove $legacyEvidence.CondaRoots
$copied = Invoke-RuntimeMove $move
$oldStillRegistered = Test-Path -LiteralPath $uninstaller -PathType Leaf
$recorded = Read-RuntimePath $proj 'conda_exe.txt'
Remove-LegacyMiniconda $proj $DefaultCondaDir
@{ Shared = $shared; Unproven = $unproven; FileKept = $fileKept; NonemptyProbeKept = $nonemptyProbeKept;
   Mode = $move.Mode; Copied = $copied; OldStillRegistered = $oldStillRegistered;
   Recorded = $recorded; Old = (Test-Path -LiteralPath $DefaultCondaDir); New = (Test-Path -LiteralPath $own) } |
   ConvertTo-Json -Compress
""")
        self.assertEqual(found, {
            "Shared": False, "Unproven": False, "FileKept": True, "NonemptyProbeKept": True,
            "Mode": "shared", "Copied": True, "OldStillRegistered": True,
            "Recorded": str(self.tmp / "Chosen folder" / "runtime" / "miniconda3" / "Scripts" / "conda.exe"),
            "Old": False, "New": True,
        })

    def test_miniconda_uninstall_waits_before_measuring_and_reporting_space(self):
        for scenario in ("winget", "registered", "timeout"):
            with self.subTest(scenario=scenario):
                found = self.run_helpers(f"$scenario = '{scenario}'\n" + r"""
$env:AMADEUS_SHARED_TOOLS = '0'
$proj = Join-Path $InstallDir 'Amadeus-Project'
$ModelsDir = Join-Path $InstallDir 'models'
$TierTable = '{"models":{}}' | ConvertFrom-Json
$EmbedCacheFolder = 'hub\embedder'
$oldConda = Join-Path $DefaultCondaDir 'Scripts\conda.exe'
$oldPython = Join-Path $DefaultCondaDir 'python.exe'
$uninstaller = Join-Path $DefaultCondaDir 'Uninstall-Miniconda3.exe'
$own = Join-Path $Layout.Conda 'Scripts\conda.exe'
$emptyFfmpeg = Join-Path $Fixture 'empty-ffmpeg'
New-Item -ItemType Directory -Force -Path (Split-Path $oldConda), (Split-Path $own), $emptyFfmpeg | Out-Null
[IO.File]::WriteAllText($oldConda, 'old conda')
[IO.File]::WriteAllText($oldPython, 'old python')
[IO.File]::WriteAllText($uninstaller, 'old uninstaller')
[IO.File]::WriteAllText($own, 'own conda')
$before = Measure-TreeGb $DefaultCondaDir
$script:calls = @()
$script:messages = @()
$script:polls = 0
if ($scenario -eq 'timeout') { $MinicondaUninstallTimeoutSeconds = 0 }
function Get-HfHome { return $Layout.HfHome }
function Log($message, $color) { $script:messages += $message }
function Get-CondaVersion($exe) { if (Test-Path -LiteralPath $exe) { return [version]'25.1' } }
function Get-WingetExe { if ($scenario -ne 'registered') { 'winget-stub' } }
function Test-WingetMinicondaTarget($path) { return $path -eq $uninstaller }
function Invoke-Tool($label, $exe, $arguments, [switch]$LogOnly) {
    $script:calls += $arguments[2]
    $global:LASTEXITCODE = if ($arguments[2] -eq 'Anaconda.Miniconda3') { 0 } else { $WingetNoApplicationsFound }
}
function Start-Process($FilePath, $ArgumentList, $WindowStyle, [switch]$Wait, [switch]$PassThru) {
    if ($FilePath -ne $uninstaller) { throw 'Unexpected uninstall target' }
    $script:calls += 'registered uninstaller'
    if ($scenario -eq 'timeout') { [IO.Directory]::Delete($DefaultCondaDir, $true) }
    return @{ ExitCode = 0 }
}
function Start-Sleep($Milliseconds) {
    $script:polls++
    switch ($script:polls) {
        1 { [IO.File]::Delete($oldConda) }
        2 { [IO.File]::Delete($oldPython) }
        3 {
            [IO.Directory]::Delete($DefaultCondaDir, $true)
            if ($scenario -eq 'registered') { [IO.Directory]::CreateDirectory($DefaultCondaDir) | Out-Null }
        }
        default { throw 'Unexpected additional poll' }
    }
}
$freed = Invoke-LegacyCleanupStep 'Old Miniconda' @($DefaultCondaDir) { Remove-LegacyMiniconda $proj $DefaultCondaDir }
$cleanupMessages = @($messages)
$script:messages = @()
Show-InstallSummary $proj $null $null $null $true @($DefaultCondaDir) @($emptyFfmpeg) $freed
@{ Calls = $calls; Polls = $polls; ReleasedAll = ($freed -eq $before -and $freed -gt 0);
   RootExists = (Test-Path -LiteralPath $DefaultCondaDir); Cleanup = $cleanupMessages; Summary = $messages } |
   ConvertTo-Json -Compress
""")
                expected = {
                    "winget": ["Anaconda.Miniconda3"],
                    "registered": ["registered uninstaller"],
                    "timeout": ["Anaconda.Miniconda3", "ContinuumAnalytics.Miniconda3", "registered uninstaller"],
                }[scenario]
                self.assertEqual(found["Calls"], expected)
                self.assertEqual(found["Polls"], 0 if scenario == "timeout" else 3)
                self.assertEqual(found["RootExists"], scenario == "registered")
                self.assertTrue(found["ReleasedAll"])
                self.assertIn("  Waiting for the old Miniconda uninstaller to finish...", found["Cleanup"])
                self.assertNotIn("Note:", "\n".join(found["Cleanup"]))
                self.assertNotIn("GB is outside it", "\n".join(found["Summary"]))
                self.assertNotIn("Windows Settings > Apps", "\n".join(found["Summary"]))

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
function Test-MovedPart($move, $repairMemory) {
    $script:sawRepair = $repairMemory -and ([IO.File]::ReadAllText($cfg).Contains("home = $new"))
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
Save-MoveJournal $move 'committed'
Repair-MoveJournal
Repair-MoveJournal
@{ RolledBack = $rolledBack; CopyBytes = ($gb * 1GB); Old = (Test-Path -LiteralPath $old);
   New = [IO.File]::ReadAllText((Join-Path $new 'python.exe'));
   Journal = (Test-Path -LiteralPath $MoveJournal) } | ConvertTo-Json -Compress
""")
        self.assertTrue(found["RolledBack"])
        self.assertEqual(found["CopyBytes"], len("original"))
        self.assertFalse(found["Old"])
        self.assertEqual(found["New"], "original")
        self.assertFalse(found["Journal"])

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
Start-InstallScratch $Layout
$values = @($env:TEMP, $env:TMP, $env:TMPDIR, $env:PIP_CACHE_DIR, $env:UV_CACHE_DIR, $env:npm_config_cache, $env:CONDA_PKGS_DIRS)
Stop-InstallRun
@{ During = $values; RestoredPip = $env:PIP_CACHE_DIR; RestoredConda = $env:CONDA_PKGS_DIRS;
   TempExists = (Test-Path -LiteralPath $Layout.Temp); CacheExists = (Test-Path -LiteralPath $Layout.Cache) } |
   ConvertTo-Json -Compress
""")
        downloads = self.tmp / "Chosen folder" / "downloads"
        self.assertEqual(found["During"], [
            *[str(downloads / "temp")] * 3,
            str(downloads / "cache" / "pip"),
            str(downloads / "cache" / "uv"),
            str(downloads / "cache" / "npm"),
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
    if ($LiteralPath -eq $Layout.Temp) {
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
                self.assertFalse(found["CacheExists"])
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
@{ Match = @(Find-CorruptPackageDirs $log $cache) } | ConvertTo-Json -Compress
""")
        self.assertEqual(found["Match"], [
            str(self.tmp / "Chosen folder" / "downloads" / "cache" / "conda-pkgs" / "pip-test"),
        ])
