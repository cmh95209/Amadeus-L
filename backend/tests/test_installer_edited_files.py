"""An update with edited, missing and clashing program files, through each installer's own STEP 3 functions."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
_GIT = shutil.which("git")
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None
_BASH = shutil.which("bash") if os.name != "nt" else None

BASH = r'''
set -eu
source "$1"
INSTALL_DIR="$2"; PROJ="$2/Amadeus-Project"; INSTALL_SCRATCH="$2/scratch"; PYTHON="$3"
BRANCH=main; LEGACY_BRANCH=old-main
update_revision="$(git -C "$PROJ" rev-parse origin/main)"; update_target=origin/main; project_update_repair=""
log() { printf '%s\n' "$*"; }
native() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi; }
move_python() { shift; "$PYTHON" -I -S -B "$(native "$INSTALL_SCRATCH/update-recovery.py")" "$@"; }
if ! check_project_update allow-repair; then echo "STOPPED: $project_update_reason"; exit 0; fi
echo "REPAIR=$project_update_repair"
if [ -n "$project_update_repair" ]; then
    move_python update-state begin "$(native "$INSTALL_DIR")" "$$" "$(native "$(type -P git)")" "$update_revision" repair
fi
check_project_update || { echo "STOPPED LATE: $project_update_reason"; exit 0; }
git -C "$PROJ" merge --ff-only --quiet "$update_revision"
echo UPDATED
'''
BASH_FUNCTIONS = ("project_personal_paths", "only_project_commits", "check_project_update", "project_update_clashes",
                  "check_project_repair")

POWERSHELL = r'''
param($Installer, $InstallDir, $Python)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$names = @('Get-ProjectUpdateDecision', 'Test-ProjectUpdateClash', 'Resolve-Exe', 'Test-RewrittenHistory')
$defs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $names -contains $n.Name }, $true)
if (@($defs).Count -ne $names.Count) { throw 'Installer update helpers missing' }
. ([scriptblock]::Create((($defs | ForEach-Object { $_.Extent.Text }) -join "`n")))
$Branch = 'main'; $LegacyBranch = 'old-main'; $FromLauncher = $false
$proj = Join-Path $InstallDir 'Amadeus-Project'
$helper = Join-Path $InstallDir 'helper.py'
function Log($text, $color){ Write-Output "$text" | Out-Host }
function Save-UpdateRecoveryHelper($git, $proj, $target){
    [IO.File]::WriteAllLines($helper, [string[]]@(& $git -C $proj show "$($target):scripts/installer_state.py"))
}
function Invoke-InstallState([string[]]$arguments){
    $messages = @(& $Python -I -S -B $helper @arguments 2>&1); $code = $LASTEXITCODE
    foreach ($line in $messages) { Log "$line" }
    if ($code -ne 0) { throw 'checkpoint failed' }
}
$git = Resolve-Exe 'git'
$target = (& $git -C $proj rev-parse origin/main | Out-String).Trim()
$decision = Get-ProjectUpdateDecision $proj $target -AllowRepair
if ($decision.Action -eq 'skip') { "STOPPED: $($decision.Reason)"; exit 0 }
"REPAIR=$(if ($decision.Repair) { 1 })"
if ($decision.Repair) { Invoke-InstallState @('begin', $InstallDir, "$PID", $git, $target, 'repair') }
$decision = Get-ProjectUpdateDecision $proj $target
if ($decision.Action -eq 'skip') { "STOPPED LATE: $($decision.Reason)"; exit 0 }
& $git -C $proj merge --ff-only --quiet $target
if ($LASTEXITCODE -eq 0) { 'UPDATED' }
'''


class EditedFilesUpdate:
    """The same story for every installer."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="amadeus-edited-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.install = Path(temporary.name).resolve() / "Amadeus home"
        self.project = self.install / "Amadeus-Project"
        source = self.install.parent / "source"
        (self.install / "runtime").mkdir(parents=True)
        (self.install / "scratch").mkdir()
        (source / "scripts").mkdir(parents=True)
        (source / "backend/data").mkdir(parents=True)
        self.git(source, "init", "-q", "-b", "main")
        for name in ("edited.py", "missing.py", "data/personality.txt"):
            (source / "backend" / name).write_bytes(b"v1\n")
        shutil.copyfile(SCRIPTS / "installer_state.py", source / "scripts/installer_state.py")
        self.commit(source, "v1")
        self.git(source.parent, "clone", "-q", "-c", "core.autocrlf=false", str(source), str(self.project))
        for name in ("edited.py", "missing.py", "new one.py"):
            (source / "backend" / name).write_bytes(b"v2\n")
        self.commit(source, "v2")
        self.git(self.project, "fetch", "-q", "origin")

    def git(self, folder, *args):
        return subprocess.run([_GIT, "-C", str(folder), *args], check=True, capture_output=True).stdout

    def commit(self, folder, message):
        self.git(folder, "-c", "core.autocrlf=false", "add", ".")
        self.git(folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message)

    def file(self, name):
        return self.project / "backend" / name

    def saved(self):
        return {path.name: path.read_bytes() for path in (self.install / "my-edits").rglob("*") if path.is_file()}

    def test_plain_update_needs_no_repair(self):
        self.file("data/personality.txt").write_bytes(b"mine\n")
        self.file("extra.py").write_bytes(b"mine\n")
        output = self.update()
        self.assertIn("UPDATED", output)
        self.assertNotIn("REPAIR=1", output)
        self.assertFalse((self.install / "my-edits").exists())

    def test_edited_missing_and_clashing_files(self):
        self.file("edited.py").write_bytes(b"my edit\n")
        self.file("missing.py").unlink()
        self.file("new one.py").write_bytes(b"my file\n")
        self.file("data/personality.txt").write_bytes(b"mine\n")
        output = self.update()
        self.assertIn("UPDATED", output)
        self.assertIn("my-edits", output)
        for name in ("edited.py", "missing.py", "new one.py"):
            self.assertEqual(self.file(name).read_bytes(), b"v2\n")
        self.assertEqual(self.file("data/personality.txt").read_bytes(), b"mine\n")
        self.assertEqual(self.saved(), {"edited.py": b"my edit\n", "new one.py": b"my file\n"})

    def test_only_a_clashing_file(self):
        self.file("new one.py").write_bytes(b"my file\n")
        self.assertIn("UPDATED", self.update())
        self.assertEqual(self.saved(), {"new one.py": b"my file\n"})

    def test_own_commit_still_stops_with_the_edit_untouched(self):
        self.file("edited.py").write_bytes(b"committed\n")
        self.commit(self.project, "mine")
        self.file("edited.py").write_bytes(b"my edit\n")
        self.assertIn("STOPPED:", self.update())
        self.assertEqual(self.file("edited.py").read_bytes(), b"my edit\n")
        self.assertFalse((self.install / "my-edits").exists())

    def test_own_branch_still_stops(self):
        self.git(self.project, "checkout", "-q", "-b", "my-branch")
        self.file("edited.py").write_bytes(b"my edit\n")
        self.assertIn("STOPPED:", self.update())
        self.assertEqual(self.file("edited.py").read_bytes(), b"my edit\n")


class BashUpdate(EditedFilesUpdate):
    INSTALLER = ""

    def update(self):
        text = (SCRIPTS / self.INSTALLER).read_text(encoding="utf-8")
        functions = []
        for name in BASH_FUNCTIONS:
            start = text.index(f"\n{name}() {{\n")
            functions.append(text[start:text.index("\n}\n", start) + 3])
        folder = self.install.parent
        (folder / "functions.sh").write_bytes("".join(functions).encode())
        (folder / "run.sh").write_bytes(BASH.encode())
        run = subprocess.run([_BASH, (folder / "run.sh").as_posix(), (folder / "functions.sh").as_posix(),
                              self.install.as_posix(), Path(sys.executable).as_posix()],
                             capture_output=True, text=True, timeout=180)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return run.stdout


@unittest.skipUnless(_BASH and _GIT, "bash + git needed")
class LinuxEditedFiles(BashUpdate, unittest.TestCase):
    INSTALLER = "install_linux.sh"


@unittest.skipUnless(_BASH and _GIT, "bash + git needed")
class MacEditedFiles(BashUpdate, unittest.TestCase):
    INSTALLER = "install_macos.sh"


@unittest.skipUnless(_POWERSHELL and _GIT, "Windows PowerShell + git needed")
class WindowsEditedFiles(EditedFilesUpdate, unittest.TestCase):
    def update(self):
        script = self.install.parent / "run.ps1"
        script.write_text(POWERSHELL, encoding="utf-8-sig")
        env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
        run = subprocess.run([_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                              str(SCRIPTS / "install_windows.ps1"), str(self.install), sys.executable],
                             capture_output=True, text=True, timeout=180, env=env)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return run.stdout


if __name__ == "__main__":
    unittest.main()
