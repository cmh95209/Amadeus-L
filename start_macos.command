#!/usr/bin/env bash
# Pass --no-model to launch without the built-in model.

set -u

# TUNABLES
UPDATE_EXIT=75
DISCORD_URL="https://discord.gg/YxYkZPSVf3"

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
cd "$PROJECT_ROOT" || exit 1
INSTALL_DIR="$(dirname "$PROJECT_ROOT")"
RUNTIME_ROOT="$INSTALL_DIR/runtime"
UPDATER="$INSTALL_DIR/downloads/updater/install_macos.sh"
PENDING="$PROJECT_ROOT/.runtime/pending_update.txt"
PENDING_ARGS="$PROJECT_ROOT/.runtime/pending_update_args.txt"
INSTALL_LOG="$INSTALL_DIR/install_macos.log"
START_PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export PATH="$START_PATH"

runtime_value() {
    if [ -f ".runtime/$1.txt" ]; then cat ".runtime/$1.txt"; fi
}

env_suffix() {
    local value
    value="$(runtime_value env_suffix)"
    case "$value" in -?*) ;; *) return 0 ;; esac
    case "$value" in *[!a-zA-Z0-9_-]*) ;; *) printf '%s' "$value" ;; esac
}

find_conda() {
    local candidate
    for candidate in "$RUNTIME_ROOT/miniconda3/bin/conda" "$RUNTIME_ROOT/miniforge3/bin/conda" \
            "$(runtime_value conda_exe)" "$(command -v conda)" "$HOME/.amadeus-tools/miniconda3/bin/conda" \
            "$HOME/anaconda3/bin/conda" "$HOME/miniconda3/bin/conda" "$HOME/miniforge3/bin/conda" \
            "$HOME/opt/anaconda3/bin/conda" "/opt/anaconda3/bin/conda" \
            "/opt/anaconda3/condabin/conda" "/opt/homebrew/Caskroom/miniconda/base/bin/conda"; do
        if [ -x "$candidate" ] && "$candidate" --version >/dev/null 2>&1; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    return 1
}

find_app_python() {
    local suffix candidate conda
    suffix="$(env_suffix)"
    for candidate in "$RUNTIME_ROOT/envs/amadeus$suffix/bin/python" "$(runtime_value app_python)" \
            "$HOME/.conda/envs/amadeus$suffix/bin/python"; do
        if [ -x "$candidate" ]; then printf '%s\n' "$candidate"; return; fi
    done
    conda="$(find_conda)" || return 1
    candidate="$("$conda" run -n "amadeus$suffix" --no-capture-output \
        python -c 'import sys; print(sys.executable)' | tail -1)"
    [ -x "$candidate" ] && printf '%s\n' "$candidate"
}

add_tools_path() {
    local tools="$1"
    [ -d "$tools" ] || return 0
    export PATH="$tools/node/bin:$tools/bin:$tools/git/bin:$tools/git-lfs/bin:$tools/ffmpeg/bin:$tools:$PATH"
}

repair_memory_paths() {
    local cm_prefix="$RUNTIME_ROOT/envs/amadeus-cm$(env_suffix)"
    [ -x "$cm_prefix/bin/python" ] || return 0
    repair_memory_config "$1" "$cm_prefix-venv/pyvenv.cfg" "$cm_prefix/bin" || return
    repair_memory_config "$1" "$PROJECT_ROOT/memory_sidecar/venv/pyvenv.cfg" "$cm_prefix/bin"
}

repair_memory_config() {
    [ -f "$2" ] || return 0
    "$1" -IS - "$2" "$3" <<'PY_MEMORY_PATHS'
import os
from pathlib import Path
import re
import sys

config, base = map(Path, sys.argv[1:])
if config.is_symlink():
    sys.exit(0)
raw = config.read_bytes()
match = re.search(rb"(?m)^(home[ \t]*=[ \t]*)([^\r\n]+)", raw)
if match and match[2] != os.fsencode(base):
    updated = raw.replace(match[2] + b"/", os.fsencode(base) + b"/")
    updated = re.sub(rb"(?m)^(home[ \t]*=[ \t]*)[^\r\n]+", lambda m: m[1] + os.fsencode(base), updated)
    temp = config.with_name(config.name + ".amadeus-start")
    temp.write_bytes(updated)
    temp.chmod(config.stat().st_mode)
    os.replace(temp, config)
for link in (config.parent / "bin").glob("python*"):
    if link.is_symlink() and os.path.isabs(os.readlink(link)):
        interpreter = base / Path(os.readlink(link)).name
        if interpreter.is_file():
            temp = link.with_name(link.name + ".amadeus-start")
            temp.unlink(missing_ok=True)
            temp.symlink_to(os.path.relpath(interpreter, link.parent))
            os.replace(temp, link)
PY_MEMORY_PATHS
}

run_launcher() (
    local python="$1" hf_home
    shift
    add_tools_path "$HOME/.amadeus-tools"
    add_tools_path "$(runtime_value tools_dir)"
    add_tools_path "$RUNTIME_ROOT/tools"
    hf_home="$RUNTIME_ROOT/cache/huggingface"
    if [ ! -d "$hf_home" ]; then hf_home="$(runtime_value hf_home)"; fi
    if [ -d "$hf_home" ]; then
        export HF_HOME="$hf_home" HF_HUB_CACHE="$hf_home/hub"
    fi
    repair_memory_paths "$python" || printf '%s\n' "Could not refresh the memory toolbox paths."
    exec "$python" "$PROJECT_ROOT/scripts/launcher.py" "$@"
)

run_updater() {
    local record="" branch source
    local unsafe_source="[[:cntrl:]\"'&|%!^<>\`$;*?]"
    # Read to EOF without stripping newlines. A NUL delimiter also invalidates the record.
    if [ -f "$PENDING_ARGS" ] && ! IFS= read -r -d '' record < "$PENDING_ARGS" && [[ "$record" == *$'\t'* ]]; then
        branch="${record%%$'\t'*}"
        source="${record#*$'\t'}"
        if [[ "$branch" =~ ^[A-Za-z0-9_][A-Za-z0-9._/-]*$ && ! "$source" =~ $unsafe_source ]]; then
            set -- --branch "$branch"
            if [ -n "$source" ]; then set -- "$@" --source "$source"; fi
        fi
    fi
    PATH="$START_PATH" bash "$UPDATER" "$INSTALL_DIR" --from-launcher "$@"
}

while :; do
    APP_PYTHON="$(find_app_python)" || {
        echo "Amadeus's app Python could not be found. See $INSTALL_LOG."
        exit 1
    }
    run_launcher "$APP_PYTHON" "$@"
    EXIT_CODE=$?
    if [ "$EXIT_CODE" -ne "$UPDATE_EXIT" ] || [ ! -f "$UPDATER" ]; then break; fi

    TAG=""
    if [ -f "$PENDING" ]; then TAG="$(cat "$PENDING")"; fi
    printf 'Updating Amadeus to %s...\n' "${TAG:-the latest version}"
    run_updater
    UPDATE_RESULT=$?
    rm -f "$PENDING" "$PENDING_ARGS" "$UPDATER"
    if [ "$UPDATE_RESULT" = 0 ]; then
        echo "Update finished. Starting Amadeus..."
    else
        if ! find_app_python >/dev/null; then
            echo "The update did not finish. See $INSTALL_LOG."
            exit "$UPDATE_RESULT"
        fi
        echo "The update did not finish. Trying to start Amadeus from this folder."
    fi
done

if [ "$EXIT_CODE" -ne 0 ]; then
    echo
    echo "Amadeus launcher exited with an error."
    echo "The details are in the logs folder: $PROJECT_ROOT/logs"
    echo "Need help? Ask on our Discord: $DISCORD_URL - and send the logs folder $PROJECT_ROOT/logs."
    read -r -p "Press Enter to close..." _ || true
fi

exit "$EXIT_CODE"
