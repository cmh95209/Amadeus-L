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
    'Env-Python', 'Invoke-CondaCreate', 'Invoke-PipInEnv', 'Get-ToolTail',
    'Get-EnvMoves', 'Read-RuntimePath', 'Find-LegacyEnvPath', 'Find-EnvPathIn', 'Get-SpaceItem',
    'Get-InstallDrive', 'Measure-InstallSpace', 'Get-VoiceSpace',
    'Save-RuntimePaths', 'Start-InstallScratch', 'Stop-InstallRun', 'Find-CorruptPackageDirs',
    'Get-MoveSpace', 'Get-TreeManifest', 'Copy-VerifiedTree', 'Test-PathUnder', 'Assert-OrdinaryPath',
    'Set-AtomicBytes', 'New-RuntimeMove', 'Save-MoveJournal', 'Assert-MovePaths', 'Remove-MoveDirectory',
    'Complete-RuntimeMove', 'Repair-MoveJournal', 'Invoke-RuntimeMove', 'Restore-MoveFiles',
    'Get-MemoryVenvPaths', 'Get-ActiveMemoryVenvPaths', 'Get-MemoryVenvHome',
    'Update-PrefixFile', 'Quote-PythonShebang', 'Update-PythonPrefix',
    'Test-SharedAmadeusTools', 'Get-ToolMoves', 'Get-CondaMove',
    'Select-AppLanguage', 'Invoke-LlmChoice', 'Update-KeptChoice', 'Confirm-NewDefaults', 'Offer-StartAmadeus')
$defs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $names -contains $n.Name }, $true)
if (@($defs).Count -ne $names.Count) { throw 'Installer helpers missing' }
$sizes = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $n.Left.Extent.Text -eq '$InstallGb' }, $true)
$helpers = @($sizes.Extent.Text) + @($defs | ForEach-Object { $_.Extent.Text })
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
