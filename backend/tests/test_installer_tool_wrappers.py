"""Linux tester v3.4.0 (bug report #5): an update stopped at its startup check because a distro npm
(/usr/bin/npm -> /usr/lib/node_modules/...) counted as "outside her tools", and the rollback left
runtime/tools/bin/git-lfs pointing at a basics folder that went back, so every re-run stopped at Step 2.
The v3.4.1 installer must repair such a PC by itself."""

import unittest

import test_installer_unix_layout as layout

INSTALLERS, script_text = layout.INSTALLERS, layout.script_text

LINUX, MAC = INSTALLERS


class ToolWrapperRepairTests(unittest.TestCase):
    run_layout = layout.LayoutShellTests.run_layout

    def test_dead_launchers_are_removed_and_everything_else_stays(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
set -e
bin="$INSTALL_DIR/runtime/tools/bin"; ff="$INSTALL_DIR/runtime/tools/ffmpeg/bin"
mkdir -p "$bin" "$ff" "$INSTALL_DIR/runtime/tools/basics/bin"
wrap() { printf '#!/bin/sh\nexec "$(dirname "$0")/%s/bin/%s" "$@"\n' "$2" "$3" >"$1/$3"; chmod +x "$1/$3"; }
wrap "$bin" ../basics git-lfs                       # the tester's broken launcher
wrap "$bin" ../basics git                           # target present: stays
printf '#!/bin/sh\nexit 0\n' >"$INSTALL_DIR/runtime/tools/basics/bin/git"; chmod +x "$INSTALL_DIR/runtime/tools/basics/bin/git"
wrap "$ff" ../conda ffprobe                         # broken FFmpeg launcher
printf '#!/bin/sh\nexec "$(dirname "$0")/../basics/bin/curl" "$@" --extra\n' >"$bin/curl"   # not ours: stays
ln -s "$HOME/nowhere" "$bin/node" 2>/dev/null || ln -s "$bin/git" "$bin/node"   # a link: never touched (Git Bash: no dangling links)
wrap "$bin" ../basics git-lfs-copy; mv "$bin/git-lfs-copy" "$bin/other-name"   # names a different tool: stays
drop_dead_tool_wrappers
for name in git-lfs git curl node other-name; do [ -e "$bin/$name" ] || [ -L "$bin/$name" ] && echo "$name=kept" || echo "$name=gone"; done
[ -e "$ff/ffprobe" ] && echo ffprobe=kept || echo ffprobe=gone
""", installer)
                for expected in ("git-lfs=gone", "git=kept", "curl=kept", "node=kept", "other-name=kept",
                                 "ffprobe=gone", "Removed a broken tool launcher:"):
                    self.assertIn(expected, output)

    def test_launchers_written_during_an_update_go_away_with_a_rollback(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
set -e
git init -q "$PROJ"
git -C "$PROJ" -c user.name=t -c user.email=t@t commit -q --allow-empty -m one
mkdir -p "$INSTALL_DIR/runtime"
cp "$3/scripts/installer_state.py" "$INSTALL_DIR/runtime/.update-recovery.py"
plan_install_layout
mkdir -p "$TOOLS_DIR/bin" "$TOOLS_DIR/basics/bin"
printf 'mine\n' >"$TOOLS_DIR/bin/keep-me"
for tool in git curl git-lfs; do printf '#!/bin/sh\necho %s-ok\n' "$tool" >"$TOOLS_DIR/basics/bin/$tool"; chmod +x "$TOOLS_DIR/basics/bin/$tool"; done
move_python update-state begin "$INSTALL_DIR" "$$" "$(type -P git)" "$(git -C "$PROJ" rev-parse HEAD)" >/dev/null
UPDATE_TRANSACTION=1
write_tool_wrappers "$TOOLS_DIR/basics" "$TOOLS_DIR/bin" git curl
write_tool_wrappers "$TOOLS_DIR/basics" "$TOOLS_DIR/bin" git-lfs
"$TOOLS_DIR/bin/git-lfs"
[ "$(cat "$TOOLS_DIR/bin/keep-me")" = mine ] && echo during=kept
ls "$TOOLS_DIR" | grep -c amadeus-update-new || true
move_python update-state recover "$INSTALL_DIR" "$$" >/dev/null   # this run owns the update
printf 'after:'; ls -A "$TOOLS_DIR/bin" | tr '\n' ' '; echo
[ ! -e "$INSTALL_DIR/runtime/.update-transaction" ] && echo journal=gone
""", installer)
                self.assertIn("git-lfs-ok", output)
                self.assertIn("during=kept", output)
                self.assertIn("after:keep-me \n", output)
                self.assertIn("journal=gone", output)

    def test_launchers_stay_after_a_committed_update_and_on_a_fresh_install(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
set -e
git init -q "$PROJ"
git -C "$PROJ" -c user.name=t -c user.email=t@t commit -q --allow-empty -m one
mkdir -p "$INSTALL_DIR/runtime"
cp "$3/scripts/installer_state.py" "$INSTALL_DIR/runtime/.update-recovery.py"
plan_install_layout
mkdir -p "$TOOLS_DIR/basics/bin"
printf '#!/bin/sh\necho lfs-ok\n' >"$TOOLS_DIR/basics/bin/git-lfs"; chmod +x "$TOOLS_DIR/basics/bin/git-lfs"
UPDATE_TRANSACTION=0
write_tool_wrappers "$TOOLS_DIR/basics" "$TOOLS_DIR/bin" git-lfs
"$TOOLS_DIR/bin/git-lfs"
rm -f "$TOOLS_DIR/bin/git-lfs"
move_python update-state begin "$INSTALL_DIR" "$$" "$(type -P git)" "$(git -C "$PROJ" rev-parse HEAD)" >/dev/null
UPDATE_TRANSACTION=1
write_tool_wrappers "$TOOLS_DIR/basics" "$TOOLS_DIR/bin" git-lfs
move_python update-state commit "$INSTALL_DIR" >/dev/null
"$TOOLS_DIR/bin/git-lfs"
""", installer)
                self.assertEqual(output.count("lfs-ok"), 2, output)

    def test_dead_launchers_go_before_anything_uses_git(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                text = script_text(installer)
                main = text.split("# <<< INSTALL LAYOUT FUNCTIONS", 1)[1]
                recover = main.index('recover_install_update || die "Could not restore the interrupted update."')
                drop = main.index("    drop_dead_tool_wrappers\n")
                preflight = main.index("! preflight_project_update; then exit 1; fi")
                self.assertLess(recover, drop)
                self.assertLess(drop, preflight)

    def test_pc_tools_count_only_from_system_folders_and_outside_home(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
sys="$1/sys"; nvm="$HOME/.nvm/bin"; hers="$INSTALL_DIR/runtime/tools/bin"
mkdir -p "$sys/bin" "$sys/lib/npm" "$nvm" "$hers"
tool() { printf '#!/bin/sh\nexit 0\n' >"$1/$2"; chmod +x "$1/$2"; }
tool "$nvm" node; tool "$nvm" git; tool "$sys/bin" git; tool "$hers" git-lfs; tool "$nvm" ffmpeg
tool "$sys/lib/npm" npm-cli.js; ln -s ../lib/npm/npm-cli.js "$sys/bin/npm"
mkdir -p "$HOME/.amadeus-tools"; tool "$HOME/.amadeus-tools" curl; ln -s "$HOME/.amadeus-tools/curl" "$sys/bin/curl"
SYSTEM_TOOL_DIRS="$sys/bin"; PATH="$nvm:$sys/bin:$hers:$PATH"; KEEP_OUTSIDE=0
for name in node git git-lfs ffmpeg npm; do printf '%s=%s\n' "$name" "$(usable_tool "$name" || echo NONE)"; done
if [ -L "$sys/bin/curl" ]; then printf 'curl=%s
' "$(usable_tool curl || echo NONE)"; else echo curl=NONE; fi
""", installer)
                lines = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
                self.assertEqual(lines["node"], "NONE", output)            # nvm only: she gets her own
                self.assertEqual(lines["ffmpeg"], "NONE", output)          # outside the system folders
                self.assertEqual(lines["curl"], "NONE", output)            # "Y": a link into the old tools folder
                self.assertTrue(lines["git"].endswith("/sys/bin/git"), output)   # skips the nvm copy first on PATH
                self.assertTrue(lines["git-lfs"].endswith("/runtime/tools/bin/git-lfs"), output)
                self.assertTrue(lines["npm"].endswith("/sys/bin/npm"), output)   # a distro-style link counts

    def test_startup_check_accepts_pc_tools_outside_home_on_both_answers(self):
        for installer in INSTALLERS:
            with self.subTest(installer=installer.name):
                output = self.run_layout(r"""
mkdir -p "$PROJ/.runtime"
plan_install_layout
sys="$1/sys"; mkdir -p "$sys/bin" "$sys/lib/node_modules/npm/bin" "$HOME/miniforge3/bin" "$HOME/miniforge3/envs/amadeus/bin"
for tool in node git git-lfs ffmpeg ffprobe; do printf '#!/bin/sh\nexit 0\n' >"$sys/bin/$tool"; done
printf '#!/bin/sh\nexit 0\n' >"$sys/lib/node_modules/npm/bin/npm-cli.js"
ln -s ../lib/node_modules/npm/bin/npm-cli.js "$sys/bin/npm"
chmod +x "$sys/bin/"* "$sys/lib/node_modules/npm/bin/npm-cli.js"
printf '#!/bin/sh\necho conda 1\n' >"$HOME/miniforge3/bin/conda"; chmod +x "$HOME/miniforge3/bin/conda"
printf '#!/bin/sh
exec "%s" "$@"
' "$2" >"$HOME/miniforge3/envs/amadeus/bin/python"
chmod +x "$HOME/miniforge3/envs/amadeus/bin/python"
APP_PREFIX="$HOME/miniforge3/envs/amadeus"; app_py="$APP_PREFIX/bin/python"; cm_py="$CM_PREFIX/bin/python"
env_python() { printf '%s' "$VOICE_PREFIX/bin/python"; }
app_ok=1; memory_ok=1; voice_ok=1; frontend_ok=1; MOVE_JOURNAL="$HOME/no-journal"; MEMORY_VENV="$CM_DIR/venv"
embedder_cached() { :; }; app_smoke() { :; }; memory_smoke() { :; }; validate_voice() { :; }
CONDA="$HOME/miniforge3/bin/conda"; SYSTEM_TOOL_DIRS="$sys/bin"
KEEP_OUTSIDE=1; KEPT_TOOLS_DIR="$HOME/.amadeus-tools"
if cleanup_startup_check >"$HOME/out" 2>&1; then echo no=pass; else echo no=fail; cat "$HOME/out"; fi
KEEP_OUTSIDE=0; KEPT_TOOLS_DIR=""; CONDA="$RUNTIME_ROOT/miniconda3/bin/conda"
mkdir -p "$RUNTIME_ROOT/miniconda3/bin"; cp "$HOME/miniforge3/bin/conda" "$CONDA"
if cleanup_startup_check >"$HOME/out" 2>&1; then echo yes=pass; else echo yes=fail; cat "$HOME/out"; fi
mkdir -p "$HOME/.nvm/bin"; mv "$sys/bin/node" "$HOME/.nvm/bin/node"; ln -s "$HOME/.nvm/bin/node" "$sys/bin/node"
if [ -L "$sys/bin/node" ]; then
    if cleanup_startup_check >"$HOME/out" 2>&1; then echo home=pass; else echo home=fail; grep -c '^Startup check failed:' "$HOME/out" || true; fi
else echo home=skipped; fi
""", installer)
                lines = output.splitlines()
                self.assertIn("no=pass", lines, output)
                self.assertIn("yes=pass", lines, output)
                self.assertTrue("home=fail" in lines or "home=skipped" in lines, output)   # a home-folder copy never counts

    def test_linux_always_uses_her_own_node(self):
        step = script_text(LINUX).split("# --- 2c. Node.js", 1)[1].split('NPM="$NODE_BIN_DIR/npm"', 1)[0]
        self.assertNotIn('command -v node)', step)        # never the PC's own Node.js
        self.assertIn('NODE_BIN_DIR="$TOOLS_DIR/node/bin"', step)
        self.assertIn('NODE_BIN_DIR="$KEPT_TOOLS_DIR/node/bin"', step)
        self.assertIn('stage_part_replacement "$TOOLS_DIR/node"', step)


if __name__ == "__main__":
    unittest.main()
