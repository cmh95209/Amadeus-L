"""Offline checks for the Linux and Mac installers' disk and runtime paths."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_installer_macos_llm import _BASH, _posix

ROOT = Path(__file__).resolve().parents[2]
MOVE_QUESTION = "Move her tools into the Amadeus folder? (Y/N, Enter = {default}): "
INSTALLERS = (ROOT / "scripts/install_linux.sh", ROOT / "scripts/install_macos.sh")
STARTS = tuple(ROOT / name for name in (
    "start_linux.sh", "start_linux_no_model.sh", "start_macos.command", "start_macos_no_model.command",
))


def script_text(path):
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def layout(path):
    text = script_text(path)
    block = text.split("# >>> INSTALL LAYOUT FUNCTIONS", 1)[1]
    return block.split("\n", 1)[1].split("# <<< INSTALL LAYOUT FUNCTIONS", 1)[0]


class LayoutStructureTests(unittest.TestCase):
    def test_shared_install_layout(self):
        self.assertEqual(layout(INSTALLERS[0]), layout(INSTALLERS[1]))
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                code = script_text(path)
                preflight = code.index("\ncheck_install_space\n")
                self.assertLess(preflight, code.index("\nstart_background_downloads\n"))
                self.assertLess(preflight, code.index("\nstep 2 "))
                project_check = code.index('! preflight_project_update; then exit')
                self.assertLess(project_check, code.index("\nplan_install_layout\n"))
                self.assertLess(project_check, code.index("\nmove_tool_files ||"))
                self.assertIn('check_project_update || project_update_failed', code)
                self.assertIn('create -p "$stage"', code)
                self.assertIn('finish_part_replacement "$stage" "$prefix" rebase', code)
                self.assertIn('HF_HOME="$EMBED_HOME" HF_HUB_CACHE="$EMBED_HOME/hub"', code)
                self.assertNotIn("--move-to-install-dir", code)
                self.assertLess(code.index("\nwrite_runtime ||"), code.index("\nwrite_layout_marker ||"))
                self.assertLess(code.index("\nwrite_runtime ||"), code.index("\nfinish_install_update\n"))
                self.assertLess(code.index("\nfinish_install_update\n"), code.index("\nretire_outside_installs\n"))
                self.assertLess(code.index("\nfinish_install_update\n"), code.index('\nif install_local_llm "$PROJ";'))
                self.assertLess(code.index("\nwrite_layout_marker ||"), code.index("\nshow_remaining_model_cache\n"))
                head_check = code.index('head_revision="$(git -C')
                self.assertLess(code.index("\ncheck_install_space\n"), head_check)
                self.assertLess(head_check, code.index("\nmove_tool_files ||"))
                legacy_plan = code.index("\nstage_conda_evidence_helper\n")
                checkout_tools = code.index("\nprepare_checkout_tools\nsetup_git_tools checkout\n")
                clone = code.index('clone_or_update "${SOURCE_DIR:-$REPO_URL}" "$PROJ" "$BRANCH"', checkout_tools)
                self.assertLess(legacy_plan, preflight)
                self.assertLess(preflight, checkout_tools)
                self.assertLess(checkout_tools, clone)
                self.assertLess(clone, code.index('\nexport PATH="$CHECKOUT_BASE_PATH"\nmove_tool_files ||'))

    def test_start_scripts_prefer_runtime_paths_and_keep_legacy_fallback(self):
        for path in (STARTS[0], STARTS[2]):
            with self.subTest(start=path.name):
                code = script_text(path)
                self.assertIn('add_tools_path "$HOME/.amadeus-tools"', code)
                self.assertLess(code.index('add_tools_path "$(runtime_value tools_dir)"'),
                                code.index('add_tools_path "$RUNTIME_ROOT/tools"'))
                self.assertLess(code.index('$RUNTIME_ROOT/miniconda3/bin/conda'),
                                code.index('$(runtime_value conda_exe)'))
                self.assertLess(code.index('$RUNTIME_ROOT/envs/amadeus$suffix/bin/python'),
                                code.index('$(runtime_value app_python)'))
                self.assertIn('python -c \'import sys; print(sys.executable)\'', code)
                self.assertIn('bash "$UPDATER" "$INSTALL_DIR" --from-launcher', code)
                self.assertIn('rm -f "$PENDING" "$PENDING_ARGS" "$UPDATER"', code)
                self.assertIn("Trying to start Amadeus from this folder.", code)
                self.assertNotIn("starting the version you had", code)
        self.assertIn('/start_linux.sh" --no-model "$@"', script_text(STARTS[1]))
        self.assertIn('/start_macos.command" --no-model "$@"', script_text(STARTS[3]))


@unittest.skipUnless(_BASH, "bash not available")
class LayoutShellTests(unittest.TestCase):
    def test_bash_syntax(self):
        for path in INSTALLERS + STARTS:
            with self.subTest(script=path.name):
                result = subprocess.run(
                    [_BASH, "-n"], input=script_text(path).encode("utf-8"), capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))

    def assert_update_arguments(self, path, record, extra_args):
        code = script_text(path)
        start = code.index("\nrun_updater() {\n")
        end = code.index("\n}\n", start) + len("\n}\n")
        script = r'''
set -u
PENDING_ARGS="$1"; START_PATH="$PATH"; UPDATER=staged-installer; INSTALL_DIR="install folder"
bash() { printf '%s\n' "$@"; }
''' + code[start:end] + "run_updater\n"
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="update-args-test-") as folder:
            handoff = Path(folder) / "pending_update_args.txt"
            if record is not None:
                handoff.write_bytes(record.encode("utf-8"))
            result = subprocess.run([_BASH, "-s", "--", _posix(handoff)], input=script.encode("utf-8"),
                                    capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(result.stdout.decode("utf-8").splitlines(),
                         ["staged-installer", "install folder", "--from-launcher", *extra_args])

    def test_start_update_arguments_keep_default_and_forward_safe_overrides(self):
        self.assert_update_arguments(STARTS[0], None, [])
        self.assert_update_arguments(STARTS[2], None, [])
        self.assert_update_arguments(STARTS[0], "release/test\t", ["--branch", "release/test"])
        self.assert_update_arguments(STARTS[2], "release/test\t/local source (test)",
                                     ["--branch", "release/test", "--source", "/local source (test)"])

    def test_start_update_arguments_reject_entire_unsafe_record(self):
        self.assert_update_arguments(STARTS[0], "release/test\t/local\nsource", [])
        self.assert_update_arguments(STARTS[2], "release/test\t/local;source", [])
        self.assert_update_arguments(STARTS[2], "release/test\t/local\0source", [])
        self.assert_update_arguments(STARTS[0], "-test\t/local source", [])

    def run_layout(self, body, installer=INSTALLERS[0]):
        with tempfile.TemporaryDirectory(prefix="amadeus_unix_layout_") as folder:
            source = script_text(installer)
            tunables = source.split("# TUNABLES  One-time installation space in GB (decimal).\n", 1)[1]
            tunables = tunables.split("\n\n", 1)[0] + "\n"
            script = r"""
set -uo pipefail
HOME="$1/home"; INSTALL_DIR="$1/install folder"
PROJ="$INSTALL_DIR/Amadeus-Project"; INSTALL_LOG="$INSTALL_DIR/install_log.txt"
RUNTIME_REPAIR_HELPER="$3/scripts/runtime_repair.py"
CM_DIR="$PROJ/memory_sidecar"; CM_BACKUP="$CM_DIR/.amadeus-venv-backup"
VOICE_ENV=GPTSoVITS; INSTALL_OS="$(uname -s)"
EMBED_MODEL_DIR=hub/models--Qwen--Qwen3-Embedding-0.6B
existing_install=1
mkdir -p "$HOME" "$INSTALL_DIR"
unset HF_HOME HF_HUB_CACHE HUGGINGFACE_HUB_CACHE XDG_CACHE_HOME AMADEUS_SHARED_TOOLS
log() { printf '%s\n' "$1"; }
die() { printf 'ERROR %s\n' "$1"; exit 1; }
""" + tunables + layout(installer) + body
            # Windows text-mode subprocess stdin turns LF back into CRLF.
            result = subprocess.run(
                [_BASH, "-s", "--", _posix(folder), _posix(sys.executable), _posix(str(ROOT))],
                input=script.encode("utf-8"), capture_output=True, timeout=120,  # 15 s alone; slower under the 4-core full suite
            )
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, output + result.stderr.decode("utf-8", errors="replace"))
        return output

    def test_dated_install_history_records_interrupted_run_and_keeps_ten_copies(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
set -e
INSTALLER_VERSION=v3.3.1
date() { if [ "$1" = +%s ]; then printf '1796029392\n'; else command date "$@"; fi; }
mkdir -p "$INSTALL_DIR/downloads"
printf 'previous platform log\n' >"$INSTALL_DIR/install_linux.log"
archive_legacy_install_log "$INSTALL_DIR/install_linux.log"
start_install_history
printf 'pre-checkout failure\n' >>"$INSTALL_LOG"
finish_install_history 1
mkdir -p "$PROJ/.git"
start_install_history
printf 'interrupted log\n' >>"$INSTALL_LOG"
for run in {1..11}; do
    start_install_history
    if [ "$run" -eq 1 ]; then mark_repair_history; fi
    printf 'Removed: pip cache (1 MB, path)\nLeft to remove: Git (needs approval)\n' >>"$INSTALL_LOG"
    if [ "$run" -eq 11 ]; then
        printf 'Removed: legacy installer settings (a)\nRemoved: legacy installer settings (b)\n' >>"$INSTALL_LOG"
        for item in c1 c2 c3 c4 c5 Git; do printf 'Removed: %s (x)\n' "$item" >>"$INSTALL_LOG"; done
    fi
    printf 'run %s\n' "$run" >>"$INSTALL_LOG"
    finish_install_history 0
done
"$2" -I -B - "$PROJ" "$INSTALL_LOG" <<'PY'
import json
from pathlib import Path
import sys

project, log = map(Path, sys.argv[1:])
folder = project / 'logs/install-history'
print(json.dumps({
    'entries': (folder / 'install-history.txt').read_text().splitlines(),
    'archives': sorted(path.name for path in folder.glob('install_log_*.txt')),
    'latest': (project / 'logs/install_log.txt').read_text(),
    'canonical': log.read_text(),
    'staged': (project.parent / 'downloads/.install-history').exists(),
    'legacy': [path.read_text() for path in project.parent.glob('install_linux_legacy.mtime.*')],
}))
PY
""", installer)
                found = json.loads(output)
                self.assertEqual(len(found["entries"]), 13)
                self.assertEqual(len({line.split(" | ", 1)[0] for line in found["entries"]}), 13)
                for line, status in zip(found["entries"], ("fresh | failed", "update | interrupted", "repair | success")):
                    self.assertIn(f"v3.3.1 | {status} |", line)
                self.assertIn("Removed: pip cache, Left to remove: Git", found["entries"][-1])
                # Repeats are dropped BEFORE the 8-item cap (rz8: a repeated "settings" line pushed out "Removed: Git"),
                # and what the cap leaves out is counted.
                self.assertTrue(found["entries"][-1].endswith(
                    "Removed: legacy installer settings, Removed: c1, Removed: c2, Removed: c3, Removed: c4, Removed: c5, "
                    "and 1 more (see the log)"), found["entries"][-1])
                self.assertEqual(len(found["archives"]), 10)
                self.assertEqual(found["legacy"], ["previous platform log\n"])
                for name in found["archives"]:
                    self.assertRegex(name, r"^install_log_\d{4}-\d{2}-\d{2}_\d{6}\.txt$")
                self.assertEqual(found["latest"], found["canonical"])
                self.assertTrue(found["latest"].endswith("run 11\n"))
                self.assertFalse(found["staged"])

    def test_storage_summary_lists_external_conda_and_kept_tools_only_when_present(self):
        output = self.run_layout(r"""
tee_to() { cat; }
app_py="$2"
HOME_ROOT="$HOME"
CONDA_HOME="$INSTALL_DIR/runtime/miniconda3"
mkdir -p "$CONDA_HOME"
show_install_storage
CONDA_HOME="$HOME/miniconda3"
mkdir -p "$CONDA_HOME" "$HOME/.amadeus-tools"
dd if=/dev/zero of="$CONDA_HOME/conda" bs=1024 count=64 2>/dev/null
dd if=/dev/zero of="$HOME/.amadeus-tools/node" bs=1024 count=64 2>/dev/null
KEEP_OUTSIDE=1
KEPT_TOOLS_DIR="$HOME/.amadeus-tools"
show_install_storage
""")
        default, updated, outside, keep = output.splitlines()
        self.assertIn("Amadeus uses about 0.0 GB in ", default)
        self.assertEqual(default, updated)
        self.assertIn("About 0.0 GB is outside it: ", outside)
        self.assertIn("miniconda3 (0.0 GB)", outside)
        self.assertIn(".amadeus-tools (0.0 GB)", outside)
        self.assertEqual(keep, "  Your tools stay in your user folder. To move them into Amadeus's folder and free 0.0 GB, "
                               "run the Amadeus installer again and answer Y.")

    def test_project_update_preflight_keeps_old_tools_and_runtime_records_when_code_is_skipped(self):
        for scenario in ("other-branch", "dirty", "diverged", "main", "launcher", "legacy", "pinned"):
            with self.subTest(scenario=scenario):
                output = self.run_layout(f"scenario={scenario}\n" + r"""
BRANCH=main LEGACY_BRANCH=feature/character-memory-spike FROM_LAUNCHER=0
if [ "$scenario" = launcher ]; then BRANCH=release/test FROM_LAUNCHER=1; fi
# Keep this preflight fixture independent of native symlink support.
HOME="$INSTALL_DIR/home"
mkdir -p "$HOME"
HOME_ROOT="$(cd "$HOME" && pwd -P)"
RUNTIME_ROOT="$(cd "$INSTALL_DIR" && pwd -P)/runtime"
TOOLS_DIR="$RUNTIME_ROOT/tools"
OLD_TOOLS_DIR="$HOME_ROOT/.amadeus-tools"
MOVE_JOURNAL="$RUNTIME_ROOT/.move-journal"
record="$PROJ/.runtime/tools_dir.txt"
mkdir -p "$PROJ/.git" "$PROJ/.runtime" "$OLD_TOOLS_DIR/node/bin"
printf '%s' "$OLD_TOOLS_DIR" >"$record"
printf '#!/bin/sh\nexit 0\n' > "$OLD_TOOLS_DIR/node/bin/node"
cp "$OLD_TOOLS_DIR/node/bin/node" "$OLD_TOOLS_DIR/node/bin/npm"
chmod +x "$OLD_TOOLS_DIR/node/bin/node" "$OLD_TOOLS_DIR/node/bin/npm"
step() { :; }
copy_install_log() { :; }
git() {
    shift 2
    case "$1:$scenario" in
        fetch:*|remote:*) return 0 ;;
        rev-parse:other-branch) printf 'release/old\n' ;;
        rev-parse:legacy) printf '%s\n' "$LEGACY_BRANCH" ;;
        rev-parse:pinned) printf 'HEAD\n' ;;
        rev-parse:*) printf 'main\n' ;;
        describe:*) printf 'v3.3.0\n' ;;
        status:dirty) printf ' M backend/main.py\n' ;;
        status:*) printf ' M backend/data/personality.txt\n' ;;
        merge-base:diverged) [ "$2" != --is-ancestor ] ;;
        merge-base:*) return 0 ;;
        log:diverged) printf 'Someone Else\n' ;;
        log:*) return 0 ;;
        *) return 2 ;;
    esac
}
if preflight_project_update; then
    move_tool_files || exit 2
    app_py=app-python cm_py=cm-python CONDA=conda EMBED_HOME="$RUNTIME_ROOT/cache/huggingface" INSTALLER_VERSION=v3.3.1
    env_python() { printf voice-python; }
    write_runtime || exit 3
fi
printf 'record=%s\n' "$(cat "$record")"
if [ -x "$TOOLS_DIR/node/bin/node" ]; then printf 'moved\n'; fi
if [ -x "$OLD_TOOLS_DIR/node/bin/node" ]; then printf 'kept\n'; fi
""")
                allowed = scenario in ("main", "launcher", "legacy", "pinned")
                self.assertEqual("moved" in output.splitlines(), allowed)
                self.assertEqual("kept" in output.splitlines(), not allowed)
                self.assertEqual("program files stay" in output, not allowed)
                self.assertRegex(output, r"record=.*/runtime/tools\n" if allowed else r"record=.*/\.amadeus-tools\n")

    def test_summary_lists_the_remaining_model_cache_outside_default_location(self):
        output = self.run_layout(r"""
HOME_ROOT="$(cd "$HOME" && pwd -P)"
RUNTIME_ROOT="$INSTALL_DIR/runtime"
EMBED_HOME="$RUNTIME_ROOT/cache/huggingface"
CONDA_HOME="$HOME_ROOT/miniconda3"
LEGACY_CONDA_ROOTS=("$CONDA_HOME")
LEGACY_EMBED_REPO="$HOME_ROOT/custom-hf/$EMBED_MODEL_DIR"
hub="${LEGACY_EMBED_REPO%/*}"
locks="$hub/.locks/${EMBED_MODEL_DIR##*/}"
target="$EMBED_HOME/$EMBED_MODEL_DIR"
ORIGINAL_PIP_CACHE="$HOME_ROOT/my pip cache"
mkdir -p "$LEGACY_EMBED_REPO" "$locks" "$CONDA_HOME/pkgs" "$ORIGINAL_PIP_CACHE" "$target"
for folder in "$LEGACY_EMBED_REPO" "$locks" "$CONDA_HOME/pkgs" "$ORIGINAL_PIP_CACHE" "$target"; do
    printf 'keep' >"$folder/file"
done
show_remaining_model_cache
for folder in "$LEGACY_EMBED_REPO" "$locks" "$CONDA_HOME/pkgs" "$ORIGINAL_PIP_CACHE" "$target"; do
    [[ "$(cat "$folder/file")" = keep ]] || exit 2
done
""")
        self.assertRegex(output, r"(?m)^\s*Older copy of her memory model: [\d.]+ GB at .*/models--Qwen--Qwen3-Embedding-0.6B$")

    def test_checked_out_head_must_match_the_fetched_commit_before_tool_moves(self):
        for installer in INSTALLERS:
            code = script_text(installer)
            start = code.index('if [ -e "$PROJ/.git" ]; then\n    log "  Found an existing Amadeus')
            end = code.index("\n# Keep old tools available", start)
            for scenario in ("matching", "mismatch", "unreadable", "checkout-failed"):
                with self.subTest(installer=installer.name, scenario=scenario):
                    fixture = f"scenario={scenario}\n" + r"""
BRANCH=main FROM_LAUNCHER=1
update_target=origin/main
update_revision=fetched-revision
old="$HOME/old tools"
mkdir -p "$old" "$PROJ/.git"
check_project_update() { project_update_action=fast-forward; }
only_project_commits() { return 1; }
defaults_not_replaced() { :; }
git() {
    shift 2
    case "$1" in
        lfs) [ "$*" = "lfs install --local" ] ;;
        diff) return 0 ;;
        merge)
            [ "$*" = "merge --ff-only --quiet $update_revision" ] || exit 5
            [ "$scenario" != checkout-failed ] ;;
        rev-parse)
            case "$scenario" in
                matching) printf '%s\n' "$update_revision" ;;
                mismatch) printf 'old-head\n' ;;
                *) return 1 ;;
            esac ;;
        *) return 2 ;;
    esac
}
die() {
    [ -d "$old" ] || exit 3
    printf 'Failed: %s\n' "$1"
    exit 0
}
"""
                    output = self.run_layout(fixture + code[start:end] + '\nprintf "would move tools\\n"\n')
                    ok = scenario == "matching"
                    self.assertEqual("Updated to the latest version" in output, ok)
                    self.assertEqual("would move tools" in output, ok)
                    self.assertEqual("Failed:" in output, not ok)

    def test_fresh_install_never_looks_up_legacy_envs(self):
        self.run_layout(r"""
legacy="$HOME/.amadeus-tools/miniconda3"
env="$legacy/envs/amadeus-test"
CONDA_EXE="$legacy/bin/conda"
mkdir -p "$PROJ/.runtime" "$legacy/bin" "$env/bin" "$env/conda-meta"
printf '%s' '-test' >"$PROJ/.runtime/env_suffix.txt"
printf '%s' "$env/bin/python" >"$PROJ/.runtime/app_python.txt"
cat >"$CONDA_EXE" <<'CONDA'
#!/bin/bash
case "$*" in
    'env list') : >"$HOME/queried-envs" ;;
    'info --base') printf '%s\n' "${0%/bin/conda}" ;;
esac
CONDA
printf '#!/bin/sh\nexit 0\n' >"$env/bin/python"
chmod +x "$CONDA_EXE" "$env/bin/python"
: >"$env/conda-meta/history"
existing_install=0
plan_install_layout
[ -z "$OLD_APP_PREFIX$OLD_CM_PREFIX$OLD_VOICE_PREFIX$CONDA" ] || exit 2
[ ! -e "$HOME/queried-envs" ] && [ -x "$env/bin/python" ]
""")

    @unittest.skipIf(os.name == "nt", "native Unix symlinks required")
    def test_half_finished_install_plans_legacy_tools_envs_and_model_without_a_checkout(self):
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                platform = "macos" if "macos" in path.name else "linux"
                output = self.run_layout(f"platform={platform}\n" + r"""
existing_install=0
legacy="$HOME/.amadeus-tools"
base="$legacy/miniconda3"
env="$base/envs/amadeus"
archive="$INSTALL_DIR/install_${platform}_legacy.mtime.abc123"
TMP="$INSTALL_DIR/scratch"
SOURCE_DIR="$3"; BRANCH=main
mkdir -p "$legacy/git/bin" "$legacy/node/bin" "$legacy/git-lfs" "$env/bin" "$env/conda-meta" "$base/bin" "$TMP"
case "$platform" in linux) label='Linux version';; macos) label='macOS version';; esac
printf '%s\n' 'STEP 0: How should Amadeus think?' "$label : Fixture" 'STEP 2: Making sure the basic tools are present' >"$archive"
printf '#!/bin/sh\nif [ "$1" = lfs ]; then command -v git-lfs >/dev/null; else echo fixture-git; fi\n' >"$legacy/git/bin/git"
printf '#!/bin/sh\necho fixture-node\n' >"$legacy/node/bin/node"
cp "$legacy/node/bin/node" "$legacy/node/bin/npm"
cp "$legacy/node/bin/node" "$base/bin/conda"
cp "$legacy/node/bin/node" "$env/bin/python"
chmod +x "$legacy/git/bin/git" "$legacy/node/bin/node" "$legacy/node/bin/npm" "$base/bin/conda" "$env/bin/python"
: >"$env/conda-meta/history"
repo="$HOME/.cache/huggingface/$EMBED_MODEL_DIR"
mkdir -p "$repo/refs" "$repo/snapshots/abc"
printf abc >"$repo/refs/main"
for file in model.safetensors config.json tokenizer.json modules.json; do printf x >"$repo/snapshots/abc/$file"; done

# Read the real evidence parser as though it came from the chosen source ref.
git() { [ "$*" = "-C $SOURCE_DIR show refs/heads/main:scripts/installer_cleanup.py" ] && cat "$SOURCE_DIR/scripts/installer_cleanup.py"; }
stage_conda_evidence_helper
unset -f git
[ "$resume_legacy_install" = 1 ] && [ ! -e "$PROJ" ] || exit 2
plan_install_layout
[ "$OLD_APP_PREFIX" = "$env" ] && [ "$(tool_source git)" = "$legacy/git" ] &&
    [ "$(tool_source node)" = "$legacy/node" ] && [ "$OLD_EMBED_REPO" = "$repo" ] || exit 3

export PATH="$legacy/node/bin:$PATH"
prepare_checkout_tools
[ "$(type -P git)" = "$legacy/git/bin/git" ] && [ -z "$CHECKOUT_GIT_LFS" ] || exit 4
[ "$(type -P node)" != "$legacy/node/bin/node" ] || exit 4
mkdir -p "$TOOLS_DIR/git-lfs/bin"
cp "$legacy/node/bin/node" "$TOOLS_DIR/git-lfs/bin/git-lfs"
use_runtime_tools
git lfs version || exit 5
# The source is untouched while Git LFS and checkout are using it.
[ ! -L "$legacy/git" ] && [ ! -e "$TOOLS_DIR/git" ] || exit 5
mkdir -p "$PROJ/.git"
export PATH="$CHECKOUT_BASE_PATH"
move_tool_files
recorded_runtime_link "$legacy/git" "$TOOLS_DIR/git" && recorded_runtime_link "$legacy/node" "$TOOLS_DIR/node" || exit 6
[ "$(type -P git)" = "$TOOLS_DIR/git/bin/git" ] && [ "$(type -P node)" = "$TOOLS_DIR/node/bin/node" ] || exit 6
git lfs version && [ -d "$legacy/git-lfs" ] && [ ! -L "$legacy/git-lfs" ] || exit 7

# Copied logs don't give a different install permission to adopt legacy tools.
printf '\nInstall folder: %s\n' "$HOME/another copy" >>"$archive"
git() { cat "$SOURCE_DIR/scripts/installer_cleanup.py"; }
stage_conda_evidence_helper
[ "$resume_legacy_install" = 0 ] || exit 8
""", installer=path)
                self.assertIn("Left an incomplete legacy tool", output)

    def test_same_named_envs_follow_the_date_plan_even_without_a_runtime_record(self):
        self.run_layout(r"""
base="$HOME/miniforge3"
user="$HOME/older"
foreign="$HOME/other/runtime"
mkdir -p "$PROJ/.runtime"
make_env() {
    mkdir -p "$1/bin" "$1/conda-meta"
    printf '#!/bin/sh\nexit 0\n' >"$1/bin/python"
    chmod +x "$1/bin/python"
    : >"$1/conda-meta/history"
}
recent="$base/envs/amadeus"
older="$user/envs/amadeus"
other="$foreign/envs/amadeus"
for prefix in "$recent" "$older" "$other"; do make_env "$prefix"; done
LEGACY_ENV_PATHS="$recent"$'\n'"$other"
plan_install_layout
[ "$OLD_APP_PREFIX" = "$recent" ] || exit 2
printf '%s' "$older/bin/python" >"$PROJ/.runtime/app_python.txt"
plan_install_layout
[ "$OLD_APP_PREFIX" = "$recent" ] || exit 3
printf '%s' "$other/bin/python" >"$PROJ/.runtime/app_python.txt"
plan_install_layout
[ "$OLD_APP_PREFIX" = "$recent" ] || exit 4
second="$HOME/.conda/envs/amadeus"
make_env "$second"
LEGACY_ENV_PATHS="$LEGACY_ENV_PATHS"$'\n'"$second"
plan_install_layout
[ -z "$OLD_APP_PREFIX" ] || exit 5
printf '%s' "$second/bin/python" >"$PROJ/.runtime/app_python.txt"
plan_install_layout
[ "$OLD_APP_PREFIX" = "$second" ] || exit 6
""")

    def test_dated_legacy_tool_is_not_a_move_source(self):
        self.run_layout(r"""
plan_install_layout
source="$HOME/.amadeus-tools/node"
mkdir -p "$source/bin"
LEGACY_PROTECTED_TOOLS="$source"
[ -z "$(tool_source node)" ] && [ -z "$(tool_source node/bin)" ] && [ -d "$source" ]
""")

    def test_private_conda_is_installed_in_batch_and_recorded_on_both_unix_paths(self):
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                code = script_text(path)
                start = code.index("\ninstall_managed_conda() {\n")
                end = code.index("\n}\n", start) + len("\n}\n")
                self.run_layout(code[start:end] + r"""
mkdir -p "$HOME/miniforge3/bin" "$PROJ/.runtime" "$INSTALL_DIR/scratch"
export REAL_HOME="$HOME"
TMP="$INSTALL_DIR/scratch"
IS_X64=1 IS_SILICON=1 MINIFORGE_URL_X64=fake MINIFORGE_URL_ARM=fake
printf '#!/bin/sh\n: >"$REAL_HOME/ran-user-conda"\n' >"$HOME/miniforge3/bin/conda"
chmod +x "$HOME/miniforge3/bin/conda"
export CONDA_EXE="$HOME/miniforge3/bin/conda"
printf '%s' "$CONDA_EXE" >"$PROJ/.runtime/conda_exe.txt"
plan_install_layout
[ -z "$CONDA" ] || exit 2
fake_download() {
    cat >"$TMP/miniforge-setup.sh" <<'MINIFORGE'
#!/bin/bash
[ "$1" = -b ] && [ "$2" = -p ] && [ "$HOME" != "$REAL_HOME" ] || exit 3
mkdir -p "$HOME/.conda" "$3/bin"
: >"$HOME/.conda/environments.txt"
echo '#!/bin/sh' >"$3/bin/conda"
chmod +x "$3/bin/conda"
MINIFORGE
}
fetch() { fake_download; }
curl() { fake_download; }
install_managed_conda || exit 2
[ "$CONDA" = "$OWN_CONDA_HOME/bin/conda" ] && [ -f "$OWN_CONDA_HOME/.amadeus-managed" ] || exit 2
[ ! -e "$HOME/.conda" ] && [ ! -e "$HOME/.condarc" ] && [ ! -e "$HOME/ran-user-conda" ] || exit 2
env_python() { printf '%s/bin/python' "$VOICE_PREFIX"; }
app_py="$APP_PREFIX/bin/python" cm_py="$CM_PREFIX/bin/python" INSTALLER_VERSION=v3.3.1
write_runtime || exit 2
[ "$(cat "$PROJ/.runtime/conda_exe.txt")" = "$CONDA" ] || exit 2
plan_install_layout
[ "$CONDA" = "$OWN_CONDA_HOME/bin/conda" ]
""", installer=path)

    @unittest.skipIf(os.name == "nt", "native Unix symlinks required")
    def test_verified_source_envs_move_to_runtime_without_a_second_copy(self):
        for path in INSTALLERS:
            with self.subTest(installer=path.name):
                self.run_layout(r"""
base="$HOME/miniforge3"
mkdir -p "$base/bin"
printf '#!/bin/sh\nexit 0\n' >"$base/bin/conda"
chmod +x "$base/bin/conda"
for name in amadeus amadeus-cm GPTSoVITS; do
    env="$base/envs/$name"
    mkdir -p "$env/bin" "$env/conda-meta"
    : >"$env/conda-meta/history"
    cp "$base/bin/conda" "$env/bin/python"
    printf '%s' "$name" >"$env/original"
done
LEGACY_ENV_PATHS="$(printf "%s\\n" "$base/envs/amadeus" "$base/envs/amadeus-cm" "$base/envs/GPTSoVITS")"
plan_install_layout
[ -z "$CONDA" ] || exit 2
[ "$OLD_APP_PREFIX" = "$base/envs/amadeus" ] && [ "$OLD_CM_PREFIX" = "$base/envs/amadeus-cm" ] &&
    [ "$OLD_VOICE_PREFIX" = "$base/envs/GPTSoVITS" ] || exit 2
validate_part() { [ -x "$2/bin/python" ]; }
move_part app "$OLD_APP_PREFIX" "$APP_PREFIX" &&
    move_part cm "$OLD_CM_PREFIX" "$CM_PREFIX" &&
    move_part voice "$OLD_VOICE_PREFIX" "$VOICE_PREFIX" || exit 2
for name in amadeus amadeus-cm GPTSoVITS; do
    recorded_runtime_link "$base/envs/$name" "$RUNTIME_ROOT/envs/$name" &&
        [ "$(cat "$RUNTIME_ROOT/envs/$name/original")" = "$name" ] || exit 2
done
[ ! -e "$MOVE_JOURNAL" ]
""", installer=path)

    def test_voice_space_uses_bytes_before_sha256(self):
        output = self.run_layout(r"""
LID_BYTES=25; LID_DEST_REL=lang; SPACE_VOICE_MODELS=1.3
VOICE_FILES='already-downloaded 50 abc123
missing 25 cde456'
bytes_missing() {
    case "$1" in */already-downloaded|*/lid.176.bin) printf 0 ;; *) printf '%s' "$2" ;; esac
}
voice_models_space
""")
        self.assertAlmostEqual(float(output), 0.325)

    def test_default_prefixes_legacy_sources_and_relative_priority(self):
        output = self.run_layout(r"""
INSTALL_DIR="$HOME/Amadeus"
PROJ="$INSTALL_DIR/Amadeus-Project"
CONDA_EXE="$HOME/miniconda3/bin/conda"
mkdir -p "$PROJ/.runtime" "$(dirname "$CONDA_EXE")"
printf '#!/usr/bin/env bash\nexit 0\n' >"$CONDA_EXE"
chmod +x "$CONDA_EXE"
plan_install_layout
[ -z "$CONDA" ] || exit 2
printf 'fresh=%s|%s|%s\n' "$APP_PREFIX" "$TOOLS_DIR" "$EMBED_HOME"
printf '%s' '-test' >"$PROJ/.runtime/env_suffix.txt"
legacy="$HOME/miniconda3/envs/amadeus-test"
LEGACY_ENV_PATHS="$legacy"
mkdir -p "$legacy/bin" "$legacy/conda-meta" "$HOME/.amadeus-tools/node"
: >"$legacy/conda-meta/history"
cp "$CONDA_EXE" "$legacy/bin/python"
printf '%s' "$legacy/bin/python" >"$PROJ/.runtime/app_python.txt"
repo="$HOME/.cache/huggingface/$EMBED_MODEL_DIR"
mkdir -p "$repo/refs" "$repo/snapshots/abc"
printf abc >"$repo/refs/main"
printf x >"$repo/snapshots/abc/model.safetensors"
printf x >"$repo/snapshots/abc/config.json"
printf x >"$repo/snapshots/abc/tokenizer.json"
printf x >"$repo/snapshots/abc/modules.json"
plan_install_layout
[ "${LEGACY_CONDA_ROOTS[0]}" = "$HOME/miniconda3" ] || exit 2
printf 'sources=%s|%s|%s\n' "$OLD_APP_PREFIX" "$(tool_source node)" "$OLD_EMBED_REPO"
mkdir -p "$APP_PREFIX/bin" "$TOOLS_DIR/node"
cp "$legacy/bin/python" "$APP_PREFIX/bin/python"
plan_install_layout
printf 'relative=%s|%s\n' "$OLD_APP_PREFIX" "$(tool_source node)"
""")
        fresh, sources, relative = output.splitlines()
        self.assertRegex(fresh, r"fresh=.*/home/Amadeus/runtime/envs/amadeus\|.*/runtime/tools\|.*/runtime/cache/huggingface")
        self.assertRegex(sources, r"sources=.*/miniconda3/envs/amadeus-test\|.*/home/\.amadeus-tools/node\|.*/home/\.cache/huggingface/hub/models--Qwen--Qwen3-Embedding-0.6B")
        self.assertRegex(relative, r"relative=.*/runtime/envs/amadeus-test\|.*/runtime/tools/node")

    def test_old_shared_switch_no_longer_changes_the_move(self):
        # MH 2026-12-01: the developer switch is gone; the Y/N question decides for every copy alike.
        output = self.run_layout(r"""
legacy_tools="$HOME/.amadeus-tools"
mkdir -p "$legacy_tools/node/bin"
: >"$legacy_tools/.shared"
export AMADEUS_SHARED_TOOLS=1
plan_install_layout
printf 'planned=%s\n' "$(tool_move_mode "$(tool_source node)")"
""")
        self.assertIn("planned=move", output.splitlines())

    def test_move_question_default_saved_answer_and_in_app_update(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
mkdir -p "$PROJ/.runtime"
eval "$(sed -n '/^read_answer() {/,/^}/p' "$3/scripts/install_linux.sh" | tr -d '\r')"
plan_install_layout
ask() { KEEP_OUTSIDE=0; FROM_LAUNCHER="$1"; ask_move_tools_in <<<"$2" >/dev/null; printf '%s:%s;' "$KEEP_OUTSIDE" "$(cat "$PROJ/.runtime/migrate_tools.txt")"; }
ask 0 ""; ask 0 n; ask 0 ""; ask 1 ""; ask 0 Y; ask 1 ""
rm "$PROJ/.runtime/migrate_tools.txt"; ask 1 ""
printf '\n'
""", installer)
                # Enter = Y the first time, then the last answer; an in-app update keeps it, none = N.
                self.assertEqual(output.strip().splitlines()[-1], "0:yes;1:no;1:no;1:no;0:yes;0:yes;1:no;")

    def test_her_own_tools_folder_does_not_count_as_outside(self):
        # WSL v3.4.0 test: after a "Y" move the record points at runtime/tools, and every later update asked again.
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
mkdir -p "$PROJ/.runtime"
plan_install_layout
mkdir -p "$RUNTIME_ROOT/tools/node/bin"
printf '%s' "$RUNTIME_ROOT/tools" >"$PROJ/.runtime/tools_dir.txt"
plan_install_layout
printf 'tools=%s\n' "$OLD_TOOLS_DIR"
if outside_tools_found; then echo outside=yes; else echo outside=no; fi
mkdir -p "$HOME/.amadeus-tools/node/bin"
rm "$PROJ/.runtime/tools_dir.txt"
plan_install_layout
if outside_tools_found; then echo legacy=yes; else echo legacy=no; fi
""", installer)
                lines = output.splitlines()
                self.assertIn("outside=no", lines)
                self.assertIn("legacy=yes", lines)
                self.assertTrue(any(line.startswith("tools=") and line.endswith("/runtime/tools") for line in lines))

    def test_her_own_working_env_inside_makes_an_old_copy_outside_a_leftover(self):
        # MH 2026-12-02: after a fresh install's "N", an in-app update (which answers N) must not switch her to the
        # earlier Amadeus's envs, and a later run must not call them "her tools".
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
mkdir -p "$PROJ/.runtime"
plan_install_layout
for env in "$HOME/miniforge3/envs/amadeus" "$RUNTIME_ROOT/envs/amadeus"; do
    mkdir -p "$env/bin"; printf '#!/bin/sh\nexit 0\n' >"$env/bin/python"; chmod +x "$env/bin/python"
done
if outside_env app amadeus >/dev/null; then echo own=outside; else echo own=inside; fi
rm "$RUNTIME_ROOT/envs/amadeus/bin/python"
printf 'broken=%s\n' "$(outside_env app amadeus)"
""", installer)
                lines = output.splitlines()
                self.assertIn("own=inside", lines)
                self.assertTrue(any(line.startswith("broken=") and line.endswith("/miniforge3/envs/amadeus")
                                    for line in lines), output)

    def test_leftovers_go_only_after_a_yes_and_an_in_app_update_never_removes_them(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                text = script_text(installer)
                self.assertIn('if [ "$answer" = Y ]; then REMOVE_AGREED=1; else plan_keep_outside; fi', text)
                self.assertIn('elif migrate_previous_install && [ "$(runtime_value migrate_tools)" = yes ]; then\n'
                              '    # Nothing of hers', text)
                self.assertNotIn('[ "$(runtime_value migrate_tools)" = no ]; then\n    plan_keep_outside', text)
                retire = text[text.index("retire_outside_installs() {"):]
                self.assertIn('elif [ "$REMOVE_AGREED" != 1 ] &&', retire[:1500])
                ask = text[text.index("ask_remove_old_leftovers() {"):text.index("plan_keep_outside() {")]
                self.assertIn('if [ "${FROM_LAUNCHER:-0}" = 1 ]; then', ask)
                self.assertIn("Remove them?", ask)

    @unittest.skipIf(os.name == "nt", "the tool-path check runs the installer's Python on Unix paths")
    def test_startup_check_accepts_kept_tools_and_conda_only_after_no(self):
        # WSL v3.4.0 test: every "N" update failed this check (kept tools and Conda outside) and rolled back.
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
mkdir -p "$PROJ/.runtime"
plan_install_layout
kept="$HOME/.amadeus-tools"
mkdir -p "$kept/bin" "$HOME/miniforge3/bin" "$HOME/miniforge3/envs/amadeus/bin"
for tool in node npm git git-lfs ffmpeg ffprobe; do printf '#!/bin/sh\nexit 0\n' >"$kept/bin/$tool"; done
printf '#!/bin/sh\necho conda 1\n' >"$HOME/miniforge3/bin/conda"
chmod +x "$kept/bin/"* "$HOME/miniforge3/bin/conda"
ln -s "$2" "$HOME/miniforge3/envs/amadeus/bin/python"
APP_PREFIX="$HOME/miniforge3/envs/amadeus"; app_py="$APP_PREFIX/bin/python"; cm_py="$CM_PREFIX/bin/python"
env_python() { printf '%s' "$VOICE_PREFIX/bin/python"; }
app_ok=1; memory_ok=1; voice_ok=1; frontend_ok=1; MOVE_JOURNAL="$HOME/no-journal"; MEMORY_VENV="$CM_DIR/venv"
embedder_cached() { :; }; app_smoke() { :; }; memory_smoke() { :; }; validate_voice() { :; }
CONDA="$HOME/miniforge3/bin/conda"; KEPT_TOOLS_DIR="$kept"
KEEP_OUTSIDE=1
if cleanup_startup_check >"$HOME/out" 2>&1; then echo no=pass; else echo no=fail; cat "$HOME/out"; fi
KEEP_OUTSIDE=0
if cleanup_startup_check >"$HOME/out" 2>&1; then echo yes=pass; else echo yes=fail; grep -c '^Startup check failed:' "$HOME/out"; fi
""", installer)
                lines = output.splitlines()
                self.assertIn("no=pass", lines, output)
                self.assertIn("yes=fail", lines, output)
                self.assertEqual(lines[lines.index("yes=fail") + 1], "1", output)   # it says why

    def test_no_uses_working_parts_where_they_are_and_puts_new_ones_inside(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
old="$HOME/miniconda3"
mkdir -p "$old/bin" "$old/envs/amadeus/bin" "$old/envs/amadeus-cm" "$HOME/.amadeus-tools/node/bin" \
    "$HOME/.cache/huggingface/$EMBED_MODEL_DIR"
printf '#!/bin/sh\nexit 0\n' >"$old/bin/conda"
cp "$old/bin/conda" "$old/envs/amadeus/bin/python"
chmod +x "$old/bin/conda" "$old/envs/amadeus/bin/python"
plan_install_layout
LEGACY_EMBED_REPO="$HOME/.cache/huggingface/$EMBED_MODEL_DIR"
outside_tools_found || exit 3
plan_keep_outside >/dev/null
use_runtime_tools
move_tool_files
printf 'app=%s\ncm=%s\nconda=%s\nkept=%s\nembed=%s\nmoved=%s\n' "$APP_PREFIX" "$CM_PREFIX" "$CONDA" \
    "$KEPT_TOOLS_DIR" "$EMBED_HOME" "$([ -e "$TOOLS_DIR/node" ] && echo yes || echo no)"
case ":$PATH:" in *":$TOOLS_DIR/node/bin:"*":$KEPT_TOOLS_DIR/node/bin:"*) echo path=ordered ;; esac
""", installer)
                found = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
                self.assertTrue(found["app"].endswith("/home/miniconda3/envs/amadeus"))
                self.assertIn("/runtime/envs/amadeus-cm", found["cm"])        # no working Python: set up inside
                self.assertTrue(found["conda"].endswith("/home/miniconda3/bin/conda"))
                self.assertTrue(found["kept"].endswith("/home/.amadeus-tools"))
                self.assertTrue(found["embed"].endswith("/home/.cache/huggingface"))
                self.assertEqual(found["moved"], "no")
                self.assertEqual(found["path"], "ordered")

    def check_legacy_tools(self, switch, shared):
        output = self.run_layout("switch=" + switch + "\n" + r"""
legacy_tools="$HOME/.amadeus-tools"
legacy_conda="$legacy_tools/miniconda3"
mkdir -p "$legacy_tools/node/bin" "$legacy_tools/speech/faster-whisper-small" "$legacy_conda/bin"
printf '#!/bin/sh\nexit 0\n' >"$legacy_tools/node/bin/node"
cp "$legacy_tools/node/bin/node" "$legacy_tools/node/bin/npm"
chmod +x "$legacy_tools/node/bin/node" "$legacy_tools/node/bin/npm"
printf speech >"$legacy_tools/speech/faster-whisper-small/.verified"
printf '#!/bin/sh\nexit 0\n' >"$legacy_conda/bin/conda"
chmod +x "$legacy_conda/bin/conda"
CONDA_EXE="$legacy_conda/bin/conda"
plan_install_layout
printf 'planned=%s|%s\n' "$(tool_move_mode "$(tool_source node)")" "$CONDA"
move_tool_files || exit 2
[ -x "$TOOLS_DIR/node/bin/node" ] || exit 2
[ "$(cat "$TOOLS_DIR/speech/faster-whisper-small/.verified")" = speech ] || exit 2
if [ "$switch" = marker ]; then
    begin_move transfer "$legacy_tools/node" "$TOOLS_DIR/node" || exit 2
    mv "$legacy_tools/node" "$legacy_tools/node.amadeus-moved" || exit 2
    : >"$MOVE_JOURNAL/committed"
    recover_move || exit 2
fi
if [ "$switch" = none ]; then
    recorded_runtime_link "$legacy_tools/node" "$TOOLS_DIR/node" &&
        recorded_runtime_link "$legacy_tools/speech" "$TOOLS_DIR/speech" || exit 2
    [ -x "$legacy_tools/node/bin/npm" ] || exit 2
else
    [ -x "$legacy_tools/node/bin/node" ] || exit 2
    [ "$(cat "$legacy_tools/speech/faster-whisper-small/.verified")" = speech ] || exit 2
    [ ! -L "$legacy_tools/node" ] && [ ! -L "$legacy_tools/speech" ] &&
        [ ! -e "$RUNTIME_ROOT/env_links.txt" ] || exit 2
    [ ! -e "$OWN_CONDA_HOME" ] || exit 2
fi
[ -x "$legacy_conda/bin/conda" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2
move_tool_files
""")
        if shared:
            self.assertIn("planned=copy|", output.splitlines())
        else:
            self.assertIn("planned=move|", output.splitlines())

    @unittest.skipIf(os.name == "nt", "native Unix symlinks required")
    def test_without_shared_switch_legacy_tools_are_moved(self):
        self.check_legacy_tools("none", shared=False)

    @unittest.skipIf(os.name == "nt", "native Unix symlinks required")
    def test_legacy_tool_and_conda_symlinks_keep_old_paths_and_are_skipped_by_another_install(self):
        output = self.run_layout(r"""
legacy_tools="$HOME/.amadeus-tools"
legacy_conda="$legacy_tools/miniforge3"
mkdir -p "$legacy_tools/node/bin" "$legacy_tools/libs/lib" "$legacy_conda/bin"
printf '#!/bin/sh\nexit 0\n' >"$legacy_tools/node/bin/node"
cp "$legacy_tools/node/bin/node" "$legacy_tools/node/bin/npm"
cp "$legacy_tools/node/bin/node" "$legacy_tools/git-lfs"
cp "$legacy_tools/node/bin/node" "$legacy_conda/bin/conda"
chmod +x "$legacy_tools/node/bin/node" "$legacy_tools/node/bin/npm" "$legacy_tools/git-lfs" "$legacy_conda/bin/conda"
plan_install_layout
[ -z "$CONDA" ] || exit 2
if move_part libs "$legacy_tools/libs" "$TOOLS_DIR/libs"; then exit 3; fi
[ -d "$legacy_tools/libs" ] && [ ! -L "$legacy_tools/libs" ] && [ ! -e "$TOOLS_DIR/libs" ] || exit 3
printf 'lib' >"$legacy_tools/libs/lib/libgomp.so.1.0.0"
move_part node "$legacy_tools/node" "$TOOLS_DIR/node" transfer || exit 4
move_tool_files || exit 4
move_part conda "$legacy_conda" "$OWN_CONDA_HOME" || exit 4
recorded_runtime_link "$legacy_conda" "$OWN_CONDA_HOME" || exit 5
for part in node libs git-lfs; do
    recorded_runtime_link "$legacy_tools/$part" "$TOOLS_DIR/$part" || exit 5
done
[ -x "$legacy_tools/node/bin/npm" ] && [ -x "$legacy_conda/bin/conda" ] || exit 5
show_runtime_links
first_tools="$TOOLS_DIR" first_conda="$OWN_CONDA_HOME"
INSTALL_DIR="$INSTALL_DIR-second"; PROJ="$INSTALL_DIR/Amadeus-Project"
mkdir -p "$INSTALL_DIR"
plan_install_layout
[ -z "$CONDA" ] && [ -z "$(tool_source node)" ] && [ -z "$(tool_source git-lfs)" ] || exit 6
[ -L "$legacy_conda" ] || exit 6
rm "$legacy_tools/node" "$legacy_tools/git-lfs" "$legacy_tools/libs" "$legacy_conda" || exit 7
[ -x "$first_tools/node/bin/npm" ] && [ -x "$first_tools/git-lfs" ] &&
    [ -f "$first_tools/libs/lib/libgomp.so.1.0.0" ] && [ -x "$first_conda/bin/conda" ]
""")
        self.assertEqual(output.count("Left a link at "), 4)

    def test_only_this_install_env_moves_out_of_a_conda_base_with_foreign_envs(self):
        self.run_layout(r"""
HOME="$INSTALL_DIR/home"
legacy="$HOME/.amadeus-tools/miniconda3"
own_env="$legacy/envs/amadeus-test"
foreign_env="$legacy/envs/.other"
mkdir -p "$PROJ/.runtime" "$legacy/bin" "$own_env/bin" "$own_env/conda-meta" "$foreign_env/bin"
printf '#!/bin/sh\nexit 0\n' >"$legacy/bin/conda"
cp "$legacy/bin/conda" "$own_env/bin/python"
cp "$legacy/bin/conda" "$foreign_env/bin/python"
chmod +x "$legacy/bin/conda" "$own_env/bin/python" "$foreign_env/bin/python"
: >"$own_env/conda-meta/history"
printf '%s' '-test' >"$PROJ/.runtime/env_suffix.txt"
printf '%s' "$foreign_env/bin/python" >"$PROJ/.runtime/app_python.txt"
CONDA_EXE="$legacy/bin/conda"
LEGACY_ENV_PATHS="$own_env"
plan_install_layout
[ -z "$CONDA" ] && [ "$OLD_APP_PREFIX" = "$own_env" ] || exit 2
app_smoke() { [ -x "$1/bin/python" ]; }
move_part app "$OLD_APP_PREFIX" "$APP_PREFIX" || exit 2
[ ! -e "$own_env" ] && [ -x "$APP_PREFIX/bin/python" ] || exit 2
[ -x "$foreign_env/bin/python" ] && [ -x "$legacy/bin/conda" ] && [ -x "$APP_PREFIX/bin/python" ]
""")

    def test_app_memory_and_voice_smokes_gate_moves_and_restore_failed_parts(self):
        self.run_layout(r"""
plan_install_layout
base="$INSTALL_DIR/legacy-conda"
OLD_APP_PREFIX="$base/envs/amadeus"
OLD_CM_PREFIX="$base/envs/amadeus-cm"
OLD_VOICE_PREFIX="$base/envs/$VOICE_ENV"
export VOICE_LOG="$INSTALL_DIR/voice-check"
for env in "$OLD_APP_PREFIX" "$OLD_CM_PREFIX" "$OLD_VOICE_PREFIX"; do
    mkdir -p "$env/bin" "$env/conda-meta"
    : >"$env/conda-meta/history"
    cat >"$env/bin/python" <<'PYTHON'
#!/bin/bash
case "$*" in
    *'import api, ddgs,'*) [ -f "${0%/bin/python}/app-installed" ] ;;
    *'import torch, torchaudio,'*'device="cuda"'*)
        printf 'called\n' >>"$VOICE_LOG"
        if [ -f "${0%/bin/python}/gpu-ready" ]; then printf 'GPU_OK\n'
        else printf 'GPU_FAIL|test\n'; fi ;;
    *) exit 1 ;;
esac
PYTHON
    chmod +x "$env/bin/python"
done
mkdir -p "$PROJ/backend" "$CM_DIR/venv/bin"
MEMORY_VENV="$CM_DIR/venv"
printf 'home = %s/bin\n' "$OLD_CM_PREFIX" >"$MEMORY_VENV/pyvenv.cfg"
cat >"$MEMORY_VENV/bin/python" <<'PYTHON'
#!/bin/bash
[[ "$*" = *'import numpy, torch, sentence_transformers'* ]] || exit 1
[ "$(cat "${0%/bin/python}/pyvenv.cfg")" != "home = $5/bin" ]
PYTHON
chmod +x "$MEMORY_VENV/bin/python"
move_python() {
    case "$1:$5" in
        repair:cm)
            mkdir -p "$MOVE_JOURNAL/undo"
            cp "$6/pyvenv.cfg" "$MOVE_JOURNAL/undo/config.json"
            printf 'home = %s/bin\n' "$3" >"$6/pyvenv.cfg" ;;
        restore:*) cp "$MOVE_JOURNAL/undo/config.json" "$MEMORY_VENV/pyvenv.cfg" ;;
    esac
}
if move_part app "$OLD_APP_PREFIX" "$APP_PREFIX"; then exit 2; fi
[ -x "$OLD_APP_PREFIX/bin/python" ] && [ ! -e "$APP_PREFIX" ] || exit 3
: >"$OLD_APP_PREFIX/app-installed"
move_part app "$OLD_APP_PREFIX" "$APP_PREFIX" || exit 4
[ ! -e "$OLD_APP_PREFIX" ] && [ -x "$APP_PREFIX/bin/python" ] || exit 5
if move_part cm "$OLD_CM_PREFIX" "$CM_PREFIX"; then exit 6; fi
[ "$(memory_base_path "$MEMORY_VENV")" = "$OLD_CM_PREFIX" ] && [ -x "$OLD_CM_PREFIX/bin/python" ] && [ ! -e "$CM_PREFIX" ] || exit 7
VOICE_BUILD=cuda
if move_part voice "$OLD_VOICE_PREFIX" "$VOICE_PREFIX"; then exit 8; fi
[ -x "$OLD_VOICE_PREFIX/bin/python" ] && [ ! -e "$VOICE_PREFIX" ] && [ "$(wc -l <"$VOICE_LOG")" -eq 1 ] || exit 9
: >"$OLD_VOICE_PREFIX/gpu-ready"
move_part voice "$OLD_VOICE_PREFIX" "$VOICE_PREFIX" || exit 10
[ ! -e "$OLD_VOICE_PREFIX" ] && [ -x "$VOICE_PREFIX/bin/python" ] && [ "$(wc -l <"$VOICE_LOG")" -eq 2 ] && [ ! -e "$MOVE_JOURNAL" ]
""")

    @unittest.skipIf(os.name == "nt", "native Unix symlinks required")
    def test_external_env_links_survive_recovery_and_can_be_unlinked_safely(self):
        for mode in ("rename", "transfer"):
            with self.subTest(mode=mode):
                output = self.run_layout(f"mode={mode}\n" + r"""
plan_install_layout
old="$HOME_ROOT/miniconda3/envs/amadeus"
OLD_APP_PREFIX="$old"
mkdir -p "$old/bin" "$old/conda-meta"
printf '#!/bin/sh\nexit 0\n' >"$old/bin/python"
chmod +x "$old/bin/python"
: >"$old/conda-meta/history"
app_smoke() { [ "${allow_smoke:-0}" = 1 ] && [ -x "$1/bin/python" ]; }
if move_part app "$old" "$APP_PREFIX" "$mode"; then exit 2; fi
[ ! -L "$old" ] && [ -x "$old/bin/python" ] && [ ! -e "$APP_PREFIX" ] || exit 3
[ ! -e "$RUNTIME_ROOT/env_links.txt" ] || exit 3
allow_smoke=1
move_part app "$old" "$APP_PREFIX" "$mode" || exit 4
[ -L "$old" ] && [ -x "$old/bin/python" ] && recorded_runtime_link "$old" "$APP_PREFIX" || exit 5
[ "$(existing_env amadeus app)" = "$APP_PREFIX" ] || exit 6
if unshared_legacy_env "$old"; then exit 6; fi

# Replay a commit after creating the link and record, before journal cleanup.
begin_move "$mode" "$old" "$APP_PREFIX" app || exit 7
: >"$MOVE_JOURNAL/validated"
: >"$MOVE_JOURNAL/committed"
recover_move || exit 7
[ -L "$old" ] && [ ! -e "$MOVE_JOURNAL" ] && [ ! -e "$old.amadeus-moved" ] || exit 8
show_runtime_links
rm "$old" || exit 9
[ ! -L "$old" ] && [ -x "$APP_PREFIX/bin/python" ] || exit 9
show_runtime_links
""")
                self.assertEqual(output.count("Left a link at "), 1)

    def test_cannot_leave_external_link_restores_original_environment(self):
        self.run_layout(r"""
plan_install_layout
old="$HOME_ROOT/miniconda3/envs/amadeus"
OLD_APP_PREFIX="$old"
mkdir -p "$old/bin" "$old/conda-meta"
printf '#!/bin/sh\nexit 0\n' >"$old/bin/python"
chmod +x "$old/bin/python"
: >"$old/conda-meta/history"
app_smoke() { [ -x "$1/bin/python" ]; }
move_python() { :; }
set_runtime_link() { return 1; }
die() {
    [ "$1" = 'Could not finish the runtime move.' ] && [ -x "$old/bin/python" ] && [ ! -L "$old" ] &&
        [ ! -e "$APP_PREFIX" ] && [ ! -e "$old.amadeus-moved" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2
    exit 0
}
move_part app "$old" "$APP_PREFIX" transfer
exit 3
""")

    def test_libgomp_move_accepts_the_same_versioned_file_as_the_llama_installer(self):
        output = self.run_layout(r"""
prefix="$INSTALL_DIR/libs"
mkdir -p "$prefix/lib"
: >"$prefix/lib/libgomp.so.1.0.0"
validate_part libs "$prefix" || exit 2
find_libgomp "$prefix"
""")
        self.assertTrue(output.endswith("/lib/libgomp.so.1.0.0\n"))
        self.assertIn('lib="$(find_libgomp "$libs")"', script_text(INSTALLERS[0]))

    def test_memory_setup_smoke_and_embedder_use_the_resolved_runtime_venv(self):
        self.run_layout(r"""
tee_to() { cat; }
plan_install_layout
MEMORY_VENV="$CM_PREFIX-venv"
cm_py="$CM_PREFIX/bin/python"
EMBED_REPO=fixture-model
export MEMORY_CALLS="$INSTALL_DIR/memory-calls"
mkdir -p "$MEMORY_VENV/bin" "$CM_DIR/venv/bin"
printf '#!/bin/bash\nexit 9\n' >"$CM_DIR/venv/bin/python"
cat >"$MEMORY_VENV/bin/python" <<'PYTHON'
#!/bin/bash
case "$*" in
    *'import numpy, torch, sentence_transformers'*) printf 'smoke\n' >>"$MEMORY_CALLS" ;;
    *'SentenceTransformer(sys.argv[1]'*fixture-model) printf 'embedder\n' >>"$MEMORY_CALLS" ;;
    *) exit 2 ;;
esac
PYTHON
chmod +x "$MEMORY_VENV/bin/python" "$CM_DIR/venv/bin/python"
app_py=setup_stub
setup_stub() {
    [ "$2" = --setup-memory ] && [ "$4" = "$cm_py" ] && [ "$6" = "$MEMORY_VENV" ] || return 1
    printf 'setup\n' >>"$MEMORY_CALLS"
}
setup_memory && prepare_embedder || exit 2
[ "$(cat "$MEMORY_CALLS")" = $'setup\nsmoke\nembedder' ]
""")

    def test_stale_install_lock_is_reclaimed_after_grace_period(self):
        self.run_layout(r"""
INSTALL_LOCK="$INSTALL_DIR/downloads/.installer-lock"
mkdir -p "$INSTALL_LOCK"
if claim_install_lock; then exit 2; fi
touch -t 200101010000 "$INSTALL_LOCK"
claim_install_lock || exit 3
[ -f "$INSTALL_LOCK/pid.$$" ] || exit 4
touch -t 200101010000 "$INSTALL_LOCK"
if claim_install_lock; then exit 5; fi
rm "$INSTALL_LOCK/pid.$$"
: >"$INSTALL_LOCK/pid.99999999"
touch -t 200101010000 "$INSTALL_LOCK"
claim_install_lock || exit 6
[ -f "$INSTALL_LOCK/pid.$$" ] && [ ! -e "$INSTALL_LOCK/pid.99999999" ]
""")

    def test_scratch_cleanup_runtime_and_interrupted_move(self):
        self.run_layout(r"""
mkdir -p "$INSTALL_DIR/downloads/temp" "$INSTALL_DIR/downloads/cache"
printf 'user' >"$INSTALL_DIR/downloads/temp/keep"
printf 'user' >"$INSTALL_DIR/downloads/cache/keep"
begin_install_scratch
case "$INSTALL_SCRATCH" in "$INSTALL_DIR/downloads/.amadeus-scratch."*) ;; *) exit 2 ;; esac
[ -f "$INSTALL_SCRATCH/.amadeus-installer" ] || exit 2
[ "$TMPDIR" = "$INSTALL_SCRATCH/temp" ] || exit 2
[ "$PIP_CACHE_DIR" = "$INSTALL_SCRATCH/cache/pip" ] || exit 2
[ "$UV_CACHE_DIR" = "$INSTALL_SCRATCH/cache/uv" ] || exit 2
[ "$npm_config_cache" = "$INSTALL_SCRATCH/cache/npm" ] || exit 2
[ "$CONDA_PKGS_DIRS" = "$INSTALL_SCRATCH/cache/conda" ] || exit 2
plan_install_layout
CONDA="$HOME/fake-conda"
env_python() { printf '%s/bin/python' "$VOICE_PREFIX"; }
app_py="$APP_PREFIX/bin/python"
cm_py="$CM_PREFIX/bin/python"
INSTALLER_VERSION=v3.3.1-pinned
write_runtime || exit 2
[ "$(cat "$PROJ/.runtime/version.txt")" = v3.3.1 ] || exit 2
[ "$(wc -l <"$PROJ/.runtime/version.txt")" -eq 0 ] || exit 2
[ "$(cat "$PROJ/.runtime/app_python.txt")" = "$app_py" ] || exit 2
[ "$(cat "$PROJ/.runtime/cm_python.txt")" = "$cm_py" ] || exit 2
[ "$(cat "$PROJ/.runtime/tools_dir.txt")" = "$TOOLS_DIR" ] || exit 2

source="$INSTALL_DIR/old-node"
target="$TOOLS_DIR/node"
mkdir -p "$source"
printf data >"$source/node-data"
begin_move rename "$source" "$target" || exit 2
mv "$source" "$target" || exit 2
recover_move || exit 2
[ -f "$source/node-data" ] && [ ! -e "$target" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2

begin_move transfer "$source" "$target" || exit 2
cp -a "$source" "$target" || exit 2
: >"$MOVE_JOURNAL/validated"
: >"$MOVE_JOURNAL/committed"
recover_move || exit 2
[ ! -e "$source" ] && [ -f "$target/node-data" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2

cleanup_install_scratch
trap - EXIT
[ ! -e "$INSTALL_SCRATCH" ] && [ ! -e "$INSTALL_LOCK" ] && \
    [ "$(cat "$INSTALL_DIR/downloads/temp/keep")" = user ] && [ "$(cat "$INSTALL_DIR/downloads/cache/keep")" = user ]
""")

    def test_space_grouping(self):
        output = self.run_layout(r"""
df() { printf 'Filesystem 1024-blocks Used Available Capacity Mounted on\ndisk 40 20 20 50%% /\n'; }
stat() {
    case "$3" in "$HOME") printf '%s' "$HOME_DEVICE" ;; *) printf 'install' ;; esac
}
SPACE_IDS=(""); SPACE_LABELS=(""); SPACE_FREE=(0); SPACE_NEEDED=(0)
HOME_DEVICE=install
space_add "$INSTALL_DIR" 2.6 install
space_add "$HOME" 6.0 home
printf 'same=%s\n' "${SPACE_NEEDED[1]}"
SPACE_IDS=(""); SPACE_LABELS=(""); SPACE_FREE=(0); SPACE_NEEDED=(0)
HOME_DEVICE=home
space_add "$INSTALL_DIR" 2.6 install
space_add "$HOME" 6.0 home
printf 'split=%s|%s\n' "${SPACE_NEEDED[1]}" "${SPACE_NEEDED[2]}"
""")
        self.assertEqual(output.splitlines(), ["same=8.6", "split=2.6|6.0"])


if __name__ == "__main__":
    unittest.main()
