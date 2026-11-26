"""Offline checks for the Linux and Mac installers' disk and runtime paths."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from test_installer_macos_llm import _BASH, _posix

ROOT = Path(__file__).resolve().parents[2]
SHARED_TOOLS_NOTICE = "Shared Amadeus tools found (developer PC) - copied, the originals stay."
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
                self.assertIn('create -p "$prefix"', code)
                self.assertIn('HF_HOME="$EMBED_HOME" HF_HUB_CACHE="$EMBED_HOME/hub"', code)
                self.assertNotIn("--move-to-install-dir", code)
                self.assertLess(code.index("\nwrite_runtime ||"), code.index("\nwrite_layout_marker ||"))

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

    def run_layout(self, body):
        with tempfile.TemporaryDirectory(prefix="amadeus_unix_layout_") as folder:
            source = script_text(INSTALLERS[0])
            tunables = source.split("# TUNABLES  One-time installation space in GB (decimal).\n", 1)[1]
            tunables = tunables.split("\n\n", 1)[0] + "\n"
            script = r"""
set -uo pipefail
HOME="$1/home"; INSTALL_DIR="$1/install folder"
PROJ="$INSTALL_DIR/Amadeus-Project"; INSTALL_LOG="$INSTALL_DIR/install.log"
CM_DIR="$PROJ/memory_sidecar"; CM_BACKUP="$CM_DIR/.amadeus-venv-backup"
VOICE_ENV=GPTSoVITS; INSTALL_OS="$(uname -s)"
EMBED_MODEL_DIR=hub/models--Qwen--Qwen3-Embedding-0.6B
mkdir -p "$HOME" "$INSTALL_DIR"
unset HF_HOME HF_HUB_CACHE HUGGINGFACE_HUB_CACHE XDG_CACHE_HOME AMADEUS_SHARED_TOOLS
log() { printf '%s\n' "$1"; }
die() { printf 'ERROR %s\n' "$1"; exit 1; }
""" + tunables + layout(INSTALLERS[0]) + body
            # Windows text-mode subprocess stdin turns LF back into CRLF.
            result = subprocess.run(
                [_BASH, "-s", "--", _posix(folder)],
                input=script.encode("utf-8"), capture_output=True, timeout=30,
            )
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, output + result.stderr.decode("utf-8", errors="replace"))
        return output

    def test_default_prefixes_legacy_sources_and_relative_priority(self):
        output = self.run_layout(r"""
INSTALL_DIR="$HOME/Amadeus"
PROJ="$INSTALL_DIR/Amadeus-Project"
CONDA_EXE="$HOME/miniconda3/bin/conda"
CONDA_CANDIDATES=("$CONDA_EXE")
mkdir -p "$PROJ/.runtime" "$(dirname "$CONDA_EXE")"
printf '#!/usr/bin/env bash\nexit 0\n' >"$CONDA_EXE"
chmod +x "$CONDA_EXE"
plan_install_layout
[ -z "$OLD_CONDA_HOME" ] || exit 2
printf 'fresh=%s|%s|%s\n' "$APP_PREFIX" "$TOOLS_DIR" "$EMBED_HOME"
: >"$HOME/miniconda3/.amadeus-managed"
printf '%s' '-test' >"$PROJ/.runtime/env_suffix.txt"
legacy="$HOME/miniconda3/envs/amadeus-test"
mkdir -p "$legacy/bin" "$HOME/.amadeus-tools/node"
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
[ "$OLD_CONDA_HOME" = "$HOME/miniconda3" ] || exit 2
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
if [ "$switch" = marker ]; then : >"$legacy_tools/.shared"; fi
if [ "$switch" = env ]; then export AMADEUS_SHARED_TOOLS=1; fi
CONDA_EXE="$legacy_conda/bin/conda"
CONDA_CANDIDATES=("$CONDA_EXE")
plan_install_layout
printf 'planned=%s|%s\n' "$(tool_move_mode "$(tool_source node)")" "$OLD_CONDA_HOME"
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
    [ ! -e "$legacy_tools/node" ] && [ ! -e "$legacy_tools/speech" ] || exit 2
else
    [ -x "$legacy_tools/node/bin/node" ] || exit 2
    [ "$(cat "$legacy_tools/speech/faster-whisper-small/.verified")" = speech ] || exit 2
    migrate_managed_conda || exit 2
    [ ! -e "$OWN_CONDA_HOME" ] || exit 2
fi
[ -x "$legacy_conda/bin/conda" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2
move_tool_files
""")
        self.assertEqual(output.splitlines().count(SHARED_TOOLS_NOTICE), int(shared))
        if shared:
            self.assertIn("planned=copy|", output.splitlines())
        else:
            self.assertRegex(output.splitlines()[0], r"planned=move\|.*/home/\.amadeus-tools/miniconda3$")

    def test_shared_marker_copies_legacy_tools_and_keeps_the_base(self):
        self.check_legacy_tools("marker", shared=True)

    def test_shared_env_var_copies_legacy_tools_and_keeps_the_base(self):
        self.check_legacy_tools("env", shared=True)

    def test_without_shared_switch_legacy_tools_are_moved(self):
        self.check_legacy_tools("none", shared=False)

    def test_only_this_install_env_moves_out_of_a_conda_base_with_foreign_envs(self):
        self.run_layout(r"""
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
CONDA_CANDIDATES=("$CONDA_EXE")
plan_install_layout
[ "$OLD_CONDA_HOME" = "$legacy" ] && [ "$OLD_APP_PREFIX" = "$own_env" ] || exit 2
app_smoke() { [ -x "$1/bin/python" ]; }
move_part app "$OLD_APP_PREFIX" "$APP_PREFIX" || exit 2
[ ! -e "$own_env" ] && [ -x "$APP_PREFIX/bin/python" ] || exit 2
check_rebuild_space() { :; }
install_managed_conda() { mkdir -p "$OWN_CONDA_HOME"; }
migrate_managed_conda || exit 2
[ -x "$foreign_env/bin/python" ] && [ -x "$legacy/bin/conda" ] && [ -d "$OWN_CONDA_HOME" ]
""")

    def test_scratch_cleanup_runtime_and_interrupted_move(self):
        self.run_layout(r"""
begin_install_scratch
[ "$TMPDIR" = "$INSTALL_DIR/downloads/temp" ] || exit 2
[ "$PIP_CACHE_DIR" = "$INSTALL_DIR/downloads/cache/pip" ] || exit 2
[ "$UV_CACHE_DIR" = "$INSTALL_DIR/downloads/cache/uv" ] || exit 2
[ "$npm_config_cache" = "$INSTALL_DIR/downloads/cache/npm" ] || exit 2
[ "$CONDA_PKGS_DIRS" = "$INSTALL_DIR/downloads/cache/conda" ] || exit 2
CONDA_CANDIDATES=("$HOME/fake-conda")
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

source="$HOME/old-node"
target="$TOOLS_DIR/node"
mkdir -p "$source"
printf data >"$source/node-data"
begin_move rename "$source" "$target" || exit 2
mv "$source" "$target" || exit 2
recover_move || exit 2
[ -f "$source/node-data" ] && [ ! -e "$target" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2

begin_move transfer "$source" "$target" || exit 2
cp -a "$source" "$target" || exit 2
: >"$MOVE_JOURNAL/committed"
recover_move || exit 2
[ ! -e "$source" ] && [ -f "$target/node-data" ] && [ ! -e "$MOVE_JOURNAL" ] || exit 2

cleanup_install_scratch
trap - EXIT
[ ! -e "$TMPDIR" ] && [ ! -e "$INSTALL_CACHE" ] && [ ! -e "$INSTALL_LOCK" ]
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
