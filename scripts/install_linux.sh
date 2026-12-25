#!/usr/bin/env bash
# ============================================================================
#  AMADEUS - ONE-SHOT INSTALLER FOR LINUX   v3.7.1  (resumable / safe to re-run)
#  This is the official Linux installer, served from Amadeus-L to new Linux
#  installs. It follows the macOS installer (install_macos.sh) step for step,
#  with the Windows installer's graphics-card rules for her built-in model.
#
#  Installs everything Amadeus needs to run on a Linux PC:
#    - the app itself (a copy of the project, straight from Amadeus-L)
#    - her three Python toolboxes (the app, her long-term memory, her voice)
#    - the voice engine and its voice models
#    - the web page (Node.js)
#    - optionally her own built-in local model (Gemma 4 + llama.cpp)
#
#  No administrator (sudo) password is needed. Tools this PC lacks (git,
#  curl, Git-LFS, FFmpeg) come from conda-forge. A chosen install folder
#  keeps Amadeus dependencies together.
#  The one thing this installer cannot do for you: your graphics card's
#  driver (NVIDIA's own driver for NVIDIA cards) - install it the usual way
#  for your Linux version first, if you want her to use the card.
#
#  TESTED ON: Ubuntu 22.04 / 24.04 and Debian 12 (and versions based on
#  them, like Linux Mint and Pop!_OS), 64-bit Intel/AMD processors (x86_64).
#  Other Linux versions should work, but are not tested.
#
#  HOW TO RUN (in a terminal):
#     wget -O install_linux.sh "<installer URL from Amadeus-L>"
#     bash install_linux.sh                 # lands in ~/Amadeus
#     bash install_linux.sh ~/Some/Folder   # or anywhere you like
#  (curl -fsSL "<URL>" -o install_linux.sh works too.)
#
#
#  TEST OPTIONS (for the project's own test installs; nobody else needs
#  them - they change only where the code comes from, never the steps):
#     --branch NAME             install that branch of Amadeus-L (default: main)
#     --source DIR              get the project files from a local Git checkout
#     --simulate-gpu nvidia|nvidia-nodriver|amd|intel|none   pretend the card
#     --simulate-vram-gb N      pretend the card has N GB of graphics memory
#     --simulate-driver X.Y     pretend the NVIDIA driver version
#     --simulate-cuda X.Y       pretend nvidia-smi reports CUDA version X.Y
#     --simulate-cc X.Y         pretend the card's generation (compute
#                               capability, e.g. 7.5 or 12.0)
#     --simulate-ram-gb N       pretend this PC has N GB of memory (-1 for unknown)
#     --hardware-check-only [--json]   only show which model this PC gets
#     --skip-llm-download       all screens, but no model downloads
#     --llm-screens-only        ONLY the model screens + its settings file
#
#  WHAT'S NEW IN v3.7.1 (December 2026):
#   - Updates continue when program files were edited or are missing. Edited
#     files are saved in the my-edits folder.
#   - App update: Kurisu 08 Holly in Merlot Christmas outfit (default for the
#     holidays, tap her pom-pom) + outfit-change reactions; movement in step
#     with her voice; local servers that hide their context size; built-in
#     context size setting.
#
#  WHAT'S NEW IN v3.7.0 (December 2026):
#   - App update: Kurisu 08 look; her passing thoughts; optional file recall
#     check; Basalt and Strata servers; settings per connection; load and
#     unload local parts. Built-in model: llama.cpp b13368 (was b11400).
#
#  WHAT'S NEW IN v3.6.0 (December 2026):
#   - App update: YouTube link watching and watch memory; self-awareness
#     (version, update news, restarts, voice/memory/connection changes);
#     steadier long chats. Installs yt-dlp 2026.10.21 for YouTube.
#
#  WHAT'S NEW IN v3.5.1 (December 2026):
#   - App update: chat groups and archive; Avatar Director (livelier Live2D,
#     mood levels, stronger smile); older launchers can see updates again.
#
#  WHAT'S NEW IN v3.5.0b (December 2026):
#   - Installer: STEP 3 names files that block an update and repairs leftovers
#     from an interrupted update; app update: editing her message is faster.
#
#  WHAT'S NEW IN v3.5.0a (December 2026):
#   - App update: fix intermittent web search failures with the built-in model.
#
#  WHAT'S NEW IN v3.5.0 (December 2026):
#   - App update: Gallery, chat search, voice volume/mute controls,
#     faster and cheaper chats (helper model, prompt cache, Flex);
#     the installer itself works the same as in v3.4.3.
#
#  WHAT'S NEW IN v3.4.3 (December 2026):
#   - A small app fix (touch replies always show in the chat); the
#     installer itself works the same as in v3.4.2.
#
#  WHAT'S NEW IN v3.4.2 (December 2026):
#   - Updates reuse her memory model already on the computer instead of
#     downloading it again, and clean up the old copy properly.
#
#  WHAT'S NEW IN v3.4.1 (December 2026):
#   - Updates no longer fail when git, Node.js or other tools came from the
#     computer itself, whether you move her tools in (Y) or keep them (N).
#
#  WHAT'S NEW IN v3.4.0 (December 2026):
#   - Updates move Amadeus's own tools into its folder and remove the copies
#     older installers left elsewhere on the computer.
#   - Settings > System can check for updates and start one.
#
#  WHAT'S NEW IN v3.3.0 (November 2026):
#   - Option C sets up Amadeus for in-app sign-in with a ChatGPT Plus or Pro plan.
#
#  WHAT'S NEW IN v3.2.1 (November 2026):
#   - The language question lists Brazilian Portuguese and European
#     Portuguese as two choices (17 languages).
#
#  WHAT'S NEW IN v3.2.0 (November 2026):
#   - The first question asks which language Amadeus shows (her page and
#     the translation of her replies). The answer is saved as
#     backend/language.txt; a re-run keeps it. Changeable in Settings.
#
#  WHAT'S NEW IN v3.1.1 (November 2026):
#   - Installers now carry the app's version number (this file was
#     Linux installer v1.x before). A pinned installer for each release (v3.0 on)
#     installs exactly that version; this one installs the latest.
#   - The last screen names the Settings buttons the app has now
#     (provider, Save, Test) and reminds you to enter your name.
#
#  WHAT'S NEW IN v1.1 (November 2026, app v3.0.3):
#   - Her voice models: only the files she uses are downloaded (about
#     1.2 GB, each checked against its official size and fingerprint) -
#     the same as on Windows. The old step copied the voice engine's whole
#     model page (every engine version) through the temp folder, which
#     needed ~13 GB there and stopped with "Could not download the voice
#     models" on PCs where that folder is small.
#
#  WHAT'S NEW IN v1.0 (November 2026, app v3.0) - first Linux release:
#   - The same steps, questions and checks as the Mac installer v1.6.
#   - Her built-in model follows the Windows rules: an NVIDIA card (with
#     NVIDIA's driver) runs her model with llama.cpp's CUDA build and her
#     voice on the card; an AMD or Intel card runs her model with the
#     Vulkan build and her voice on the processor. The model size follows
#     the card's memory (the same table as on Windows).
#   - No sudo: missing basics (git, curl, Git-LFS, FFmpeg) come from
#     conda-forge; Node.js is the official build, in your home folder.
#   - Adds "Amadeus" to your desktop's app menu, plus start_linux.sh.
#
#  BEFORE RUNNING, HAVE AT HAND (optional, but makes it faster):
#   - nothing required; the installer fetches everything it needs.
#   - Option A (graphics card with 6 GB+): about 9 GB of free disk for her
#     model (plus about 1 GB for llama.cpp's NVIDIA build).
#   - Option B: a cloud service (OpenRouter, OpenAI, ...) or a local model
#     server you already run (Ollama, LM Studio, llama.cpp). You connect
#     her to it AFTER install, from her page.
#
#  AFTER IT FINISHES:
#   Open your app menu and choose "Amadeus" (or run
#   ~/Amadeus/Amadeus-Project/start_linux.sh) and follow her introduction.
# ============================================================================

set -uo pipefail

# ----------------------------------------------------------------------------
#  Pretty output
# ----------------------------------------------------------------------------
if [ -t 1 ]; then
    C_RESET=$'\033[0m'; C_DIM=$'\033[2m'; C_BOLD=$'\033[1m'
    C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YEL=$'\033[33m'; C_BLU=$'\033[34m'
else
    C_RESET=""; C_DIM=""; C_BOLD=""; C_RED=""; C_GRN=""; C_YEL=""; C_BLU=""
fi

INSTALL_LOG=""   # set once INSTALL_DIR is known; every line is tee'd to it
# The Amadeus help channel (one constant per script): every failure ends
# with this line + the exact file to send.
DISCORD_URL="https://discord.gg/YxYkZPSVf3"
tee_to() { if [ -n "$INSTALL_LOG" ]; then tee -a "$INSTALL_LOG"; else cat; fi; }

log()  { printf '%s%s%s\n' "$C_DIM" "$1" "$C_RESET" | tee_to; }
step() {
    printf '%s\n' "============================================================" | tee_to
    printf '%s %sSTEP %s: %s%s\n' "$C_BOLD" "$C_BLU" "$1" "$2" "$C_RESET" | tee_to
    printf '%s\n' "============================================================" | tee_to
}
die() {
    local extra="${3:-}"
    printf '%s%s%s\n' "$C_BOLD$C_RED" "STOPPED: $1" "$C_RESET" | tee_to
    if [ -n "${2:-}" ]; then
        printf '%s%s%s\n' "$C_DIM" "$2" "$C_RESET" | tee_to
    fi
    copy_install_log
    # Where to get help: the Discord + the exact file to send - the install
    # log, and voice_pip.log when the voice packages failed.
    if [ -n "${INSTALL_LOG:-}" ]; then
        printf '%s\n' "Need help? Ask on our Discord: $DISCORD_URL - and send the file $INSTALL_LOG." | tee_to
    else
        printf '%s\n' "Need help? Ask on our Discord: $DISCORD_URL." | tee_to
    fi
    if [ -n "$extra" ]; then
        printf '%s\n' "  (and this one too: $extra)" | tee_to
    fi
    exit 1
}

# ----------------------------------------------------------------------------
#  The app's language (multi-language, 2026-11-19): one question, saved as
#  backend/language.txt (the app's own setting, changeable in Settings).
#  The installer itself stays English.
# ----------------------------------------------------------------------------
APP_LANGUAGE=""
APP_LANGUAGES="en|English|English
zh|Simplified Chinese|中文
ja|Japanese|日本語
ko|Korean|한국어
es|Spanish|Español
fr|French|Français
de|German|Deutsch
pt|Brazilian Portuguese|Português (Brasil)
pt-pt|European Portuguese|Português (Portugal)
ru|Russian|Русский
ar|Arabic|العربية
hi|Hindi|हिन्दी
ta|Tamil|தமிழ்
ms|Malay|Bahasa Melayu
id|Indonesian|Bahasa Indonesia
th|Thai|ไทย
vi|Vietnamese|Tiếng Việt"
select_app_language() {
    [ -f "$PROJ/backend/language.txt" ] && return 0   # a re-run keeps it
    [ -t 0 ] || return 0   # no one typing (scripted runs, tests): the app asks later
    local a="" i=0 _t n
    log ""
    log "  Which language should Amadeus show (her page and the translation of her replies)?"
    while IFS='|' read -r c en own; do
        i=$((i + 1))
        if [ "$en" = "$own" ]; then printf '  %2d) %s\n' "$i" "$own"; else printf '  %2d) %s  (%s)\n' "$i" "$own" "$en"; fi
    done <<EOF_LANGS
$APP_LANGUAGES
EOF_LANGS
    n=$i   # menu size
    for _t in 1 2 3 4 5 6 7 8 9 10; do
        read -r -p "  Type a number and press Enter (just Enter = English): " a || a="1"
        a="$(printf '%s' "$a" | tr -d '[:space:]')"
        [ -z "$a" ] && a="1"
        case "$a" in *[!0-9]*) continue ;; esac
        if [ "$a" -ge 1 ] && [ "$a" -le "$n" ]; then break; fi
    done
    case "$a" in ''|*[!0-9]*) a=1 ;; esac
    { [ "$a" -ge 1 ] && [ "$a" -le "$n" ]; } || a=1
    APP_LANGUAGE="$(printf '%s\n' "$APP_LANGUAGES" | sed -n "${a}p" | cut -d'|' -f1)"
    log "  (language: $APP_LANGUAGE)"
    return 0
}
save_app_language() {
    local path="$PROJ/backend/language.txt"
    [ -n "$APP_LANGUAGE" ] && [ -d "$PROJ/backend" ] && [ ! -f "$path" ] || return 0
    {
        printf '%s\n' "$APP_LANGUAGE"
        printf '%s\n' "# Amadeus display language: change the code on the first line, save,"
        printf '%s\n' "# then refresh the Amadeus page. Unknown or empty = English."
        printf '# %s\n' "$(printf '%s\n' "$APP_LANGUAGES" | awk -F'|' '{ printf "%s%s %s", (NR > 1 ? ", " : ""), $1, $2 }')"
    } > "$path" 2>/dev/null || true
    return 0
}

# The installer's log, copied into the app's logs folder so it stays with the
# other logs (the launcher keeps the copy up to date on start). A problem
# copying it never stops the install.
copy_install_log() {
    [ -n "${INSTALL_LOG:-}" ] || return 0
    [ -f "$INSTALL_LOG" ] || return 0
    [ -n "${PROJ:-}" ] && [ -d "$PROJ" ] || return 0
    mkdir -p "$PROJ/logs" 2>/dev/null || return 0
    if cp -f "$INSTALL_LOG" "$PROJ/logs/install_log.txt" 2>/dev/null; then
        log "  Install log also copied to: $PROJ/logs/install_log.txt"
    fi
    return 0
}

# ----------------------------------------------------------------------------
#  Configuration (keep in sync with the Windows and Mac installers)
# ----------------------------------------------------------------------------
REPO_URL="https://github.com/cmh95209/Amadeus-L"
BRANCH="main"
INSTALLER_VERSION="v3.7.1"
LEGACY_BRANCH="feature/character-memory-spike"
GPT_REPO_URL="https://github.com/RVC-Boss/GPT-SoVITS.git"
# Her voice's model files: only the 8 she loads (about 1.2 GB), pinned to
# one version of the voice engine's model page, each checked against its
# published size + SHA-256 - the same list as the Windows installer. (The
# old step cloned the whole page - every engine version - which needed
# ~13 GB in the temp folder; on many Linux PCs /tmp lives in memory and is
# far smaller, so the download stopped half-way. Tester report 2026-11-09.)
VOICE_REPO_URL="https://huggingface.co/lj1995/GPT-SoVITS/resolve/8f8857563c040d542de108a2c18b0425abd6c9c5"
# One "path bytes sha256" per line.
VOICE_FILES="chinese-roberta-wwm-ext-large/config.json 963 3d57de2fd7e80d0e5c8ff194f0bbb6baa10df7e43fc262a0cc71298a78b0a3e5
chinese-roberta-wwm-ext-large/tokenizer.json 268962 173796956820ea27bd14f76bf28162607ff4254807e2948253eb5b46f5bb643b
chinese-roberta-wwm-ext-large/pytorch_model.bin 651225145 e53a693acc59ace251d143d068096ae0d7b79e4b1b503fa84c9dcf576448c1d8
chinese-hubert-base/config.json 1449 c3e5060a1277e0f078cc6be9da4528a605dba6ece93018981fe2c820e5c7b103
chinese-hubert-base/preprocessor_config.json 212 dcd684124d06722947939d41ea6ae58dbf10968c60a11a29f23ddc602c64a29b
chinese-hubert-base/pytorch_model.bin 188811417 24164f129c66499d1346e2aa55f183250c223161ec2770c0da3d3b08cf432d3c
gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt 155315150 732f94e63b148066e24c7f9d2637f3374083e637635f07fbdb695dee20ddbe1f
gsv-v2final-pretrained/s2G2333k.pth 106035259 924fdccaa3c574bf139c25c9759aa1ed3b3f99e19a7c529ee996c2bc17663695"

# Miniforge: the community-maintained conda build (no license conditions).
# Stable "latest release" links - they always point at the newest build.
MINIFORGE_URL_X64="https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh"
MINIFORGE_URL_ARM="https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-aarch64.sh"

# Node.js (for the web page). Pinned LTS release (the same as on Windows and
# Mac); the official tarball is unpacked into the home folder.
NODE_VER="v24.21.0"
NODE_DIST_BASE="https://nodejs.org/dist/$NODE_VER"

# The ~130 MB language-identification model her voice engine uses to tell
# which language a line is in (the same address as the other installers).
LID_URL="https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.bin"
LID_DEST_REL="GPT_SoVITS/pretrained_models/fast_langdetect"

NLTK_RESOURCES="averaged_perceptron_tagger_eng averaged_perceptron_tagger cmudict"

# The voice engine's graphics-card PyTorch (CUDA 12.8 build) runs on cards
# of generation ("compute capability") 7.5 or newer = RTX 20 / GTX 16 series
# onwards - the same rule as the Windows installer.
VOICE_MIN_COMPUTE_CAP="7.5"

# Her voice engine's toolbox. Spelled exactly the way the launcher starts it
# ("conda run -n GPTSoVITS"): Linux tells upper and lower case apart.
VOICE_ENV="GPTSoVITS"

# TUNABLES  One-time installation space in GB (decimal).
SPACE_VOICE_CUDA=6.0
SPACE_VOICE_CPU=1.6
SPACE_TORCH_CUDA_PEAK=2.6
SPACE_TORCH_CPU_PEAK=0.3
SPACE_MEMORY_VENV=1.1
SPACE_EMBEDDER=1.2
SPACE_VOICE_MODELS=1.3
SPACE_APP=0.5
SPACE_APP_PYTHON=0.1  # each of the app and memory base environments
SPACE_NODE_MODULES=0.3
SPACE_TOOLS=0.9
SPACE_TOOLS_NODE=0.1
SPACE_TOOLS_SPEECH=0.5
SPACE_CONDA=0.9
SPACE_LLAMA=0.8
SPACE_MARGIN=1.10
NODE_MIN_MAJOR=18
INSTALL_LOCK_GRACE_SECONDS=10
BYTES_PER_GB=1000000000
BYTES_PER_KIB=1024

EMBED_REPO="Qwen/Qwen3-Embedding-0.6B"
EMBED_MODEL_DIR="hub/models--Qwen--Qwen3-Embedding-0.6B"
LID_BYTES=131266198   # the published size (the other installers check the same file)

# ----------------------------------------------------------------------------
#  Machine layout (detected up front)
# ----------------------------------------------------------------------------
ARCH="$(uname -m)"
IS_X64=0
case "$ARCH" in x86_64|amd64) IS_X64=1 ;; esac
IS_WSL=0
if grep -qi microsoft /proc/version 2>/dev/null; then IS_WSL=1; fi

# Where Amadeus itself lands (the first argument that is not an option, or
# the user's Amadeus folder), plus the test options (see the top).
INSTALL_DIR=""
SIM_RAM_GB=-1
SIM_RAM_SET=0
SIM_GPU=""
SIM_VRAM_GB=-1
SIM_DRIVER=""
SIM_CUDA=""
SIM_CC=""
HARDWARE_CHECK_ONLY=0
JSON_OUT=0
SKIP_LLM_DOWNLOAD=0
LLM_SCREENS_ONLY=0
FROM_LAUNCHER=0
SOURCE_DIR=""
while [ $# -gt 0 ]; do
    case "$1" in
        --branch)          BRANCH="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --source)          SOURCE_DIR="${2:?Missing --source directory}"; shift 2 ;;
        --simulate-ram-gb) SIM_RAM_SET=1; SIM_RAM_GB="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --simulate-gpu)    SIM_GPU="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --simulate-vram-gb) SIM_VRAM_GB="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --simulate-driver) SIM_DRIVER="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --simulate-cuda)   SIM_CUDA="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --simulate-cc)     SIM_CC="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        --hardware-check-only) HARDWARE_CHECK_ONLY=1; shift ;;
        --json)            JSON_OUT=1; shift ;;
        --skip-llm-download) SKIP_LLM_DOWNLOAD=1; shift ;;
        --llm-screens-only) LLM_SCREENS_ONLY=1; SKIP_LLM_DOWNLOAD=1; shift ;;
        --from-launcher) FROM_LAUNCHER=1; shift ;;
        --*) printf 'Unknown option: %s\n' "$1"; exit 2 ;;
        *)   INSTALL_DIR="$1"; shift ;;
    esac
done
case "$BRANCH" in ''|-*|*[!A-Za-z0-9._/-]*) printf 'Invalid --branch: %s\n' "$BRANCH"; exit 2 ;; esac
case "$SIM_RAM_GB" in -1|[0-9]|[0-9][0-9]|[0-9][0-9][0-9]) ;; *) printf 'Invalid --simulate-ram-gb: %s\n' "$SIM_RAM_GB"; exit 2 ;; esac
case "$SIM_VRAM_GB" in -1|[0-9]|[0-9][0-9]|[0-9][0-9][0-9]) ;; *) printf 'Invalid --simulate-vram-gb: %s\n' "$SIM_VRAM_GB"; exit 2 ;; esac
case "$SIM_GPU" in ''|nvidia|nvidia-nodriver|amd|intel|none) ;; *) printf 'Invalid --simulate-gpu: %s (nvidia, nvidia-nodriver, amd, intel or none)\n' "$SIM_GPU"; exit 2 ;; esac
case "$SIM_DRIVER" in ''|[0-9]*) ;; *) printf 'Invalid --simulate-driver: %s\n' "$SIM_DRIVER"; exit 2 ;; esac
case "$SIM_DRIVER" in *[!0-9.]*) printf 'Invalid --simulate-driver: %s\n' "$SIM_DRIVER"; exit 2 ;; esac
case "$SIM_CUDA" in ''|[0-9]*) ;; *) printf 'Invalid --simulate-cuda: %s\n' "$SIM_CUDA"; exit 2 ;; esac
case "$SIM_CUDA" in *[!0-9.]*) printf 'Invalid --simulate-cuda: %s\n' "$SIM_CUDA"; exit 2 ;; esac
case "$SIM_CC" in ''|[0-9]*) ;; *) printf 'Invalid --simulate-cc: %s\n' "$SIM_CC"; exit 2 ;; esac
case "$SIM_CC" in *[!0-9.]*) printf 'Invalid --simulate-cc: %s\n' "$SIM_CC"; exit 2 ;; esac
if [ "$FROM_LAUNCHER" = 1 ]; then
    export GIT_TERMINAL_PROMPT=0 PIP_NO_INPUT=1
fi
if [ -n "$SOURCE_DIR" ]; then
    SOURCE_DIR="$(cd -- "$SOURCE_DIR" && pwd -P)" && [ -e "$SOURCE_DIR/.git" ] || {
        printf 'Invalid --source: expected a local Git project folder.\n' >&2
        exit 2
    }
fi
INSTALL_DIR="${INSTALL_DIR:-$HOME/Amadeus}"
case "$INSTALL_DIR" in /*) ;; *) INSTALL_DIR="$PWD/$INSTALL_DIR" ;; esac
# Everything below works from the home folder: started inside some git
# folder, git (and "git lfs install") would act on THAT folder - or stop
# when it cannot read it (2026-11-08, WSL test: voice models arrived as
# Git-LFS placeholders).
cd "$HOME" 2>/dev/null || cd /
PROJ="$INSTALL_DIR/Amadeus-Project"
LEGACY_PLATFORM_LOG="$INSTALL_DIR/install_linux.log"
INSTALL_LOG="$INSTALL_DIR/install_log.txt"

CM_DIR="$PROJ/memory_sidecar"
CM_BACKUP="$CM_DIR/.amadeus-venv-backup"
NODE_BIN_DIR=""   # directory holding node+npm (system one or ours)
NPM=""

# ----------------------------------------------------------------------------
#  Helpers
# ----------------------------------------------------------------------------
ensure_tools_dir() { mkdir -p "$TOOLS_DIR" "$TOOLS_DIR/bin"; }

# Download $1 to $2 with whichever tool this PC has (Ubuntu 24.04 ships wget
# but no curl). Only for the first downloads: from step 2 on, curl is always
# there (the system's, or conda-forge's in ~/.amadeus-tools).
fetch() {
    if command -v curl >/dev/null 2>&1; then
        curl -L --fail --retry 3 --retry-delay 5 --connect-timeout 30 --progress-bar -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q --show-progress --tries=3 -O "$2" "$1" || { rm -f "$2"; return 1; }
    else
        return 1
    fi
}

# All three project environments use the prefix selected during preflight.
env_prefix() {
    case "$1" in
        amadeus) printf '%s' "$APP_PREFIX" ;;
        amadeus-cm) printf '%s' "$CM_PREFIX" ;;
        "$VOICE_ENV") printf '%s' "$VOICE_PREFIX" ;;
    esac
}

ensure_env() {
    local name="$1" py="${2:-3.10}" prefix stage
    prefix="$(env_prefix "$name")"
    if [ -x "$prefix/bin/python" ]; then
        log "  toolbox '$name' already present - reusing it."
        return 0
    fi
    log "  building toolbox '$name' (Python $py) - this can take a minute..."
    stage="$prefix"
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ] && [ -e "$prefix" ]; then
        stage="$(stage_part_replacement "$prefix")" || die "Could not journal the rebuild of '$name'."
    fi
    "$CONDA" create -p "$stage" "python=$py" -y -q -c conda-forge --override-channels && [ -x "$stage/bin/python" ] && \
        finish_part_replacement "$stage" "$prefix" rebase && [ -x "$prefix/bin/python" ] || \
        die "Could not build the '$name' toolbox." "See the install log for details: $INSTALL_LOG"
}

env_python() {
    local prefix
    prefix="$(env_prefix "$1")"
    [ -n "$prefix" ] && printf '%s/bin/python' "$prefix"
}

# Use the toolbox's own Python directly, as on Windows.
pip_in_env() {
    local py
    py="$(env_python "$1")"; shift
    "$py" -m pip "$@"
}

run_in_env() {
    local py code="$2"
    py="$(env_python "$1")"; shift 2
    "$py" -c "$code" "$@"
}

# git clone (or refresh) a repo. $1 url  $2 dest  $3 branch ('' = default)
clone_or_update() {
    local url="$1" dest="$2" branch="$3"
    if [ -d "$dest/.git" ]; then
        log "  repo already present at $dest - updating it (best effort)..."
        (
            cd "$dest" || exit 0
            git lfs install --local >>"${INSTALL_LOG:-/dev/null}" 2>&1 || exit 1
            git fetch --quiet origin 2>/dev/null || true
            if [ -n "$branch" ]; then
                git checkout --quiet "$branch" 2>/dev/null || true
                git merge --ff-only --quiet "origin/$branch" 2>/dev/null || true
            else
                git pull --ff-only --quiet 2>/dev/null || true
            fi
        ) || die "Could not set up Git LFS in $dest." "See $INSTALL_LOG."
    else
        if [ -n "$branch" ]; then
            git -c "filter.lfs.process=git-lfs filter-process" -c filter.lfs.required=true clone --quiet --branch "$branch" "$url" "$dest" \
                || die "Could not download the project files from $url." \
                       "Check your internet connection, then re-run the installer."
        else
            git -c "filter.lfs.process=git-lfs filter-process" -c filter.lfs.required=true clone --quiet "$url" "$dest" \
                || die "Could not download the project files from $url." \
                       "Check your internet connection, then re-run the installer."
        fi
        git -C "$dest" lfs install --local >>"${INSTALL_LOG:-/dev/null}" 2>&1 ||
            die "Could not set up Git LFS in $dest." "See $INSTALL_LOG."
    fi
}

# >>> BUILT-IN MODEL FUNCTIONS (tests/test_installer_linux.py runs them)
# ============================================================================
#  Her built-in local model (option A) - the same design as the Windows
#  installer (v4.13) and the Mac installer (v1.6): the A/B question first, a
#  look at this PC, background downloads, every file checked (size +
#  SHA-256), llama.cpp's own start test, and the app's settings file
#  backend/data/local_llm.json.
# ============================================================================
# >>> LINUX TIER TABLE (copy of the PC tiers, the models and the "linux"
#     llama.cpp builds of scripts/local_llm_tiers.json - tests/test_llm_tiers.py
#     keeps the two equal)
LLAMA_RELEASE="b13368"
DEDICATED_CARD_MIN_GB=2
VOICE_ON_CPU_MIN_RAM_GB=16
DISK_HEADROOM_GB=2
# build min_nvidia_driver (0 = any card) native_cc (comma-joined card
# generations the build contains native code for; "-" = none; measured from
# the official b13368 archives), then name bytes sha256 per file
LINUX_BUILDS="cuda-13.5 580 8.6,8.9,10.3,12.0,12.1 llama-b13368-bin-ubuntu-cuda-13.5-x64.tar.gz 227579048 5e02a5c20816617e12a1a80bccb28adb796effd60a277280bedece458d7f3ebd cudart-llama-b13368-bin-ubuntu-cuda-13.5-x64.tar.gz 444080035 23b3f4a151e762dc15690450a4504b6d0e32cce441a6b6fbe9ae9c5cb3cb875d
cuda-12.8 570 8.6,8.9,12.0 llama-b13368-bin-ubuntu-cuda-12.8-x64.tar.gz 242645820 ded84158a9ea5af84349398dee449a17ab266584a2aa77ddfd1cf8dd7729cf82 cudart-llama-b13368-bin-ubuntu-cuda-12.8-x64.tar.gz 594379620 c9bd3c9415eecbd5295e160845264d153e6715977be83b3469130d2900f5bc22
vulkan 0 - llama-b13368-bin-ubuntu-vulkan-x64.tar.gz 29003767 cf3808175fe69d93f2b5283a9585638603cb61a7b4e6bb7e03fc2f8994ebddd5"
# id min_vram_gb model context kv_cache voice_device history_default vram_need_gb warning(1/0)
PC_TIERS="6-7 6 12B-Q3 16384 q4_0 cpu 6000 4.6 1
8-11 8 12B-Q3 16384 q4_0 cpu 6000 6.5 0
12-15 12 12B 24576 q8_0 cuda 14000 9.6 0
16-23 16 12B 32768 f16 cuda 22000 11.0 0
24-plus 24 12B 49152 f16 cuda 32000 11.5 0"
# key|label|repo|revision|file|bytes|sha256|vision file|vision saved as|vision bytes|vision sha256
PC_MODELS="12B|Gemma 4 12B (QAT)|unsloth/gemma-4-12b-it-qat-GGUF|980b060c40a8539ac159e0501a3e0f66a6365af3|gemma-4-12B-it-qat-UD-Q4_K_XL.gguf|6716356800|90fd44e29e0d7cffeb0fd00dc73cfdab9ed0b0e95306ecf7821ea634c940c370|mmproj-F16.gguf|gemma-4-12B-it-qat-mmproj-F16.gguf|175115840|ecc4e93128da8363b7dbf2193eab98cf1142353f52ceaa0c95c0872997aaadd3
12B-Q3|Gemma 4 12B (3-bit, for 8 GB cards)|unsloth/gemma-4-12b-it-GGUF|fc034cfff751157913579611efad8462ac1be606|gemma-4-12b-it-Q3_K_M.gguf|5693872960|dbf58f4c413b82b27106867eb42f7087e4172a172f6f201e2e11598a6582e504|mmproj-F16.gguf|gemma-4-12b-it-mmproj-F16.gguf|175115840|91f086971e56d7a7d8d39e271873fccdb49541bd259d6e02c401a4f1cb7a219e"
# <<< LINUX TIER TABLE

# The model and llama.cpp live NEXT TO the project folder, not in it (the
# same reason as on Windows: a broken project folder may be deleted and
# downloaded again, which must never take a 6-7 GB model with it).
MODELS_DIR="$INSTALL_DIR/models"
LLM_CHOICE_FILE="$MODELS_DIR/local_llm_choice.json"
CHOICE_KEPT=0   # 1 = the user answered Y to "keep that choice?" on a re-run
DOWNLOAD_RETRY_DELAY=15
LLM_PORT=8091

# Field N (1 = key) of one model's table line, e.g. model_field 12B 2 = label.
model_field() {
    local line
    line="$(printf '%s\n' "$PC_MODELS" | grep "^$1|" | head -1)"
    printf '%s' "$line" | cut -d'|' -f"$2"
}

# The files of one llama.cpp build, one "name bytes sha256" per line.
build_files() {
    printf '%s\n' "$LINUX_BUILDS" | awk -v b="$1" '$1 == b { for (i = 4; i + 2 <= NF; i += 3) print $i, $(i + 1), $(i + 2) }'
}

# Nearest whole GB, halves rounded up (the same rule as the Windows
# installer and scripts/llm_tiers.py round_gb).
round_gb_bytes() { echo $(( ($1 + 536870912) / 1073741824 )); }

# GB with one decimal, rounded UP (download sizes).
bytes_to_gb_up() { awk -v b="$1" 'BEGIN { g = b / 1073741824 * 10; i = int(g); if (g > i) i++; printf "%.1f", i / 10 }'; }

# "610.88" -> 610; anything unreadable -> 0 (scripts/llm_tiers.py driver_major).
driver_major() {
    local head="${1%%.*}"
    case "$head" in ''|*[!0-9]*) echo 0 ;; *) echo "$head" ;; esac
}

# "13.5" >= "13.0" (versions like nvidia-smi's "CUDA Version" line; a missing
# minor counts as 0). 0 = yes, 1 = no / unreadable.
ver_ge() {
    local a1="${1%%.*}" a2="${1#*.}" b1="${2%%.*}" b2="${2#*.}"
    [ "$a2" = "$1" ] && a2=0
    [ "$b2" = "$2" ] && b2=0
    case "$a1$b1" in ''|*[!0-9]*) return 1 ;; esac
    if [ "$a1" -gt "$b1" ]; then return 0; fi
    if [ "$a1" -lt "$b1" ]; then return 1; fi
    [ "$a2" -ge "$b2" ]
}

# "13.5" > "13.0" (same shape as ver_ge). 0 = yes, 1 = no / unreadable.
ver_gt() {
    local a1="${1%%.*}" a2="${1#*.}" b1="${2%%.*}" b2="${2#*.}"
    [ "$a2" = "$1" ] && a2=0
    [ "$b2" = "$2" ] && b2=0
    case "$a1$b1" in ''|*[!0-9]*) return 1 ;; esac
    if [ "$a1" -gt "$b1" ]; then return 0; fi
    if [ "$a1" -lt "$b1" ]; then return 1; fi
    [ "$a2" -gt "$b2" ]
}

# The newest CUDA version this PC's NVIDIA driver can run: nvidia-smi's own
# header line "CUDA Version: X.Y" (newer drivers write "CUDA UMD Version").
# That is what decides whether a CUDA 13.x build will actually run (a CUDA
# 13.5 build on a driver that stops at 13.0 crashes at first GPU use).
# Prints "" when nvidia-smi is missing or can't say (then the driver number
# alone decides - and no 13.x build is picked).
detect_cuda_version() {
    local out v=""
    command -v nvidia-smi >/dev/null 2>&1 || return 0
    out="$(nvidia-smi 2>/dev/null | head -3)"
    v="$(printf '%s\n' "$out" | sed -n 's/.*CUDA UMD Version[[:space:]]*:[[:space:]]*\([0-9]\{1,2\}\.[0-9]\{1,2\}\).*/\1/p' | head -1)"
    [ -n "$v" ] || v="$(printf '%s\n' "$out" | sed -n 's/.*CUDA Version[[:space:]]*:[[:space:]]*\([0-9]\{1,2\}\.[0-9]\{1,2\}\).*/\1/p' | head -1)"
    printf '%s' "$v"
}

# 0 = the word is in the comma-joined list ("x" in ",x,y,") - used for the
# builds' native_cc lists.
in_comma_list() {
    case "$1" in *",$2,"*) return 0 ;; esac
    return 1
}

# Which llama.cpp build: the newest CUDA build this NVIDIA driver can run.
# A build is picked when it passes the driver-number check
# (min_nvidia_driver) AND either: the driver reports a CUDA version at or
# above the build's (the "CUDA Version" line of nvidia-smi's header), OR the
# card's generation is in the build's native_cc list - the build then holds
# native code for this card, and CUDA's minor-version compatibility lets the
# driver's lower CUDA version run it (a card whose generation we don't know
# is never treated as native). When the CUDA version can't be read, the
# driver-number rule still applies, but 13.x builds are left out (a driver we
# can't verify); else Vulkan (AMD / Intel / an old or unreadable NVIDIA
# driver) - the same rule as scripts/llm_tiers.py pick_build with the table's
# "linux" builds.
# $1 vendor  $2 NVIDIA driver version  $3 CUDA version nvidia-smi reports
# ("" = unreadable)  $4 the card's generation ("" = unknown)
pick_build() {
    local vendor="$1" major best="" b need native bver hv cc
    if [ "$vendor" = "nvidia" ]; then
        major="$(driver_major "$2")"
        hv="$(printf '%s' "${3:-}")"
        case "$hv" in ''|*[!0-9.]*|*.*.*|*.|.|.*) hv="" ;; esac
        cc="$(printf '%s' "${4:-}")"
        case "$cc" in ''|[0-9]*.[0-9]*|[0-9]) ;; *) cc="" ;; esac
        while read -r b need native rest; do
            [ -n "$b" ] || continue
            case "$b" in cuda-*) ;; *) continue ;; esac
            [ "$need" -gt 0 ] && [ "$major" -ge "$need" ] || continue
            bver="${b#cuda-}"
            if [ -n "$hv" ] && ver_ge "$hv" "$bver"; then
                if [ -z "$best" ] || ver_gt "$bver" "${best#cuda-}"; then best="$b"; fi
                continue
            fi
            if [ -n "$cc" ] && [ "$native" != "-" ] && in_comma_list ",$native," "$cc"; then
                if [ -z "$best" ] || ver_gt "$bver" "${best#cuda-}"; then best="$b"; fi
            fi
        done <<< "$LINUX_BUILDS"
        if [ -z "$hv" ]; then
            # CUDA version unreadable: the old driver-number rule, minus 13.x.
            while read -r b need native rest; do
                [ -n "$b" ] || continue
                case "$b" in cuda-13*) continue ;; cuda-*) ;; *) continue ;; esac
                if [ "$need" -gt 0 ] && [ "$major" -ge "$need" ]; then
                    bver="${b#cuda-}"
                    if [ -z "$best" ] || ver_gt "$bver" "${best#cuda-}"; then best="$b"; fi
                fi
            done <<< "$LINUX_BUILDS"
        fi
    fi
    echo "${best:-vulkan}"
}

# The decision for this PC - the same rules as scripts/llm_tiers.py
# choose_linux (the project's tests run both on the same inputs).
# $1 vendor (nvidia / nvidia-nodriver / amd / intel / "")  $2 graphics GB
# $3 memory GB (-1 = unknown)  $4 NVIDIA driver version  $5 x86_64 (1/0)
# $6 CUDA version nvidia-smi reports ("" = unreadable)  $7 the card's
# generation ("" = unknown)
# Sets CH_OFFERED (1/0), CH_REASON, and when offered CH_TIER, CH_MODEL,
# CH_CONTEXT, CH_KV, CH_VOICE, CH_HISTORY, CH_NEED, CH_WARN, CH_BUILD.
pc_choose() {
    local vendor="$1" vram="$2" ram="$3" driver="$4" x64="$5" cuda="${6:-}" cc="${7:-}"
    local id min model ctx kv voice hist need warn
    CH_OFFERED=0; CH_REASON=""; CH_TIER=""; CH_MODEL=""; CH_CONTEXT=""; CH_KV=""
    CH_VOICE=""; CH_HISTORY=""; CH_NEED=""; CH_WARN=0; CH_BUILD=""
    if [ "$x64" != 1 ]; then CH_REASON="not_x64"; return 0; fi
    if [ "$vendor" = "nvidia-nodriver" ]; then CH_REASON="nvidia_no_driver"; return 0; fi
    if [ -z "$vendor" ] || [ "$vram" -lt "$DEDICATED_CARD_MIN_GB" ] 2>/dev/null; then CH_REASON="no_card"; return 0; fi
    while read -r id min model ctx kv voice hist need warn; do
        [ -n "$id" ] || continue
        if [ "$vram" -ge "$min" ] 2>/dev/null; then
            CH_TIER="$id"; CH_MODEL="$model"; CH_CONTEXT="$ctx"; CH_KV="$kv"; CH_VOICE="$voice"
            CH_HISTORY="$hist"; CH_NEED="$need"; CH_WARN="$warn"
        fi
    done <<< "$PC_TIERS"
    if [ -z "$CH_TIER" ]; then CH_REASON="small_card"; return 0; fi
    # Her voice engine can use only NVIDIA cards; on any other card it runs
    # on the processor, which needs plenty of normal memory.
    [ "$vendor" = "nvidia" ] || CH_VOICE="cpu"
    if [ "$CH_VOICE" = "cpu" ] && [ "$ram" -ge 0 ] 2>/dev/null && [ "$ram" -lt "$VOICE_ON_CPU_MIN_RAM_GB" ]; then
        CH_TIER=""; CH_MODEL=""; CH_CONTEXT=""; CH_KV=""; CH_VOICE=""; CH_HISTORY=""; CH_NEED=""; CH_WARN=0
        CH_REASON="low_ram"; return 0
    fi
    CH_OFFERED=1; CH_BUILD="$(pick_build "$vendor" "$driver" "$cuda" "$cc")"
}

# Everything option A downloads (bytes): model + its vision file + llama.cpp.
llm_download_bytes() {
    local bytes
    bytes=$(( $(model_field "$1" 6) + $(model_field "$1" 10) ))
    bytes=$(( bytes + $(build_files "$2" | awk '{ s += $2 } END { print s + 0 }') ))
    echo "$bytes"
}

# Free space (GB, one decimal) where $1 is (or will be), -1 when unknown.
free_disk_gb() {
    local d="$1"
    while [ -n "$d" ] && [ ! -d "$d" ]; do d="$(dirname "$d")"; done
    df -Pk "${d:-/}" 2>/dev/null | awk 'NR == 2 { printf "%.1f", int($4 / 1048576 * 10) / 10; found = 1 } END { if (!found) print "-1" }'
}

# The biggest graphics card (sets CARD_VENDOR, CARD_NAME, CARD_VRAM_GB,
# CARD_DRIVER, CARD_CAP, CARD_CUDA). NVIDIA: nvidia-smi (exact memory,
# driver, generation and the newest CUDA the driver can run). AMD / Intel:
# the kernel's own record in /sys (amdgpu reports the card's memory there).
# An NVIDIA card the kernel lists but nvidia-smi cannot report has no
# NVIDIA driver: "nvidia-nodriver". Built-in graphics (little or no memory
# of their own) count as no card.
detect_card() {
    local out line name mem drv cap gb d vendor_id vendor bytes nv_seen=0
    CARD_VENDOR=""; CARD_NAME=""; CARD_VRAM_GB=0; CARD_DRIVER=""; CARD_CAP=""; CARD_CUDA=""
    if command -v nvidia-smi >/dev/null 2>&1; then
        out="$(nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader,nounits 2>/dev/null)"
        # A driver too old for the compute_cap field answers with an error.
        printf '%s\n' "$out" | grep -q '^[^,]*, *[0-9]' \
            || out="$(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>/dev/null)"
        while IFS=',' read -r name mem drv cap; do
            mem="$(printf '%s' "$mem" | tr -d ' ')"
            case "$mem" in ''|*[!0-9]*) continue ;; esac
            gb=$(( (mem + 512) / 1024 ))
            if [ -z "$CARD_VENDOR" ] || [ "$gb" -gt "$CARD_VRAM_GB" ]; then
                CARD_VENDOR="nvidia"; CARD_VRAM_GB="$gb"
                CARD_NAME="$(printf '%s' "$name" | sed 's/^ *//; s/ *$//')"
                CARD_DRIVER="$(printf '%s' "$drv" | tr -d ' ')"
                CARD_CAP="$(printf '%s' "${cap:-}" | tr -d ' ')"
                case "$CARD_CAP" in [0-9]*.[0-9]*|[0-9]) ;; *) CARD_CAP="" ;; esac
            fi
        done <<< "$out"
    fi
    # The newest CUDA the driver can run (decides which CUDA build will run).
    if [ "$CARD_VENDOR" = "nvidia" ] && [ -z "$CARD_CUDA" ]; then
        CARD_CUDA="$(detect_cuda_version)"
    fi
    [ -n "$CARD_VENDOR" ] && return 0
    for d in /sys/class/drm/card*; do
        case "${d##*/}" in card*-*) continue ;; esac   # a screen connection, not a card
        [ -r "$d/device/vendor" ] || continue
        vendor_id="$(cat "$d/device/vendor" 2>/dev/null)"
        case "$vendor_id" in
            0x10de) nv_seen=1; continue ;;
            0x1002) vendor="amd" ;;
            0x8086) vendor="intel" ;;
            *) continue ;;
        esac
        bytes="$(cat "$d/device/mem_info_vram_total" 2>/dev/null || echo 0)"
        case "$bytes" in ''|*[!0-9]*) bytes=0 ;; esac
        gb="$(round_gb_bytes "$bytes")"
        if [ "$gb" -ge "$DEDICATED_CARD_MIN_GB" ] && { [ -z "$CARD_VENDOR" ] || [ "$gb" -gt "$CARD_VRAM_GB" ]; }; then
            CARD_VENDOR="$vendor"; CARD_VRAM_GB="$gb"
            CARD_NAME="$([ "$vendor" = amd ] && echo "AMD graphics card" || echo "Intel graphics card")"
        fi
    done
    if [ -z "$CARD_VENDOR" ] && [ "$nv_seen" = 1 ]; then
        CARD_VENDOR="nvidia-nodriver"; CARD_NAME="NVIDIA graphics card (no NVIDIA driver found)"
    fi
}

# Normal memory in whole GB, -1 when unknown. Linux reports a little less
# than what is fitted (the kernel and built-in graphics keep some), so the
# number is rounded UP: a 16 GB PC that shows 15.3 GB still counts as 16.
detect_ram_gb() {
    local kb
    kb="$(awk '/^MemTotal:/ { print $2 }' /proc/meminfo 2>/dev/null)"
    case "$kb" in ''|*[!0-9]*) echo -1 ;; *) echo $(( (kb + 1048575) / 1048576 )) ;; esac
}

# Look at this PC (honouring the --simulate-* test options) and decide.
# Sets HW_* and the CH_* decision.
hardware_check() {
    HW_SIMULATED=0
    HW_X64="$IS_X64"
    if [ -n "$SIM_GPU" ]; then
        HW_SIMULATED=1
        CARD_VENDOR="$SIM_GPU"; [ "$SIM_GPU" = "none" ] && CARD_VENDOR=""
        CARD_NAME="(pretend ${SIM_GPU} card)"; CARD_VRAM_GB=0; CARD_DRIVER=""; CARD_CAP=""; CARD_CUDA=""
        if [ "$SIM_GPU" = "nvidia" ]; then CARD_DRIVER="610.88"; fi
    else
        detect_card
    fi
    if [ "$SIM_VRAM_GB" -ge 0 ] 2>/dev/null; then HW_SIMULATED=1; CARD_VRAM_GB="$SIM_VRAM_GB"; fi
    if [ -n "$SIM_DRIVER" ]; then HW_SIMULATED=1; CARD_DRIVER="$SIM_DRIVER"; fi
    if [ -n "$SIM_CUDA" ]; then HW_SIMULATED=1; CARD_CUDA="$SIM_CUDA"; fi
    if [ -n "$SIM_CC" ]; then HW_SIMULATED=1; CARD_CAP="$SIM_CC"; fi
    # An explicit -1 simulates unknown RAM. Only probe this PC if the option was omitted.
    if [ "$SIM_RAM_SET" = 1 ]; then
        HW_SIMULATED=1
        HW_RAM_GB="$SIM_RAM_GB"
    else
        HW_RAM_GB="$(detect_ram_gb)"
    fi
    HW_DISK_GB="$(free_disk_gb "$INSTALL_DIR")"
    pc_choose "$CARD_VENDOR" "$CARD_VRAM_GB" "$HW_RAM_GB" "$CARD_DRIVER" "$HW_X64" "${CARD_CUDA:-}" "${CARD_CAP:-}"
    HW_DL_GB=0
    if [ "$CH_OFFERED" = 1 ]; then HW_DL_GB="$(bytes_to_gb_up "$(llm_download_bytes "$CH_MODEL" "$CH_BUILD")")"; fi
}

build_label() {
    case "$1" in
        cuda-*) echo "NVIDIA (CUDA ${1#cuda-}) build" ;;
        vulkan) echo "Vulkan build" ;;
        *) echo "$1 build" ;;
    esac
}

# Plain-language summary lines of a hardware check (screen + log).
format_hardware_check() {
    if [ -n "$CARD_VENDOR" ]; then
        log "  Graphics card : $CARD_NAME$([ "$CARD_VRAM_GB" -gt 0 ] 2>/dev/null && echo " - $CARD_VRAM_GB GB")$([ -n "$CARD_DRIVER" ] && echo ", driver $CARD_DRIVER")$([ -n "${CARD_CUDA:-}" ] && echo ", CUDA $CARD_CUDA")$([ -n "$CARD_CAP" ] && echo ", generation $CARD_CAP")"
    else
        log "  Graphics card : none found (or built-in graphics only)"
    fi
    if [ "$HW_RAM_GB" -ge 0 ] 2>/dev/null; then log "  Memory        : $HW_RAM_GB GB"
    else log "  Memory        : unknown"; fi
    log "  Free disk     : $HW_DISK_GB GB"
    if [ "$CH_OFFERED" = 1 ]; then
        log "  Local model   : $(model_field "$CH_MODEL" 2) ($HW_DL_GB GB download, with its helper program)"
        log "  Settings      : $CH_CONTEXT context, $CH_KV memory, voice on the $([ "$CH_VOICE" = cuda ] && echo "graphics card" || echo "processor"), $(build_label "$CH_BUILD")"
    else
        case "$CH_REASON" in
            not_x64)          log "  Local model   : not offered - it needs a 64-bit Intel/AMD processor (option B only)" ;;
            nvidia_no_driver) log "  Local model   : not offered - NVIDIA's driver is not installed (option B for now)" ;;
            small_card)       log "  Local model   : not offered - it needs a graphics card with at least 6 GB (option B only)" ;;
            low_ram)          log "  Local model   : not offered - her voice would need at least $VOICE_ON_CPU_MIN_RAM_GB GB of memory (option B only)" ;;
            *)                log "  Local model   : not offered - it needs a graphics card (option B only)" ;;
        esac
    fi
    if [ "$HW_SIMULATED" = 1 ]; then log "  (TEST: pretend hardware values in use)"; fi
}

json_str() { printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"; }
json_bool() { if [ "$1" = 1 ]; then printf 'true'; else printf 'false'; fi; }

# One line of JSON (the project's tests read it): --hardware-check-only --json.
hardware_json() {
    local choice
    if [ "$CH_OFFERED" = 1 ]; then
        choice="{\"offered\": true, \"reason\": \"\", \"tier\": \"$CH_TIER\", \"model\": \"$CH_MODEL\", \"context\": $CH_CONTEXT, \"kv_cache\": \"$CH_KV\", \"voice_device\": \"$CH_VOICE\", \"history_default\": $CH_HISTORY, \"vram_need_gb\": $CH_NEED, \"warning\": $(json_bool "$CH_WARN"), \"build\": \"$CH_BUILD\"}"
    else
        choice="{\"offered\": false, \"reason\": \"$CH_REASON\"}"
    fi
    printf '{"x64": %s, "vendor": %s, "card": %s, "vram_gb": %s, "driver": %s, "cuda": %s, "cc": %s, "ram_gb": %s, "disk_free_gb": %s, "simulated": %s, "download_gb": %s, "choice": %s}\n' \
        "$(json_bool "$HW_X64")" "$(json_str "$CARD_VENDOR")" "$(json_str "$CARD_NAME")" "$CARD_VRAM_GB" \
        "$(json_str "$CARD_DRIVER")" "$(json_str "${CARD_CUDA:-}")" "$(json_str "${CARD_CAP:-}")" "$HW_RAM_GB" "$HW_DISK_GB" "$(json_bool "$HW_SIMULATED")" "$HW_DL_GB" "$choice"
}

# A value from one of our flat JSON files (one "key": value per line - how
# this installer and the app's json.dump(indent=4) write them). Strings come
# back without their quotes; "" when the key is missing.
json_get() {
    [ -f "$1" ] || return 0
    sed -n "s/^[[:space:]]*\"$2\":[[:space:]]*\\(.*\\)\$/\\1/p" "$1" | head -1 \
        | sed -e 's/,[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e 's/\\"/"/g' -e 's/\\\\/\\/g'
}

# What mode the app uses NOW: its own setting (backend/data/local_llm.json
# of the project this installer updates), which the user can change in
# Settings at any time. "" when the project or the file is not there yet
# (a first install) or the file is unreadable.
app_llm_mode() {
    local cfg="$1/backend/data/local_llm.json" m
    [ -f "$cfg" ] || return 0
    m="$(json_get "$cfg" mode)"
    case "$m" in builtin|custom|chatgpt) printf '%s' "$m" ;; esac
}

# Ask until the answer is one of the valid ones (upper-cased): sets ANSWER.
# Gives up after many empty / wrong answers, so a closed input never loops.
read_answer() {
    local prompt="$1" a i v
    shift
    i=0
    while [ $i -lt 20 ]; do
        a=""
        read -r -p "$prompt: " a || a=""
        a="$(printf '%s' "$a" | tr -d '[:space:]' | tr '[:lower:]' '[:upper:]')"
        for v in "$@"; do
            if [ "$a" = "$v" ]; then ANSWER="$a"; log "  (answer: $a)"; return 0; fi
        done
        log "  Please type one of: $*"
        i=$((i + 1))
    done
    die "No answer was given."
}

# The chosen option (CHOICE_*), saved next to the project so a re-run asks
# only "keep it?".
set_choice_custom() { CHOICE_MODE="${1:-custom}"; CHOICE_MODEL=""; CHOICE_CHOSEN="$(date '+%Y-%m-%dT%H:%M:%S')"; }
set_choice_from_check() {   # $1 = mode (builtin / custom), $2 = chosen time ("" = now)
    CHOICE_MODE="$1"; CHOICE_MODEL="$CH_MODEL"; CHOICE_TIER="$CH_TIER"; CHOICE_BUILD="$CH_BUILD"
    CHOICE_CONTEXT="$CH_CONTEXT"; CHOICE_KV="$CH_KV"; CHOICE_VOICE="$CH_VOICE"; CHOICE_HISTORY="$CH_HISTORY"
    CHOICE_NEED="$CH_NEED"; CHOICE_SIMULATED="$HW_SIMULATED"
    CHOICE_CHOSEN="${2:-$(date '+%Y-%m-%dT%H:%M:%S')}"
}
write_choice_file() {
    mkdir -p "$MODELS_DIR"
    if [ "$CHOICE_MODE" = "builtin" ]; then
        printf '{\n    "mode": "builtin",\n    "model": "%s",\n    "tier": "%s",\n    "build": "%s",\n    "context": %s,\n    "kv_cache": "%s",\n    "voice_device": "%s",\n    "history_default": %s,\n    "vram_need_gb": %s,\n    "simulated": %s,\n    "chosen": "%s"\n}\n' \
            "$CHOICE_MODEL" "$CHOICE_TIER" "$CHOICE_BUILD" "$CHOICE_CONTEXT" "$CHOICE_KV" "$CHOICE_VOICE" \
            "$CHOICE_HISTORY" "$CHOICE_NEED" "$(json_bool "$CHOICE_SIMULATED")" "$CHOICE_CHOSEN" > "$LLM_CHOICE_FILE"
    else
        printf '{\n    "mode": "%s",\n    "chosen": "%s"\n}\n' "$CHOICE_MODE" "$CHOICE_CHOSEN" > "$LLM_CHOICE_FILE"
    fi
}

# Option A on this PC: show what was found, then confirm (or option B).
confirm_local_model() {
    local need
    log ""
    format_hardware_check
    log ""
    if [ "$CH_OFFERED" != 1 ]; then
        case "$CH_REASON" in
            not_x64)
                log "  Her built-in model needs a 64-bit Intel or AMD processor (this PC has: $ARCH). So Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server)." ;;
            nvidia_no_driver)
                log "  This PC has an NVIDIA graphics card, but NVIDIA's own driver is not installed (or not working), so her model cannot use the card yet."
                log "  Install the NVIDIA driver the usual way for your Linux version (on Ubuntu: the 'Additional Drivers' app), restart the PC, then run this installer again to get her built-in model."
                log "  For now, Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server)." ;;
            small_card)
                log "  Her built-in model needs a graphics card with at least 6 GB of its own memory (this one has $CARD_VRAM_GB GB). The smaller models that would fit don't sound like her, so Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server)." ;;
            low_ram)
                log "  On this PC her voice has to run on the processor, which needs at least $VOICE_ON_CPU_MIN_RAM_GB GB of normal memory (this PC has $HW_RAM_GB GB). So Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server)." ;;
            *)
                log "  Her built-in model needs a graphics card (NVIDIA, AMD or Intel, 6 GB or more). This PC has none, so Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server)." ;;
        esac
        read -r -p "Press Enter to continue with option B " _ || true
        set_choice_custom; return 0
    fi
    if [ "$CH_WARN" = 1 ]; then
        log "  NOTICE: this graphics card has only $CARD_VRAM_GB GB. Her model then runs partly on the processor - she answers, but slowly."
    fi
    need="$(awk -v a="$HW_DL_GB" -v b="$DISK_HEADROOM_GB" 'BEGIN { printf "%.1f", a + b }')"
    if [ "${LLM_SCREENS_ONLY:-0}" = 1 ] && awk -v f="$HW_DISK_GB" -v n="$need" 'BEGIN { exit !(f >= 0 && f < n) }'; then
        log "  Not enough free disk space for the local model: it needs about $need GB, this disk has $HW_DISK_GB GB free."
        read_answer "Type B to continue with option B, or Q to stop here (free up space, then run the installer again)" B Q
        if [ "$ANSWER" = "Q" ]; then
            log "Stopped - nothing was changed. Free up some space, then run the installer again."
            read -r -p "Press Enter to close this window " _ || true
            exit 0
        fi
        set_choice_custom; return 0
    fi
    read_answer "Download $(model_field "$CH_MODEL" 2) ($HW_DL_GB GB) while everything else installs? Type Y (yes) or B (do it myself instead)" Y B
    if [ "$ANSWER" = "B" ]; then set_choice_custom; return 0; fi
    set_choice_from_check builtin ""
}

# STEP 0: the very first question, before anything is downloaded.
llm_choice_step() {
    local prev_mode prev_model prev_chosen
    step 0 "How should Amadeus think?"
    if [ -f "$LLM_CHOICE_FILE" ]; then
        prev_mode="$(json_get "$LLM_CHOICE_FILE" mode)"
        prev_model="$(json_get "$LLM_CHOICE_FILE" model)"
        prev_chosen="$(json_get "$LLM_CHOICE_FILE" chosen)"
        if [ "$prev_mode" = "custom" ] || [ "$prev_mode" = "chatgpt" ] || { [ "$prev_mode" = "builtin" ] && [ -n "$(model_field "$prev_model" 1)" ]; }; then
            if [ "$prev_mode" = "builtin" ]; then log "  Last time you chose: A) her built-in local model - $(model_field "$prev_model" 2)"
            elif [ "$prev_mode" = "chatgpt" ]; then log "  Last time you chose: C) use your ChatGPT plan (Plus or Pro)"
            else log "  Last time you chose: B) you connect a model yourself"; fi
            # What the app uses NOW: if the user switched the mode in
            # Settings since the last install, say so (the app's mode wins).
            local app_mode expected_mode="$prev_mode"
            if [ "$prev_mode" = "chatgpt" ]; then expected_mode="custom"; fi
            app_mode="$(app_llm_mode "$PROJ")"
            if [ -n "$app_mode" ] && [ "$app_mode" != "$expected_mode" ]; then
                if [ "$app_mode" = "custom" ]; then
                    log "  In the app you switched to your own model since - that stays. (The built-in model is still kept up to date, so you can switch back in Settings.)"
                elif [ "$app_mode" = "chatgpt" ]; then
                    log "  In the app you switched to ChatGPT since - that stays."
                else
                    log "  In the app you switched to her built-in model since - that stays."
                fi
            fi
            if [ "${FROM_LAUNCHER:-0}" = 1 ]; then ANSWER=Y
            else read_answer "Keep that choice? Type Y (yes) or N (choose again)" Y N; fi
            if [ "$ANSWER" = "Y" ]; then
                CHOICE_KEPT=1   # the app's current mode wins over this answer
                if [ "$prev_mode" = "builtin" ] && [ "$CH_OFFERED" = 1 ] && [ "$CH_MODEL" = "$prev_model" ]; then
                    # A kept choice takes this installer's settings for the
                    # same model (a newer table can change them).
                    set_choice_from_check builtin "$prev_chosen"
                elif [ "$prev_mode" = "builtin" ]; then
                    CHOICE_MODE="builtin"; CHOICE_MODEL="$prev_model"
                    CHOICE_TIER="$(json_get "$LLM_CHOICE_FILE" tier)"; CHOICE_BUILD="$(json_get "$LLM_CHOICE_FILE" build)"
                    CHOICE_CONTEXT="$(json_get "$LLM_CHOICE_FILE" context)"; CHOICE_KV="$(json_get "$LLM_CHOICE_FILE" kv_cache)"
                    CHOICE_VOICE="$(json_get "$LLM_CHOICE_FILE" voice_device)"; [ -n "$CHOICE_VOICE" ] || CHOICE_VOICE="cpu"
                    CHOICE_HISTORY="$(json_get "$LLM_CHOICE_FILE" history_default)"; CHOICE_NEED="$(json_get "$LLM_CHOICE_FILE" vram_need_gb)"
                    CHOICE_SIMULATED="$([ "$(json_get "$LLM_CHOICE_FILE" simulated)" = "true" ] && echo 1 || echo 0)"
                    CHOICE_CHOSEN="$prev_chosen"
                else
                    CHOICE_MODE="$prev_mode"; CHOICE_MODEL=""; CHOICE_CHOSEN="$prev_chosen"
                fi
                write_choice_file
                return 0
            fi
        fi
    fi
    if [ "${FROM_LAUNCHER:-0}" = 1 ]; then
        CHOICE_KEPT=1
        set_choice_custom
        return 0
    fi
    log "  How should Amadeus think?"
    log "    A) Install and set up a local model automatically (private, runs on this PC, no account needed)"
    log "    B) I'll do it myself (choose this if using a cloud model or your own local model)"
    log "    C) Use my ChatGPT plan (Plus or Pro) - no model download, you sign in inside the app"
    CHOICE_KEPT=0   # a fresh choice sets the mode from the answer
    read_answer "Type A, B or C" A B C
    case "$ANSWER" in
        A) confirm_local_model ;;
        B) set_choice_custom ;;
        C) set_choice_custom chatgpt ;;
    esac
    write_choice_file
    if [ "$CHOICE_MODE" = "builtin" ]; then
        log "  Chosen: $(model_field "$CHOICE_MODEL" 2) - it downloads in the background while everything else installs."
    elif [ "$CHOICE_MODE" = "chatgpt" ]; then
        log "  Chosen: option C - sign in with ChatGPT in Settings after the install."
    else
        log "  Chosen: option B - you connect a model yourself in Settings after the install."
    fi
}

file_size() { if [ -f "$1" ]; then wc -c < "$1" | tr -d ' '; else echo 0; fi; }
sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
    else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# Download one file and prove it is the official one (size + SHA-256). Safe
# to re-run: a finished, checked file is skipped (a ".verified" note next to
# it saves re-checking 7 GB every time); a half-finished ".part" continues
# where it stopped; a damaged download is deleted. Returns 1 with the reason
# in VF_ERROR.
get_verified_file() {
    local url="$1" dest="$2" bytes="$3" sha="$4" label="$5"
    local marker="$dest.verified" stamp="$4 $3" part="$2.part" try have got
    VF_ERROR=""
    if [ -f "$dest" ] && [ -f "$marker" ] && [ "$(cat "$marker")" = "$stamp" ] && [ "$(file_size "$dest")" = "$bytes" ]; then
        log "  Already have $label (checked) - skipping."; return 0
    fi
    mkdir -p "$(dirname "$dest")"
    if [ -f "$dest" ]; then
        # Present but not checked yet (e.g. an interrupted check): check it now.
        if [ "$(file_size "$dest")" = "$bytes" ] && [ "$(sha256_of "$dest")" = "$sha" ]; then
            printf '%s' "$stamp" > "$marker"
            log "  Already have $label (checked) - skipping."; return 0
        fi
        mv -f "$dest" "$part"
    fi
    if [ "$(file_size "$part")" = "$bytes" ]; then
        printf '%s\n' "  $label: already downloaded in the background, from $url" >> "$INSTALL_LOG"
    else
        log "  Downloading $label ($(bytes_to_gb_up "$bytes") GB)..."
        log "  from: $url"
    fi
    try=1
    while [ $try -le 4 ]; do
        have="$(file_size "$part")"
        if [ "$have" -gt "$bytes" ]; then rm -f "$part"; fi
        [ "$(file_size "$part")" = "$bytes" ] && break
        curl -L --fail --retry 5 --retry-delay 10 --connect-timeout 30 -C - --progress-bar -o "$part" "$url"
        printf '%s\n' "  download attempt $try ($label): curl exit $?, $(file_size "$part") of $bytes bytes" >> "$INSTALL_LOG"
        [ "$(file_size "$part")" = "$bytes" ] && break
        if [ $try -lt 4 ]; then
            log "  The download was interrupted - trying again shortly (it continues where it stopped)..."
            sleep "$DOWNLOAD_RETRY_DELAY"
        fi
        try=$((try + 1))
    done
    if [ "$(file_size "$part")" != "$bytes" ]; then
        VF_ERROR="Could not download $label right now. Check your internet connection, then run the installer again - it continues where it stopped."
        return 1
    fi
    log "  Checking the downloaded file (about a minute for the big ones)..."
    got="$(sha256_of "$part")"
    printf '%s\n' "  checksum $label: $got (expected $sha)" >> "$INSTALL_LOG"
    if [ "$got" != "$sha" ]; then
        rm -f "$part"
        VF_ERROR="$label was downloaded but is damaged (its checksum does not match the official one), so it was deleted. Run the installer again to download it fresh."
        return 1
    fi
    mv -f "$part" "$dest"
    printf '%s' "$stamp" > "$marker"
    log "  $label downloaded and checked."
}

hf_url() { printf 'https://huggingface.co/%s/resolve/%s/%s?download=true' "$1" "$2" "$3"; }
llama_url() { printf 'https://github.com/ggml-org/llama.cpp/releases/download/%s/%s' "$LLAMA_RELEASE" "$1"; }

# Unpack a .tar.gz into $2. Entries that would land outside it (an absolute
# path or "..") are refused before anything is unpacked.
expand_tar_safe() {
    local list
    list="$(tar -tzf "$1" 2>/dev/null)" || { VF_ERROR="The llama.cpp download could not be read."; return 1; }
    if printf '%s\n' "$list" | grep -E -q '^/|(^|/)\.\.(/|$)'; then
        VF_ERROR="Unsafe path in $(basename "$1") - not unpacked."; return 1
    fi
    mkdir -p "$2"
    tar -xzf "$1" -C "$2" || { VF_ERROR="The llama.cpp download could not be unpacked."; return 1; }
}

# conda-forge's libgomp (in ~/.amadeus-tools/libs) copied into $1 as
# libgomp.so.1. Returns 1 when it cannot be had.
provide_libgomp() {
    local libs="$TOOLS_DIR/libs" lib
    lib="$(find_libgomp "$libs")"
    if [ -z "$lib" ]; then
        [ -n "${CONDA:-}" ] || return 1
        rm -rf "$libs"
        "$CONDA" create -y -q -p "$libs" -c conda-forge --override-channels libgomp >>"$INSTALL_LOG" 2>&1 || return 1
        lib="$(find_libgomp "$libs")"
        [ -n "$lib" ] || return 1
    fi
    cp -L "$lib" "$1/libgomp.so.1"
}

# Which graphics system a build must see in llama-server --list-devices.
build_device_word() {
    case "$1" in cuda-*) echo "CUDA" ;; vulkan) echo "Vulkan" ;; *) echo "" ;; esac
}

# Download + unpack one llama.cpp build ($1, e.g. cuda-13.5) into
# models/llama.cpp/<release>-linux-<build>/ and prove its server program
# starts AND sees the graphics card. Sets LLAMA_EXE (or returns 1 with
# VF_ERROR). The NVIDIA builds come in two parts (llama.cpp + NVIDIA's
# runtime files); the runtime files are put next to llama-server, where it
# looks for them.
install_llama_build() {
    local build="$1" dir="$MODELS_DIR/llama.cpp/$LLAMA_RELEASE-linux-$1" done_file dl name bytes sha
    local found srv_dir sub ver code devices word files
    done_file="$dir/install_complete.txt"
    LLAMA_EXE=""
    if [ -f "$done_file" ] && [ -x "$(cat "$done_file")" ]; then
        LLAMA_EXE="$(cat "$done_file")"
        log "  Already have llama.cpp $LLAMA_RELEASE ($(build_label "$build")) - skipping."; return 0
    fi
    files="$(build_files "$build")"
    if [ -z "$files" ]; then VF_ERROR="Unknown llama.cpp build: $build"; return 1; fi
    dl="${LLAMA_DOWNLOADS:-$MODELS_DIR/downloads}"
    while read -r name bytes sha; do
        [ -n "$name" ] || continue
        get_verified_file "$(llama_url "$name")" "$dl/$name" "$bytes" "$sha" "llama.cpp $name" || { LLAMA_NOT_DOWNLOADED=1; return 1; }
    done <<< "$files"
    rm -rf "$dir"
    log "  Unpacking llama.cpp ($(build_label "$build"))..."
    while read -r name bytes sha; do
        [ -n "$name" ] || continue
        expand_tar_safe "$dl/$name" "$dir" || return 1
    done <<< "$files"
    found="$(find "$dir" -type f -name llama-server | head -1)"
    if [ -z "$found" ]; then VF_ERROR="The llama.cpp download ($build) has no llama-server."; return 1; fi
    srv_dir="$(dirname "$found")"
    for sub in "$dir"/*/; do
        sub="${sub%/}"
        [ -d "$sub" ] && [ "$sub" != "$srv_dir" ] || continue
        cp -a "$sub/." "$srv_dir/" && rm -rf "$sub"
    done
    chmod +x "$found" 2>/dev/null || true
    # llama.cpp's Linux builds need the OpenMP helper library (libgomp.so.1):
    # part of most desktops, but missing on minimal systems (2026-11-08,
    # WSL test: "error while loading shared libraries: libgomp.so.1"). Then
    # conda-forge's copy goes next to llama-server, where it looks first.
    if command -v ldd >/dev/null 2>&1 && ldd "$found" 2>/dev/null | grep -q 'libgomp\.so\.1 => not found'; then
        log "  (adding the helper library llama.cpp needs (libgomp) from conda-forge...)"
        provide_libgomp "$srv_dir" || log "  (could not add it right now - details in the install log)"
    fi
    # Start test: the program must run (catches a missing library file) ...
    ver="$("$found" --version 2>&1)"; code=$?
    printf '%s\n' "  llama-server --version (exit $code): $ver" >> "$INSTALL_LOG"
    if [ $code -ne 0 ]; then VF_ERROR="llama.cpp ($(build_label "$build")) would not start on this PC: $(printf '%s' "$ver" | tail -2)"; return 1; fi
    # ... and must see the graphics card (without it, it would quietly run
    # on the processor - far too slow for her).
    word="$(build_device_word "$build")"
    devices="$("$found" --list-devices 2>&1)"
    printf '%s\n' "  llama-server --list-devices: $devices" >> "$INSTALL_LOG"
    if [ -n "$word" ] && ! printf '%s\n' "$devices" | grep -q "$word"; then
        VF_ERROR="llama.cpp ($(build_label "$build")) could not see your graphics card. Make sure its driver is installed (for AMD/Intel cards: the Mesa Vulkan driver, package mesa-vulkan-drivers)."
        return 1
    fi
    printf '%s' "$found" > "$done_file"
    while read -r name bytes sha; do
        [ -n "$name" ] && rm -f "$dl/$name" "$dl/$name.verified"
    done <<< "$files"
    LLAMA_EXE="$found"
    log "  llama.cpp $LLAMA_RELEASE ($(build_label "$build")) ready."
}

# The chosen build, or - when an NVIDIA build cannot be set up (download
# or start test failed) - the Vulkan build, the same fallback as the
# Windows installer v4.13.2. Updates CHOICE_BUILD when it falls back.
# When an update's NVIDIA build only failed to DOWNLOAD, the older llama.cpp
# already in use is kept instead (it runs on the card, Vulkan is slower).
# $1 project
LLAMA_NOT_DOWNLOADED=0
install_llama_with_fallback() {
    local first_error
    LLAMA_NOT_DOWNLOADED=0
    install_llama_build "$CHOICE_BUILD" && return 0
    [ "$CHOICE_BUILD" != "vulkan" ] || return 1
    first_error="$VF_ERROR"
    log "  $first_error"
    if [ "$LLAMA_NOT_DOWNLOADED" = 1 ] && [ -n "${1:-}" ] && keep_old_llama "$1"; then return 0; fi
    log "  Trying llama.cpp's Vulkan build instead..."
    if install_llama_build vulkan; then CHOICE_BUILD="vulkan"; return 0; fi
    VF_ERROR="$first_error (the Vulkan build did not work either: $VF_ERROR)"
    return 1
}

# An update brings a newer llama.cpp. When that one cannot be installed right
# now (a failed download), the older one this Amadeus already uses stays in
# use: sets LLAMA_EXE, or returns 1 when there is none that works.
KEPT_LLAMA_RELEASE=""
keep_old_llama() {
    local cfg="$1/backend/data/local_llm.json" exe rel build
    KEPT_LLAMA_RELEASE=""
    [ "$(json_get "$cfg" server_ok)" = "true" ] || return 1
    exe="$(json_get "$cfg" server_exe)"; rel="$(json_get "$cfg" llama_release)"; build="$(json_get "$cfg" build)"
    [ -n "$rel" ] && [ "$rel" != "$LLAMA_RELEASE" ] && [ -n "$build" ] || return 1
    [ -f "$exe" ] && [ -x "$exe" ] || return 1
    LLAMA_EXE="$exe"; KEPT_LLAMA_RELEASE="$rel"; CHOICE_BUILD="$build"
    log "  Her model keeps running with the llama.cpp you already have ($rel). Run the installer again later to get the newer one."
}

# The app's built-in-model settings: backend/data/local_llm.json (the same
# fields as the Windows installer writes). Written even when a download
# failed (model_ok / server_ok false), so the app knows the model is
# missing. Option B on a PC that could run her model: the same file with
# mode "custom" (llama.cpp is installed, so Settings can switch to Built-in
# later). Option B elsewhere: an old file is kept, but switched to "custom".
# What the user changed in the app survives a re-run: the model file picked
# in Settings (selected_file, while it still exists) and the conversation
# memory number for the built-in model (history_budget). A KEPT choice
# (CHOICE_KEPT=1): the mode the app uses NOW wins over the remembered
# answer - the user may have switched it in Settings since the last
# install (all other fields are still updated). A fresh choice always sets
# the mode from the answer.
# $1 project  $2 mode  $3 llama-server path  $4 server ok (1/0)  $5 model path  $6 model ok (1/0)
write_local_llm_config() {
    local proj="$1" mode="$2" exe="$3" server_ok="$4" model_path="$5" model_ok="$6"
    local cfg="$proj/backend/data/local_llm.json" sel="" budget="" extra="" app_mode=""
    mkdir -p "$proj/backend/data"
    if [ "${CHOICE_KEPT:-0}" = 1 ]; then
        app_mode="$(app_llm_mode "$proj")"
        # Only in-app sign-in can set ChatGPT mode. A kept choice keeps it (other fields still refresh).
    fi
    if [ "$mode" = "custom" ] && [ -z "$CHOICE_MODEL" ]; then
        if [ "$app_mode" = "chatgpt" ]; then return 0; fi
        if [ -f "$cfg" ]; then
            sed -E 's/^([[:space:]]*"mode":[[:space:]]*)"(builtin|chatgpt)"/\1"custom"/' "$cfg" > "$cfg.tmp" && mv -f "$cfg.tmp" "$cfg"
        elif [ "$CHOICE_MODE" = "chatgpt" ]; then
            printf '{\n    "mode": "custom"\n}\n' > "$cfg.tmp" && mv -f "$cfg.tmp" "$cfg"
        fi
        return 0
    fi
    if [ -f "$cfg" ]; then
        sel="$(json_get "$cfg" selected_file)"
        budget="$(json_get "$cfg" history_budget)"
    fi
    case "$app_mode" in builtin|custom|chatgpt) mode="$app_mode" ;; esac
    if [ -n "$sel" ] && [ -f "$sel" ]; then extra="$extra,
    \"selected_file\": $(json_str "$sel")"; fi
    case "$budget" in ''|*[!0-9]*) ;; *) extra="$extra,
    \"history_budget\": $budget" ;; esac
    cat > "$cfg.tmp" <<EOF
{
    "mode": "$mode",
    "model": "$CHOICE_MODEL",
    "model_label": $(json_str "$(model_field "$CHOICE_MODEL" 2)"),
    "model_file": $(json_str "$model_path"),
    "model_ok": $(json_bool "$model_ok"),
    "server_exe": $(json_str "$exe"),
    "server_ok": $(json_bool "$server_ok"),
    "llama_release": "${KEPT_LLAMA_RELEASE:-$LLAMA_RELEASE}",
    "build": "$CHOICE_BUILD",
    "tier": "$CHOICE_TIER",
    "context": $CHOICE_CONTEXT,
    "kv_cache": "$CHOICE_KV",
    "voice_device": "$CHOICE_VOICE",
    "gpu_layers": 999,
    "port": $LLM_PORT,
    "history_default": $CHOICE_HISTORY,
    "vram_need_gb": $CHOICE_NEED,
    "simulated": $(json_bool "$CHOICE_SIMULATED"),
    "written": "$(date '+%Y-%m-%dT%H:%M:%S')",
    "installer": "linux-$INSTALLER_VERSION"$extra
}
EOF
    mv -f "$cfg.tmp" "$cfg"
    log "  Built-in model settings saved: $cfg"
}

# The model step for option A: llama.cpp + model + vision file. A failed
# download never stops the install - the summary says what to do.
# Returns 0 when everything she needs is in place.
install_builtin_llm() {
    local proj="$1" file model_path exe="" server_ok=0 model_ok=0 vision
    file="$(model_field "$CHOICE_MODEL" 5)"
    model_path="$MODELS_DIR/$file"
    if [ "$SKIP_LLM_DOWNLOAD" = 1 ]; then
        log "  (TEST: --skip-llm-download - nothing is downloaded; the settings file is written as 'missing'.)"
    else
        if install_llama_with_fallback "$proj"; then exe="$LLAMA_EXE"; server_ok=1
        else
            log "  $VF_ERROR"
            if keep_old_llama "$proj"; then exe="$LLAMA_EXE"; server_ok=1; fi
        fi
        if get_verified_file "$(hf_url "$(model_field "$CHOICE_MODEL" 3)" "$(model_field "$CHOICE_MODEL" 4)" "$file")" \
                "$model_path" "$(model_field "$CHOICE_MODEL" 6)" "$(model_field "$CHOICE_MODEL" 7)" \
                "$(model_field "$CHOICE_MODEL" 2)"; then
            model_ok=1
        else
            log "  $VF_ERROR"
        fi
        # Her vision file: lets her built-in model see the pictures and
        # video frames you show her. A failed download never stops the install.
        vision="$(model_field "$CHOICE_MODEL" 9)"
        if ! get_verified_file "$(hf_url "$(model_field "$CHOICE_MODEL" 3)" "$(model_field "$CHOICE_MODEL" 4)" "$(model_field "$CHOICE_MODEL" 8)")" \
                "$MODELS_DIR/$vision" "$(model_field "$CHOICE_MODEL" 10)" "$(model_field "$CHOICE_MODEL" 11)" \
                "$(model_field "$CHOICE_MODEL" 2) - vision file"; then
            log "  Vision file not downloaded - she works, but cannot see pictures or videos until you run the installer again: $VF_ERROR"
        fi
    fi
    write_local_llm_config "$proj" builtin "$exe" "$server_ok" "$model_path" "$model_ok"
    [ "$server_ok" = 1 ] && [ "$model_ok" = 1 ]
}

# Option B on a PC that could run her model: llama.cpp too (no model), so
# Settings -> Connection -> Built-in can run a GGUF of the user's own later,
# with this PC's tier settings.
install_local_model_runner() {
    local proj="$1" exe="" model_path model_ok=0
    local keep_mode="$CHOICE_MODE" keep_chosen="$CHOICE_CHOSEN"
    set_choice_from_check custom "$keep_chosen"
    mkdir -p "$MODELS_DIR"
    if [ "$SKIP_LLM_DOWNLOAD" = 1 ]; then log "  (TEST: --skip-llm-download - llama.cpp is not downloaded.)"
    elif install_llama_with_fallback "$proj"; then exe="$LLAMA_EXE"
    else
        log "  $VF_ERROR"
        if keep_old_llama "$proj"; then exe="$LLAMA_EXE"; fi
    fi
    model_path="$MODELS_DIR/$(model_field "$CHOICE_MODEL" 5)"
    # Her own tier model, if an earlier option-A install left it (checked).
    if [ -f "$model_path" ] && [ -f "$model_path.verified" ]; then model_ok=1; fi
    write_local_llm_config "$proj" custom "$exe" "$([ -n "$exe" ] && echo 1 || echo 0)" "$model_path" "$model_ok"
    CHOICE_MODE="$keep_mode"
    [ -n "$exe" ]
}

# ---------- the big downloads start in the background ----------
# Right after the A/B question, curl (no window) fetches llama.cpp + her
# model + its vision file into the same ".part" files get_verified_file
# uses: when the install reaches the model step it finds them finished (or
# half-finished, and continues them) and checks each one exactly as before.
# A re-run first stops a download an earlier run left. (No curl on this PC
# yet: the model step downloads them itself, with conda-forge's curl.)
bg_pid_file() { printf '%s' "$MODELS_DIR/downloads/background_$1.pid"; }

# Every file the chosen option downloads at its model step, one per line:
# url|dest|bytes|sha256 (already downloaded and checked ones left out).
local_llm_files() {
    local name bytes sha file build
    { [ "$CHOICE_MODE" = "builtin" ] || [ "$CH_OFFERED" = 1 ]; } || return 0
    build="${CHOICE_BUILD:-$CH_BUILD}"
    {
    if [ ! -f "$MODELS_DIR/llama.cpp/$LLAMA_RELEASE-linux-$build/install_complete.txt" ]; then
        build_files "$build" | while read -r name bytes sha; do
            [ -n "$name" ] && printf '%s|%s|%s|%s\n' "$(llama_url "$name")" "${LLAMA_DOWNLOADS:-$MODELS_DIR/downloads}/$name" "$bytes" "$sha"
        done
    fi
    if [ "$CHOICE_MODE" = "builtin" ]; then
        file="$(model_field "$CHOICE_MODEL" 5)"
        printf '%s|%s|%s|%s\n' "$(hf_url "$(model_field "$CHOICE_MODEL" 3)" "$(model_field "$CHOICE_MODEL" 4)" "$file")" \
            "$MODELS_DIR/$file" "$(model_field "$CHOICE_MODEL" 6)" "$(model_field "$CHOICE_MODEL" 7)"
        printf '%s|%s|%s|%s\n' "$(hf_url "$(model_field "$CHOICE_MODEL" 3)" "$(model_field "$CHOICE_MODEL" 4)" "$(model_field "$CHOICE_MODEL" 8)")" \
            "$MODELS_DIR/$(model_field "$CHOICE_MODEL" 9)" "$(model_field "$CHOICE_MODEL" 10)" "$(model_field "$CHOICE_MODEL" 11)"
    fi
    } | while IFS='|' read -r u d b s; do
        if [ -f "$d" ] && [ -f "$d.verified" ] && [ "$(cat "$d.verified")" = "$s $b" ]; then continue; fi
        printf '%s|%s|%s|%s\n' "$u" "$d" "$b" "$s"
    done
}

# Is this pid a download we started (curl) and still running?
bg_alive() { [ -n "$1" ] && kill -0 "$1" 2>/dev/null && ps -p "$1" -o comm= 2>/dev/null | grep -q curl; }

stop_background_downloads() {
    local pf id
    for pf in "$MODELS_DIR"/downloads/background_*.pid; do
        [ -f "$pf" ] || continue
        id="$(cat "$pf" 2>/dev/null)"
        if bg_alive "$id"; then kill "$id" 2>/dev/null; sleep 1; fi
        rm -f "$pf"
    done
}

start_background_downloads() {
    local list u d b s todo=0 total=0 log_file
    local args
    args=()
    [ "$SKIP_LLM_DOWNLOAD" = 1 ] && return 0
    command -v curl >/dev/null 2>&1 || return 0
    BG_TRIED=1
    stop_background_downloads
    list="$(local_llm_files)"
    [ -n "$list" ] || return 0
    log_file="$MODELS_DIR/downloads/background_model.log"
    mkdir -p "$MODELS_DIR/downloads"
    while IFS='|' read -r u d b s; do
        [ -n "$u" ] || continue
        [ -f "$d" ] && continue                              # unchecked file: the model step decides
        [ "$(file_size "$d.part")" -ge "$b" ] 2>/dev/null && continue
        mkdir -p "$(dirname "$d")"
        args+=(-o "$d.part" "$u"); todo=$((todo + 1)); total=$((total + b))
    done <<< "$list"
    [ $todo -gt 0 ] || return 0
    nohup curl -L --fail --retry 5 --retry-delay 10 --connect-timeout 30 -C - -s -S \
        "${args[@]}" >/dev/null 2>>"$log_file" &
    BG_DOWNLOAD_PID=$!
    printf '%s' "$BG_DOWNLOAD_PID" > "$(bg_pid_file model)"
    if [ "$CHOICE_MODE" = "builtin" ]; then
        log "  Her model files ($(bytes_to_gb_up "$total") GB) start downloading in the background now, while everything else installs."
    else
        log "  llama.cpp (to run a model of your own later) starts downloading in the background now."
    fi
    printf '%s\n' "  background download 'model' (curl pid $(cat "$(bg_pid_file model)")): $todo file(s)" >> "$INSTALL_LOG"
}

# When the model step needs them: let a still-running background download
# finish (showing its progress); get_verified_file then checks every file.
wait_background() {
    local pf id list total have u d b s
    pf="$(bg_pid_file model)"
    [ -f "$pf" ] || return 0
    id="$(cat "$pf" 2>/dev/null)"
    if bg_alive "$id"; then
        list="$(local_llm_files)"
        total="$(printf '%s\n' "$list" | awk -F'|' '{ s += $3 } END { print s + 0 }')"
        log "  Downloading her model - still going in the background, waiting for it to finish..."
        while bg_alive "$id"; do
            have=0
            while IFS='|' read -r u d b s; do
                [ -n "$d" ] || continue
                if [ -f "$d" ]; then have=$((have + $(file_size "$d")))
                else have=$((have + $(file_size "$d.part"))); fi
            done <<< "$list"
            printf '\r  %s of %s GB   ' "$(bytes_to_gb_up "$have")" "$(bytes_to_gb_up "$total")"
            sleep 2
        done
        printf '\n'
        printf '%s\n' "  background 'model' finished" >> "$INSTALL_LOG"
    fi
    rm -f "$pf"
}

# The model step for whichever option was chosen. Returns 0 when option
# A's model is ready (option B: when llama.cpp is in place).
install_local_llm() {
    local proj="$1"
    wait_background
    if [ "$CHOICE_MODE" = "builtin" ]; then install_builtin_llm "$proj"; return $?; fi
    if [ "$CH_OFFERED" = 1 ]; then install_local_model_runner "$proj"; return $?; fi
    write_local_llm_config "$proj" custom "" 0 "" 0   # switches an earlier option-A install off
    return 1
}
# <<< BUILT-IN MODEL FUNCTIONS

# >>> NEW DEFAULTS FUNCTIONS (the same as install_macos.sh)
# ---------- new default personality + voice rules (v3.0) ----------
# The same as the Windows installer (Confirm-NewDefaults / Apply-NewDefaults).
# On an update, right after the A/B question: when a NEWER version is coming
# (this copy's commit differs from the newest one) and her personality or
# voice rules differ from that version's defaults, the user is asked whether
# to replace them (Y: the current ones go to Amadeus-Project/backups/ first;
# N: kept - Settings still offers the new default with one click). Applied in
# step 3, only after the update really happened. The texts are compared like
# the app does (backend/defaults_refresh.py normalize: line ends, trailing
# spaces, outer blank lines).
REPLACE_DEFAULTS=0
DEFAULTS_OFFER=""

# stdin -> stdout, normalized like defaults_refresh.normalize.
normal_text() {
    tr -d '\r' | awk '
        { sub(/[[:space:]]+$/, ""); line[NR] = $0 }
        END {
            first = 0; last = 0
            for (i = 1; i <= NR; i++) if (line[i] != "") { if (!first) first = i; last = i }
            if (!first) exit
            sub(/^[[:space:]]+/, "", line[first])
            for (i = first; i <= last; i++) print line[i]
        }'
}

# The new version's default for one file ($1 = commit, $2 = personality /
# voice): the personality's default file, and the voice rules'
# DEFAULT_VOICE_BLOCK inside ja_voice.py. Fails when there is none.
new_default_text() {
    if [ "$2" = "personality" ]; then
        git -C "$PROJ" show "$1:backend/data/personality.default.txt" 2>/dev/null
        return
    fi
    git -C "$PROJ" show "$1:backend/ja_voice.py" 2>/dev/null | awk '
        BEGIN { q = "\"\"\""; mark = "DEFAULT_VOICE_BLOCK = r" q }
        done { next }
        !on {
            i = index($0, mark)
            if (!i) next
            on = 1
            $0 = substr($0, i + length(mark))
        }
        {
            j = index($0, q)
            if (j) { printf "%s\n", substr($0, 1, j - 1); done = 1; next }
            print
        }
        END { exit !done }'
}

# Which files a coming update would change (DEFAULTS_OFFER: "" or e.g. "her
# personality and her voice rules"). "" when there is no install yet, it is
# already the newest version, the check failed (offline), or nothing differs.
defaults_to_offer() {
    local head newest target="origin/$BRANCH" f user label tmp
    DEFAULTS_OFFER=""
    [ -d "$PROJ/.git" ] || return 0
    command -v git >/dev/null 2>&1 || return 0
    # The project moved from cmh95209/Amadeus-Project to cmh95209/Amadeus-L
    # (2026-11-21): installs made before that switch to the new address.
    if [ -n "${update_target:-}" ]; then
        target="$update_target"
    elif [ -n "${SOURCE_DIR:-}" ]; then
        git -C "$PROJ" fetch --quiet "$SOURCE_DIR" "refs/heads/$BRANCH" >/dev/null 2>&1 || return 0
        target=FETCH_HEAD
    else
        case "$(git -C "$PROJ" remote get-url origin 2>/dev/null)" in
            https://github.com/cmh95209/Amadeus-Project|https://github.com/cmh95209/Amadeus-Project.git|https://github.com/cmh95209/Amadeus-Project/)
                git -C "$PROJ" remote set-url origin "$REPO_URL" >/dev/null 2>&1 || true ;;
        esac
        git -C "$PROJ" fetch --quiet origin "$BRANCH" >/dev/null 2>&1 || return 0
    fi
    head="$(git -C "$PROJ" rev-parse HEAD 2>/dev/null || true)"
    newest="$(git -C "$PROJ" rev-parse --verify --quiet "$target" 2>/dev/null || true)"
    if [ -z "$newest" ] || [ "$head" = "$newest" ]; then return 0; fi
    tmp="${TMP:-/tmp}/amadeus_defaults_$$"
    for f in personality voice; do
        if [ "$f" = "personality" ]; then user="$PROJ/backend/data/personality.txt"; label="her personality"
        else user="$PROJ/backend/data/voice_ja.txt"; label="her voice rules"; fi
        [ -f "$user" ] || continue
        new_default_text "$newest" "$f" > "$tmp.new" || continue
        normal_text < "$tmp.new" > "$tmp.a"
        normal_text < "$user" > "$tmp.b"
        if ! cmp -s "$tmp.a" "$tmp.b"; then DEFAULTS_OFFER="${DEFAULTS_OFFER:+$DEFAULTS_OFFER and }$label"; fi
    done
    rm -f "$tmp.new" "$tmp.a" "$tmp.b"
}

notice() { printf '%s%s%s\n' "${C_BOLD:-}${C_BLU:-}" "$1" "${C_RESET:-}" | tee_to; }

# The question (after the A/B one). Sets REPLACE_DEFAULTS=1 for "Y".
confirm_new_defaults() {
    REPLACE_DEFAULTS=0
    defaults_to_offer
    [ -n "$DEFAULTS_OFFER" ] || return 0
    log ""
    notice "  ============================================================"
    notice "   IMPORTANT: this update brings new versions of $DEFAULTS_OFFER"
    notice "   with lots of improvements."
    notice ""
    notice "   If you choose Y, your current versions are REPLACED by the"
    notice "   new defaults. They are saved first in a new folder inside"
    notice "     $PROJ/backups"
    notice "   (copy anything you want back from there)."
    notice ""
    notice "   Choose N to keep your own versions. You can still switch to"
    notice "   the new defaults later in Settings, with one click."
    notice "  ============================================================"
    read_answer "Replace them with the new defaults? Type Y (yes) or N (no, keep mine)" Y N
    if [ "$ANSWER" = "Y" ]; then REPLACE_DEFAULTS=1; fi
}

# Step 3, after the update: save the current files, then put the new
# defaults in place (the voice rules are removed - the app rebuilds them
# from its new default, closeness levels included, when she starts).
apply_new_defaults() {
    local dir saved="" f
    dir="$PROJ/backups/$(date '+%Y-%m-%d_%H%M%S')"
    mkdir -p "$dir"
    for f in personality.txt voice_ja.txt; do
        if [ -f "$PROJ/backend/data/$f" ]; then
            cp -p "$PROJ/backend/data/$f" "$dir/$f"
            saved="${saved:+$saved, }$f"
        fi
    done
    cat > "$dir/README.txt" <<EOF
Saved by the Amadeus installer on $(date) before her new defaults were put in place.

  personality.txt -> backend/data/personality.txt  (her personality)
  voice_ja.txt    -> backend/data/voice_ja.txt     (her voice rules)

To go back to your version: close Amadeus, copy the file back to that place, start Amadeus again.
(Or copy just the parts you want into her Settings - Personality and mood.)
EOF
    if [ -f "$PROJ/backend/data/personality.default.txt" ]; then
        cp -f "$PROJ/backend/data/personality.default.txt" "$PROJ/backend/data/personality.txt"
    fi
    rm -f "$PROJ/backend/data/voice_ja.txt"
    log "  Her new default personality and voice rules are in place. Your previous versions ($saved) are in: $dir"
}

# Step 3 could not update this copy: a "Y" from the start is NOT applied.
defaults_not_replaced() {
    if [ "${REPLACE_DEFAULTS:-0}" = 1 ]; then
        log "  Her personality and voice rules were NOT replaced: this copy could not be updated (see above)."
    fi
    return 0
}
# <<< NEW DEFAULTS FUNCTIONS

# >>> APP MENU FUNCTIONS (tests/test_installer_linux.py runs them)
# Adds Amadeus to the desktop's app menu (the freedesktop.org standard every
# common Linux desktop follows): ~/.local/share/applications/*.desktop. The
# entry opens a terminal window running start_linux.sh (her status lines and
# "Press Enter to close" live there). $1 project folder  $2 1 = also the
# "without her model" entry (option A only; removed otherwise).
desktop_quote() { printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/`/\\`/g' -e 's/\$/\\$/g')"; }
write_menu_entries() {
    local proj="$1" with_no_model="$2" apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    local icon="$proj/frontend/public/icons/icon-512.png"
    mkdir -p "$apps" || return 1
    cat > "$apps/amadeus.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Amadeus
Comment=Start Amadeus
Exec=$(desktop_quote "$proj/start_linux.sh")
Path=$proj
Icon=$icon
Terminal=true
Categories=Utility;
EOF
    if [ "$with_no_model" = 1 ]; then
        cat > "$apps/amadeus-no-model.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Amadeus (without her model)
Comment=Start Amadeus without loading her built-in model
Exec=$(desktop_quote "$proj/start_linux_no_model.sh")
Path=$proj
Icon=$icon
Terminal=true
Categories=Utility;
EOF
    else
        rm -f "$apps/amadeus-no-model.desktop"
    fi
    chmod +x "$apps/amadeus.desktop" "$apps/amadeus-no-model.desktop" 2>/dev/null || true
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps" >/dev/null 2>&1
    return 0
}
# <<< APP MENU FUNCTIONS

choose_voice_build() {
    HAS_NVIDIA=0
    VOICE_BUILD="cpu"
    if [ -z "$SIM_GPU" ] && [ "$CARD_VENDOR" = nvidia ]; then
        HAS_NVIDIA=1
        if [ -z "$CARD_CAP" ] || awk -v c="$CARD_CAP" -v m="$VOICE_MIN_COMPUTE_CAP" 'BEGIN { exit !(c + 0 >= m + 0) }'; then
            VOICE_BUILD="cuda"
        fi
    fi
}

llama_complete_file() { printf '%s/llama.cpp/%s-linux-%s/install_complete.txt' "$MODELS_DIR" "$LLAMA_RELEASE" "$1"; }

torch_probe='
try:
    import torch
    print("T|" + torch.__version__ + "|" + str(torch.version.cuda or "cpu") + "|" + str(torch.cuda.is_available()))
except Exception:
    print("NONE")
'
# >>> INSTALL LAYOUT FUNCTIONS (keep in sync with the other Unix installer)

gpu_probe='
import torch
if not torch.cuda.is_available():
    print("GPU_NO")
else:
    try:
        x = torch.ones(8, device="cuda")
        print("GPU_OK" if float((x * 2).sum()) == 16.0 else "GPU_FAIL|wrong result")
    except Exception as e:
        print("GPU_FAIL|" + (str(e).strip().splitlines() or [""])[0])
'

# >>> PROJECT UPDATE FUNCTIONS
project_personal_paths() {
    printf '%s\n' '((llm_server|llm_model|personality|api_key|chatgpt_model|chatgpt_reasoning)\.txt|chatgpt_(auth|settings)\.json|memory_bridge\.secret)'
}

fetch_project_update() {
    if [ -z "${SOURCE_DIR:-}" ]; then
        # Existing installs may still use the project's previous address.
        case "$(git -C "$PROJ" remote get-url origin 2>/dev/null)" in
            https://github.com/cmh95209/Amadeus-Project|https://github.com/cmh95209/Amadeus-Project.git|https://github.com/cmh95209/Amadeus-Project/)
                git -C "$PROJ" remote set-url origin "$REPO_URL" >/dev/null 2>&1 || true ;;
        esac
    fi
    if [ -n "${SOURCE_DIR:-}" ] || { [ "${FROM_LAUNCHER:-0}" = 1 ] && [ "$BRANCH" != main ]; }; then
        update_target=FETCH_HEAD
        git -C "$PROJ" fetch --quiet "${SOURCE_DIR:-origin}" "refs/heads/$BRANCH"
    else
        update_target="origin/$BRANCH"
        git -C "$PROJ" fetch --quiet origin
    fi
}

only_project_commits() {
    local authors target="${update_revision:-$update_target}"
    git -C "$PROJ" merge-base HEAD "$target" >/dev/null 2>&1 || return 1
    authors="$(git -C "$PROJ" log --format=%an "$target..HEAD" 2>/dev/null)" || return 1
    ! grep -q -v -x -e '' -e 'cmh95209' -e 'Amadeus Local Build' <<< "$authors"
}

check_project_update() {
    local current status tag switch=0 target="${update_revision:-${update_target:-}}"
    project_update_action=fast-forward
    project_update_reason="Could not check the existing Amadeus checkout."
    current="$(git -C "$PROJ" rev-parse --abbrev-ref HEAD 2>/dev/null)" || return 1
    if [ "$current" = HEAD ] && [ "$BRANCH" = main ]; then
        tag="$(git -C "$PROJ" describe --tags --exact-match HEAD 2>/dev/null)"
    else
        tag=""
    fi
    if { [ "$current" = "$LEGACY_BRANCH" ] && [ "$current" != "$BRANCH" ]; } || [[ "$tag" =~ ^v[0-9] ]]; then
        switch=1
    elif [ "$current" != "$BRANCH" ] &&
            ! { [ "${FROM_LAUNCHER:-0}" = 1 ] && [ "$BRANCH" != main ] && [ "$current" = main ]; }; then
        project_update_reason="This folder is on branch '$current'. The requested update is on '$BRANCH'."
        return 1
    fi
    status="$(git -C "$PROJ" status --porcelain --untracked-files=no --ignore-submodules=none 2>/dev/null)" || return 1
    # A missing file does not stop Git. The repair already tried to put it back.
    [ "${1:-}" = allow-repair ] || status="$(grep -v '^ D ' <<< "$status" || true)"
    if { [ -n "$status" ] && { grep -Eq '^(AA|DD) ' <<< "$status" ||
            grep -Eqv "^[ MADT][ MADT] (.*/)?$(project_personal_paths)\"?$" <<< "$status"; }; } ||
            { [ "${1:-}" = allow-repair ] && [ -n "$target" ] && project_update_clashes "$target"; }; then
        project_update_reason="This folder has unsaved local changes."
        [ "${1:-}" = allow-repair ] && [ -n "$target" ] || return 1
        check_project_repair "$target" || return 1
        project_update_repair=1
    fi
    if [ -z "$target" ]; then
        project_update_reason="Could not fetch the Amadeus update."
        return 1
    fi
    if [ "$switch" = 0 ]; then
        if git -C "$PROJ" merge-base --is-ancestor HEAD "$target" >/dev/null 2>&1; then return 0; fi
        if git -C "$PROJ" merge-base --is-ancestor "$target" HEAD >/dev/null 2>&1; then
            project_update_reason="This folder is ahead of the requested revision."
            return 1
        fi
    fi
    if ! only_project_commits; then
        project_update_reason="Your existing Amadeus copy has diverged and cannot be updated automatically."
        return 1
    fi
    if [ "$switch" = 1 ]; then project_update_action=switch; else project_update_action=rewritten-history; fi
}

# The user has a file of their own where the update brings a new one.
project_update_clashes() {
    local name
    while IFS= read -r -d '' name; do
        if [ -e "$PROJ/$name" ] || [ -L "$PROJ/$name" ]; then return 0; fi
    done < <(git -C "$PROJ" diff --name-only --no-renames -z --diff-filter=A HEAD "$1" 2>/dev/null)
    return 1
}

check_project_repair() {
    local executable output
    [ -n "${INSTALL_SCRATCH:-}" ] || return 1
    executable="$(type -P git)" || return 1
    "$executable" -C "$PROJ" show "$1:scripts/installer_state.py" >"$INSTALL_SCRATCH/update-recovery.py" ||
        return 1
    output="$(move_python check-update-state check-dirty "$INSTALL_DIR" "$executable" HEAD "$1" 2>&1)" || {
        [ -z "$output" ] || log "$output"
        return 1
    }
}

preflight_project_update() {
    project_update_repair=""
    if [ -e "$PROJ/.git" ]; then
        local recorded legacy="$HOME/.amadeus-tools" own="$INSTALL_DIR/runtime/tools"
        recorded="$(runtime_value tools_dir)"
        case "$recorded" in "$legacy"|/*/runtime/tools) ;; *) recorded="$legacy" ;; esac
        local PATH="$own/git/bin:$own/bin:$own/git-lfs/bin:$own/git-lfs:$own:$recorded/git/bin:$recorded/bin:$recorded/git-lfs/bin:$recorded/git-lfs:$recorded:$legacy/git/bin:$legacy/bin:$legacy/git-lfs/bin:$legacy/git-lfs:$legacy:$PATH"
        update_revision=""
        if fetch_project_update >>"$INSTALL_LOG" 2>&1; then
            update_revision="$(git -C "$PROJ" rev-parse --verify "$update_target^{commit}" 2>/dev/null)" || update_revision=""
        fi
        [ -n "$update_revision" ] || update_target=""
        if check_project_update allow-repair; then return 0; fi
    elif [ -f "$PROJ/backend/main.py" ]; then
        project_update_reason="This project has no Git checkout to update."
    else
        return 0
    fi
    step 3 "Checking the Amadeus project"
    log "  $project_update_reason"
    log "The update did not apply. Her program files stay where they are."
    copy_install_log
    return 1
}

project_update_failed() {
    defaults_not_replaced
    die "$1" "Run the installer again after the project can be updated."
}

# A failed download (Git LFS "[404] Object does not exist on the server", no network) is not a local change: the
# update says so instead of "diverged". $1 = the file holding git's error output.
DOWNLOAD_FAILED_TEXT="A download failed: check your internet connection and run the update again (nothing was changed)."
download_failed() {
    grep -qiE 'smudge error|error downloading|object does not exist on the server|\[[45][0-9][0-9]\]|could not resolve host|unable to access|failed to connect|connection (timed out|refused|reset)|operation timed out|network is unreachable|external filter .*failed|batch response|rpc failed|early eof|tls handshake' "$1" 2>/dev/null
}

project_download_failed() {
    defaults_not_replaced
    die "$DOWNLOAD_FAILED_TEXT" "The details are in $INSTALL_LOG."
}
# <<< PROJECT UPDATE FUNCTIONS
runtime_value() {
    local path="$PROJ/.runtime/$1.txt"
    if [ -f "$path" ]; then cat "$path"; fi
}

read_env_suffix() {
    local suffix
    suffix="$(runtime_value env_suffix)"
    case "$suffix" in -?*) ;; *) return 0 ;; esac
    case "$suffix" in *[!a-zA-Z0-9_-]*) ;; *) printf '%s' "$suffix" ;; esac
}

find_conda_for_install() {
    local candidate prefix
    for prefix in "$OWN_CONDA_HOME" "$RUNTIME_ROOT/miniforge3"; do
        candidate="$prefix/bin/conda"
        if [ -x "$candidate" ] && [ ! -L "$candidate" ] &&
            [ "$(cd "$prefix/bin" && pwd -P)" = "$prefix/bin" ] && "$candidate" --version >/dev/null 2>&1; then
            printf '%s' "$candidate"
            return
        fi
    done
}

unshared_legacy_env() {
    local path="$1"
    [ -d "$path" ] && [ ! -L "$path" ] && [ "$(cd "$path" && pwd -P)" = "$path" ] || return 1
    case "$path" in
        "$RUNTIME_ROOT/envs/"*) return 0 ;;
        */runtime/envs/*) return 1 ;;
    esac
}

find_legacy_named_env() {
    local name="$1" alternate="$2" recorded="$3" candidate found="" count=0
    while IFS= read -r candidate; do
        [ -n "$candidate" ] || continue
        case "${candidate##*/}" in "$name"|"$alternate") ;; *) continue ;; esac
        [ -x "$candidate/bin/python" ] && is_conda_env_dir "$candidate" && unshared_legacy_env "$candidate" || continue
        if [ "$candidate" = "$recorded" ]; then printf '%s' "$candidate"; return; fi
        found="$candidate"
        count=$((count + 1))
    done <<< "${LEGACY_ENV_PATHS:-}"
    if [ "$count" = 1 ]; then printf '%s' "$found"; fi
}

refresh_legacy_migration_paths() {
    local planned kind path
    local extra=()
    LEGACY_MOVE_DATES_READY=0
    LEGACY_ENV_PATHS=""
    LEGACY_PROTECTED_TOOLS=""
    if [ -n "${LEGACY_RECORDED_CONDA:-}" ]; then extra+=("$LEGACY_RECORDED_CONDA"); fi
    planned="$(move_python legacy-migration-paths "${RUNTIME_ROOT%/runtime}" "$HOME_ROOT" "${extra[@]}" 2>>"$INSTALL_LOG")" ||
        return 1
    LEGACY_MOVE_DATES_READY=1
    while IFS=$'\t' read -r kind path; do
        case "$kind" in
            env) LEGACY_ENV_PATHS="$LEGACY_ENV_PATHS"$'\n'"$path" ;;
            keep-tool) LEGACY_PROTECTED_TOOLS="$LEGACY_PROTECTED_TOOLS"$'\n'"$path" ;;
        esac
    done <<< "$planned"
}

legacy_tool_is_protected() {
    local path="$1" kept
    while IFS= read -r kept; do
        [ -n "$kept" ] || continue
        case "$path" in "$kept"|"$kept/"*) return 0 ;; esac
    done <<< "${LEGACY_PROTECTED_TOOLS:-}"
    return 1
}

existing_env() {
    local name="$1" role="$2" python target="$RUNTIME_ROOT/envs/$1" alternate=""
    if [ "$role" = voice ]; then
        case "$name" in GPTSoVITS*) alternate="GPTSoVits${name#GPTSoVITS}" ;;
                        GPTSoVits*) alternate="GPTSoVITS${name#GPTSoVits}" ;; esac
    fi
    if [ -x "$target/bin/python" ]; then printf '%s' "$target"; return; fi
    if [ -n "$alternate" ] && [ -x "$RUNTIME_ROOT/envs/$alternate/bin/python" ]; then
        printf '%s' "$RUNTIME_ROOT/envs/$alternate"
        return
    fi
    migrate_previous_install || return 0
    python="$(runtime_value "${role}_python")"
    find_legacy_named_env "$name" "$alternate" "${python%/bin/python}"
}

embedder_cached() {
    [ -n "$1" ] && embedder_repo_cached "$1/$EMBED_MODEL_DIR"
}

embedder_repo_cached() {
    local repo="$1" rev snapshot
    [ -s "$repo/refs/main" ] || return 1
    rev="$(cat "$repo/refs/main")"
    case "$rev" in ''|*[!a-f0-9]*) return 1 ;; esac
    snapshot="$repo/snapshots/$rev"
    [ -s "$snapshot/model.safetensors" ] && [ -s "$snapshot/config.json" ] && \
        [ -s "$snapshot/tokenizer.json" ] && [ -s "$snapshot/modules.json" ]
}

find_embedder_repo() {
    local candidate recorded resolved
    recorded="$(runtime_value hf_home)"
    for candidate in "$EMBED_HOME/$EMBED_MODEL_DIR" "${recorded:+$recorded/$EMBED_MODEL_DIR}" \
            "${HF_HUB_CACHE:+$HF_HUB_CACHE/${EMBED_MODEL_DIR#hub/}}" \
            "${HUGGINGFACE_HUB_CACHE:+$HUGGINGFACE_HUB_CACHE/${EMBED_MODEL_DIR#hub/}}" \
            "${HF_HOME:-${XDG_CACHE_HOME:-$HOME_ROOT/.cache}/huggingface}/$EMBED_MODEL_DIR" \
            "$HOME_ROOT/.cache/huggingface/$EMBED_MODEL_DIR"; do
        if [ -n "$candidate" ] && [ ! -L "$candidate" ] && embedder_repo_cached "$candidate"; then
            resolved="$(cd "$candidate" && pwd -P)" || continue
            if [ "${1:-}" = external ]; then
                case "$resolved" in "${RUNTIME_ROOT%/runtime}"/*) continue ;; esac
            fi
            printf '%s' "$resolved"
            return
        fi
    done
}

plan_install_layout() {
    local install_root recorded base
    install_root="$(cd "$INSTALL_DIR" && pwd -P)"
    HOME_ROOT="$(cd "$HOME" && pwd -P)"
    RUNTIME_ROOT="$install_root/runtime"
    OWN_CONDA_HOME="$RUNTIME_ROOT/miniconda3"
    TOOLS_DIR="$RUNTIME_ROOT/tools"
    EMBED_HOME="$RUNTIME_ROOT/cache/huggingface"
    MOVE_JOURNAL="$RUNTIME_ROOT/.move-journal"
    check_owned_path "$MOVE_JOURNAL"
    check_owned_path "$OWN_CONDA_HOME"
    local tool_dir
    for tool_dir in node git git-lfs ffmpeg/bin ffmpeg/conda speech basics libs bin; do
        check_owned_path "$TOOLS_DIR/$tool_dir"
    done
    check_owned_path "$EMBED_HOME/$EMBED_MODEL_DIR"
    recover_move || die "Could not recover the interrupted runtime move." "See $MOVE_JOURNAL and $INSTALL_LOG."

    recorded="$(runtime_value conda_exe)"
    case "$recorded" in /*/bin/conda) LEGACY_RECORDED_CONDA="${recorded%/bin/conda}" ;; esac
    case "$recorded" in
        /*/runtime/miniconda3/bin/conda|/*/runtime/miniforge3/bin/conda)
            if [ ! -e "$recorded" ]; then
                base="${recorded%/bin/conda}"
                repair_existing_part conda "$base" "$RUNTIME_ROOT/${base##*/}" || \
                    die "Could not repair the Conda paths after the install folder was moved."
            fi ;;
    esac
    recorded="$(runtime_value tools_dir)"
    case "$recorded" in
        /*/runtime/tools)
            if [ ! -e "$recorded" ]; then
                repair_existing_part tools "$recorded" "$TOOLS_DIR" || \
                    die "Could not repair the tool paths after the install folder was moved."
            fi ;;
    esac
    ENV_SUFFIX="$(read_env_suffix)"
    CONDA="$(find_conda_for_install)"
    CONDA_HOME="${CONDA%/bin/conda}"
    CONDA_HOME="${CONDA_HOME:-$OWN_CONDA_HOME}"
    if migrate_previous_install && [ -n "${CONDA_EVIDENCE_HELPER:-}" ]; then
        refresh_legacy_migration_paths || true
    fi
    OLD_APP_PREFIX="$(existing_env "amadeus$ENV_SUFFIX" app)"
    OLD_CM_PREFIX="$(existing_env "amadeus-cm$ENV_SUFFIX" cm)"
    OLD_VOICE_PREFIX="$(existing_env "$VOICE_ENV$ENV_SUFFIX" voice)"
    APP_PREFIX="$RUNTIME_ROOT/envs/amadeus$ENV_SUFFIX"
    CM_PREFIX="$RUNTIME_ROOT/envs/amadeus-cm$ENV_SUFFIX"
    VOICE_PREFIX="$RUNTIME_ROOT/envs/$VOICE_ENV$ENV_SUFFIX"
    case "$OLD_VOICE_PREFIX" in "$RUNTIME_ROOT/envs/"*) VOICE_PREFIX="$OLD_VOICE_PREFIX" ;; esac
    check_owned_path "$APP_PREFIX"
    check_owned_path "$CM_PREFIX"
    check_owned_path "$VOICE_PREFIX"

    OLD_TOOLS_DIR="$(runtime_value tools_dir)"
    case "$OLD_TOOLS_DIR" in
        "$HOME_ROOT/.amadeus-tools"|/*/runtime/tools) ;;
        *) OLD_TOOLS_DIR="" ;;
    esac
    [ -d "$OLD_TOOLS_DIR" ] || OLD_TOOLS_DIR="$HOME_ROOT/.amadeus-tools"
    OLD_EMBED_REPO="$(find_embedder_repo)"
    LEGACY_EMBED_REPO="$(find_embedder_repo external)"
    LEGACY_CONDA_ROOTS=()
    local prefix root
    for prefix in "$OLD_APP_PREFIX" "$OLD_CM_PREFIX" "$OLD_VOICE_PREFIX"; do
        case "$prefix" in /*/envs/*)
            root="${prefix%/envs/*}"
            if [ "$prefix" = "$root/envs/${prefix##*/}" ]; then remember_legacy_conda_root "$root"; fi ;;
        esac
    done
}

remember_legacy_conda_root() {
    local root="$1" known
    case "$root/" in "$RUNTIME_ROOT/"*) return 0 ;; esac
    [ -x "$root/bin/conda" ] || return 0
    for known in ${LEGACY_CONDA_ROOTS[@]+"${LEGACY_CONDA_ROOTS[@]}"}; do
        [ "$known" != "$root" ] || return 0
    done
    LEGACY_CONDA_ROOTS+=("$root")
}

# MH 2026-12-01: an update that finds her tools outside her folder asks whether to move them in. "N" keeps every
# old part that works where it is and updates her in place (plan_keep_outside); a part that is missing or broken is
# set up inside her folder, never outside. The answer is remembered for in-app updates, which cannot ask.
KEEP_OUTSIDE=0
KEPT_TOOLS_DIR=""
# Leftovers outside her folder are removed only after a "yes": this run's Y to the move question, a saved Y when
# nothing of hers is outside any more, or a Y to "Remove them?" (MH 2026-12-02).
REMOVE_AGREED=0

# A working env of hers that an earlier version left outside her folder. $1 = role, then the env's names.
outside_env() {
    local role="$1" recorded name candidate
    shift
    # Her own working env inside her folder wins: an old copy outside is then only a leftover, never "hers"
    # (an in-app update after a fresh install's "N" must not switch her to it, MH 2026-12-02).
    for name in "$@"; do
        candidate="$RUNTIME_ROOT/envs/$name"
        [ -x "$candidate/bin/python" ] && "$candidate/bin/python" -c 'import sys' >/dev/null 2>&1 && return 1
    done
    recorded="$(runtime_value "${role}_python")"
    for name in "$@"; do
        for candidate in "${recorded%/bin/python}" ${LEGACY_RECORDED_CONDA:+"$LEGACY_RECORDED_CONDA/envs/$name"} \
            "$HOME_ROOT/miniconda3/envs/$name" "$HOME_ROOT/miniforge3/envs/$name" "$HOME_ROOT/anaconda3/envs/$name" \
            "$HOME_ROOT/.amadeus-tools/miniconda3/envs/$name" "$HOME_ROOT/.amadeus-tools/miniforge3/envs/$name" \
            "$HOME_ROOT/.conda/envs/$name"; do
            [ -n "$candidate" ] && [ "${candidate##*/}" = "$name" ] || continue
            case "$candidate/" in "$RUNTIME_ROOT/"*) continue ;; esac
            [ -d "$candidate" ] && [ ! -L "$candidate" ] && [ -x "$candidate/bin/python" ] &&
                "$candidate/bin/python" -c 'import sys' >/dev/null 2>&1 || continue
            printf '%s' "$candidate"
            return 0
        done
    done
    return 1
}

voice_env_names() {
    case "$VOICE_ENV$ENV_SUFFIX" in
        GPTSoVITS*) printf '%s\n%s\n' "$VOICE_ENV$ENV_SUFFIX" "GPTSoVits${ENV_SUFFIX}" ;;
        *) printf '%s\n%s\n' "$VOICE_ENV$ENV_SUFFIX" "GPTSoVITS${ENV_SUFFIX}" ;;
    esac
}

outside_tools_found() {
    local part
    outside_env app "amadeus$ENV_SUFFIX" >/dev/null || outside_env cm "amadeus-cm$ENV_SUFFIX" >/dev/null ||
        outside_env voice $(voice_env_names) >/dev/null ||
        { [ -n "${LEGACY_EMBED_REPO:-}" ] && ! embedder_repo_cached "$EMBED_HOME/$EMBED_MODEL_DIR"; } && return 0
    # Her own tools folder (recorded after a "Y" move or a fresh install) is not "outside" (WSL v3.4.0 test: the
    # question came back on every later update).
    case "$OLD_TOOLS_DIR/" in "$RUNTIME_ROOT/"*) return 1 ;; esac
    for part in node git git-lfs ffmpeg speech basics libs; do
        [ -e "$OLD_TOOLS_DIR/$part" ] && return 0
    done
    return 1
}

# Sets KEEP_OUTSIDE=1 when the user keeps her tools where they are (Y is the first default; an in-app update cannot
# ask and keeps the last answer, none = N).
ask_move_tools_in() {
    local saved default answer
    saved="$(runtime_value migrate_tools)"
    if [ "${FROM_LAUNCHER:-0}" = 1 ]; then
        if [ "$saved" = yes ]; then answer=Y; else answer=N; fi
        log "  Her tools outside her folder: using your last answer ($answer)."
    else
        if [ "$saved" = no ]; then default=N; else default=Y; fi
        log ""
        log "  Amadeus found her tools from an earlier version outside her folder."
        log "  Y = move them into the Amadeus folder and remove the old programs Amadeus put on this computer."
        log "  N = leave everything where it is (nothing is moved or removed); she is updated in place."
        read_answer "Move her tools into the Amadeus folder? (Y/N, Enter = $default)" Y N ""
        answer="${ANSWER:-$default}"
    fi
    mkdir -p "$PROJ/.runtime" && if [ "$answer" = Y ]; then printf yes; else printf no; fi >"$PROJ/.runtime/migrate_tools.txt" ||
        log "  (could not save the answer)"
    if [ "$answer" = Y ]; then REMOVE_AGREED=1; else plan_keep_outside; fi
}

# A fresh install that finds an earlier, deleted Amadeus's leftovers asks before removing them (MH 2026-12-01).
# Enter = Y; no answer (closed input, an update from the app) = N: everything stays.
ask_remove_old_leftovers() {
    local a i
    if [ "${FROM_LAUNCHER:-0}" = 1 ]; then
        log "  Old Amadeus tools from an earlier install were found in your user folder; they stay (nobody could be asked)."
        return 1
    fi
    log ""
    for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
        a=""
        if ! read -r -p "Old Amadeus tools from an earlier install were found in your user folder. Remove them? (Y/N, Enter = Y): " a && [ -z "$a" ]; then
            log "  (no answer: the old tools stay)"
            return 1
        fi
        a="$(printf '%s' "$a" | tr -d '[:space:]' | tr '[:lower:]' '[:upper:]')"
        case "$a" in
            ""|Y) log "  (answer: Y)"; return 0 ;;
            N) log "  (answer: N - the old tools stay)"; return 1 ;;
        esac
        log "  Please type one of: Y, N"
    done
    return 1
}

# "N": every old part that works is used where it is; nothing is moved.
plan_keep_outside() {
    local prefix root
    KEEP_OUTSIDE=1
    PREFER_PRIVATE_MAC_TOOLS=0
    OLD_APP_PREFIX=""
    OLD_CM_PREFIX=""
    OLD_VOICE_PREFIX=""
    OLD_EMBED_REPO=""
    if prefix="$(outside_env app "amadeus$ENV_SUFFIX")"; then APP_PREFIX="$prefix"; fi
    if prefix="$(outside_env cm "amadeus-cm$ENV_SUFFIX")"; then CM_PREFIX="$prefix"; fi
    if prefix="$(outside_env voice $(voice_env_names))"; then VOICE_PREFIX="$prefix"; fi
    for root in "${APP_PREFIX%/envs/*}" "${LEGACY_RECORDED_CONDA:-}"; do
        case "$root/" in "$RUNTIME_ROOT/"*|/) continue ;; esac
        if [ -n "$root" ] && [ -x "$root/bin/conda" ] && "$root/bin/conda" --version >/dev/null 2>&1; then
            CONDA="$root/bin/conda"
            CONDA_HOME="$root"
            break
        fi
    done
    if [ -d "$OLD_TOOLS_DIR" ] && [ "$OLD_TOOLS_DIR" != "$TOOLS_DIR" ]; then KEPT_TOOLS_DIR="$OLD_TOOLS_DIR"; fi
    if [ -n "${LEGACY_EMBED_REPO:-}" ]; then EMBED_HOME="${LEGACY_EMBED_REPO%/"$EMBED_MODEL_DIR"}"; fi
    log "  Keeping her tools where they are (app: $APP_PREFIX)."
}

migrate_previous_install() {
    [ "${existing_install:-0}" = 1 ] || [ "${resume_legacy_install:-0}" = 1 ]
}

stage_conda_evidence_helper() {
    CONDA_EVIDENCE_HELPER=""
    LEGACY_MOVE_DATES_READY=0
    resume_legacy_install=0
    local legacy="$HOME/.amadeus-tools" own="$INSTALL_DIR/runtime/tools"
    local PATH="$own/git/bin:$own/bin:$legacy/git/bin:$legacy/basics/bin:$PATH"
    local helper="$TMP/conda-evidence.py"
    if [ "${existing_install:-0}" = 1 ]; then
        # The old checkout may predate the verifier. Use the checked update target for planning.
        if [ -n "${update_revision:-}" ] &&
            git -C "$PROJ" show "$update_revision:scripts/installer_cleanup.py" >"$helper" 2>>"$INSTALL_LOG"; then
            CONDA_EVIDENCE_HELPER="$helper"
        fi
        return 0
    fi
    local archive url
    for archive in "$INSTALL_DIR"/install_*_legacy.mtime.*; do
        [ -f "$archive" ] && [ ! -L "$archive" ] && break
    done
    [ -f "$archive" ] && [ ! -L "$archive" ] || return 0

    # A run stopped before cloning has no checkout to read. Ask the same
    # helper used for cleanup, from the source of the project being installed.
    if [ -n "${SOURCE_DIR:-}" ]; then
        git -C "$SOURCE_DIR" show "refs/heads/$BRANCH:scripts/installer_cleanup.py" >"$helper" 2>>"$INSTALL_LOG" || return 0
    else
        url="https://raw.githubusercontent.com/cmh95209/Amadeus-L/$BRANCH/scripts/installer_cleanup.py"
        if command -v curl >/dev/null 2>&1; then
            curl -fsSL --max-time 30 -o "$helper" "$url" 2>>"$INSTALL_LOG" || return 0
        elif command -v wget >/dev/null 2>&1; then
            wget -q -T 30 -O "$helper" "$url" 2>>"$INSTALL_LOG" || return 0
        else
            return 0
        fi
    fi
    CONDA_EVIDENCE_HELPER="$helper"
    if move_python has-legacy-log "$INSTALL_DIR" 2>>"$INSTALL_LOG"; then
        resume_legacy_install=1
    else
        CONDA_EVIDENCE_HELPER=""
    fi
}

# A chosen runtime location must not lead back to an old folder that the
# user may later remove. The install root itself is already resolved.
check_owned_path() {
    local path="$1"
    while [[ "$path" = "$RUNTIME_ROOT" || "$path" = "$RUNTIME_ROOT/"* ]]; do
        [ ! -L "$path" ] || die "The runtime path $path is a link to another folder." \
            "Choose an install folder with its own runtime folders."
        path="$(dirname "$path")"
    done
}

# A pending marker survives a killed installer and is archived before the next log rotates.
INSTALL_HISTORY_LIMIT=10
INSTALL_HISTORY_ITEMS=8
INSTALL_HISTORY_PATTERN='^install_log_[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}\.txt$'

archive_legacy_install_log() {
    local source="$1" archive name
    [ ! -f "$INSTALL_LOG" ] && [ -f "$source" ] && [ ! -L "$source" ] || return 0
    name="${source##*/}"
    archive="$(mktemp "$INSTALL_DIR/${name%.log}_legacy.mtime.XXXXXX")" || return 1
    if ! cp -p "$source" "$archive"; then
        rm -f "$archive"
        return 1
    fi
}

install_history_directory() {
    if [ -d "$PROJ/.git" ] && [ ! -L "$PROJ" ] && [ ! -L "$PROJ/logs" ]; then
        printf '%s' "$PROJ/logs/install-history"
    else
        printf '%s' "$INSTALL_DIR/downloads/.install-history"
    fi
}

finish_install_history() {
    local status="$1" marker="$INSTALL_DIR/downloads/.install-run" directory staged
    local stamp version kind result summary line old destination i
    local -a archives=()
    [ -f "$marker" ] && [ ! -L "$marker" ] && [ -f "$INSTALL_LOG" ] && [ ! -L "$INSTALL_LOG" ] || return 0
    { IFS= read -r stamp && IFS= read -r version && IFS= read -r kind; } <"$marker" || return 1
    [[ "$stamp" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}$ ]] || return 1
    directory="$(install_history_directory)"
    destination="$directory/install-history.txt"
    staged="$INSTALL_DIR/downloads/.install-history"
    [ ! -L "$directory" ] && [ ! -L "$destination" ] && mkdir -p "$directory" || return 1
    if [ "$directory" != "$staged" ] && [ -d "$staged" ] && [ ! -L "$staged" ]; then
        for old in "$staged"/install_log_????-??-??_??????.txt; do
            [[ "${old##*/}" =~ $INSTALL_HISTORY_PATTERN ]] && [ -f "$old" ] && [ ! -L "$old" ] || continue
            [ ! -L "$directory/${old##*/}" ] && cp -p "$old" "$directory/${old##*/}" && rm "$old" || return 1
        done
        if [ -f "$staged/install-history.txt" ] && [ ! -L "$staged/install-history.txt" ]; then
            while IFS= read -r old; do
                grep -Fqx -- "$old" "$destination" 2>/dev/null ||
                    printf '%s\n' "$old" >>"$destination" || return 1
            done <"$staged/install-history.txt"
            rm "$staged/install-history.txt" || return 1
        fi
        rmdir "$staged" 2>/dev/null || true
    fi
    [ ! -L "$directory/install_log_$stamp.txt" ] && cp -p "$INSTALL_LOG" "$directory/install_log_$stamp.txt" || return 1
    result=failed
    case "$status" in 0) result=success ;; interrupted) result=interrupted ;; esac
    summary="$(awk -v max="$INSTALL_HISTORY_ITEMS" '
        match($0, /(Removed:|Left to remove:|Kept:) /) {
            item = substr($0, RSTART)
            sub(/ [(].*$/, "", item)
            if (!seen[item]++) {
                if (count < max) {
                    printf "%s%s", (count ? ", " : ""), item
                    count++
                } else {
                    extra++
                }
            }
        }
        END { if (extra) printf ", and %d more (see the log)", extra }' "$INSTALL_LOG")"
    line="${stamp:0:10} ${stamp:11:2}:${stamp:13:2}:${stamp:15:2} | $version | $kind |"
    grep -Fq -- "$line" "$destination" 2>/dev/null ||
        printf '%s %s | %s\n' "$line" "$result" "${summary:-no outside cleanup reported}" >>"$destination" || return 1
    for old in "$directory"/install_log_????-??-??_??????.txt; do
        [[ "${old##*/}" =~ $INSTALL_HISTORY_PATTERN ]] && [ -f "$old" ] && [ ! -L "$old" ] || continue
        archives+=("$old")
    done
    for ((i=0; i<${#archives[@]}-INSTALL_HISTORY_LIMIT; i++)); do
        rm "${archives[i]}" || return 1
    done
    if [ "$directory" != "$staged" ]; then
        [ ! -L "$PROJ/logs/install_log.txt" ] && cp -p "$INSTALL_LOG" "$PROJ/logs/install_log.txt" || return 1
    fi
    rm "$marker"
}

write_install_history_marker() {
    local marker="$1" stage
    shift
    [ ! -L "$marker" ] || return 1
    stage="$(mktemp "$marker.XXXXXX")" || return 1
    if ! { printf '%s\n' "$@" >"$stage" && mv -f "$stage" "$marker"; }; then
        rm -f "$stage"
        return 1
    fi
}

start_install_history() {
    local marker="$INSTALL_DIR/downloads/.install-run" kind=fresh stamp epoch directory staged key
    if [ -f "$marker" ]; then finish_install_history interrupted || return 1; fi
    [ ! -L "$marker" ] || return 1
    [ ! -e "$PROJ/.git" ] && [ ! -f "$PROJ/backend/main.py" ] || kind=update
    epoch="$(date +%s)"
    directory="$(install_history_directory)"
    staged="$INSTALL_DIR/downloads/.install-history"
    [ ! -L "$directory" ] && [ ! -L "$staged" ] &&
        [ ! -L "$directory/install-history.txt" ] && [ ! -L "$staged/install-history.txt" ] || return 1
    while :; do
        if [ "$INSTALL_OS" = Darwin ]; then stamp="$(date -r "$epoch" '+%Y-%m-%d_%H%M%S')" || return 1
        else stamp="$(date -d "@$epoch" '+%Y-%m-%d_%H%M%S')" || return 1; fi
        # The index still reserves timestamps after an archive has been trimmed.
        key="${stamp:0:10} ${stamp:11:2}:${stamp:13:2}:${stamp:15:2}"
        [ -e "$directory/install_log_$stamp.txt" ] || [ -e "$staged/install_log_$stamp.txt" ] ||
            grep -q "^$key |" "$directory/install-history.txt" "$staged/install-history.txt" 2>/dev/null || break
        epoch=$((epoch + 1))
    done
    [ ! -L "$INSTALL_LOG" ] && : >"$INSTALL_LOG" || return 1
    write_install_history_marker "$marker" "$stamp" "$INSTALLER_VERSION" "$kind" || return 1
    INSTALL_HISTORY_STARTED=1
}

mark_repair_history() {
    local marker="$INSTALL_DIR/downloads/.install-run" stamp version
    [ -f "$marker" ] || return 0
    { IFS= read -r stamp && IFS= read -r version; } <"$marker" || return 1
    write_install_history_marker "$marker" "$stamp" "$version" repair
}

recover_install_update() {
    local journal="$INSTALL_DIR/runtime/.update-transaction" output
    [ -e "$journal" ] || return 0
    [ ! -L "$journal" ] && [ -f "$INSTALL_DIR/runtime/.update-recovery.py" ] &&
        [ ! -L "$INSTALL_DIR/runtime/.update-recovery.py" ] || return 1
    output="$(move_python update-state recover "$INSTALL_DIR" "$@" 2>&1)" || {
        printf '%s\n' "$output" >&2
        return 1
    }
    if [ -n "$output" ]; then log "$output"; fi
}

begin_install_update() {
    [ -d "$PROJ/.git" ] || return 0
    local runtime="$INSTALL_DIR/runtime" previous legacy="$HOME/.amadeus-tools" executable output
    previous="$(runtime_value tools_dir)"
    case "$previous" in "$legacy"|/*/runtime/tools) ;; *) previous="$legacy" ;; esac
    local own="$runtime/tools"
    local PATH="$own/git/bin:$own/bin:$own/git-lfs/bin:$own/git-lfs:$own:$previous/git/bin:$previous/bin:$previous/git-lfs/bin:$previous/git-lfs:$previous:$legacy/git/bin:$legacy/bin:$legacy/git-lfs/bin:$legacy/git-lfs:$legacy:$PATH"
    executable="$(type -P git)" || return 1
    if [ "$("$executable" -C "$PROJ" rev-parse --verify 'HEAD^{commit}')" = "$update_revision" ]; then
        mark_repair_history || return 1
    fi
    [ ! -L "$runtime" ] && mkdir -p "$runtime" || return 1
    [ ! -L "$runtime/.update-recovery.py" ] || return 1
    if [ -z "${project_update_repair:-}" ]; then
        "$executable" -C "$PROJ" show "$update_revision:scripts/installer_state.py" >"$INSTALL_SCRATCH/update-recovery.py" ||
            return 1
    fi
    "$executable" -C "$PROJ" show "$update_revision:scripts/runtime_repair.py" >"$INSTALL_SCRATCH/runtime-repair.py" ||
        return 1
    mv -f "$INSTALL_SCRATCH/update-recovery.py" "$runtime/.update-recovery.py" || return 1
    RUNTIME_REPAIR_HELPER="$INSTALL_SCRATCH/runtime-repair.py"
    UPDATE_TRANSACTION=1
    output="$(move_python update-state begin "$INSTALL_DIR" "$$" "$executable" "$update_revision" ${project_update_repair:+repair} 2>&1)" || {
        [ -z "$output" ] || log "$output"
        return 1
    }
    [ -z "$output" ] || log "$output"
    if [ -n "${project_update_repair:-}" ]; then
        check_project_update || project_update_failed "$project_update_reason"
    fi
}

finish_install_update() {
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ]; then
        if ! cleanup_startup_check >"$INSTALL_SCRATCH/startup-check.txt" 2>&1; then
            cat "$INSTALL_SCRATCH/startup-check.txt" >>"$INSTALL_LOG"
            # The rollback puts the old log back: show the reason on screen too.
            grep '^Startup check failed:' "$INSTALL_SCRATCH/startup-check.txt" | tail -n 3 | tee_to
            die "The updated runtime did not pass its startup check."
        fi
        cat "$INSTALL_SCRATCH/startup-check.txt" >>"$INSTALL_LOG"
        move_python update-state commit "$INSTALL_DIR" >>"$INSTALL_LOG" 2>&1 ||
            die "Could not commit the verified update."
        UPDATE_TRANSACTION=0
    fi
}

stage_part_replacement() {
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ]; then
        move_python update-state stage "$INSTALL_DIR" "$1" || return 1
        printf '%s.amadeus-update-new' "$1"
    else
        printf '%s' "$1"
    fi
}

finish_part_replacement() {
    [ "$1" != "$2" ] || return 0
    if [ "${3:-}" = rebase ]; then move_python rebase "$1" "$2" || return 1; fi
    move_python update-state swap "$INSTALL_DIR" "$2"
}

cleanup_install_scratch() {
    local status=$?
    if [ -n "${BG_DOWNLOAD_PID:-}" ]; then
        if bg_alive "$BG_DOWNLOAD_PID"; then
            kill "$BG_DOWNLOAD_PID" 2>/dev/null || true
            wait "$BG_DOWNLOAD_PID" 2>/dev/null || true
        fi
        rm -f "$(bg_pid_file model)"
    fi
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ]; then
        if [ "$status" = 0 ]; then status=1; fi
        recover_install_update "$$" || log "  Update recovery will resume before the next start."
    else
        if [ -n "${MOVE_JOURNAL:-}" ]; then
            recover_move || log "  An interrupted move will be recovered on the next installer run."
        fi
        restore_runtime
        recover_memory_rebuild
    fi
    if [ "${INSTALL_HISTORY_STARTED:-0}" = 1 ]; then
        case "$status" in 129|130|143) status=interrupted ;; esac
        finish_install_history "$status" || log "  Could not archive this install log."
    fi
    [ -z "${RUNTIME_STAGE:-}" ] || rm -rf "$RUNTIME_STAGE"
    if [ -n "${INSTALL_SCRATCH:-}" ] && [ ! -L "$INSTALL_SCRATCH" ] && \
            [ -f "$INSTALL_SCRATCH/.amadeus-installer" ] && [ ! -L "$INSTALL_SCRATCH/.amadeus-installer" ]; then
        rm -rf "$INSTALL_SCRATCH"
    fi
    rm -f "$INSTALL_LOCK/pid.$$"
    rmdir "$INSTALL_LOCK"
}

begin_install_scratch() {
    local downloads="$INSTALL_DIR/downloads"
    INSTALL_LOCK="$downloads/.installer-lock"
    if [ -L "$downloads" ]; then
        die "The installer's downloads folder is a link to another folder." "Choose an install folder with its own downloads folder."
    fi
    mkdir -p "$downloads" || die "Could not create the installer's downloads folder."
    if ! claim_install_lock; then
        die "The installer's scratch folder is locked or cannot be created." \
            "Close any other installer for this folder before trying again."
    fi
    trap cleanup_install_scratch EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    trap 'exit 129' HUP
    INSTALL_SCRATCH="$(mktemp -d "$downloads/.amadeus-scratch.XXXXXX")" || \
        die "Could not create the installer's scratch folder."
    : >"$INSTALL_SCRATCH/.amadeus-installer" || die "Could not mark the installer's scratch folder."
    INSTALL_CACHE="$INSTALL_SCRATCH/cache"
    ORIGINAL_INSTALL_TEMP="$(cd "${TMPDIR:-/tmp}" 2>/dev/null && pwd -P)" || ORIGINAL_INSTALL_TEMP=""
    ORIGINAL_DEFAULTS_TEMP="$(cd "${TMP:-/tmp}" 2>/dev/null && pwd -P)" || ORIGINAL_DEFAULTS_TEMP=""
    TMP="$INSTALL_SCRATCH/temp"
    mkdir "$TMP" "$INSTALL_CACHE" || die "Could not create the installer's scratch folders."
    export CONDA_PKGS_DIRS="$INSTALL_CACHE/conda"
    export TMP TMPDIR="$TMP" TEMP="$TMP" PIP_CACHE_DIR="$INSTALL_CACHE/pip" UV_CACHE_DIR="$INSTALL_CACHE/uv"
    export npm_config_cache="$INSTALL_CACHE/npm" HOMEBREW_CACHE="$INSTALL_CACHE/homebrew" HOMEBREW_TEMP="$TMP"
    export HOMEBREW_NO_INSTALL_CLEANUP=1 HF_XET_CACHE="$INSTALL_CACHE/hf-xet"
}

claim_install_lock() {
    local owner pid modified now
    [ ! -L "$INSTALL_LOCK" ] || return 1
    if ! mkdir "$INSTALL_LOCK" 2>/dev/null; then
        [ -d "$INSTALL_LOCK" ] || return 1
        set -- "$INSTALL_LOCK"/pid.*
        [ "$#" = 1 ] || return 1
        owner="$1"
        if [ -e "$owner" ]; then
            [ -f "$owner" ] && [ ! -L "$owner" ] || return 1
            pid="${owner##*.}"
            case "$pid" in ''|0|*[!0-9]*) return 1 ;; esac
            if kill -0 "$pid" 2>/dev/null; then return 1; fi
        fi
        if [ "$INSTALL_OS" = Darwin ]; then modified="$(stat -f %m "$INSTALL_LOCK")"
        else modified="$(stat -c %Y "$INSTALL_LOCK")"; fi
        case "$modified" in ''|*[!0-9]*) return 1 ;; esac
        now="$(date +%s)"
        [ "$(( now - modified ))" -ge "$INSTALL_LOCK_GRACE_SECONDS" ] || return 1
        if [ -f "$owner" ]; then rm "$owner" 2>/dev/null || return 1; fi
        rmdir "$INSTALL_LOCK" 2>/dev/null && mkdir "$INSTALL_LOCK" 2>/dev/null || return 1
    fi
    owner="$INSTALL_LOCK/pid.$$"
    (set -C; : >"$owner") || return 1
    set -- "$INSTALL_LOCK"/pid.*
    if [ "$#" = 1 ] && [ "$1" = "$owner" ]; then return 0; fi
    rm -f "$owner"
    return 1
}

# Register a filesystem once, even when both paths are on it.
space_add() {
    local path="$1" gb="$2" label="$3" dir="$1" id free i
    while [ ! -d "$dir" ]; do dir="$(dirname "$dir")"; done
    if [ "$INSTALL_OS" = Darwin ]; then id="$(stat -f %d "$dir")"
    else id="$(stat -c %d "$dir")"; fi
    [ -n "$id" ] || die "Could not check free disk space in $path." "Check that the folder is accessible."
    for ((i=0; i<${#SPACE_IDS[@]}; i++)); do
        if [ "${SPACE_IDS[i]}" = "$id" ]; then
            SPACE_NEEDED[i]="$(LC_ALL=C awk -v a="${SPACE_NEEDED[i]}" -v b="$gb" 'BEGIN { print a+b }')"
            return
        fi
    done
    free="$(df -Pk "$dir" | awk 'NR == 2 { print $4 }')"
    case "$free" in ''|*[!0-9]*) die "Could not check free disk space in $path." "Check that the disk is mounted." ;; esac
    SPACE_IDS+=("$id")
    SPACE_LABELS+=("$label")
    SPACE_FREE+=("$free")
    SPACE_NEEDED+=("$gb")
}

# Bash 3.2 treats an empty array as unset under set -u. The first entry
# is seeded from the install filesystem before checking the home folder.
check_install_space() {
    local i role source target folder memory_gb="$SPACE_MEMORY_VENV"
    local have need short=0 voice_gb="$SPACE_VOICE_CPU" torch_peak="$SPACE_TORCH_CPU_PEAK"
    local app_files_gb missing voice_models llama_marker="${CHOICE_BUILD:-$CH_BUILD}"
    SPACE_IDS=("") SPACE_LABELS=("") SPACE_FREE=(0) SPACE_NEEDED=(0)
    space_add "$INSTALL_DIR" 0 "$INSTALL_DIR"
    if [ "$VOICE_BUILD" = cuda ]; then
        voice_gb="$SPACE_VOICE_CUDA"
        torch_peak="$SPACE_TORCH_CUDA_PEAK"
    fi
    app_files_gb="$(LC_ALL=C awk -v all="$SPACE_APP" -v py="$SPACE_APP_PYTHON" 'BEGIN { print all-2*py }')"
    [ -d "$PROJ/.git" ] && [ -d "$PROJ/GPT-SoVITS/.git" ] || \
        space_add "$INSTALL_DIR" "$app_files_gb" "$INSTALL_DIR"
    for role in app cm voice; do
        case "$role" in
            app) source="$OLD_APP_PREFIX"; target="$APP_PREFIX" ;;
            cm) source="$OLD_CM_PREFIX"; target="$CM_PREFIX" ;;
            voice) source="$OLD_VOICE_PREFIX"; target="$VOICE_PREFIX" ;;
        esac
        if [ -n "$source" ] && [ -x "$source/bin/python" ]; then
            check_move_space "$source" "$target"
        elif [ "$role" = voice ]; then
            space_add "$target" "$voice_gb" "$target"
            space_add "$INSTALL_DIR" "$torch_peak" "$INSTALL_DIR"
        else
            space_add "$target" "$SPACE_APP_PYTHON" "$target"
        fi
    done
    [ -d "$PROJ/frontend/node_modules" ] || space_add "$INSTALL_DIR" "$SPACE_NODE_MODULES" "$INSTALL_DIR"
    if [ ! -f "$CM_PREFIX-venv/.venv_installed" ] && [ ! -f "$CM_DIR/.venv_installed" ]; then
        space_add "$INSTALL_DIR" "$memory_gb" "$INSTALL_DIR"
    fi
    if [ -n "$OLD_EMBED_REPO" ]; then
        check_move_space "$OLD_EMBED_REPO" "$EMBED_HOME/$EMBED_MODEL_DIR" copy "$SPACE_EMBEDDER"
    else
        space_add "$EMBED_HOME" "$SPACE_EMBEDDER" "$EMBED_HOME"
    fi
    if [ -z "$CONDA" ]; then
        space_add "$OWN_CONDA_HOME" "$SPACE_CONDA" "$OWN_CONDA_HOME"
    fi
    local tool_from
    for folder in node git git-lfs ffmpeg speech basics libs; do
        tool_from="$(tool_source "$folder")"
        check_move_space "$tool_from" "$TOOLS_DIR/$folder" "$(tool_move_mode "$tool_from")"
    done
    check_tools_space

    voice_models="$(voice_models_space)"
    space_add "$INSTALL_DIR" "$voice_models" "$INSTALL_DIR"
    if [ "$SKIP_LLM_DOWNLOAD" != 1 ]; then
        if [ -n "$llama_marker" ] && [ ! -x "$(cat "$(llama_complete_file "$llama_marker")" 2>/dev/null)" ]; then
            space_add "$INSTALL_DIR" "$SPACE_LLAMA" "$INSTALL_DIR"
        fi
        if [ "$CHOICE_MODE" = builtin ]; then
            missing=$(( $(bytes_missing "$MODELS_DIR/$(model_field "$CHOICE_MODEL" 5)" "$(model_field "$CHOICE_MODEL" 6)") + \
                        $(bytes_missing "$MODELS_DIR/$(model_field "$CHOICE_MODEL" 9)" "$(model_field "$CHOICE_MODEL" 10)") ))
            space_add "$INSTALL_DIR" "$(gb_from_bytes "$missing")" "$INSTALL_DIR"
        fi
    fi
    log "  Free disk space needed for this install"
    for ((i=1; i<${#SPACE_IDS[@]}; i++)); do
        need="$(LC_ALL=C awk -v n="${SPACE_NEEDED[i]}" -v margin="$SPACE_MARGIN" 'BEGIN { print n*margin }')"
        have="$(gb_from_bytes "$(( SPACE_FREE[i] * BYTES_PER_KIB ))")"
        log "$(LC_ALL=C awk -v n="$need" -v f="$have" -v where="${SPACE_LABELS[i]}" \
            'BEGIN { printf "    Needs %.2f GB in %s (free %.2f GB)", n, where, f }')"
        if LC_ALL=C awk -v n="$need" -v f="$have" 'BEGIN { exit !(n > f) }'; then short=1; fi
    done
    [ "$short" = 0 ] || die "There is not enough free disk space to install Amadeus." \
        "Free up space on the disk shown above, or choose an install folder on a disk with more space. Downloads have not started."
}

gb_from_bytes() {
    LC_ALL=C awk -v bytes="$1" -v gb="$BYTES_PER_GB" 'BEGIN { printf "%.10f", bytes/gb }'
}

bytes_missing() {
    local dest="$1" size="$2" have
    [ "$(file_size "$dest")" != "$size" ] || { printf '0'; return; }
    have="$(file_size "$dest.part")"
    if [ "$have" -gt "$size" ]; then have=0; fi
    printf '%s' "$(( size - have ))"
}

voice_models_space() {
    local root="$PROJ/GPT-SoVITS" rel bytes sha total="$LID_BYTES" missing
    missing="$(bytes_missing "$root/$LID_DEST_REL/lid.176.bin" "$LID_BYTES")"
    while read -r rel bytes sha; do
        [ -n "$rel" ] || continue
        total=$(( total + bytes ))
        missing=$(( missing + $(bytes_missing "$root/GPT_SoVITS/pretrained_models/$rel" "$bytes") ))
    done <<< "$VOICE_FILES"
    LC_ALL=C awk -v missing="$missing" -v total="$total" -v gb="$SPACE_VOICE_MODELS" 'BEGIN { print gb*missing/total }'
}

cache_kib() {
    [ -d "$1" ] && [ ! -L "$1" ] || { printf '0'; return; }
    du -sk "$1" 2>/dev/null | awk '{print $1} END {if (!NR) print 0}'
}

show_saved_cache() {
    local label="$1" path="$2" size
    case "$path" in /*) ;; *) return 0 ;; esac
    case "$path/" in "${RUNTIME_ROOT%/runtime}/"*) return 0 ;; esac
    [ -d "$path" ] || return 0
    size="$(cache_kib "$path")"
    log "  $label: $(LC_ALL=C awk -v n="$size" -v k="$BYTES_PER_KIB" -v g="$BYTES_PER_GB" \
        'BEGIN {printf "%.2f GB", n*k/g}') at $path"
}

show_remaining_model_cache() {
    if [ "${LEGACY_EMBED_REPO:-}" != "$HOME_ROOT/.cache/huggingface/$EMBED_MODEL_DIR" ]; then
        show_saved_cache "Older copy of her memory model" "${LEGACY_EMBED_REPO:-}"
    fi
}

show_install_storage() {
    local python="${app_py:-}"
    if [ ! -x "$python" ]; then python="$CONDA_HOME/bin/python"; fi
    if [ ! -x "$python" ]; then return 0; fi
    "$python" -IS - "$INSTALL_DIR" "$BYTES_PER_KIB" "$BYTES_PER_GB" "${KEEP_OUTSIDE:-0}" \
        "$CONDA_HOME" "${KEPT_TOOLS_DIR:-}" "${APP_PREFIX:+${APP_PREFIX%/*}}" "${EMBED_HOME:-}" <<'PY_STORAGE' | tee_to
from pathlib import Path
import subprocess
import sys

install, kib, gb, keep, *external_paths = sys.argv[1:]
root = Path(install).resolve()

def size(path):
    try:
        result = subprocess.run(["du", "-sk", str(path)], capture_output=True, check=True)
        return int(result.stdout.split()[0]) * int(kib) / int(gb)
    except (OSError, subprocess.CalledProcessError, ValueError, IndexError):
        return None

inside = size(root)
if inside is None:
    sys.exit(0)

print(f"  Amadeus uses about {inside:.1f} GB in {install}.")
paths = {Path(path).resolve() for path in external_paths if path and Path(path).is_dir()}
outside = 0.0
places = []
for path in sorted(paths):
    if path == root or root in path.parents or any(parent in paths for parent in path.parents):
        continue
    amount = size(path)
    if amount is None:
        continue
    if path in root.parents:
        amount = max(0, amount - inside)
    if amount > 0:
        outside += amount
        places.append(f"{path} ({amount:.1f} GB)")
if places:
    print(f"  About {outside:.1f} GB is outside it: {', '.join(places)}.")
    if keep == "1":
        print(f"  Your tools stay in your user folder. To move them into Amadeus's folder and free {outside:.1f} GB, "
              "run the Amadeus installer again and answer Y.")
PY_STORAGE
}

check_tools_space() {
    local node_major rest speech
    speech="$(tool_source speech)/faster-whisper-small"
    local node_dir
    node_dir="$(tool_source node)"
    node_major="$(PATH="${node_dir:-$TOOLS_DIR/node}/bin:$PATH" node -p 'process.versions.node.split(".")[0]' 2>/dev/null)"
    if ! [ "${node_major:-0}" -ge "$NODE_MIN_MAJOR" ] 2>/dev/null ||
        { { [ "${PREFER_PRIVATE_MAC_TOOLS:-0}" = 1 ] || [ "$INSTALL_OS" = Linux ]; } && [ -z "$node_dir" ]; }; then
        space_add "$TOOLS_DIR" "$SPACE_TOOLS_NODE" "$TOOLS_DIR"
    fi
    if [ "$INSTALL_OS" = Darwin ] && [ ! -x "$TOOLS_DIR/git/bin/git" ]; then
        space_add "$TOOLS_DIR" "${SPACE_PRIVATE_GIT:-0.2}" "$TOOLS_DIR"
    fi
    if [ ! -s "$speech/.verified" ] || [ ! -s "$speech/model.bin" ] || [ ! -s "$speech/config.json" ] || \
            [ ! -s "$speech/tokenizer.json" ] || [ ! -s "$speech/vocabulary.txt" ]; then
        space_add "$TOOLS_DIR" "$SPACE_TOOLS_SPEECH" "$TOOLS_DIR"
    fi
    if ! tools_on_path "$TOOLS_DIR" && ! tools_on_path "$OLD_TOOLS_DIR"; then
        rest="$(LC_ALL=C awk -v all="$SPACE_TOOLS" -v node="$SPACE_TOOLS_NODE" -v speech="$SPACE_TOOLS_SPEECH" \
            'BEGIN { print all-node-speech }')"
        space_add "$TOOLS_DIR" "$rest" "$TOOLS_DIR"
    fi
}

tools_on_path() (
    export PATH="$1/bin:$1:$1/ffmpeg/bin:$PATH"
    usable_tool git >/dev/null && usable_tool curl >/dev/null && usable_tool git-lfs >/dev/null &&
        usable_tool ffmpeg >/dev/null && usable_tool ffprobe >/dev/null
)

# Isolate the helper from .pth files while repairing their paths.
move_python() {
    local py candidate helper profile="${HOME_ROOT:-$HOME}"
    for candidate in "$(type -P python3)" "$(type -P python)" "$(runtime_value app_python)" \
            "$INSTALL_DIR/runtime/envs/amadeus$(read_env_suffix)/bin/python" \
            "$INSTALL_DIR/runtime/miniconda3/bin/python" "$INSTALL_DIR/runtime/miniforge3/bin/python" \
            "$INSTALL_DIR/runtime/.update-transaction/moves"/*-previous/bin/python \
            "$profile/.conda/envs/amadeus$(read_env_suffix)/bin/python" "${APP_PREFIX:-}/bin/python" \
            "${OLD_APP_PREFIX:-}/bin/python" "${CONDA_HOME:-}/bin/python" \
            "${OWN_CONDA_HOME:-}/bin/python" "${MOVE_FROM:-}/bin/python" "${MOVE_TO:-}/bin/python" \
            "${LEGACY_RECORDED_CONDA:-}/bin/python" "$profile/miniforge3/bin/python" "$profile/miniconda3/bin/python"; do
        [ -n "$candidate" ] && [ -x "$candidate" ] && "$candidate" -IS -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null || continue
        py="$candidate"
        break
    done
    [ -n "${py:-}" ] || return 1
    case "$1" in
        check-update-state)
            shift
            "$py" -I -S -B "$INSTALL_SCRATCH/update-recovery.py" "$@"
            return ;;
        update-state)
            shift
            "$py" -I -S -B "$INSTALL_DIR/runtime/.update-recovery.py" "$@"
            return ;;
        restore|repair|rebase)
            helper="${RUNTIME_REPAIR_HELPER:-$PROJ/scripts/runtime_repair.py}"
            [ -f "$helper" ] && [ ! -L "$helper" ] || return 1
            if [ "$1" = restore ]; then
                "$py" -I -S -B "$helper" restore "$4"
            elif [ "$1" = rebase ]; then
                "$py" -I -S -B "$helper" rebase "$2" "$2" "$3" --unix
            elif [ -n "$6" ]; then
                "$py" -I -S -B "$helper" prefix "$3" "$2" "$3" "$4" "$6" --unix
            else
                "$py" -I -S -B "$helper" prefix "$3" "$2" "$3" "$4" --unix
            fi
            return ;;
        legacy-migration-paths|has-legacy-log)
            local action="$1"; shift
            "$py" -I -S -B "$CONDA_EVIDENCE_HELPER" "--$action" "$@"
            return ;;
    esac
    if [ "$1" = copy-embedder ]; then
        helper="$PROJ/scripts/installer_cleanup.py"
        [ -f "$helper" ] && [ ! -L "$helper" ] && [ ! -L "$PROJ/scripts" ] && [ ! -L "$PROJ" ] || return 1
        "$py" -I -S -B "$helper" --copy-embedder "$2" "$3"
        return
    fi
    "$py" -IS - "$@" <<'PY_MOVE'
import os
from pathlib import Path
import stat
import sys

action, source, target, journal, role, cm_venv = sys.argv[1:]
source, target = map(Path, (source, target))


def inventory(path):
    result = {}
    paths = [path]
    if path.is_dir() and not path.is_symlink():
        for directory, dirs, files in os.walk(path):
            paths.extend(Path(directory) / name for name in dirs + files)
    for item in paths:
        info = item.lstat()
        value = os.readlink(item) if item.is_symlink() else info.st_size if item.is_file() else None
        result[str(item.relative_to(path))] = (stat.S_IFMT(info.st_mode), value)
    return result


if action == "size":
    print(sum(value for kind, value in inventory(source).values() if kind == stat.S_IFREG))
elif action == "link":
    # Create exactly this directory entry, even if another process claims its name.
    source.symlink_to(target, target_is_directory=True)
elif action == "verify":
    sys.exit(inventory(source) != inventory(target))

PY_MOVE
}

path_exists() { [ -e "$1" ] || [ -L "$1" ]; }

runtime_link_recorded() {
    local from to record="$RUNTIME_ROOT/env_links.txt"
    [ -f "$record" ] && [ ! -L "$record" ] || return 1
    while IFS= read -r from && IFS= read -r to; do
        if [ "$from" = "$1" ] && [ "$to" = "$2" ]; then return 0; fi
    done <"$record"
    return 1
}

recorded_runtime_link() {
    local target
    [ -L "$1" ] || return 1
    target="$(readlink "$1")" || return 1
    [ -z "${2:-}" ] || [ "$target" = "$2" ] || return 1
    runtime_link_recorded "$1" "$target"
}

should_link_move() {
    case "$1" in rename|transfer) ;; *) return 1 ;; esac
    case "$2/" in "${RUNTIME_ROOT%/runtime}/"*) return 1 ;; *) return 0 ;; esac
}

set_runtime_link() {
    local from="$1" to="$2" record="$RUNTIME_ROOT/env_links.txt" stage
    recorded_runtime_link "$from" "$to" && return 0
    path_exists "$from" && return 1
    check_owned_path "$record"
    if ! runtime_link_recorded "$from" "$to"; then
        stage="$(mktemp "$record.XXXXXX")" || return 1
        if ! { { [ ! -f "$record" ] || cat "$record"; } && printf '%s\n' "$from" "$to"; } >"$stage" ||
                ! mv -f "$stage" "$record"; then
            rm -f "$stage"
            return 1
        fi
    fi
    MOVE_TO="$to" move_python link "$from" "$to" "$MOVE_JOURNAL" "" ""
}

show_runtime_links() {
    local from to record="$RUNTIME_ROOT/env_links.txt"
    [ -f "$record" ] && [ ! -L "$record" ] || return 0
    while IFS= read -r from && IFS= read -r to; do
        if [ -e "$to" ] && [ -L "$from" ] && [ "$(readlink "$from")" = "$to" ]; then
            log "  Left a link at $from so other Amadeus copies and programs can still find these files."
        fi
    done <"$record"
}

device_id() {
    local path="$1"
    while [ ! -e "$path" ]; do path="$(dirname "$path")"; done
    if [ "$INSTALL_OS" = Darwin ]; then stat -f %d "$path"
    else stat -c %d "$path"; fi
}

# Before commit, recovery restores the original. After commit it leaves
# the compatibility link and finishes retiring any cross-filesystem copy.
recover_move() {
    local from to mode stage retired leave_link=0 retire_copy=0
    [ -d "$MOVE_JOURNAL" ] || return 0
    if [ ! -f "$MOVE_JOURNAL/plan" ]; then rm -rf "$MOVE_JOURNAL"; return; fi
    {
        IFS= read -r mode && IFS= read -r from && IFS= read -r to
    } <"$MOVE_JOURNAL/plan" || return 1
    case "$to" in "$RUNTIME_ROOT/"*) ;; *) return 1 ;; esac
    case "$from:$to" in *'/../'*|*'/./'*) return 1 ;; esac
    case "$from" in /*) ;; *) return 1 ;; esac
    check_owned_path "$to"
    stage="$to.amadeus-moving"
    retired="$from.amadeus-moved"
    if [ -f "$MOVE_JOURNAL/validated" ] && should_link_move "$mode" "$from"; then
        leave_link=1
        [ "$(cd "${from%/*}" && pwd -P)" = "${from%/*}" ] || return 1
        if [ -L "$from" ]; then recorded_runtime_link "$from" "$to" || return 1; fi
    fi
    if [ -f "$MOVE_JOURNAL/committed" ] &&
            { [ "$mode" != rename ] || [ -f "$MOVE_JOURNAL/validated" ] || path_exists "$from"; }; then
        path_exists "$to" || return 1
        if [ "${UPDATE_TRANSACTION:-0}" = 1 ]; then leave_link=0; fi
        if [ "$mode" = transfer ]; then
            if [ "${UPDATE_TRANSACTION:-0}" = 1 ] || [ ! -f "$MOVE_JOURNAL/validated" ]; then
                # Preserve a source from an older journal.
                leave_link=0
                if ! path_exists "$from" && path_exists "$retired"; then
                    mv "$retired" "$from" || return 1
                fi
            else
                if path_exists "$from" && ! { [ "$leave_link" = 1 ] && recorded_runtime_link "$from" "$to"; }; then
                    if path_exists "$retired"; then return 1; fi
                    if [ "$leave_link" = 1 ] && [ -f "$MOVE_JOURNAL/source-detached" ]; then return 1; fi
                    mv "$from" "$retired" || return 1
                fi
                retire_copy=1
                if [ "$leave_link" = 1 ]; then : >"$MOVE_JOURNAL/source-detached" || return 1; fi
            fi
        fi
        if [ "$leave_link" = 1 ] && ! set_runtime_link "$from" "$to"; then
            if ! path_exists "$from"; then
                rm -f "$MOVE_JOURNAL/committed" && recover_move || return 1
            fi
            return 1
        fi
        [ "$retire_copy" = 0 ] || rm -rf "$retired" || return 1
    else
        if [ "$leave_link" = 1 ] && [ "$mode" = transfer ] && path_exists "$retired"; then
            path_exists "$from" && return 1
            mv "$retired" "$from" || return 1
        fi
        if compgen -G "$MOVE_JOURNAL/undo/*.json" >/dev/null; then
            MOVE_FROM="$from" MOVE_TO="$to" move_python restore "$from" "$to" "$MOVE_JOURNAL" "" "" || return 1
        fi
        case "$mode" in
            rename) if ! path_exists "$from"; then mv "$to" "$from" || return 1; fi ;;
            transfer|copy) rm -rf "$to" "$stage" || return 1 ;;
            repair) ;;
            *) return 1 ;;
        esac
    fi
    # After removing the plan, recovery can discard any leftover journal files.
    rm "$MOVE_JOURNAL/plan" && rm -rf "$MOVE_JOURNAL"
}

begin_move() {
    mkdir -p "$(dirname "$3")" && mkdir "$MOVE_JOURNAL" || return 1
    printf '%s\n' "$@" >"$MOVE_JOURNAL/plan.new" && mv "$MOVE_JOURNAL/plan.new" "$MOVE_JOURNAL/plan"
}

commit_move() {
    : >"$MOVE_JOURNAL/validated" && : >"$MOVE_JOURNAL/committed" || die "Could not commit the runtime move."
    recover_move || die "Could not finish the runtime move." "See $MOVE_JOURNAL and $INSTALL_LOG."
}

move_part() {
    local role="$1" from="$2" to="$3" mode="${4:-move}" stage="$3.amadeus-moving"
    local from_device to_device venv=""
    [ -n "$from" ] && [ "$from" != "$to" ] || return 0
    if ! path_exists "$from"; then
        case "$role" in app|cm|voice) return 1 ;; *) return 0 ;; esac
    fi
    check_owned_path "$to"
    if path_exists "$to" || path_exists "$stage" || path_exists "$from.amadeus-moved"; then return 1; fi
    [ ! -L "$from" ] || return 1
    case "$role" in
        app|cm|voice)
            local owned
            case "$role" in
                app) owned="$OLD_APP_PREFIX" ;; cm) owned="$OLD_CM_PREFIX" ;; voice) owned="$OLD_VOICE_PREFIX" ;;
            esac
            [ "$from" = "$owned" ] && is_conda_env_dir "$from" && unshared_legacy_env "$from" || return 1
            case "${from##*/}:$role" in
                amadeus-cm:app|amadeus-cm-*:app) return 1 ;;
                amadeus:app|amadeus-*:app|amadeus-cm:cm|amadeus-cm-*:cm|GPTSoVITS:voice|GPTSoVITS-*:voice|GPTSoVits:voice|GPTSoVits-*:voice) ;;
                *) return 1 ;;
            esac ;;
    esac
    case "$from$to" in *$'\n'*) return 1 ;; esac
    if [ "$mode" = move ]; then
        from_device="$(device_id "$from")" && to_device="$(device_id "$(dirname "$to")")" || return 1
        if [ "$from_device" = "$to_device" ]; then mode=rename; else mode=transfer; fi
    fi
    if [ "$role" = cm ]; then
        case "${MEMORY_VENV:-}" in
            "$CM_PREFIX-venv"|"$CM_DIR/venv")
                if [ "$(memory_base_path "$MEMORY_VENV")" = "$from" ]; then venv="$MEMORY_VENV"; fi ;;
        esac
    fi
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ]; then
        # Move a private copy first so the old checkout can still use its original runtime.
        mode=copy
        move_python update-state move "$INSTALL_DIR" "$role" "$from" "$to" "$mode" ||
            die "Could not journal the update move of $role."
    fi
    begin_move "$mode" "$from" "$to" || die "Could not journal the move of $role."
    log "  Moving $role into $to..."
    if {
        if [ "$mode" = rename ]; then
            mv "$from" "$to"
        elif [ "$role" = embedder ]; then
            MOVE_FROM="$from" MOVE_TO="$stage" move_python copy-embedder "$from" "$stage" && mv "$stage" "$to"
        else
            cp -a "$from" "$stage" && MOVE_FROM="$from" MOVE_TO="$stage" \
                move_python verify "$from" "$stage" "$MOVE_JOURNAL" "" "" && mv "$stage" "$to"
        fi
    } && repair_moved_part "$role" "$from" "$to" "$venv" \
        && validate_part "$role" "$to" "$venv" >>"$INSTALL_LOG" 2>&1; then
        commit_move
        return 0
    fi
    recover_move || die "Could not restore $role after its move failed." "See $MOVE_JOURNAL and $INSTALL_LOG."
    # The copy was discarded and the original is untouched. An old toolbox that fails its checks (for example a
    # half-built one from a stopped install) is rebuilt by the caller; cleanup retires the old one later.
    log "  The move of $role failed its checks. Its original files were kept."
    return 1
}

is_conda_env_dir() {
    [ -f "$1/conda-meta/history" ] && ! path_exists "$1/bin/conda" &&
        ! path_exists "$1/condabin/conda" && ! path_exists "$1/envs"
}

repair_moved_part() {
    case "$1" in
        node|speech|libs|embedder) return 0 ;;
        *) MOVE_FROM="$2" MOVE_TO="$3" move_python repair "$2" "$3" "$MOVE_JOURNAL" "$1" "$4" ;;
    esac
}

check_move_space() {
    local from="$1" to="$2" mode="${3:-move}" minimum="${4:-0}" from_device to_device bytes gb
    [ -n "$from" ] && [ "$from" != "$to" ] && path_exists "$from" && ! path_exists "$to" || return 0
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ]; then mode=copy; fi
    from_device="$(device_id "$from")" && to_device="$(device_id "$(dirname "$to")")" || \
        die "Could not check the disks for $from and $to."
    [ "$mode" = copy ] || [ "$from_device" != "$to_device" ] || return 0
    bytes="$(MOVE_FROM="$from" move_python size "$from" "$to" "$MOVE_JOURNAL" "" "")" || \
        die "Could not measure the size of $from."
    gb="$(gb_from_bytes "$bytes")"
    space_add "$to" "$(LC_ALL=C awk -v gb="$gb" -v min="$minimum" 'BEGIN { print (gb > min ? gb : min) }')" "$to"
}

check_rebuild_space() {
    local target="$1" gb="$2" label="$3"
    SPACE_IDS=("") SPACE_LABELS=("") SPACE_FREE=(0) SPACE_NEEDED=(0)
    space_add "$target" "$gb" "$label"
    if LC_ALL=C awk -v free="${SPACE_FREE[1]}" -v gb="$gb" -v margin="$SPACE_MARGIN" \
            -v kib="$BYTES_PER_KIB" -v decimal="$BYTES_PER_GB" \
            'BEGIN { exit !(free*kib < gb*margin*decimal) }'; then
        die "There is not enough free space to rebuild $label." "The original files were kept. See $INSTALL_LOG."
    fi
}

tool_source() {
    local folder="$1" directory
    if path_exists "$TOOLS_DIR/$folder"; then printf '%s/%s' "$TOOLS_DIR" "$folder"; return; fi
    migrate_previous_install || return 0
    [ "${LEGACY_MOVE_DATES_READY:-1}" = 1 ] || return 0
    for directory in "$OLD_TOOLS_DIR" "$HOME_ROOT/.amadeus-tools"; do
        # Legacy links remain useful for startup, but are not migration sources.
        [ -d "$directory" ] && [ "$(cd "$directory" && pwd -P)" = "$directory" ] &&
            [ ! -L "$directory/$folder" ] && path_exists "$directory/$folder" || continue
        legacy_tool_is_protected "$directory/$folder" && continue
        printf '%s/%s' "$directory" "$folder"
        return
    done
}

tool_move_mode() {
    case "${1%/*}" in
        "$HOME_ROOT/.amadeus-tools") printf move ;;
        "$TOOLS_DIR"|"") printf move ;;
        *) printf copy ;;
    esac
}

move_certificate_probe='
import os, ssl, sys

def python_has_certificates(prefix):
    cafile = ssl.get_default_verify_paths().openssl_cafile
    return (cafile and os.path.isfile(cafile)) or os.path.isfile(os.path.join(prefix, "ssl", "cert.pem"))
'
move_prefix_probe="$move_certificate_probe"'
import pip
assert os.path.abspath(sys.prefix) == os.path.abspath(sys.argv[1])
assert python_has_certificates(sys.prefix)
'
app_imports='import api, ddgs, e2k, PIL, pypdf, docx'

app_smoke() {
    local probe="$app_imports"
    if [ "${2:-}" = move ]; then probe="$move_prefix_probe$probe"; fi
    (cd "$PROJ/backend" && "$1/bin/python" -B -c "$probe" "$1")
}

memory_smoke() {
    local venv="$1" base="${2:-}" probe='import numpy, torch, sentence_transformers'
    if [ -n "$base" ]; then
        probe="$move_certificate_probe"'
assert os.path.abspath(sys.base_prefix) == os.path.abspath(sys.argv[1])
assert python_has_certificates(sys.base_prefix)
'"$probe"
    fi
    "$venv/bin/python" -I -B -c "$probe" "$base"
}

voice_imports='import torch, torchaudio, torchvision, librosa, transformers, gradio, soundfile'

validate_voice() {
    local python="$1" prefix="${2:-}" probe="$voice_imports" expected=SMOKE_OK out
    if [ -n "$prefix" ]; then probe="$move_prefix_probe$probe"; fi
    if [ "$VOICE_BUILD" = cuda ]; then
        probe="$probe$gpu_probe"
        expected=GPU_OK
    else
        probe="$probe"$'\n''assert torch.version.cuda is None
if sys.platform == "darwin" and torch.backends.mps.is_available():
    assert float((torch.ones(8, device="mps") * 2).sum()) == 16.0
print("SMOKE_OK")'
        probe="import sys"$'\n'"$probe"
    fi
    out="$(PATH="${python%/*}:$PATH" "$python" -I -B -c "$probe" "$prefix" 2>&1)" || {
        printf '%s\n' "$out"
        return 1
    }
    printf '%s\n' "$out"
    grep -qx "$expected" <<< "$out"
}

find_libgomp() {
    local lib
    for lib in "$1/lib/"libgomp.so.1*; do
        if [ -f "$lib" ]; then printf '%s\n' "$lib"; return 0; fi
    done
    return 1
}

validate_part() {
    local role="$1" prefix="$2" venv="${3:-}" tool
    case "$role" in
        app) app_smoke "$prefix" move ;;
        cm) [ -n "$venv" ] && memory_smoke "$venv" "$prefix" ;;
        voice) validate_voice "$prefix/bin/python" "$prefix" ;;
        node) "$prefix/bin/node" --version && PATH="$prefix/bin:$PATH" "$prefix/bin/npm" --version ;;
        ffmpeg) "$prefix/bin/ffmpeg" -version && "$prefix/bin/ffprobe" -version ;;
        git-lfs)
            if [ -d "$prefix" ]; then
                if [ -x "$prefix/bin/git-lfs" ]; then "$prefix/bin/git-lfs" version
                else "$prefix/git-lfs" version; fi
            else "$prefix" version; fi ;;
        git)
            if [ -d "$prefix" ]; then "$prefix/bin/git" --version; else "$prefix" --version; fi ;;
        basics)
            [ -x "$prefix/bin/git" ] || [ -x "$prefix/bin/curl" ] || [ -x "$prefix/bin/git-lfs" ] || return 1
            for tool in git curl; do
                [ ! -x "$prefix/bin/$tool" ] || "$prefix/bin/$tool" --version || return 1
            done
            [ ! -x "$prefix/bin/git-lfs" ] || "$prefix/bin/git-lfs" version ;;
        libs) find_libgomp "$prefix" >/dev/null ;;
        conda) "$prefix/bin/conda" --version && "$prefix/bin/conda" info --base ;;
        embedder) embedder_cached "$EMBED_HOME" ;;
        speech) [ -s "$prefix/faster-whisper-small/.verified" ] ;;
    esac
}

remove_legacy_tools_from_path() {
    [ "$KEEP_OUTSIDE" != 1 ] || return 0
    local entry entries=("") kept=("")
    local IFS=:
    read -r -a entries <<< "$PATH"
    for entry in "${entries[@]}"; do
        case "$entry" in
            "$TOOLS_DIR"|"$TOOLS_DIR/"*) kept+=("$entry") ;;
            "$OLD_TOOLS_DIR"|"$OLD_TOOLS_DIR/"*|"$HOME_ROOT/.amadeus-tools"|"$HOME_ROOT/.amadeus-tools/"*) ;;
            *) kept+=("$entry") ;;
        esac
    done
    export PATH="${kept[*]:1}"
}

use_runtime_tools() {
    local kept=""
    if [ -n "$KEPT_TOOLS_DIR" ]; then
        kept="$KEPT_TOOLS_DIR/node/bin:$KEPT_TOOLS_DIR/bin:$KEPT_TOOLS_DIR/git/bin:$KEPT_TOOLS_DIR/git-lfs/bin:"
        kept="$kept$KEPT_TOOLS_DIR/git-lfs:$KEPT_TOOLS_DIR/ffmpeg/bin:$KEPT_TOOLS_DIR:"
    fi
    export PATH="$TOOLS_DIR/node/bin:$TOOLS_DIR/bin:$TOOLS_DIR/git/bin:$TOOLS_DIR/git-lfs/bin:$TOOLS_DIR/git-lfs:$TOOLS_DIR:$kept$PATH"
    hash -r
}

prepare_checkout_tools() {
    local part source bin
    CHECKOUT_BASICS=""
    CHECKOUT_GIT=""
    CHECKOUT_GIT_LFS=""
    remove_legacy_tools_from_path
    CHECKOUT_BASE_PATH="$PATH"
    for part in basics git git-lfs; do
        source="$(tool_source "$part")"
        [ -n "$source" ] && [ "$source" != "$TOOLS_DIR/$part" ] || continue
        if ! validate_part "$part" "$source" >>"$INSTALL_LOG" 2>&1; then
            log "  Left an incomplete legacy tool at $source."
            continue
        fi
        if [ -d "$source" ]; then
            bin="$source/bin"
            if [ "$part" = git-lfs ] && [ ! -x "$bin/git-lfs" ]; then bin="$source"; fi
        else
            bin="${source%/*}"
        fi
        export PATH="$bin:$PATH"
        case "$part" in
            basics) CHECKOUT_BASICS="$source" ;;
            git) CHECKOUT_GIT="$bin/git" ;;
            git-lfs) CHECKOUT_GIT_LFS="$bin/git-lfs" ;;
        esac
    done
    if [ -z "$CHECKOUT_GIT" ] && [ -n "$CHECKOUT_BASICS" ] && [ -x "$CHECKOUT_BASICS/bin/git" ]; then
        CHECKOUT_GIT="$CHECKOUT_BASICS/bin/git"
    fi
    if [ -z "$CHECKOUT_GIT_LFS" ] && [ -n "$CHECKOUT_BASICS" ] && [ -x "$CHECKOUT_BASICS/bin/git-lfs" ]; then
        CHECKOUT_GIT_LFS="$CHECKOUT_BASICS/bin/git-lfs"
    fi
    use_runtime_tools
}

move_tool_files() {
    local folder from mode
    if [ "$KEEP_OUTSIDE" = 1 ]; then use_runtime_tools; return 0; fi
    remove_legacy_tools_from_path
    for folder in node git git-lfs ffmpeg speech basics libs; do
        from="$(tool_source "$folder")"
        mode="$(tool_move_mode "$from")"
        move_part "$folder" "$from" "$TOOLS_DIR/$folder" "$mode" || true
    done
    local wrapped=()
    for folder in git curl git-lfs; do
        [ ! -x "$TOOLS_DIR/basics/bin/$folder" ] || wrapped+=("$folder")
    done
    if [ ${#wrapped[@]} -gt 0 ]; then write_tool_wrappers "$TOOLS_DIR/basics" "$TOOLS_DIR/bin" "${wrapped[@]}" || return 1; fi
    use_runtime_tools
}

# Her small tool launchers in runtime/tools/bin. During an update the folder is rebuilt beside the old one and
# swapped in through the update journal, so a rollback takes the new launchers away with the parts they point at
# (Linux tester v3.4.0: a rollback left runtime/tools/bin/git-lfs pointing at a basics folder that went back, and
# every re-run stopped at Step 2).
write_tool_wrappers() {
    local prefix="$1" bin="$2" stage tool
    shift 2
    stage="$bin"
    if [ "$bin" = "$TOOLS_DIR/bin" ]; then
        mkdir -p "$TOOLS_DIR" || return 1
        stage="$(stage_part_replacement "$bin")" || return 1
        if [ "$stage" != "$bin" ]; then
            mkdir "$stage" || return 1
            if [ -d "$bin" ]; then cp -pR "$bin/." "$stage/" || return 1; fi
        fi
    fi
    for tool in "$@"; do write_tool_wrapper "$prefix" "$stage" "$tool" || return 1; done
    finish_part_replacement "$stage" "$bin"
}

# A launcher in her tools folder whose target is gone can never work, but it still counts as "present" and hides
# the real tool (Linux tester v3.4.0: a rolled-back update left one for Git-LFS). Runs before anything uses git, so
# a re-run repairs such a PC by itself. Only exact launcher files this installer writes are removed.
drop_dead_tool_wrappers() {
    local bin file tool relative
    for bin in "$INSTALL_DIR/runtime/tools/bin" "$INSTALL_DIR/runtime/tools/ffmpeg/bin"; do
        [ -d "$bin" ] && [ ! -L "$bin" ] || continue
        for file in "$bin"/*; do
            [ -f "$file" ] && [ ! -L "$file" ] || continue
            tool="${file##*/}"
            for relative in ../basics ../conda; do
                [ "$(cat "$file" 2>/dev/null)" = "$(printf '#!/bin/sh
exec "$(dirname "$0")/%s/bin/%s" "$@"' "$relative" "$tool")" ] ||
                    continue
                [ ! -e "$bin/$relative/bin/$tool" ] || continue
                rm -f "$file" && log "  Removed a broken tool launcher: $file"
            done
        done
    done
    return 0
}

# Which copy of a tool she may use (Linux tester v3.4.0, MH 2026-12-04: an update must never fail because a tool came
# from the PC, whatever the answer to the move question). Her own copies (her tools folder, the kept one after "N",
# the old one during the checkout) always count. The PC's own copy counts only when it sits in a standard system
# folder and its real file is not in the home folder: an app started from the desktop menu sees no nvm, Volta,
# asdf, Linuxbrew or Conda folders, and a "Y" cleanup may remove an old Conda in the home folder. Anything else and
# she gets her own copy. The update's startup check accepts exactly these (cleanup_startup_check).
SYSTEM_TOOL_DIRS="/usr/local/bin /usr/bin /bin /usr/sbin /sbin"
case "$(uname -s)" in Darwin) SYSTEM_TOOL_DIRS="/opt/homebrew/bin $SYSTEM_TOOL_DIRS" ;; esac

# Follows links without dirname/basename: the startup check runs it with a narrowed PATH.
real_path() {
    local path="$1" folder count=0
    case "$path" in */*) ;; *) path="./$path" ;; esac
    while [ -L "$path" ] && [ "$count" -lt 40 ]; do
        folder="$(cd -P "${path%/*}/" 2>/dev/null && pwd)" || return 1
        path="$(PATH="$PATH:/usr/bin:/bin" readlink "$path")" || return 1
        case "$path" in /*) ;; *) path="$folder/$path" ;; esac
        count=$((count + 1))
    done
    [ ! -L "$path" ] || return 1
    folder="$(cd -P "${path%/*}/" 2>/dev/null && pwd)" || return 1
    printf '%s/%s' "$folder" "${path##*/}"
}

# A folder of hers on PATH: her tools, the kept ones after "N", the old ones during the checkout, the scratch toolbox.
her_tool_folder() {
    local folder="${1%/}" root
    for root in "$INSTALL_DIR/runtime/tools" "${TOOLS_DIR:-}" "${KEPT_TOOLS_DIR:-}" "${OLD_TOOLS_DIR:-}" \
            "${HOME_ROOT:-$HOME}/.amadeus-tools" "${TMP:+$TMP/tools}"; do
        [ -n "$root" ] || continue
        case "$folder/" in "$root"/*) return 0 ;; esac
    done
    return 1
}

# Where a system-folder link may lead inside the home or install folder: only her current tools (and the kept ones
# after "N"), never an old folder a "Y" cleanup removes. Compared with links resolved (a linked home or install path).
her_link_target() {
    local real="$1" root resolved
    for root in "$INSTALL_DIR/runtime/tools" "${TOOLS_DIR:-}" "${TMP:+$TMP/tools}"; do
        [ -n "$root" ] && resolved="$(cd -P "$root" 2>/dev/null && pwd)" || continue
        case "$real" in "$resolved"/*) return 0 ;; esac
    done
    if [ "${KEEP_OUTSIDE:-0}" = 1 ] && [ -n "${KEPT_TOOLS_DIR:-}" ] &&
            resolved="$(cd -P "$KEPT_TOOLS_DIR" 2>/dev/null && pwd)"; then
        case "$real" in "$resolved"/*) return 0 ;; esac
    fi
    return 1
}

# Prints the first copy of $1 on PATH that she may use; fails when there is none.
usable_tool() {
    local entry exe real home install entries=()
    home="$(cd -P "${HOME_ROOT:-$HOME}" 2>/dev/null && pwd)" || home="${HOME_ROOT:-$HOME}"
    install="$(cd -P "$INSTALL_DIR" 2>/dev/null && pwd)" || install="$INSTALL_DIR"
    IFS=: read -r -a entries <<< "$PATH"
    [ ${#entries[@]} -gt 0 ] || return 1
    for entry in "${entries[@]}"; do
        [ -n "$entry" ] && exe="$entry/$1" && [ -f "$exe" ] && [ -x "$exe" ] || continue
        if her_tool_folder "$entry"; then printf '%s' "$exe"; return 0; fi
        case " $SYSTEM_TOOL_DIRS " in *" ${entry%/} "*) ;; *) continue ;; esac
        real="$(real_path "$exe")" || continue
        case "$real" in "$home"/*|"$install"/*) her_link_target "$real" || continue ;; esac
        printf '%s' "$exe"
        return 0
    done
    return 1
}

write_tool_wrapper() {
    local prefix="$1" bin="$2" tool="$3" relative stage
    case "$prefix:$bin" in
        */ffmpeg/conda:*/ffmpeg/bin|*/ffmpeg/conda:*/ffmpeg/bin.amadeus-update-new) relative=../conda ;;
        */basics:*/tools/bin|*/basics:*/tools/bin.amadeus-update-new) relative=../basics ;;
        *) return 1 ;;
    esac
    [ -x "$prefix/bin/$tool" ] && mkdir -p "$bin" || return 1
    stage="$(mktemp "$bin/.wrapper.XXXXXX")" || return 1
    printf '#!/bin/sh\nexec "$(dirname "$0")/%s/bin/%s" "$@"\n' "$relative" "$tool" >"$stage" && \
        chmod +x "$stage" && mv -f "$stage" "$bin/$tool"
    local rc=$?
    if [ "$rc" != 0 ]; then rm -f "$stage"; fi
    return "$rc"
}

rebuild_ffmpeg_env() {
    local target="$1" err="$2" stage
    stage="$(stage_part_replacement "$target")" || return 1
    if [ "$stage" = "$target" ]; then rm -rf "$stage" || return 1; fi
    # Prefer the H.264 encoder the app falls back on.
    { "$CONDA" create -y -q -p "$stage" -c conda-forge --override-channels 'ffmpeg=*=gpl*' ||
        "$CONDA" create -y -q -p "$stage" -c conda-forge --override-channels ffmpeg; } >>"$err" 2>&1 || return 1
    [ -x "$stage/bin/ffmpeg" ] && [ -x "$stage/bin/ffprobe" ] && finish_part_replacement "$stage" "$target" rebase
}

repair_existing_part() {
    local role="$1" old="$2" target="$3" venv="${4:-}"
    [ -n "$old" ] && [ -d "$target" ] || return 0
    check_owned_path "$target"
    if [ "$old" = "$target" ] && [ -z "$venv" ]; then return 0; fi
    begin_move repair "$old" "$target" || die "Could not journal the repair of $target."
    if MOVE_FROM="$old" MOVE_TO="$target" move_python repair "$old" "$target" "$MOVE_JOURNAL" "$role" "$venv" && \
            { [ "$role" != cm ] || [ -z "$venv" ] || memory_smoke "$venv" "$target" >>"$INSTALL_LOG" 2>&1; }; then
        commit_move
        return 0
    fi
    recover_move || die "Could not undo the repair of $target."
    return 1
}

relocated_prefix() {
    local role="$1" target="$2" recorded
    recorded="$(runtime_value "${role}_python")"
    case "$recorded" in
        /*/runtime/envs/*/bin/python)
            if [ "${recorded%/bin/python}" != "$target" ] && [ -d "$target" ] && [ ! -e "$recorded" ]; then
                printf '%s' "${recorded%/bin/python}"
            fi ;;
    esac
}

prepare_embedder() {
    embedder_cached "$EMBED_HOME" && return 0
    if [ -n "$OLD_EMBED_REPO" ]; then
        if move_part embedder "$OLD_EMBED_REPO" "$EMBED_HOME/$EMBED_MODEL_DIR" copy; then
            embedder_cached "$EMBED_HOME" && return 0
        fi
    fi
    local fresh=0
    [ -e "$EMBED_HOME/$EMBED_MODEL_DIR" ] || fresh=1
    mkdir -p "$EMBED_HOME" || return 1
    log "  Downloading the memory model into $EMBED_HOME..."
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "Downloading the memory model into $EMBED_HOME..." >>"$INSTALL_LOG"
    HF_HOME="$EMBED_HOME" HF_HUB_CACHE="$EMBED_HOME/hub" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
        "$MEMORY_VENV/bin/python" -B -c '
import sys
import torch
from sentence_transformers import SentenceTransformer
SentenceTransformer(sys.argv[1], device="cpu",
                    model_kwargs={"torch_dtype": torch.float16, "low_cpu_mem_usage": True})
' "$EMBED_REPO" >>"$INSTALL_LOG" 2>&1 || return 1
    if [ "$fresh" = 1 ] && embedder_cached "$EMBED_HOME"; then
        log "  Downloaded the memory model into $EMBED_HOME."
        printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "Downloaded the memory model into $EMBED_HOME." >>"$INSTALL_LOG"
    fi
}

# The marker and venv are paired. An interrupted rebuild keeps its backup
# until the replacement has passed the memory import check.
recover_memory_rebuild() {
    [ ! -L "$CM_DIR" ] || return 1
    restore_memory_backup "$CM_DIR/venv" "$CM_DIR/.venv_installed" "$CM_BACKUP" || return 1
    local runtime_venv="$INSTALL_DIR/runtime/envs/amadeus-cm$(read_env_suffix)-venv"
    [ ! -L "$INSTALL_DIR/runtime" ] && [ ! -L "$INSTALL_DIR/runtime/envs" ] || return 1
    restore_memory_backup "$runtime_venv" "$runtime_venv/.venv_installed" "$runtime_venv.amadeus-backup"
}

restore_memory_backup() {
    local venv="$1" marker="$2" backup="$3" completed="$3.done"
    [ ! -L "$backup" ] && [ ! -L "$completed" ] || return 1
    if [ -d "$completed" ]; then rm -rf "$completed" || return 1; fi
    [ -d "$backup" ] || return 0
    if [ -f "$backup/committed" ]; then
        mv "$backup" "$completed" && rm -rf "$completed"
        return
    fi
    if [ -d "$backup/venv" ]; then
        rm -rf "$venv" || return 1
        mv "$backup/venv" "$venv" || return 1
    fi
    if [ -f "$backup/.venv_installed" ]; then
        mv -f "$backup/.venv_installed" "$marker" || return 1
    fi
    rm -rf "$backup"
}

resolve_memory_venv() {
    "$app_py" -I -B -c '
from pathlib import Path
import sys
project = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(project / "backend"))
from runtime_paths import memory_venv
print(memory_venv(project / ".runtime", project / "memory_sidecar"))
' "$PROJ"
}

memory_base_path() {
    local home
    [ -f "$1/pyvenv.cfg" ] || return 0
    home="$(sed -n 's/^home[[:space:]]*=[[:space:]]*//p' "$1/pyvenv.cfg" | head -1)"
    case "$home" in */bin) printf '%s' "${home%/bin}" ;; esac
}

setup_memory() {
    local base rc marker backup stage
    case "$MEMORY_VENV" in
        "$CM_DIR/venv") marker="$CM_DIR/.venv_installed"; backup="$CM_BACKUP" ;;
        "$CM_PREFIX-venv") marker="$MEMORY_VENV/.venv_installed"; backup="$MEMORY_VENV.amadeus-backup" ;;
        *) memory_smoke "$MEMORY_VENV" >>"$INSTALL_LOG" 2>&1; return ;;
    esac
    base="$(memory_base_path "$MEMORY_VENV")"
    if [ -f "$marker" ]; then
        if [ "$base" = "$CM_PREFIX" ] && memory_smoke "$MEMORY_VENV" >>"$INSTALL_LOG" 2>&1; then return 0; fi
        if [ -n "$base" ] && repair_existing_part cm "$base" "$CM_PREFIX" "$MEMORY_VENV"; then return 0; fi
    fi
    stage="$MEMORY_VENV"
    if [ "${UPDATE_TRANSACTION:-0}" = 1 ] && [ -d "$MEMORY_VENV" ]; then
        check_rebuild_space "$MEMORY_VENV" "$SPACE_MEMORY_VENV" "the memory toolbox"
        stage="$(stage_part_replacement "$MEMORY_VENV")" || return 1
    elif [ -f "$marker" ]; then
        check_rebuild_space "$MEMORY_VENV" "$SPACE_MEMORY_VENV" "the memory toolbox"
        mkdir "$backup" || return 1
        if [ "$MEMORY_VENV" = "$CM_DIR/venv" ]; then
            mv "$marker" "$backup/" || return 1
        fi
        if [ -d "$MEMORY_VENV" ]; then mv "$MEMORY_VENV" "$backup/venv" || return 1; fi
    fi
    HF_HOME="$EMBED_HOME" HF_HUB_CACHE="$EMBED_HOME/hub" "$app_py" \
        "$PROJ/scripts/launcher.py" --setup-memory --cm-python "$cm_py" --cm-venv "$stage" 2>&1 \
        | grep -v '^Progress [0-9]* of [0-9]*$' | tee_to >/dev/null
    rc=${PIPESTATUS[0]}
    if [ "$rc" = 0 ] && [ "$stage" != "$MEMORY_VENV" ]; then
        finish_part_replacement "$stage" "$MEMORY_VENV" rebase || return 1
        if [ "$MEMORY_VENV" = "$CM_DIR/venv" ]; then
            mv -f "$MEMORY_VENV/.venv_installed" "$marker" || return 1
        fi
    fi
    if [ "$rc" = 0 ] && memory_smoke "$MEMORY_VENV" >>"$INSTALL_LOG" 2>&1; then
        if [ -d "$backup" ]; then : >"$backup/committed" || return 1; fi
        return 0
    fi
    if [ -d "$backup" ]; then rm -f "$marker"; fi
    return 1
}

write_layout_marker() {
    local path="$PROJ/.runtime/layout.txt"
    if [ "$app_ok" != 1 ] || [ "$memory_ok" != 1 ] || [ "$voice_ok" != 1 ] ||             ! embedder_cached "$EMBED_HOME"; then
        rm -f "$path"
        return
    fi
    printf '%s' 'one-folder v1' >"$path.new" && mv -f "$path.new" "$path"
}

# With "N" (KEEP_OUTSIDE=1) her kept tools folder and kept Conda count as hers too (WSL v3.4.0 test: every "N"
# update failed this check and rolled back). Each failure says which part failed, in the install log.
cleanup_startup_check() (
    startup_check_failed() { printf 'Startup check failed: %s\n' "$1"; return 1; }
    [ "$app_ok" = 1 ] && [ "$memory_ok" = 1 ] && [ "$voice_ok" = 1 ] && [ "$frontend_ok" = 1 ] ||
        startup_check_failed "a setup step did not finish (app=$app_ok memory=$memory_ok voice=$voice_ok page=$frontend_ok)" || return 1
    [ ! -e "$MOVE_JOURNAL" ] || startup_check_failed "a move is still unfinished ($MOVE_JOURNAL)" || return 1
    embedder_cached "$EMBED_HOME" || startup_check_failed "her memory model is missing in $EMBED_HOME" || return 1
    [ "$app_py" = "$APP_PREFIX/bin/python" ] && [ "$cm_py" = "$CM_PREFIX/bin/python" ] &&
        [ "$(env_python "$VOICE_ENV")" = "$VOICE_PREFIX/bin/python" ] ||
        startup_check_failed "her Python records do not match the planned environments" || return 1
    local tool executable tool_paths=() kept="" kept_root=""
    if [ "${KEEP_OUTSIDE:-0}" = 1 ] && [ -n "${KEPT_TOOLS_DIR:-}" ]; then
        kept_root="$KEPT_TOOLS_DIR"
        kept="$KEPT_TOOLS_DIR/node/bin:$KEPT_TOOLS_DIR/bin:$KEPT_TOOLS_DIR/git/bin:$KEPT_TOOLS_DIR/git-lfs/bin:"
        kept="$kept$KEPT_TOOLS_DIR/git-lfs:$KEPT_TOOLS_DIR/ffmpeg/bin:$KEPT_TOOLS_DIR:"
    fi
    export PATH="$TOOLS_DIR/node/bin:$TOOLS_DIR/bin:$TOOLS_DIR/git/bin:$TOOLS_DIR/git-lfs/bin:$TOOLS_DIR/ffmpeg/bin:$TOOLS_DIR:$kept$(printf %s "$SYSTEM_TOOL_DIRS" | tr " " :)"
    unset PYTHONPATH PYTHONHOME CONDA_PREFIX VIRTUAL_ENV SSL_CERT_FILE SSL_CERT_DIR REQUESTS_CA_BUNDLE
    unset LD_LIBRARY_PATH LD_PRELOAD DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH DYLD_INSERT_LIBRARIES
    export PYTHONNOUSERSITE=1 HF_HOME="$EMBED_HOME" HF_HUB_CACHE="$EMBED_HOME/hub"
    hash -r
    for tool in git git-lfs node npm ffmpeg ffprobe; do
        executable="$(usable_tool "$tool")" || startup_check_failed "$tool was not found where she may use it" || return 1
        tool_paths+=("$executable")
    done
    "$app_py" -I -B -c '
from pathlib import Path
import sys

runtime = Path(sys.argv[1]).resolve()
kept = (Path(sys.argv[2]).resolve(),) if sys.argv[2] else ()
home, install = Path(sys.argv[3]).resolve(), Path(sys.argv[4]).resolve()
# Her own copies, or a PC copy whose real file is outside the home folder and her install folder (usable_tool: a
# distro npm links into /usr/lib or /usr/share - Linux tester v3.4.0 - and still counts).
for tool in map(Path, sys.argv[5:]):
    actual = tool.resolve(strict=True)
    if not (any(actual.is_relative_to(root) for root in (runtime / "tools", *kept))
            or not any(actual.is_relative_to(root) for root in (home, install))):
        print(f"Startup check failed: {tool} is outside her tools ({actual})")
        sys.exit(1)
' "$RUNTIME_ROOT" "$kept_root" "$(cd -P "${HOME_ROOT:-$HOME}" && pwd)" "$(cd -P "$INSTALL_DIR" && pwd)" "${tool_paths[@]}" ||
        return 1
    git --version && git-lfs version && node --version && npm --version &&
        ffmpeg -version && ffprobe -version || startup_check_failed "a tool did not start" || return 1
    app_smoke "$APP_PREFIX" move || startup_check_failed "her app environment did not start ($APP_PREFIX)" || return 1
    memory_smoke "$MEMORY_VENV" "$CM_PREFIX" ||
        startup_check_failed "her memory environment did not start ($MEMORY_VENV, base $CM_PREFIX)" || return 1
    validate_voice "$VOICE_PREFIX/bin/python" "$VOICE_PREFIX" ||
        startup_check_failed "her voice environment did not start ($VOICE_PREFIX)" || return 1
    case "$CONDA" in
        "$RUNTIME_ROOT/"*) "$CONDA" --version ;;
        *) [ "${KEEP_OUTSIDE:-0}" = 1 ] && "$CONDA" --version ;;
    esac || startup_check_failed "her Conda is missing or outside her folder ($CONDA)"
)

remember_first_arrival() {
    local helper="$PROJ/scripts/installer_cleanup.py"
    [ -f "$helper" ] && [ ! -L "$helper" ] && [ -x "$app_py" ] || return 0
    "$app_py" -I -B "$helper" --remember-first-arrival "$INSTALL_DIR" "$HOME_ROOT" >>"$INSTALL_LOG" 2>&1 || true
}

retire_outside_installs() {
    local helper="$PROJ/scripts/installer_cleanup.py" args=() output
    [ -f "$helper" ] && [ ! -L "$helper" ] && [ -x "$app_py" ] || return 0
    [ "$app_py" = "$APP_PREFIX/bin/python" ] || return 0
    if [ "$KEEP_OUTSIDE" = 1 ]; then
        # "N": her old tools stay where they are; only junk and caches go.
        args+=(--keep-outside)
    elif [ "$REMOVE_AGREED" != 1 ] &&
        { ! "$app_py" -I -B "$helper" --has-old-amadeus-items "$INSTALL_DIR" "$HOME_ROOT" 2>>"$INSTALL_LOG" ||
            ! ask_remove_old_leftovers; }; then
        # Leftovers of an earlier, deleted Amadeus (a fresh install, or a later run after its "N") go only when the
        # user says yes; an in-app update cannot ask and leaves them.
        args+=(--receipts-only)
    elif cleanup_startup_check >>"$INSTALL_LOG" 2>&1; then
        args+=(--apply)
        if [ "$INSTALL_OS" = Darwin ] && private_dev_tools_ready >>"$INSTALL_LOG" 2>&1; then
            args+=(--own-dev-tools-ready)
        fi
        if [ "$INSTALL_OS" = Darwin ] && ffmpeg_works "$FFMPEG_BIN"; then args+=(--own-ffmpeg-ready); fi
    fi
    if [ -n "${OUTSIDE_MENU_DIR:-}" ]; then args+=(--menu "$OUTSIDE_MENU_DIR"); fi
    if [ -n "${ORIGINAL_INSTALL_TEMP:-}" ]; then args+=(--legacy-temp "$ORIGINAL_INSTALL_TEMP"); fi
    if [ -n "${ORIGINAL_DEFAULTS_TEMP:-}" ]; then args+=(--legacy-temp "$ORIGINAL_DEFAULTS_TEMP"); fi
    if [ -n "${LEGACY_RECORDED_CONDA:-}" ]; then args+=(--legacy-conda-root "$LEGACY_RECORDED_CONDA"); fi
    output="$("$app_py" -I -B "$helper" \
        --install "$INSTALL_DIR" --home "$HOME_ROOT" --hf-home "$EMBED_HOME" \
        --active-conda "$CONDA" "${args[@]}" 2>>"$INSTALL_LOG")" || true
    if [ -n "$output" ]; then printf '%s\n' "$output" | tee_to; fi
}

private_dev_tools_ready() (
    local exe tool paths=()
    export PATH="$TOOLS_DIR/node/bin:$TOOLS_DIR/bin:$TOOLS_DIR/git/bin:$TOOLS_DIR/git-lfs/bin:$TOOLS_DIR:/usr/bin:/bin:/usr/sbin:/sbin"
    for tool in git git-lfs node npm; do
        exe="$(type -P "$tool")" || return 1
        paths+=("$exe")
    done
    "$app_py" -I -B -c '
from pathlib import Path
import sys
root = Path(sys.argv[1])
sys.exit(not all(Path(exe).resolve(strict=True).is_relative_to(root) for exe in sys.argv[2:]))
' "$TOOLS_DIR" "${paths[@]}" || return 1
    git --version && git-lfs version && node --version && npm --version
)

write_runtime() {
    local runtime="$PROJ/.runtime" i
    local files=(app_python conda_exe voice_python tools_dir hf_home cm_python version)
    local values=("$app_py" "$CONDA" "$(env_python "$VOICE_ENV")" "${KEPT_TOOLS_DIR:-$TOOLS_DIR}" "$EMBED_HOME" "$cm_py" "${INSTALLER_VERSION%-pinned}")
    mkdir -p "$runtime" || return 1
    RUNTIME_STAGE="$(mktemp -d "$runtime/.installer.XXXXXX")" || return 1
    for ((i=0; i<${#files[@]}; i++)); do
        if [ -e "$runtime/${files[i]}.txt" ] && [ ! -f "$runtime/${files[i]}.txt" ]; then return 1; fi
        if [ -f "$runtime/${files[i]}.txt" ]; then
            cp -p "$runtime/${files[i]}.txt" "$RUNTIME_STAGE/${files[i]}.old" || return 1
        fi
        printf '%s' "${values[i]}" >"$RUNTIME_STAGE/${files[i]}.new" || return 1
    done
    RUNTIME_PENDING=1
    for ((i=0; i<${#files[@]}; i++)); do
        mv -f "$RUNTIME_STAGE/${files[i]}.new" "$runtime/${files[i]}.txt" || return 1
    done
    RUNTIME_SWITCHED=1
}

restore_runtime() {
    [ "${RUNTIME_PENDING:-0}" = 1 ] && [ "${RUNTIME_SWITCHED:-0}" = 0 ] || return 0
    local file name
    for file in app_python conda_exe voice_python tools_dir hf_home cm_python version; do
        [ ! -f "$RUNTIME_STAGE/$file.new" ] || continue
        name="$PROJ/.runtime/$file.txt"
        if [ -f "$RUNTIME_STAGE/$file.old" ]; then mv -f "$RUNTIME_STAGE/$file.old" "$name"
        else rm -f "$name"; fi
    done
}

# <<< INSTALL LAYOUT FUNCTIONS

# Test: only look at this PC and say which model it would get (installs
# nothing, creates no folder).
if [ "$HARDWARE_CHECK_ONLY" = 1 ]; then
    INSTALL_LOG=""
    hardware_check
    if [ "$JSON_OUT" = 1 ]; then hardware_json
    else printf 'Amadeus hardware check (nothing is installed):\n'; format_hardware_check; fi
    exit 0
fi

INSTALL_OS="$(uname -s)"
if [ "$LLM_SCREENS_ONLY" != 1 ]; then
    begin_install_scratch
    recover_install_update || die "Could not restore the interrupted update."
fi

if [ "$LLM_SCREENS_ONLY" != 1 ]; then
    archive_legacy_install_log "$LEGACY_PLATFORM_LOG" || log "  Could not preserve the previous install log."
    start_install_history || die "Could not open the install history."
    drop_dead_tool_wrappers
fi

# The folder first: the banner below already goes to the install log.
mkdir -p "$INSTALL_DIR" || die "Could not create the install folder." "Check that you can write to $INSTALL_DIR."

# ----------------------------------------------------------------------------
#  BANNER
# ----------------------------------------------------------------------------
printf '%s%s%s\n' "$C_BOLD" "============================================================" "$C_RESET" | tee_to
printf '%s AMADEUS INSTALLER for LINUX  %s%s\n' "$C_BOLD" "$INSTALLER_VERSION" "$C_RESET" | tee_to
printf '%s This installs everything Amadeus needs on this PC:%s\n' "$C_BOLD" "$C_RESET" | tee_to
printf '%s\n' "   - the app (into: $INSTALL_DIR)" | tee_to
printf '%s\n' "   - three Python toolboxes: the app, her memory, her voice" | tee_to
printf '%s\n' "   - her voice engine + voice models + the web page" | tee_to
printf '%s\n' "  Install folder: $INSTALL_DIR" | tee_to
printf '%s It is safe to re-run this script at any time: finished steps are%s\n' "$C_BOLD" "$C_RESET" | tee_to
printf '%s skipped and missing pieces are repaired (downloads resume).%s\n' "$C_RESET" | tee_to
printf '%s%s%s\n' "$C_BOLD" "============================================================" "$C_RESET" | tee_to

mkdir -p "$INSTALL_DIR"
[ ! -L "$INSTALL_LOG" ] || die "The install log is a link to another location."
if [ "$LLM_SCREENS_ONLY" = 1 ]; then : >"$INSTALL_LOG"; fi
printf '%s\n' "Install started at $(date '+%Y-%m-%d %H:%M:%S')" "Install folder: $INSTALL_DIR" >>"$INSTALL_LOG"

if [ "$BRANCH" != "main" ] || [ "$SIM_RAM_SET" = 1 ] || [ -n "$SIM_GPU" ] || [ "$SIM_VRAM_GB" != "-1" ] \
        || [ -n "$SIM_DRIVER" ] || [ -n "$SIM_CUDA" ] || [ -n "$SIM_CC" ] || [ "$SKIP_LLM_DOWNLOAD" = 1 ]; then
    log "TEST OPTIONS in use:"
    if [ "$BRANCH" != "main" ]; then log "  branch            : $BRANCH"; fi
    if [ -n "$SIM_GPU" ]; then log "  pretend card      : $SIM_GPU"; fi
    if [ "$SIM_VRAM_GB" != "-1" ]; then log "  pretend card mem. : $SIM_VRAM_GB GB"; fi
    if [ -n "$SIM_DRIVER" ]; then log "  pretend driver    : $SIM_DRIVER"; fi
    if [ -n "$SIM_CUDA" ]; then log "  pretend CUDA      : $SIM_CUDA"; fi
    if [ -n "$SIM_CC" ]; then log "  pretend generation: $SIM_CC"; fi
    if [ "$SIM_RAM_SET" = 1 ]; then log "  pretend memory    : $SIM_RAM_GB GB"; fi
    if [ "$SKIP_LLM_DOWNLOAD" = 1 ]; then log "  no local-model downloads (screens + settings file only)"; fi
fi
if [ "$(uname -s)" != "Linux" ] && [ "$LLM_SCREENS_ONLY" != 1 ]; then
    die "This installer is for Linux (this machine is: $(uname -s))." \
        "Windows uses install_windows.ps1, Macs use install_macos.sh."
fi

# ----------------------------------------------------------------------------
#  STEP 0: how should she think? (before anything is downloaded)
# ----------------------------------------------------------------------------
if [ "$LLM_SCREENS_ONLY" != 1 ] && ! preflight_project_update; then exit 1; fi
if [ "$LLM_SCREENS_ONLY" != 1 ]; then
    begin_install_update || die "Could not create a recovery checkpoint for the previous install."
fi
if [ "$FROM_LAUNCHER" = 0 ]; then select_app_language; fi
hardware_check
llm_choice_step
if [ "$LLM_SCREENS_ONLY" = 1 ]; then
    install_local_llm "$PROJ" || true
    log "TEST: --llm-screens-only - stopping here (nothing else was installed)."
    exit 0
fi
recover_memory_rebuild || die "Could not restore the memory toolbox after an interrupted update."
existing_install=0
if [ -e "$PROJ/.git" ] || [ -f "$PROJ/backend/main.py" ]; then existing_install=1; fi
stage_conda_evidence_helper
plan_install_layout
if migrate_previous_install && outside_tools_found; then
    ask_move_tools_in
elif migrate_previous_install && [ "$(runtime_value migrate_tools)" = yes ]; then
    # Nothing of hers is outside any more: nothing to keep or move, and the saved "yes" still holds for leftovers.
    REMOVE_AGREED=1
fi
choose_voice_build
check_install_space

# The second question: new default personality + voice rules (only on an
# update that brings a newer version and when they differ from it).
if [ "$FROM_LAUNCHER" = 0 ]; then confirm_new_defaults; fi
log ""
log "Everything else installs now. It downloads several gigabytes, so give it time."
if [ "$FROM_LAUNCHER" = 0 ]; then read -r -p "Press Enter to begin " _ || true; fi
LLAMA_DOWNLOADS="$TMP/llama"
start_background_downloads

# ----------------------------------------------------------------------------
#  STEP 1: sanity checks
# ----------------------------------------------------------------------------
step 1 "Checking your PC"

OS_NAME="unknown Linux"; OS_ID=""; OS_LIKE=""
if [ -r /etc/os-release ]; then
    OS_NAME="$(. /etc/os-release && printf '%s' "${PRETTY_NAME:-${NAME:-Linux}}")"
    OS_ID="$(. /etc/os-release && printf '%s' "${ID:-}")"
    OS_LIKE="$(. /etc/os-release && printf '%s' "${ID_LIKE:-}")"
fi
log "  Linux version : $OS_NAME"
log "  Processor     : $ARCH"
case " $OS_ID $OS_LIKE " in
    *" ubuntu "*|*" debian "*) ;;
    *) log "  NOTE: Amadeus is tested on Ubuntu and Debian (and Linux versions based on them). This one should work too, but is not tested - if something fails, send the install log." ;;
esac
if [ "$IS_X64" != 1 ]; then
    log "  NOTE: Amadeus is tested on 64-bit Intel/AMD processors (x86_64). On $ARCH it should work, but is not tested."
fi
if [ "$IS_WSL" = 1 ]; then
    log "  (This is Linux inside Windows (WSL) - fine for testing; on Windows itself, install_windows.ps1 is the usual way.)"
fi
format_hardware_check
if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1 && [ ! -x "$OLD_TOOLS_DIR/bin/curl" ]; then
    die "This PC has neither curl nor wget (one of them is needed to download anything)." \
        "Install one (on Ubuntu/Debian: sudo apt install wget), then run this installer again."
fi
for tool in tar gzip awk sed grep; do
    command -v "$tool" >/dev/null 2>&1 || die "The basic tool '$tool' is missing on this PC." \
        "Install it with your Linux version's package manager, then run this installer again."
done

# ----------------------------------------------------------------------------
#  STEP 2: prerequisites (conda, git, curl, Git-LFS, node, ffmpeg)
# ----------------------------------------------------------------------------
step 2 "Making sure the basic tools are present"

install_managed_conda() {
    local mf_url stage
    local installing="$RUNTIME_ROOT/.miniforge-installing"
    check_owned_path "$installing"
    if [ -f "$installing" ] && [ "${UPDATE_TRANSACTION:-0}" != 1 ]; then rm -rf "$OWN_CONDA_HOME" || return 1; fi
    [ ! -e "$OWN_CONDA_HOME" ] || [ -f "$installing" ] ||
        die "A Conda folder already exists and could not be used." "See $OWN_CONDA_HOME."
    stage="$(stage_part_replacement "$OWN_CONDA_HOME")" || return 1
    log "  Installing Miniforge at $OWN_CONDA_HOME..."
    mkdir -p "$(dirname "$OWN_CONDA_HOME")" || die "Could not create the Conda folder."
    mf_url=$([ "$IS_X64" = 1 ] && echo "$MINIFORGE_URL_X64" || echo "$MINIFORGE_URL_ARM")
    PATH="$OLD_TOOLS_DIR/bin:$PATH" fetch "$mf_url" "$TMP/miniforge-setup.sh" \
        || die "Could not download Miniforge." "Check your internet connection and re-run the installer."
    : >"$installing" || die "Could not prepare to install Miniforge."
    # Constructor can register its base even in batch mode. Keep that registration in scratch.
    local private_home="$TMP/conda-home"
    mkdir -p "$private_home" || die "Could not prepare Miniforge's private setup folder."
    if ! HOME="$private_home" XDG_CONFIG_HOME="$private_home/config" XDG_CACHE_HOME="$private_home/cache" \
        bash "$TMP/miniforge-setup.sh" -b -p "$stage" >"$INSTALL_LOG.tmp" 2>&1 ||
        ! "$stage/bin/conda" --version >>"$INSTALL_LOG.tmp" 2>&1; then
        rm -rf "$stage" && rm -f "$installing"
        tail -5 "$INSTALL_LOG.tmp" | tee_to
        die "The Miniforge install step failed." "See: $INSTALL_LOG.tmp - then re-run this installer."
    fi
    finish_part_replacement "$stage" "$OWN_CONDA_HOME" rebase || return 1
    CONDA_HOME="$OWN_CONDA_HOME"
    CONDA="$CONDA_HOME/bin/conda"
    : >"$CONDA_HOME/.amadeus-managed" || die "Could not mark Amadeus' Conda installation."
    rm -f "$installing"
    log "  Miniforge installed at $CONDA_HOME."
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "Miniforge installed at $CONDA_HOME." >>"$INSTALL_LOG"
}

export CONDA_REGISTER_ENVS=false
if [ -z "$CONDA" ]; then
    install_managed_conda || die "Could not set up Conda."
else
    log "  Conda: using Amadeus's private installation at $CONDA_HOME."
fi
setup_git_tools() {
    local tools="$TOOLS_DIR" basic_env basic_stage tool lfs_probe missing=()
    if [ "${1:-}" = checkout ] && [ -n "$CHECKOUT_BASICS" ]; then
        # Adding LFS to a temporary toolbox lets the old basics folder move after checkout.
        tools="$TMP/tools"
    fi
    basic_env="$tools/basics"
    mkdir -p "$tools/bin" || die "Could not prepare the Git tools folder."
    case ":$PATH:" in *":$tools/bin:"*) ;; *) export PATH="$tools/bin:$PATH" ;; esac
    hash -r
    for tool in git curl git-lfs; do
        usable_tool "$tool" >/dev/null || missing+=("$tool")
    done
    if [ ${#missing[@]} -eq 0 ]; then
        if [ "${1:-}" = checkout ] && [ -n "$CHECKOUT_GIT$CHECKOUT_GIT_LFS$CHECKOUT_BASICS" ]; then
            log "  Using verified legacy tools for the project checkout."
        else
            log "  git, curl, Git-LFS: present."
        fi
    else
        log "  Setting up what this PC lacks (${missing[*]}) from conda-forge - a minute or two..."
        if ! "$CONDA" install -y -q -p "$basic_env" -c conda-forge --override-channels "${missing[@]}" >>"$INSTALL_LOG" 2>&1; then
            basic_stage="$basic_env"
            if [ "$tools" = "$TOOLS_DIR" ] && [ -e "$basic_env" ]; then
                basic_stage="$(stage_part_replacement "$basic_env")" || die "Could not journal the Git tools rebuild."
            fi
            if "$CONDA" create -y -q -p "$basic_stage" -c conda-forge --override-channels "${missing[@]}" >>"$INSTALL_LOG" 2>&1; then
                finish_part_replacement "$basic_stage" "$basic_env" rebase || die "Could not switch to the new Git tools."
            fi
        fi
        if [ -d "$basic_env/bin" ]; then
            local wrapped=()
            for tool in "${missing[@]}"; do
                [ ! -x "$basic_env/bin/$tool" ] || wrapped+=("$tool")
            done
            if [ ${#wrapped[@]} -gt 0 ]; then
                write_tool_wrappers "$basic_env" "$tools/bin" "${wrapped[@]}" || die "Could not set up the Git tools."
            fi
            hash -r
        fi
        for tool in "${missing[@]}"; do
            usable_tool "$tool" >/dev/null || die "Could not set up '$tool'." \
                "Re-run the installer - it retries just this step. (Or install it yourself: on Ubuntu/Debian, sudo apt install $tool.)"
        done
        log "  Ready: ${missing[*]} (in $tools)."
    fi
    log "  git: $(git --version 2>/dev/null | head -1)"
    lfs_probe="$(git lfs version 2>&1 | tail -1)"
    if printf '%s' "$lfs_probe" | grep -q "git-lfs/"; then
        log "  Git-LFS ready."
    else
        log "  (asking Git-LFS to identify itself said: $lfs_probe)"
        die "Could not set up Git-LFS (the line above explains why)." \
            "Re-run the installer - it retries just this step. If it fails again, send the install log."
    fi
}

prepare_checkout_tools
setup_git_tools checkout

# The model files the background download could not start without curl.
[ "${BG_TRIED:-0}" = 1 ] || start_background_downloads

# ----------------------------------------------------------------------------
#  STEP 3: the app itself (from Amadeus-L, main branch)
# ----------------------------------------------------------------------------
step 3 "Getting Amadeus (the project files)"

if [ -e "$PROJ/.git" ]; then
    log "  Found an existing Amadeus at $PROJ - updating it..."
    git -C "$PROJ" lfs install --local >>"${INSTALL_LOG:-/dev/null}" 2>&1 ||
        die "Could not set up Git LFS in the Amadeus checkout." "See $INSTALL_LOG."
    if [ -z "${update_target:-}" ]; then
        fetch_project_update || project_update_failed "Could not reach the project repository."
    fi
    if [ -z "${update_revision:-}" ]; then
        update_revision="$(git -C "$PROJ" rev-parse --verify "$update_target^{commit}" 2>/dev/null)" ||
            project_update_failed "Could not resolve the fetched Amadeus update."
    fi
    check_project_update || project_update_failed "$project_update_reason"
    # Personal live-value files (her saved connection, personality) are kept
    # out of the update - the same rule as the Windows installer. Only files
    # that are actually changed are shelved, and only a shelf made here is
    # put back afterwards.
    personal="$(git -C "$PROJ" diff --name-only HEAD 2>/dev/null \
                | grep -E "(^|/)$(project_personal_paths)$" || true)"
    stashed=""
    if [ -n "$personal" ] && git -C "$PROJ" stash push --quiet -m "amadeus-installer-personal" -- $personal; then
        stashed="$(git -C "$PROJ" rev-parse --verify --quiet 'stash@{0}' || true)"
    fi
    # The user's own versions go back over whatever the update brought (not
    # 'stash pop', which merged a changed shipped personality.txt into theirs).
    restore_personal() {
        [ -n "$stashed" ] || return 0
        local f
        for f in $personal; do
            if git -C "$PROJ" cat-file -e "$stashed:$f" 2>/dev/null; then
                git -C "$PROJ" show "$stashed:$f" > "$PROJ/$f"
            fi
        done
        if [ "$(git -C "$PROJ" rev-parse --verify --quiet 'stash@{0}' || true)" = "$stashed" ]; then
            git -C "$PROJ" stash drop --quiet >/dev/null 2>&1 || true
        fi
        stashed=""
    }
    update_git_errors="$(mktemp "${TMP:-/tmp}/project-update-git.XXXXXX" 2>/dev/null)" || update_git_errors=/dev/null
    if [ "$project_update_action" = switch ]; then
        if git -C "$PROJ" checkout --quiet -B "$BRANCH" "$update_revision" 2>"$update_git_errors"; then
            if [ "$update_target" != FETCH_HEAD ]; then
                git -C "$PROJ" branch --quiet --set-upstream-to "$update_target" "$BRANCH" >/dev/null 2>&1 || true
            fi
            if [ "$BRANCH" != "$LEGACY_BRANCH" ]; then
                git -C "$PROJ" branch --quiet -D "$LEGACY_BRANCH" >/dev/null 2>&1 || true
            fi
            log "  (switched this copy to the $BRANCH branch)"
        else
            restore_personal
            cat "$update_git_errors" >>"${INSTALL_LOG:-/dev/null}" 2>/dev/null || true
            if download_failed "$update_git_errors"; then project_download_failed; fi
            project_update_failed "Could not switch the project to the requested branch."
        fi
    else
        if ! git -C "$PROJ" merge --ff-only --quiet "$update_revision" 2>"$update_git_errors"; then
            if ! download_failed "$update_git_errors" && only_project_commits &&
                    git -C "$PROJ" reset --quiet --keep "$update_revision" 2>>"$update_git_errors"; then
                log "  (the project's history was cleaned up - moved this copy onto it)"
            else
                restore_personal
                cat "$update_git_errors" >>"${INSTALL_LOG:-/dev/null}" 2>/dev/null || true
                # "Diverged" only for real local changes, never for a failed download.
                if download_failed "$update_git_errors"; then project_download_failed; fi
                project_update_failed "Your existing Amadeus copy has diverged and cannot be updated automatically."
            fi
        fi
    fi
    restore_personal
    head_revision="$(git -C "$PROJ" rev-parse --verify 'HEAD^{commit}' 2>/dev/null)" || head_revision=""
    if [ -z "$head_revision" ] || [ "$head_revision" != "$update_revision" ]; then
        project_update_failed "The update did not apply to this project."
    fi
    APPLY_UPDATED_DEFAULTS="${REPLACE_DEFAULTS:-0}"
    log "  Updated to the latest version on the $BRANCH branch."
elif [ -n "${update_target:-}" ]; then
    project_update_failed "The installed project has no Git checkout to update."
else
    log "  Downloading the project (a few dozen MB)..."
    clone_or_update "${SOURCE_DIR:-$REPO_URL}" "$PROJ" "$BRANCH"
    log "  Project files ready."
fi
chmod +x "$PROJ/start_linux.sh" "$PROJ/start_linux_no_model.sh" 2>/dev/null || true
# Her reference voice (and the project's other Git-LFS files) must be real
# files, not Git-LFS placeholders - a copy made before Git-LFS was set up
# has placeholders, and her voice then fails on every line (2026-11-08 test).
REF_WAV="$PROJ/backend/assets/reference_audio/kurisu10s.wav"
if [ -f "$REF_WAV" ] && head -c 100 "$REF_WAV" | grep -q "git-lfs"; then
    log "  (her voice files arrived as Git-LFS placeholders - fetching the real files...)"
    git -C "$PROJ" lfs pull >>"$INSTALL_LOG" 2>&1 || true
fi
if [ -f "$REF_WAV" ] && head -c 100 "$REF_WAV" | grep -q "git-lfs"; then
    die "Her voice files could not be downloaded (Git-LFS)." \
        "Check your internet connection, then re-run the installer."
fi

# Keep old tools available until the fetched project has been checked out.
if [ "$resume_legacy_install" = 1 ]; then
    CONDA_EVIDENCE_HELPER="$PROJ/scripts/installer_cleanup.py"
    [ -f "$CONDA_EVIDENCE_HELPER" ] && [ ! -L "$CONDA_EVIDENCE_HELPER" ] &&
        move_python has-legacy-log "$INSTALL_DIR" 2>>"$INSTALL_LOG" ||
        die "The old install log could not be verified after checkout."
fi
if migrate_previous_install && [ "$KEEP_OUTSIDE" != 1 ]; then
    CONDA_EVIDENCE_HELPER="$PROJ/scripts/installer_cleanup.py"
    if refresh_legacy_migration_paths; then
        OLD_APP_PREFIX="$(existing_env "amadeus$ENV_SUFFIX" app)"
        OLD_CM_PREFIX="$(existing_env "amadeus-cm$ENV_SUFFIX" cm)"
        OLD_VOICE_PREFIX="$(existing_env "$VOICE_ENV$ENV_SUFFIX" voice)"
    fi
fi
export PATH="$CHECKOUT_BASE_PATH"
move_tool_files || die "Could not finish setting up the Amadeus tools."
# A failed tool move leaves its source intact. Fill any gap inside the runtime.
if ! usable_tool git >/dev/null || ! usable_tool curl >/dev/null || ! usable_tool git-lfs >/dev/null; then
    setup_git_tools
fi

# --- 2c. Node.js (runs the web page). Always her own copy in her tools folder (or, after an update answered "N",
# the one in her kept tools folder): a PC's own Node.js is often a distro package or nvm copy whose npm lives
# outside both, and the update's startup check then refused it (Linux tester v3.4.0, "/usr/bin/npm is outside her
# tools"). The same as on a Mac since v3.4.0.
node_ok() {
    local executable="${1:-node}" major
    command -v "$executable" >/dev/null 2>&1 || return 1
    major="$("$executable" -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)"
    [ "${major:-0}" -ge "$NODE_MIN_MAJOR" ] 2>/dev/null
}
if node_ok "$TOOLS_DIR/node/bin/node" && [ -x "$TOOLS_DIR/node/bin/npm" ]; then
    NODE_BIN_DIR="$TOOLS_DIR/node/bin"
    export PATH="$NODE_BIN_DIR:$PATH"; hash -r
    log "  Node.js: using her own ($(node --version))."
elif [ "${KEEP_OUTSIDE:-0}" = 1 ] && [ -n "$KEPT_TOOLS_DIR" ] && node_ok "$KEPT_TOOLS_DIR/node/bin/node" &&
        [ -x "$KEPT_TOOLS_DIR/node/bin/npm" ]; then
    NODE_BIN_DIR="$KEPT_TOOLS_DIR/node/bin"
    export PATH="$NODE_BIN_DIR:$PATH"; hash -r
    log "  Node.js: using her kept one ($(node --version))."
else
    log "  Installing the official Node.js build into $TOOLS_DIR..."
    node_arch=$([ "$IS_X64" = 1 ] && echo "linux-x64" || echo "linux-arm64")
    curl -L --fail --progress-bar -o "$TMP/node.tar.gz" \
        "$NODE_DIST_BASE/node-$NODE_VER-$node_arch.tar.gz" \
        || die "Could not download Node.js." "Check your internet connection and re-run the installer."
    node_stage="$(stage_part_replacement "$TOOLS_DIR/node")" || die "Could not journal the Node.js replacement."
    if [ "$node_stage" = "$TOOLS_DIR/node" ]; then rm -rf "$node_stage"; fi
    mkdir -p "$node_stage" || die "Could not prepare the Node.js folder."
    tar -xzf "$TMP/node.tar.gz" -C "$node_stage" --strip-components=1 \
        || die "Could not unpack Node.js." "Re-run the installer."
    finish_part_replacement "$node_stage" "$TOOLS_DIR/node" || die "Could not switch to the new Node.js."
    rm -f "$TMP/node.tar.gz"
    export PATH="$TOOLS_DIR/node/bin:$PATH"
    hash -r
    node_ok "$TOOLS_DIR/node/bin/node" || die "Node.js was installed but does not run on this PC." "Send the install log."
    NODE_BIN_DIR="$TOOLS_DIR/node/bin"
    log "  Node.js ready ($(node --version), in $TOOLS_DIR)."
fi
NPM="$NODE_BIN_DIR/npm"

# --- 2d. FFmpeg for videos. A PC that already has ffmpeg + ffprobe keeps its
# own; otherwise conda-forge's build in its own small toolbox, with small
# launchers in ~/.amadeus-tools/ffmpeg/bin, where the launcher and the app
# look for it (the same place as on Windows and Mac). Never fatal: without
# it only videos are missing (a re-run adds it).
FFMPEG_BIN="$TOOLS_DIR/ffmpeg/bin"
FFMPEG_ENV="$TOOLS_DIR/ffmpeg/conda"
ffmpeg_works() {
    "$1/ffmpeg" -hide_banner -version >/dev/null 2>&1 \
        && "$1/ffprobe" -hide_banner -version >/dev/null 2>&1
}
if usable_tool ffmpeg >/dev/null && usable_tool ffprobe >/dev/null; then
    log "  FFmpeg: present on this PC - videos use it."
elif ffmpeg_works "$FFMPEG_BIN"; then
    log "  FFmpeg for videos: already set up."
else
    log "  FFmpeg for videos: setting it up from conda-forge (a few minutes)..."
    ff_err="$INSTALL_DIR/ffmpeg-err.log"
    : > "$ff_err"
    ff_new="$(stage_part_replacement "$FFMPEG_BIN")" || die "Could not journal the FFmpeg replacement."
    mkdir -p "$ff_new" || die "Could not prepare the FFmpeg folder."
    if [ ! -x "$FFMPEG_ENV/bin/ffmpeg" ] || [ ! -x "$FFMPEG_ENV/bin/ffprobe" ]; then
        rebuild_ffmpeg_env "$FFMPEG_ENV" "$ff_err" || true
    fi
    if [ -x "$FFMPEG_ENV/bin/ffmpeg" ] && [ -x "$FFMPEG_ENV/bin/ffprobe" ]; then
        for ff_name in ffmpeg ffprobe; do
            write_tool_wrapper "$FFMPEG_ENV" "$ff_new" "$ff_name"
        done
    fi
    if ffmpeg_works "$ff_new"; then
        finish_part_replacement "$ff_new" "$FFMPEG_BIN" || die "Could not switch to the new FFmpeg tools."
        log "  FFmpeg for videos ready (from conda-forge, in $TOOLS_DIR)."
    else
        rm -f "$ff_new/ffmpeg" "$ff_new/ffprobe"
        printf '%s  WARNING: FFmpeg could not be set up now - Amadeus works, but videos need it. Run the installer again later (details: %s).%s\n' \
            "$C_YEL" "$ff_err" "$C_RESET" | tee_to
    fi
fi

# --- 2e. Speech model for videos: faster-whisper "small", pinned
# (backend/transcribe.py lists the same files - a test keeps them equal).
# Never fatal: the app fetches it itself when it is missing.
SPEECH_REV="536b0662742c02347bc0e980a01041f333bce120"
SPEECH_DIR="$TOOLS_DIR/speech/faster-whisper-small"
# "N": a complete speech model in the old tools folder stays in use there (an incomplete one is set up inside).
if [ -n "$KEPT_TOOLS_DIR" ] && [ ! -s "$SPEECH_DIR/model.bin" ] &&
        [ "$(wc -c <"$KEPT_TOOLS_DIR/speech/faster-whisper-small/model.bin" 2>/dev/null || echo 0)" -eq 483546902 ]; then
    SPEECH_DIR="$KEPT_TOOLS_DIR/speech/faster-whisper-small"
fi
speech_ok=1
mkdir -p "$SPEECH_DIR"
for spec in \
    "config.json 2370 b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828" \
    "model.bin 483546902 3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671" \
    "tokenizer.json 2203239 fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab" \
    "vocabulary.txt 459861 34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"; do
    read -r sp_name _sp_size sp_sha <<< "$spec"
    sp_file="$SPEECH_DIR/$sp_name"
    if [ -f "$sp_file" ] && [ "$(sha256_of "$sp_file")" = "$sp_sha" ]; then
        continue
    fi
    curl -L --fail --retry 5 --retry-delay 10 -C - --progress-bar -o "$sp_file.part" \
        "https://huggingface.co/Systran/faster-whisper-small/resolve/$SPEECH_REV/$sp_name" || true
    if [ -f "$sp_file.part" ] && [ "$(sha256_of "$sp_file.part")" = "$sp_sha" ]; then
        mv -f "$sp_file.part" "$sp_file"
    else
        rm -f "$sp_file.part"
        speech_ok=0
        break
    fi
done
if [ "$speech_ok" = 1 ]; then
    printf '%s' "$SPEECH_REV" > "$SPEECH_DIR/.verified"
    log "  Speech model for videos ready."
else
    log "  The speech model for videos could not be downloaded now - Amadeus downloads it herself later."
fi

# ----------------------------------------------------------------------------
#  STEP 4: the voice engine (GPT-SoVITS) + her voice patches
# ----------------------------------------------------------------------------
step 4 "Setting up the voice engine"

GPT="$PROJ/GPT-SoVITS"
voice_checkout="$GPT"
if [ ! -e "$GPT" ]; then
    voice_checkout="$(stage_part_replacement "$GPT")" || die "Could not journal the new voice checkout."
fi
clone_or_update "$GPT_REPO_URL" "$voice_checkout" ""
finish_part_replacement "$voice_checkout" "$GPT" || die "Could not put the voice checkout in place."
# Pin the voice engine to the version Amadeus is tested with (the same pin
# as the other installers).
GPT_SOVITS_COMMIT="48b1a0169a28582a8984402f82cf438d3bfa6aca"
if [ "$(git -C "$GPT" rev-parse HEAD 2>/dev/null)" != "$GPT_SOVITS_COMMIT" ]; then
    log "  Switching the voice engine to the tested version (${GPT_SOVITS_COMMIT:0:7})..."
    git -C "$GPT" cat-file -e "${GPT_SOVITS_COMMIT}^{commit}" 2>/dev/null \
        || git -C "$GPT" fetch --quiet origin "$GPT_SOVITS_COMMIT" \
        || die "Could not download the tested voice engine version." \
               "Check your internet connection, then re-run the installer."
    git -C "$GPT" checkout --force --quiet "$GPT_SOVITS_COMMIT" \
        || die "Could not switch the voice engine to its tested version." \
               "Re-run the installer, or report this."
fi
[ "$(git -C "$GPT" rev-parse HEAD 2>/dev/null)" = "$GPT_SOVITS_COMMIT" ] \
    || die "The voice engine is not on its tested version." "Re-run the installer, or report this."
log "  Voice engine is on the tested version."

VOICE_PATCH="$PROJ/scripts/voice-patch"
if [ -d "$VOICE_PATCH" ]; then
    cp -R "$VOICE_PATCH/." "$GPT/"
    log "  Voice patches applied."
else
    die "The voice patch files are missing from the project." \
        "Re-run the installer to get a fresh copy, or report this."
fi

# ----------------------------------------------------------------------------
#  STEP 5: the app's Python toolbox
# ----------------------------------------------------------------------------
step 5 "Setting up Amadeus's Python toolboxes"

app_moved=0
app_ok=1
if [ -n "$OLD_APP_PREFIX" ] && [ "$OLD_APP_PREFIX" != "$APP_PREFIX" ]; then
    if move_part app "$OLD_APP_PREFIX" "$APP_PREFIX"; then
        app_moved=1
    else
        log "  The old app toolbox could not be moved - setting up a new one."
    fi
fi
repair_existing_part app "$(relocated_prefix app "$APP_PREFIX")" "$APP_PREFIX" || \
    die "Could not repair the app toolbox paths."
ensure_env amadeus
if [ "$app_moved" = 0 ]; then
    pip_in_env amadeus install Flask flask-cors requests tqdm langchain langchain-openai pydantic ddgs e2k pillow pypdf python-docx \
        || die "Could not install the app's packages." "See the install log for details: $INSTALL_LOG"
fi
# YouTube link watching (yt-dlp, newest build for the app env's Python 3.10). Runs for a moved
# toolbox too (the line above is skipped then). Not fatal: she works without it.
pip_in_env amadeus install yt-dlp==2026.10.21 >>"$INSTALL_LOG" 2>&1 \
    || log "  WARNING: yt-dlp could not be installed - YouTube links will use the transcript only."
if [ "$app_moved" = 0 ] && ! app_smoke "$APP_PREFIX" >>"$INSTALL_LOG" 2>&1; then
    app_ok=0
    log "  WARNING: the app startup smoke test failed. See $INSTALL_LOG."
    [ "$FROM_LAUNCHER" = 0 ] || die "The app toolbox did not pass its startup test."
fi
log "  App toolbox checked."

app_py="$(env_python amadeus)"
MEMORY_VENV="$(resolve_memory_venv)" || die "Could not resolve the memory toolbox path."
case "$MEMORY_VENV" in
    "$CM_PREFIX-venv") check_owned_path "$MEMORY_VENV" ;;
    "$CM_DIR/venv") [ ! -L "$CM_DIR" ] && [ ! -L "$MEMORY_VENV" ] ||
        die "The memory toolbox is linked to another folder." ;;
esac
move_part cm "$OLD_CM_PREFIX" "$CM_PREFIX" ||
    log "  The old memory base toolbox could not be moved - setting up a new one."
ensure_env amadeus-cm 3.13
cm_py="$(env_python amadeus-cm)"
repair_existing_part cm "$(relocated_prefix cm "$CM_PREFIX")" "$CM_PREFIX" || \
    die "Could not repair the memory base toolbox paths."
log "  Setting up her memory..."
memory_ok=0
if setup_memory; then
    memory_ok=1
    log "  Her memory is set up."
else
    log "  Her memory could not be set up right now. See $PROJ/logs/memory-setup.log."
fi
recover_memory_rebuild || die "Could not recover the memory toolbox."
prepare_embedder || log "  The memory model is unavailable. Amadeus will check again when she starts."

# ----------------------------------------------------------------------------
#  STEP 6: the voice toolbox (PyTorch first, then the rest)
# ----------------------------------------------------------------------------
step 6 "Setting up the voice engine's toolbox (big download, be patient)"

voice_moved=0
if [ -n "$OLD_VOICE_PREFIX" ] && [ "$OLD_VOICE_PREFIX" != "$VOICE_PREFIX" ]; then
    if move_part voice "$OLD_VOICE_PREFIX" "$VOICE_PREFIX"; then
        voice_moved=1
    else
        log "  The old voice toolbox could not be moved - setting up a new one."
    fi
fi
repair_existing_part voice "$(relocated_prefix voice "$VOICE_PREFIX")" "$VOICE_PREFIX" || \
    die "Could not repair the voice toolbox paths."
ensure_env "$VOICE_ENV"
PIP_LOG="$INSTALL_DIR/voice_pip.log"
: > "$PIP_LOG"
[ "$voice_moved" = 1 ] || pip_in_env "$VOICE_ENV" install --quiet --upgrade pip >/dev/null 2>&1 || true

# --- 6a. PyTorch FIRST, with the build that matches this PC (the Windows
#         rule): an NVIDIA card with a working driver, generation 7.5 or
#         newer (RTX 20 / GTX 16 series onwards) gets the graphics-card
#         build (CUDA 12.8); every other PC the processor build. (Linux's
#         plain "pip install torch" would fetch a 3 GB graphics-card build
#         even on a PC without one, so the build is always named.)
if [ "$HAS_NVIDIA" = 1 ]; then
    log "  Graphics card: $CARD_NAME - $CARD_VRAM_GB GB, driver $CARD_DRIVER$([ -n "${CARD_CUDA:-}" ] && echo ", CUDA $CARD_CUDA"), generation ${CARD_CAP:-unknown}"
fi
torch_info=""
if [ "$voice_moved" = 0 ]; then torch_info="$(run_in_env "$VOICE_ENV" "$torch_probe" 2>/dev/null | tail -1)"; fi
printf '%s\n' "  PyTorch check: $torch_info (NVIDIA card: $HAS_NVIDIA, voice build: $VOICE_BUILD)" >> "$INSTALL_LOG"
torch_ready=0
case "$torch_info" in
    T\|*)
        tp_tag="$(printf '%s' "$torch_info" | cut -d'|' -f3)"
        tp_can="$(printf '%s' "$torch_info" | cut -d'|' -f4)"
        if [ "$VOICE_BUILD" = "cuda" ] && [ "$tp_can" = "True" ]; then torch_ready=1; fi
        if [ "$VOICE_BUILD" = "cpu" ] && [ "$tp_tag" = "cpu" ]; then torch_ready=1; fi
        ;;
esac
install_torch() {   # $1 = cu128 / cpu
    pip_in_env "$VOICE_ENV" uninstall -y torch torchvision torchaudio >>"$PIP_LOG" 2>&1 || true
    pip_in_env "$VOICE_ENV" install torch torchvision torchaudio --index-url "https://download.pytorch.org/whl/$1" 2>&1 | tee -a "$PIP_LOG" >/dev/null
    return "${PIPESTATUS[0]}"
}
if [ "$voice_moved" = 1 ]; then
    log "  PyTorch is ready in the relocated voice toolbox."
elif [ $torch_ready = 1 ]; then
    log "  PyTorch $(printf '%s' "$torch_info" | cut -d'|' -f2) is already in place for this PC - skipping the download."
else
    if [ "$VOICE_BUILD" = "cuda" ]; then
        log "  NVIDIA card found - installing PyTorch's graphics-card build (CUDA 12.8, about 3 GB)..."
        torch_index="cu128"
    else
        if [ "$HAS_NVIDIA" = 1 ]; then
            log "  This graphics card is too old for the voice engine's graphics-card build (it needs an RTX 20 / GTX 16 series card or newer). Her voice will run on the processor - it works, just slower."
        elif [ "$CARD_VENDOR" = "amd" ] || [ "$CARD_VENDOR" = "intel" ]; then
            log "  Her voice runs on the processor on this PC (the voice engine can only use NVIDIA cards) - it works, just a little slower."
        else
            log "  No NVIDIA card found - installing PyTorch's processor build (her voice works, just a little slower)."
        fi
        torch_index="cpu"
    fi
    log "  (a large download - this is normal; keep the window open)"
    if ! install_torch "$torch_index"; then
        tail -15 "$PIP_LOG" | tee_to
        die "Could not install PyTorch." "See: $PIP_LOG" "$PIP_LOG"
    fi
    log "  PyTorch installed."
fi

if [ "$voice_moved" = 0 ]; then
    # --- 6b. The rest of the voice engine's packages (from its list, already
    #         carrying Amadeus' voice patches).
    log "  Installing the voice engine's remaining packages..."
    if ! pip_in_env "$VOICE_ENV" install -r "$GPT/extra-req.txt" --no-deps 2>&1 | tee -a "$PIP_LOG" >/dev/null; then
        log "  WARNING: 'extra-req' install had issues - continuing (see $PIP_LOG)."
    fi
    voice_reqs_ok=0
    if pip_in_env "$VOICE_ENV" install -r "$GPT/requirements.txt" 2>&1 | tee -a "$PIP_LOG" >/dev/null; then
        voice_reqs_ok=1
    else
        # A package that has to be built on this PC needs a C compiler, which
        # many desktops lack: conda-forge's compiler goes into the voice toolbox
        # (no sudo), then the list is tried again.
        log "  (a package needs a C compiler - adding conda-forge's to the voice toolbox and trying again...)"
        if "$CONDA" install -y -q -p "$VOICE_PREFIX" -c conda-forge --override-channels c-compiler cxx-compiler make >>"$PIP_LOG" 2>&1 \
                && pip_in_env "$VOICE_ENV" install -r "$GPT/requirements.txt" 2>&1 | tee -a "$PIP_LOG" >/dev/null; then
            voice_reqs_ok=1
        fi
    fi
    if [ $voice_reqs_ok = 0 ]; then
        # Last resort: without the optional Japanese text helper (her voice code
        # treats it as optional) - better than a voice engine that never starts.
        log "  (full package list failed - retrying without the optional Japanese text helper)"
        grep -v '^pyopenjtalk-prebuilt' "$GPT/requirements.txt" > "$TMP/requirements-core.txt"
        pip_in_env "$VOICE_ENV" install -r "$TMP/requirements-core.txt" 2>&1 | tee -a "$PIP_LOG" >/dev/null \
            || { tail -15 "$PIP_LOG" | tee_to; die "Could not install the voice engine's packages." "See: $PIP_LOG" "$PIP_LOG"; }
    fi
fi

# ----------------------------------------------------------------------------
#  STEP 7: check the voice engine can use this PC's graphics card
# ----------------------------------------------------------------------------
step 7 "Checking the voice engine's hardware support"

# A real calculation on the card, not just "is a card there?": a card too
# old for this PyTorch says "available" and then fails here.
if [ "$voice_moved" = 1 ]; then
    log "  The relocated voice toolbox passed its startup test."
elif [ "$VOICE_BUILD" = "cuda" ]; then
    gpu_check="$(run_in_env "$VOICE_ENV" "$gpu_probe" 2>&1 | tail -1)"
    printf '%s\n' "  PyTorch GPU check: $gpu_check" >> "$INSTALL_LOG"
    case "$gpu_check" in
        GPU_OK) log "  PyTorch can use your graphics card - her voice will run on it." ;;
        GPU_FAIL\|*kernel\ image*|GPU_FAIL\|*not\ compatible*|GPU_FAIL\|*compute\ capability*|GPU_FAIL\|*sm_[0-9]*)
            log "  Your graphics card could not run the voice engine's graphics-card build. Switching her voice to the processor (works, just slower)..."
            install_torch cpu || { tail -15 "$PIP_LOG" | tee_to; die "Could not install PyTorch (processor build)." "See: $PIP_LOG" "$PIP_LOG"; }
            VOICE_BUILD=cpu
            log "  Her voice will run on the processor." ;;
        GPU_FAIL*) log "  NOTE: PyTorch sees your card but a test calculation on it failed (details in the install log). If her voice does not work, update your NVIDIA driver and re-run this installer once." ;;
        *) log "  NOTE: PyTorch is installed but could not see the card yet. Update your NVIDIA driver, then re-run this installer once." ;;
    esac
else
    torch_check="$(run_in_env "$VOICE_ENV" "$torch_probe" 2>/dev/null | tail -1)"
    case "$torch_check" in
        T\|*) log "  Voice hardware: processor mode (PyTorch $(printf '%s' "$torch_check" | cut -d'|' -f2))." ;;
        *) log "  WARNING: PyTorch could not be loaded in the voice toolbox - her voice will not work until this is fixed. Send the log." ;;
    esac
fi

voice_ok=1
if [ "$voice_moved" = 0 ] && ! validate_voice "$VOICE_PREFIX/bin/python" >>"$INSTALL_LOG" 2>&1; then
    voice_ok=0
    if [ "$FROM_LAUNCHER" = 1 ]; then
        die "The voice toolbox did not pass its startup test." "See $PIP_LOG and $INSTALL_LOG."
    fi
fi

# ----------------------------------------------------------------------------
#  STEP 8: her voice models + pre-downloads
# ----------------------------------------------------------------------------
step 8 "Downloading her voice models (about 1.2 GB the first time)"

GPT_PKG="$GPT/GPT_SoVITS"
PRETRAINED="$GPT_PKG/pretrained_models"
mkdir -p "$PRETRAINED"

# Straight into the voice engine's folder (not the temp folder); a re-run
# skips the files already checked and continues a half-finished one.
while read -r vf_rel vf_bytes vf_sha; do
    [ -n "$vf_rel" ] || continue
    if ! get_verified_file "$VOICE_REPO_URL/$vf_rel?download=true" "$PRETRAINED/$vf_rel" \
            "$vf_bytes" "$vf_sha" "voice file $(basename "$vf_rel")" </dev/null; then
        die "Could not download her voice models." "$VF_ERROR"
    fi
done <<VOICE_LIST
$VOICE_FILES
VOICE_LIST
log "  Voice models are in place."

# Pre-download the ~130 MB language-identification model.
LID_FILE="$PRETRAINED/$LID_DEST_REL/lid.176.bin"
mkdir -p "$PRETRAINED/$LID_DEST_REL"
if [ -f "$LID_FILE" ] && [ "$(file_size "$LID_FILE")" != "$LID_BYTES" ]; then
    rm -f "$LID_FILE"
fi
if [ -f "$LID_FILE" ]; then
    log "  Voice language model already present."
else
    log "  Pre-downloading the voice language model (~130 MB)..."
    if curl -L --fail --retry 3 --retry-delay 5 -s -S -o "$LID_FILE.part" "$LID_URL" 2>>"$INSTALL_LOG" \
        && [ "$(file_size "$LID_FILE.part")" = "$LID_BYTES" ]; then
        mv -f "$LID_FILE.part" "$LID_FILE"
        log "  Voice language model pre-downloaded."
    else
        rm -f "$LID_FILE.part"
        log "  WARNING: could not pre-download the voice language model right now."
        log "  (If she is offline at first start, her voice will retry the download automatically.)"
    fi
fi

# Pre-fetch the Western-script text data her voice engine needs.
NLTK_DIR="$GPT/runtime/nltk_data"
nltk_code='
import os, socket, sys
socket.setdefaulttimeout(120)
os.environ.setdefault("NLTK_DATA", sys.argv[1])
os.makedirs(os.environ["NLTK_DATA"], exist_ok=True)
import nltk
ok = True
for res in sys.argv[2:]:
    try:
        nltk.data.find(res)
    except LookupError:
        try:
            nltk.download(res, quiet=True, download_dir=os.environ["NLTK_DATA"])
        except Exception:
            ok = False
print("NLTK_DATA_OK" if ok else "NLTK_DATA_PARTIAL")
'
# shellcheck disable=SC2086
nltk_out="$(run_in_env "$VOICE_ENV" "$nltk_code" "$NLTK_DIR" $NLTK_RESOURCES 2>/dev/null | tail -1)"
case "$nltk_out" in
    NLTK_DATA_OK)      log "  Voice text data for Western-script words is in place." ;;
    NLTK_DATA_PARTIAL) log "  (some Western-script text data could not be fetched right now - she will retry at first use.)" ;;
    *)                 log "  (the Western-script text data check was skipped - if a line with a Western word is later unvoiced, it self-heals at next start.)" ;;
esac

# ----------------------------------------------------------------------------
#  STEP 9: the web page (Node.js packages)
# ----------------------------------------------------------------------------
step 9 "Preparing the web page"

# The packages are set up again when an update changes them or the Node.js that runs them: the stamp holds
# package.json, package-lock.json and the Node.js version they were last set up with (written after success).
FRONTEND_STAMP="$PROJ/frontend/node_modules/.amadeus-deps"
frontend_stamp() {
    cat "$PROJ/frontend/package.json" "$PROJ/frontend/package-lock.json" 2>/dev/null
    PATH="$NODE_BIN_DIR:$PATH" node --version 2>/dev/null
}
frontend_ok=1
if [ -d "$PROJ/frontend/node_modules" ] && [ -f "$FRONTEND_STAMP" ] && frontend_stamp | cmp -s - "$FRONTEND_STAMP"; then
    log "  Web page already prepared - skipping."
else
    log "  Downloading the web page's packages..."
    # One retry: a single network drop otherwise left no page tools (Sandbox v3.4.0).
    if ( cd "$PROJ/frontend" && PATH="$NODE_BIN_DIR:$PATH" "$NPM" install --no-audit --no-fund ) ||
        { log "  The web page's package download did not finish - trying once more.";
          ( cd "$PROJ/frontend" && PATH="$NODE_BIN_DIR:$PATH" "$NPM" install --no-audit --no-fund ); }; then
        frontend_stamp >"$FRONTEND_STAMP" 2>/dev/null || true
        log "  Web page ready."
    else
        frontend_ok=0
        [ "$FROM_LAUNCHER" = 0 ] || die "Could not finish preparing the web page." "See $INSTALL_LOG."
        [ -x "$PROJ/frontend/node_modules/.bin/vite" ] ||
            die "Her web page's parts could not be downloaded (check your internet connection)." \
                "Run the installer again: it resumes where it stopped."
        log "  WARNING: the web page's package download did not finish."
        log "  (If the page does not open later, re-run this installer - it resumes where it stopped.)"
    fi
fi
remember_first_arrival


# ----------------------------------------------------------------------------
#  STEP 11: done
# ----------------------------------------------------------------------------
write_runtime || die "Could not save the Amadeus runtime paths." "Check that you can write to $PROJ/.runtime."
write_layout_marker || die "Could not save the runtime layout marker."
finish_install_update
save_app_language
if [ "${APPLY_UPDATED_DEFAULTS:-0}" = 1 ]; then apply_new_defaults; fi

# Step 10 also saves the user's model choice. Apply it after the update check.
LLM_READY=0
if [ "$CHOICE_MODE" = "builtin" ]; then
    step 10 "Setting up her built-in local model - $(model_field "$CHOICE_MODEL" 2) (big download, be patient)"
else
    step 10 "Setting up the local-model helper (llama.cpp)"
fi
if install_local_llm "$PROJ"; then LLM_READY=1; fi

if write_menu_entries "$PROJ" "$([ "$CHOICE_MODE" = "builtin" ] && echo 1 || echo 0)"; then
    OUTSIDE_MENU_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    log "  Added Amadeus to your app menu."
else
    log "  (Could not add Amadeus to the app menu - start her with start_linux.sh instead.)"
fi
retire_outside_installs

step 11 "All done"

show_install_storage
show_remaining_model_cache
show_runtime_links

printf '%s\n' "" | tee_to
printf '%s%s AMADEUS IS READY! %s%s\n' "$C_BOLD" "$C_GRN" "$C_BOLD" "$C_RESET" | tee_to
printf '%s\n' "" | tee_to
if [ "$CHOICE_MODE" = "builtin" ]; then
    if [ "$LLM_READY" = 1 ]; then
        log "  Everything is installed. Amadeus thinks with her built-in local model ($(model_field "$CHOICE_MODEL" 2)) - nothing to connect."
    else
        printf '%s%s%s\n' "$C_YEL" "  Everything is installed EXCEPT her built-in local model (see the messages above)." "$C_RESET" | tee_to
        printf '%s%s%s\n' "$C_YEL" "  Run this installer again when you can - it continues the download where it stopped." "$C_RESET" | tee_to
    fi
    log "  To START Amadeus: choose \"Amadeus\" in your app menu, or run:"
    log "       $PROJ/start_linux.sh"
    log "  (You can switch to your own model or a cloud service any time in Settings -> Connection.)"
    log "  When another program needs the graphics card, start \"Amadeus (without her model)\""
    log "  instead (start_linux_no_model.sh; load her model later in Settings -> Connection)."
    log ""
    log "(Install log saved to: $INSTALL_LOG)"
    copy_install_log
    printf '%s\n' "" | tee_to
    if [ "$FROM_LAUNCHER" = 0 ]; then read -r -p "Press Enter to close this window" _ || true; fi
    exit 0
fi
log "  Here is what to do next:"
log "  1) START Amadeus: choose \"Amadeus\" in your app menu, or run:"
log "       $PROJ/start_linux.sh"
if [ "$CHOICE_MODE" = "chatgpt" ]; then
    log '  2) In Amadeus, go to Settings -> Connection and click "Sign in with ChatGPT".'
    log "     You'll need a ChatGPT Plus or Pro plan."
else
    log "  2) When she opens in your browser, read her introduction message -"
    log "     it walks you through connecting your model, step by step."
    log "  3) (Shortcut) You can also open Settings -> Connection, pick your"
    log "     provider (or type your server's address), paste its API key and"
    log "     press Save. Then pick your model (type to search) and press Test."
fi
log "     Also enter your name under Preferences and press Save - she waits"
log "     for it."
if [ "$LLM_READY" = 1 ]; then
    log "  To run a GGUF model on this PC instead: put the file in"
    log "       $MODELS_DIR"
    log "     then choose Built-in in Settings -> Connection and press Refresh list."
fi
log ""
log "(Install log saved to: $INSTALL_LOG)"
copy_install_log

printf '%s\n' "" | tee_to
if [ "$FROM_LAUNCHER" = 0 ]; then read -r -p "Press Enter to close this window" _ || true; fi
