# ============================================================================
#  AMADEUS - ONE-SHOT INSTALLER FOR WINDOWS   v3.7.1  (resumable / safe to re-run)
#  Installs everything Amadeus needs to run.
#
#  This is the official installer for Amadeus-L. It is also attached to the
#  latest release on GitHub, if you prefer downloading it from there.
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
#   - The installer checks the install drive before writing anything.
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
#   - Korean for her voice works on Windows too (patched word splitter).
#
#  WHAT'S NEW IN v3.1.1 (November 2026):
#   - Installers now carry the app's version number (this file was
#     Windows installer v4.13.x before). A pinned installer for each release (v3.0 on)
#     installs exactly that version; this one installs the latest.
#   - The last screen names the Settings buttons the app has now
#     (provider, Save, Test) and reminds you to enter your name.
#
#  WHAT'S NEW IN v4.13.4 (November 2026, app v3.0):
#   - A Miniconda already on the PC that is too old (before 23.10 for a new
#     install; before 4.9 always) is no longer used: Amadeus gets her own
#     copy (%USERPROFILE%\.amadeus-tools\miniconda3) and yours stays as it
#     is. The conda version is now in install_log.txt.
#   - The fallback Miniconda download installs correctly (its target folder
#     was passed in quotes, which the silent installer does not accept).
#
#  WHAT'S NEW IN v4.13.3 (November 2026, app v3.0):
#   - The installer writes down where her Python and conda are
#     (.runtime\app_python.txt, .runtime\conda_exe.txt), and the start
#     script, the health check and the launcher use that. They also look in
#     every place the installer accepts a Miniconda (including an all-users
#     C:\ProgramData\miniconda3) and in %USERPROFILE%\.conda\envs. (Before,
#     such PCs got "Amadeus's Python (conda env "amadeus") could not be found".)
#
#  WHAT'S NEW IN v4.13.2 (November 2026, app v3.0):
#   - An NVIDIA card keeps the NVIDIA (CUDA) version of llama.cpp when it
#     only failed to DOWNLOAD (for example while GitHub is down): no more
#     switch to the slower general (Vulkan) version. Run the installer again
#     later and it fetches the right one. Vulkan is still the fallback when
#     the CUDA version is downloaded but cannot start on the PC.
#
#  WHAT'S NEW IN v4.13.1 (November 2026, app v3.0):
#   - A Node.js already on the PC that cannot run her web page (older than
#     version 20, or the 32-bit build) is no longer used: Amadeus gets her
#     own copy (%USERPROFILE%\.amadeus-tools\node) and yours stays as it is.
#     Her web page's parts are set up again once when the Node.js changes.
#     (Before, an old Node.js made the app stop with "WebUI did not become
#     ready" on every start.)
#
#  WHAT'S NEW IN v4.13 (November 2026, app v3.0):
#   - The speech model for videos is downloaded during the install.
#   - (also in v4.12.2) Graphics cards older than the RTX 20 / GTX 16
#     series get the processor version of her voice.
#   - (also in v4.12.3) A damaged Miniconda download cache ("... appears to
#     be corrupted") is repaired automatically and the step retried once.
#   - (also in v4.12.2) A Python toolbox left broken by an earlier install
#     that stopped is rebuilt automatically, and an install folder that is
#     not a full path (for example just "Yes") is refused with a clear message.
#   - Her own built-in local model, no account needed. The very first
#     question is how Amadeus should think: A) a local model set up
#     automatically, or B) your own model / a cloud service (as before).
#     For A the installer looks at your graphics card and memory, picks the
#     Gemma 4 model that fits this PC, and downloads it (and llama.cpp, the
#     program that runs it) in the background while everything else
#     installs, resumable and checked against the official checksums.
#     Models live in <install folder>\models.
#   - Her voice downloads only the files it uses (~1.2 GB instead of ~6.5 GB,
#     and no ~13 GB leftover in the temp folder), also in the background;
#     her memory's search model (~1.2 GB) downloads during the install
#     instead of at her first start.
#   - "Install Amadeus.bat": download it and double-click it - it fetches
#     this installer and runs it (no PowerShell line to paste).
#   - No administrator needed: run it in a normal PowerShell window. Git,
#     Miniconda and FFmpeg install for your user only; Node.js, when
#     missing, goes into your own folder (%USERPROFILE%\.amadeus-tools\node).
#   - Faster: the project downloads only its latest version (~24 MB
#     instead of ~186 MB), and her model downloads alongside the rest.
#   - A calm screen: one progress box per step (the current package and its
#     download percentage) instead of hundreds of scrolling lines.
#   - install_log.txt now records EVERYTHING the helper programs print (pip,
#     conda, git, winget, npm), with their result codes - one file to send
#     if something goes wrong. It is saved as UTF-8.
#   - At the end it offers to start Amadeus right away.
#   - Her memory (about 1.3 GB) is set up during the install, in step 5 -
#     her first start no longer begins with that download.
#   - The app's logs are in a normal, visible "logs" folder inside the
#     project folder (they used to be in the hidden-looking .runtime\logs).
#   - Option B on a PC with a graphics card also installs llama.cpp (no
#     model): put a GGUF file in the models folder and choose Built-in in
#     Settings -> Connection to run it on this PC.
#
#  WHAT'S NEW IN v4.12.1 (October 2026, app v2.1.1):
#   - The voice engine (GPT-SoVITS) is pinned to the version Amadeus is
#     tested with. The installer used to take the voice engine's newest
#     version, and its October 2026 update made her voice take minutes per
#     line instead of seconds. An install that already got it is moved back
#     to the tested version on the next run (Amadeus' own settings,
#     conversations and the downloaded voice files stay).
#
#  WHAT'S NEW IN v4.12 (October 2026, app v2.1):
#   - Installs and updates the fork's main branch (it used to follow a
#     feature branch). An existing install from an older installer is moved
#     to main automatically when it holds nothing of your own.
#   - Installs e2k, the small offline model her voice uses to say English
#     words the Japanese way.
#   - An existing install updates even though the project's published
#     history was cleaned up once: a copy holding nothing of your own is
#     moved onto the new history, and your saved settings stay as they are.
#
#  WHAT'S NEW IN v4.11 (October 2026):
#   - The long package-download steps no longer run through a helper
#     program that could freeze on some Windows PCs without saying
#     anything. The installer now gives each job to the toolbox's own
#     Python directly - same packages, same results, and a stalled
#     download gives up after two minutes instead of freezing forever.
#     If a machine keeps its toolboxes in an unusual place, the old
#     helper route is still used as a fallback, so nothing can get worse
#     than before.
#   - If the right GPU engine is already installed, the installer now sees
#     it and skips the 2.5 GB download - re-runs on such machines move on
#     in seconds instead of minutes.
#   - The web interface setup skips a pointless background check, saving
#     a few seconds on fresh machines.
#
#  WHAT'S NEW IN v4.10 (October 2026):
#   - The installer can now put Amadeus in a folder of your choice: add
#     -InstallDir "C:\Some\Place" to the run command and everything lands
#     there instead. Without that, everything works exactly as before (your
#     user's Amadeus folder).
#
#  WHAT'S NEW IN v4.9 (October 2026):
#   - Her longest replies no longer get cut off: the built-in reply-size
#     limit is bigger now (this is what the "Output max tokens = 4096"
#     setting was working around - you can leave that box unticked).
#   - A rare glitch could leave her English text box showing a copy of
#     her Japanese line. The app now recognizes that (even when the line
#     contains a Western name, like yours) and falls back cleanly - and
#     writes what it saw to the log so the cause can be found. Teaching
#     you Japanese inside her English line is unaffected.
#   - If you pick a model the server does not know (for example a
#     ":batch" model, which only answers in bulk jobs hours later), the
#     error now says exactly that instead of a technical code - and the
#     Settings connection test now warns you about ":batch" names
#     before you save them.
#   - When a web search runs but finds nothing, she answers from her own
#     knowledge and says she could not verify it online (the same
#     honesty wording used when a search fails).
#
#  WHAT'S NEW IN v4.8 (October 2026):
#   - Her web search now works on fresh PCs. General web search runs through
#     a small search library (ddgs) that was missing from the install list,
#     so on a fresh machine she could only answer from her own knowledge -
#     and honestly said so. (Weather always worked: it uses its own data
#     feed and never needed this library.) Found by the fresh-VM test.
#     The install smoke test now also checks for it, so a missing search
#     library can never again hide silently.
#
#  WHAT'S NEW IN v4.7 (October 2026):
#   - If you were already using Amadeus, the installer now updates your
#     install properly. It no longer mistakes the files Amadeus writes on
#     your behalf (her saved connection, her personality notes) for
#     "unsaved work of yours" and refuses to update - found by the
#     fresh-VM test. Your saved values are kept either way: an update
#     only ever touches program files.
#
#  WHAT'S NEW IN v4.6 (October 2026):
#   - The fresh-install test found one more case where her first voice line
#     could come out silent: when a line contains Western-script words (the
#     name you typed in, "AI", ...), her voice engine needs a few small text
#     data files that a fresh PC does not have - and its automatic download
#     was looking for them under old file names, so it fetched the wrong
#     ones. The installer now pre-downloads those files (a few MB), and
#     Amadeus checks for them again every time she starts.
#
#  WHAT'S NEW IN v4.5 (October 2026):
#   - The fresh-install test found the voice engine crashing on launch on a
#     clean machine: its text processing needed jieba_fast, a package that
#     only ships as a source build (needs a C compiler most fresh PCs do
#     not have). The installer now applies the COMPLETE proven set of voice
#     patches (five files) to the GPT-SoVITS copy - the exact code the
#     voice engine is proven to run with, no compiler required.
#
#  WHAT'S NEW IN v4.4 (October 2026):
#   - Cleaner output: conda's "a newer version of conda exists" banners are
#     suppressed (harmless but confusing), and the steps no longer talk
#     about "your fork".
#   - The ALL DONE screen now says what Amadeus actually needs: a cloud
#     model service (e.g. OpenRouter or OpenAI) or a local model server
#     (e.g. KoboldCpp, Unsloth Desktop, NInfer, Ollama or vLLM) - and
#     points you to her introduction message, which walks you through
#     connecting it.
#
#  WHAT'S NEW IN v4.3 (October 2026):
#   - The installer no longer tries to connect Amadeus to a model server
#     while it installs (the fresh-install test showed that step could stop
#     the whole install). Connecting your model - local or cloud - happens
#     when Amadeus first opens, or any time in Settings -> Connection.
#
#  WHAT'S NEW IN v4.2 (October 2026):
#   - The voice engine no longer needs a C compiler on a fresh PC: its
#     Japanese text helper now installs as a prebuilt wheel (building the
#     original package from source fails on machines with modern CMake), and
#     if that one package is ever unavailable the install continues without
#     it - voice still works. Found by the fresh-install test.
#
#  WHAT'S NEW IN v4.1 (October 2026):
#   - Fixed the winget name for Miniconda: Anaconda renamed the package in
#     winget's catalog (the old "ContinuumAnalytics.Miniconda3" is gone,
#     which stopped fresh installs on machines with current winget). The
#     installer now tries the new name first, the old name second (for
#     machines whose winget still knows only the old one), and then its
#     official-download fallback - one of the three always delivers.
#
#  WHAT'S NEW IN v4 (October 2026):
#   - The Miniconda step is now bulletproof: if your PC's winget cannot
#     find or install Miniconda (seen on some fresh systems, e.g. Windows
#     Sandbox), the installer automatically falls back to Anaconda's own
#     official download - the same program, through a link that never
#     changes, with no extra steps for you.
#
#  WHAT'S NEW IN v3 (October 2026):
#   - Installs the long-term memory update: Amadeus remembers you across
#     conversations (her memory engine runs as its own helper program).
#   - The memory engine runs in its own newer Python setup, so it installs
#     cleanly on every machine.
#   - On a brand-new install she now "meets" you first: a short welcome,
#     then you connect her model, and she asks for your name.
#   - Newer Miniconda's terms-of-service check is handled automatically
#     (fixes installs that stopped at Step 5 on some machines).
#
#  WHAT'S NEW IN v2 (September 13, 2026):
#   - Installs YOUR fork (since v4.12 its main branch; local LLM support, multi-session
#     conversations, voice replay, connection test button, ...) instead of
#     the original project.
#   - Existing installs get gently updated from the fork when it is safe
#     (edited program files are saved in my-edits first).
#   - No longer overwrites backend/llm.py - the project now ships a smarter
#     one that re-finds your model server after Unsloth restarts.
#   - (Superseded in v4.3: the installer no longer auto-saves a model
#     server address - Amadeus asks for it when you first open her.)
#   - Updated package list + a startup smoke test for the backend.
#
#  HOW TO RUN (same every time - it picks up where it left off):
#   1) Save this file somewhere you remember, e.g. your Downloads folder.
#      (If you moved it elsewhere, put its real path in step 3.)
#   2) Windows key -> type "PowerShell" -> open it. (No administrator needed:
#      everything installs for your own user account. "Run as administrator"
#      still works too.)
#   3) Paste this ONE line and press Enter:
#        Set-ExecutionPolicy -Scope Process Bypass; & "$HOME\Downloads\install_windows.ps1"
#      (Optional: add  -InstallDir "E:\Some\Place"  at the end to install
#       somewhere other than your user's Amadeus folder.)
#   4) Wait. If it ever stops, send your helper the install_log.txt in the
#      folder you installed into.
# ============================================================================

param(
    # Optional: where to install. Example:
    #   .\install_windows.ps1 -InstallDir "C:\Some\Place"
    # Without it, the default (your user profile's "Amadeus" folder) is used.
    [string]$InstallDir = "",
    # ---- Test options (for the project's own test installs; testers never
    #      need them). They change only WHERE the code comes from and the
    #      NAMES of the Python environments - every step below runs the same.
    # Clone from a git repo on this PC instead of GitHub (no push needed).
    [string]$Source = "",
    # Which branch to install (default: the released one).
    [string]$Branch = "main",
    # Give this install its own Python environments (e.g. "test" ->
    # amadeus-test, amadeus-cm-test, GPTSoVits-test), so a test install never
    # touches the environments of another install on the same PC. Remembered
    # in the install folder: a re-run without it keeps the same suffix.
    [string]$EnvSuffix = "",
    # Pretend the graphics card has this much memory (GB), to walk through
    # every local-model tier on one PC. -1 = use the real card.
    [int]$SimulateVramGB = -1,
    # Same for normal memory (RAM, GB). -1 = the real amount.
    [int]$SimulateRamGB = -1,
    # Only look at this PC (graphics card, memory, disk) and print which
    # local model it would get - installs nothing, creates no folder.
    # Add -Json for machine-readable output (used by the project's tests).
    [switch]$HardwareCheckOnly,
    [switch]$Json,
    # Test: go through every built-in-model screen and write its settings
    # file, but download no model (the app then sees the model as missing).
    [switch]$SkipLlmDownload,
    # Test: ONLY the built-in-model screens + settings file (implies
    # -SkipLlmDownload): no programs, environments or project download.
    [switch]$LlmScreensOnly,
    [switch]$FromLauncher
)
$InstallerVersion = "v3.7.1"

# TUNABLES: additional disk space in GB, including unpacked programs.
$InstallGb = @{
    VoiceGpu = 6.0; VoiceCpu = 1.6; TorchGpuPeak = 2.6; TorchCpuPeak = 0.3
    AppEnv = 0.2; CmEnv = 0.2; MemoryVenv = 1.1; Embedder = 1.2
    VoiceModels = 1.3; Project = 0.5; NodeModules = 0.3
    Tools = 0.9; Git = 0.05; Node = 0.12; Ffmpeg = 0.35; Speech = 0.5
    Miniconda = 0.9; Llama = 0.8; Headroom = 0.10
}
# TUNABLE: how deep her deepest file sits below the install folder: the voice toolbox's longest file (178
# characters, measured 2026-12-01) + "\runtime\envs\GPTSoVits" + an update's ".amadeus-moving" staging name.
# Windows stops at 260 characters for a full path, so a longer folder gets a warning (finding #7).
$DeepestRuntimePath = 216
$MinicondaDownloadAttempts = 3
$MinicondaDownloadTimeoutSeconds = 3600
$TempCleanupAttempts = 4
$TempCleanupRetrySeconds = 10
$DiskDisplayScale = 10
# Set in step 2 when the PC's own Node.js could not run her web page and
# Amadeus' own copy is used instead (step 9 then sets the web page's parts up
# again with it).
$NodeSwitched = $false
$ErrorActionPreference = "Continue"
$ProgressPreference    = "SilentlyContinue"   # makes downloads noticeably faster
$InitialPath = $env:Path
# Newer Miniconda (25.1 and up - what this installer installs) ships a
# plugin that refuses to build environments unattended until Anaconda's
# channel Terms of Service are accepted (CondaToSNonInteractiveError).
# This variable tells that plugin to accept them automatically, so the
# install never stops waiting for a human. Older conda ignores it.
$env:CONDA_PLUGINS_AUTO_ACCEPT_TOS = "yes"

# An install folder must be a full path (D:\Amadeus, \\server\share\Amadeus).
# A bare word such as "Yes" typed after the command would otherwise become a
# folder inside wherever the window happens to be - C:\Windows\System32 in
# an Administrator window (2026-11 tester report).
# A folder path long enough that her deepest files would pass Windows' 260-character limit: say so before
# anything is installed or updated, and suggest a shorter folder (no full long-path rework, MH 2026-12-01).
function Show-LongPathWarning($dir){
    $length = ([string]$dir).TrimEnd('\').Length
    if ($length + $DeepestRuntimePath + $EnvSuffix.Length -lt 260) { return $false }
    Log ("  WARNING: this folder's path is long (" + $length + " characters). Windows stops at 260 characters for a " +
        "file's full path, and some of her files sit about " + $DeepestRuntimePath + " characters deep inside it, so " +
        "they may fail to install or update. A shorter folder is safer, e.g. run the installer again with " +
        "-InstallDir C:\Amadeus.") "Yellow"
    return $true
}

function Test-InstallDirOk($dir){
    return ([string]$dir -match '^[A-Za-z]:\\' -or [string]$dir -match '^\\\\[^\\]+\\[^\\]+')
}
if ($InstallDir -and -not (Test-InstallDirOk $InstallDir)) {
    Write-Host ""
    Write-Host ("INSTALL STOPPED: '" + $InstallDir + "' is not a full folder path.") -ForegroundColor Red
    Write-Host "Use a full path such as D:\Amadeus after -InstallDir, or leave -InstallDir out" -ForegroundColor Yellow
    Write-Host "to install in your user folder (" (Join-Path $env:USERPROFILE "Amadeus") ")." -ForegroundColor Yellow
    if (-not $FromLauncher) { Read-Host "Press Enter to close this window" | Out-Null }
    exit 1
}
# Her default folder is in the user folder. Miniconda cannot install into a path with letters outside plain
# English (C:\Users\Mueller written with a u-umlaut: Sandbox v3.4.0 x8), so such a user gets C:\Amadeus instead (MH 2026-12-02), unless
# their user folder already holds her. An explicit -InstallDir always wins.
function Get-DefaultInstallDir($userFolder, $systemDrive){
    $inUserFolder = Join-Path $userFolder "Amadeus"
    if ([string]$userFolder -notmatch '[^\x20-\x7E]') { return $inUserFolder }
    if (Test-Path -LiteralPath (Join-Path $inUserFolder "Amadeus-Project")) { return $inUserFolder }
    if (-not $systemDrive) { $systemDrive = "C:" }
    return (Join-Path ($systemDrive.TrimEnd('\') + '\') "Amadeus")
}
# The Amadeus help channel (one constant per script): every failure
# message ends with this line + the exact file to send.
$DiscordHelpUrl = "https://discord.gg/YxYkZPSVf3"
# The install drive must be a real disk that is there and takes files: a letter with nothing behind it (an
# empty DVD drive or card reader, an unplugged USB drive) stopped a tester with only "The device is not ready"
# (v3.4.0 report #1). Checked once before anything is written; the problem says which drive and what to do.
# Plain words for each kind of drive Windows reports.
$DriveKindWords = @{
    Fixed = "a hard drive"; Removable = "a USB stick or memory-card drive"; CDRom = "a CD/DVD drive"
    Network = "a network drive"; Ram = "a RAM drive"; NoRootDirectory = "not a drive on this PC"
    Unknown = "an unknown kind of drive"
}
# What Windows says about the drive that holds $dir (a UNC path \\server\share counts as a network drive).
function Get-InstallDriveFacts($dir){
    $root = [IO.Path]::GetPathRoot([string]$dir)
    if ($root -like '\\*') { return [pscustomobject]@{ Name = $root.TrimEnd('\'); Exists = $true; IsReady = $true; DriveType = "Network" } }
    try {
        $info = New-Object IO.DriveInfo $root
        return [pscustomobject]@{ Name = $info.Name.TrimEnd('\'); Exists = ($info.DriveType.ToString() -ne "NoRootDirectory")
            IsReady = $info.IsReady; DriveType = $info.DriveType.ToString() }
    } catch {
        return [pscustomobject]@{ Name = $root.TrimEnd('\'); Exists = $false; IsReady = $false; DriveType = "NoRootDirectory" }
    }
}
# Writes and deletes a tiny file in $dir (made if missing; removed again when the test fails and it was empty).
# Opened the same way as the install lock, so a drive that refuses that lock is caught here. "" = it worked.
function Test-InstallDriveWrite($dir){
    $made = -not (Test-Path -LiteralPath $dir)
    try {
        New-Item -ItemType Directory -Force -Path $dir -ErrorAction Stop | Out-Null
        $probe = Join-Path $dir (".amadeus-drive-check-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
        $stream = [IO.FileStream]::new($probe, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite,
            [IO.FileShare]::None, 1, [IO.FileOptions]::DeleteOnClose)
        try { $stream.WriteByte(65); $stream.Flush() } finally { $stream.Dispose() }
        if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe -Force -ErrorAction Stop }
        return ""
    } catch {
        $why = $_.Exception.Message
        if ($_.Exception.InnerException) { $why = $_.Exception.InnerException.Message }
        if ($made -and (Test-Path -LiteralPath $dir) -and -not (Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue)) {
            Remove-Item -LiteralPath $dir -Force -ErrorAction SilentlyContinue
        }
        return ([string]$why).Trim()
    }
}
# The problem with this drive in plain words, or "" when it is fine. $drive = Get-InstallDriveFacts' answer;
# $hasInstall = she already lives in this folder (an update: a network/RAM drive she already runs from only
# gets a warning, so updates keep working); $writeError = Test-InstallDriveWrite's answer ($null = not run yet).
function Get-InstallDriveProblem($drive, $hasInstall, $writeError){
    $name = $drive.Name
    $kind = $DriveKindWords[[string]$drive.DriveType]
    if (-not $kind) { $kind = $DriveKindWords.Unknown }
    if (-not $drive.Exists) { return ("Drive " + $name + " does not exist on this PC.") }
    if (-not $drive.IsReady) {
        return ("Drive " + $name + " is not ready. Windows says it is " + $kind + ", but there is no disk in it " +
            "or it is not connected (an empty DVD drive or card reader often has a letter like this).")
    }
    if ($drive.DriveType -eq "CDRom") { return ("Drive " + $name + " is " + $kind + ". Amadeus can't be installed on a CD or DVD.") }
    if (-not $hasInstall -and $drive.DriveType -in @("Network", "Ram", "Unknown", "NoRootDirectory")) {
        return ($name + " is " + $kind + ". Amadeus needs a drive inside this PC or plugged into it " +
            "(a hard drive or a USB drive), not a network, RAM or cloud drive.")
    }
    if ($writeError) {
        return ("The installer could not save a small test file on drive " + $name + " (" + $kind + "): " + $writeError +
            " The drive may be read-only or full, or it may be a cloud/virtual drive that can't hold Amadeus.")
    }
    return ""
}
# Stops the install with the drive problem, how to fix it and the help line (no install log exists yet).
function Stop-InstallDrive($problem){
    $systemDrive = if ($env:SystemDrive) { $env:SystemDrive.TrimEnd('\') } else { "C:" }
    Write-Host ""
    Write-Host ("INSTALL STOPPED: " + $problem) -ForegroundColor Red
    Write-Host ("To fix it: check the drive letter in File Explorer (This PC), or install on this PC's own disk: " +
        "run the same command again with -InstallDir " + $systemDrive + "\Amadeus at the end (or leave -InstallDir out).") -ForegroundColor Yellow
    Write-Host ("Need help? Ask on our Discord: " + $DiscordHelpUrl + " - and send a screenshot of this window.") -ForegroundColor Yellow
    if (-not $FromLauncher) { Read-Host "Press Enter to close this window" | Out-Null }
    exit 1
}
# $writeTest = $false: only ask Windows about the drive (writes nothing; runs as soon as the folder is known).
function Assert-InstallDrive($dir, $writeTest){
    $drive = Get-InstallDriveFacts $dir
    $hasInstall = $drive.Exists -and $drive.IsReady -and (Test-Path -LiteralPath ([IO.Path]::Combine($dir, "Amadeus-Project")))
    $problem = Get-InstallDriveProblem $drive $hasInstall $null
    if (-not $problem -and $writeTest) { $problem = Get-InstallDriveProblem $drive $hasInstall (Test-InstallDriveWrite $dir) }
    if ($problem) { Stop-InstallDrive $problem }
    if ($writeTest -and $drive.DriveType -in @("Network", "Ram", "Unknown")) {
        Write-Host ("  Note: Amadeus is on " + $DriveKindWords[[string]$drive.DriveType] + " (" + $drive.Name + "). " +
            "A drive inside this PC is safer.") -ForegroundColor Yellow
    }
}
$script:PlainFolderMoved = $false
if (-not $InstallDir) {
    $InstallDir = Get-DefaultInstallDir $env:USERPROFILE $env:SystemDrive
    $script:PlainFolderMoved = $InstallDir -ne (Join-Path $env:USERPROFILE "Amadeus")
}
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
Assert-InstallDrive $InstallDir $false
function Test-SamePath($a, $b){
    if (-not $a -or -not $b) { return $false }
    return [IO.Path]::GetFullPath($a).TrimEnd('\') -eq [IO.Path]::GetFullPath($b).TrimEnd('\')
}
function Get-InstallLayout($dir, $profile){
    $dir = [IO.Path]::GetFullPath($dir)
    $runtime = Join-Path $dir "runtime"
    # Short on purpose: pip builds packages several folders deep in here, and Windows without long paths
    # stops at 260 characters (a 32-character name broke the voice packages in the 2026-11-29 test).
    $scratch = Join-Path $dir ("downloads\.am" + [guid]::NewGuid().ToString("N").Substring(0, 6))
    return [pscustomobject]@{
        Runtime = $runtime
        LegacyTools = Join-Path $profile ".amadeus-tools"
        Tools = Join-Path $runtime "tools"
        Conda = Join-Path $runtime "miniconda3"
        Envs = Join-Path $runtime "envs"
        HfHome = Join-Path $runtime "cache\huggingface"
        Scratch = $scratch
        Temp = Join-Path $scratch "temp"
        Cache = Join-Path $scratch "cache"
    }
}
$LogPath    = Join-Path $InstallDir "install_log.txt"
# Set once step 6 has written voice_pip.log: a failure in the voice-package
# steps then sends that log with the install log too.
$VoicePipLog = $null
# Since v2.1 every install follows Amadeus-L's main branch. Installs made by
# older installers sit on the old feature branch; they are moved to main
# (Step 3) when they hold nothing of the user's own.
$ForkUrl       = "https://github.com/cmh95209/Amadeus-L.git"
$LegacyBranch  = "feature/character-memory-spike"
# The voice engine is PINNED to the version Amadeus is tested with (2026-08-18).
# Its newest version (October 2026: "V5" + a CUDA-graph rework) made her voice
# take minutes per line instead of seconds; an upgrade happens only after it
# is tested here (see the V5 evaluation on the roadmap).
$GptSovitsUrl    = "https://github.com/RVC-Boss/GPT-SoVITS.git"
$GptSovitsCommit = "48b1a0169a28582a8984402f82cf438d3bfa6aca"
# -Source: a local repo stands in for GitHub everywhere (first clone AND the
# update check on a re-run), so a re-run picks up new local commits.
if ($Source) { $ForkUrl = (Resolve-Path -LiteralPath $Source -ErrorAction SilentlyContinue).Path }

# The install log is UTF-8 (Windows' old default encoding turned Japanese text
# and pip's symbols into "?"). Log = screen + log; Write-LogOnly = log only
# (the full output of every outside program lands there - see Invoke-Tool).
$Utf8NoBom = New-Object Text.UTF8Encoding $false
function Write-LogLines($lines, $file = $LogPath){
    if (-not $lines -or -not $file) { return }
    try { [IO.File]::AppendAllText($file, (($lines -join "`r`n") + "`r`n"), $Utf8NoBom) } catch {}
}
function Log($msg, $color="Gray"){
    Write-Host $msg -ForegroundColor $color
    Write-LogLines @(("{0}  {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg))
}
function Write-LogOnly($msg){ Write-LogLines @(("{0}  {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg)) }

# The whole install in one bar (progress box at the top of the window);
# Invoke-Tool shows the current program's progress under it.
$TotalSteps = 11
function Step($n,$title){
    Log ""; Log ("==== STEP $n of $TotalSteps : $title ====") "Cyan"
    $ProgressPreference = "Continue"
    Write-Progress -Id 1 -Activity "Installing Amadeus" -Status ("Step $n of $TotalSteps : $title") `
        -PercentComplete ([int]([math]::Min(100, [math]::Max(0, $n) * 100 / $TotalSteps)))
}

# Windows command-line quoting for one argument list (the rules every
# Microsoft C program uses to split its command line back into arguments).
function Join-ProcessArgs([string[]]$list){
    $parts = foreach ($a in $list) {
        $a = [string]$a
        if ($a -ne "" -and $a -notmatch '[\s"]') { $a; continue }
        $sb = New-Object Text.StringBuilder
        [void]$sb.Append('"'); $bs = 0
        foreach ($ch in $a.ToCharArray()) {
            if ($ch -eq [char]'\') { $bs++; continue }
            if ($ch -eq [char]'"') { [void]$sb.Append(('\' * ($bs * 2 + 1)) + '"'); $bs = 0; continue }
            if ($bs) { [void]$sb.Append('\' * $bs); $bs = 0 }
            [void]$sb.Append($ch)
        }
        [void]$sb.Append(('\' * ($bs * 2)) + '"')
        $sb.ToString()
    }
    return ($parts -join ' ')
}

# Run one outside program (pip, conda, git, npm) the quiet way:
#  * EVERY line it prints goes into install_log.txt (and $ExtraLog), under a
#    ">>> label" heading, with its result code - so a tester's log always
#    shows WHY something failed, not only that it did;
#  * the screen gets one progress line instead of hundreds: pip's current
#    package + download percentage (its "raw" progress mode), git's own
#    percentages, else the label and the time so far;
#  * $LASTEXITCODE is the program's result code, as with a direct call, and
#    $script:LastToolTail holds its last 15 lines for error messages.
# Lines are read as they come (a carriage return counts as a line end, so
# git's in-place progress updates arrive live).
$script:LastToolTail = @()
$script:LastToolLines = @()
$script:LastToolInstalled = 0
function Invoke-Tool {
    param([string]$Label, [string]$Exe, [string[]]$Arguments = @(), [string]$ExtraLog = "", [switch]$LogOnly)
    $ProgressPreference = "Continue"
    $started = Get-Date
    $tail = New-Object Collections.Generic.Queue[string]
    $all = New-Object Collections.Generic.List[string]
    $buffer = New-Object Collections.Generic.List[string]
    $buffer.Add(("{0}  >>> {1}: {2} {3}" -f (Get-Date -Format 'HH:mm:ss'), $Label, $Exe, (Join-ProcessArgs $Arguments)))
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = Join-ProcessArgs $Arguments
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
    $psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"
    $psi.WorkingDirectory = (Get-Location).ProviderPath   # honours Push-Location
    try { $proc = [Diagnostics.Process]::Start($psi) }
    catch {
        $buffer.Add("      | could not start: " + $_.Exception.Message)
        Write-LogLines $buffer; Write-LogLines $buffer $ExtraLog
        $script:LastToolTail = @("could not start " + $Exe + ": " + $_.Exception.Message); $script:LastToolLines = $script:LastToolTail
        $global:LASTEXITCODE = 9009
        return
    }
    $count = 0; $current = ""; $pct = -1; $installed = 0; $lastDraw = [datetime]::MinValue
    $handle = {
        param($line)
        $t = $line.TrimEnd()
        if ($t -eq "") { return }
        if ($t -match '^Progress (\d+) of (\d+)$') {          # pip --progress-bar raw
            if ([double]$Matches[2] -gt 0) { $pct = [int](100 * [double]$Matches[1] / [double]$Matches[2]) }
            return                                            # not worth a log line
        }
        if ($t -match '^\s*(?<what>[A-Za-z][A-Za-z ]{2,30}):\s+(?<p>\d{1,3})%') {   # git / git-lfs
            $pct = [int]$Matches.p; $current = $Matches.what.Trim()
            if ($pct -lt 100) { return }                      # log each phase once, when done
        }
        elseif ($t -match '^Collecting (\S+)') { $count++; $current = $Matches[1]; $pct = -1 }
        elseif ($t -match '^\s*Downloading (\S+) \((.+)\)') { $current = "downloading " + $Matches[1] + " (" + $Matches[2] + ")"; $pct = 0 }
        elseif ($t -match '^Installing collected packages: (.+)$') { $current = "installing " + (($Matches[1] -split ',').Count) + " packages"; $pct = -1 }
        elseif ($t -match '^Successfully installed (.+)$') { $installed = (($Matches[1].Trim()) -split '\s+').Count }
        $buffer.Add("      | " + $t)
        $all.Add($t); $tail.Enqueue($t); while ($tail.Count -gt 15) { [void]$tail.Dequeue() }
    }
    $outTask = $proc.StandardOutput.ReadLineAsync(); $outDone = $false
    $errTask = $proc.StandardError.ReadLineAsync(); $errDone = $false
    while (-not ($outDone -and $errDone)) {
        $pending = @()
        if (-not $outDone) { $pending += $outTask }
        if (-not $errDone) { $pending += $errTask }
        [void][Threading.Tasks.Task]::WaitAny([Threading.Tasks.Task[]]$pending, 250)
        if (-not $outDone -and $outTask.IsCompleted) {
            $l = $outTask.Result
            if ($null -eq $l) { $outDone = $true } else { . $handle $l; $outTask = $proc.StandardOutput.ReadLineAsync() }
        }
        if (-not $errDone -and $errTask.IsCompleted) {
            $l = $errTask.Result
            if ($null -eq $l) { $errDone = $true } else { . $handle $l; $errTask = $proc.StandardError.ReadLineAsync() }
        }
        $now = Get-Date
        if (-not $LogOnly -and ($now - $lastDraw).TotalMilliseconds -ge 250) {
            $lastDraw = $now
            $secs = [int]($now - $started).TotalSeconds
            $elapsed = if ($secs -ge 60) { "{0} min {1} s" -f [int][math]::Floor($secs / 60), ($secs % 60) } else { "$secs s" }
            if ($count -gt 0) { $status = "Package " + $count + ": " + $current }
            elseif ($current) { $status = $current }
            else { $status = "working..." }
            $status = $status + "   (" + $elapsed + ")"
            if ($pct -ge 0) { Write-Progress -Id 2 -ParentId 1 -Activity $Label -Status $status -PercentComplete ([math]::Min(100, $pct)) }
            else { Write-Progress -Id 2 -ParentId 1 -Activity $Label -Status $status }
        }
        if ($buffer.Count -ge 50) { Write-LogLines $buffer; Write-LogLines $buffer $ExtraLog; $buffer.Clear() }
    }
    $proc.WaitForExit()
    $code = $proc.ExitCode
    if (-not $LogOnly) { Write-Progress -Id 2 -ParentId 1 -Activity $Label -Completed }
    $buffer.Add(("{0}  <<< {1}: exit {2} ({3} s)" -f (Get-Date -Format 'HH:mm:ss'), $Label, $code, [int]((Get-Date) - $started).TotalSeconds))
    Write-LogLines $buffer; Write-LogLines $buffer $ExtraLog
    $script:LastToolTail = $tail.ToArray()
    $script:LastToolLines = $all.ToArray()
    $script:LastToolInstalled = $installed
    $global:LASTEXITCODE = $code
}

# The last lines a failed program printed, for an error message.
function Get-ToolTail { return ($script:LastToolTail -join "`n") }

# Full path of a program on PATH (Invoke-Tool starts programs directly).
function Resolve-Exe($name){
    $c = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return $c.Source }
    return $name
}
# ---------- The app's language (multi-language, 2026-11-19) ----------
# One question: which language Amadeus' page and her translation use. The
# installer itself stays English; the answer is only saved as
# backend\language.txt (the app's own setting, changeable in Settings).
# Native names are \u escapes: this file must stay plain ASCII.
$InstallLanguages = @(
    @("en", "English", "English"), @("zh", "Simplified Chinese", "\u4e2d\u6587"),
    @("ja", "Japanese", "\u65e5\u672c\u8a9e"), @("ko", "Korean", "\ud55c\uad6d\uc5b4"),
    @("es", "Spanish", "Espa\u00f1ol"), @("fr", "French", "Fran\u00e7ais"),
    @("de", "German", "Deutsch"), @("pt", "Brazilian Portuguese", "Portugu\u00eas (Brasil)"),
    @("pt-pt", "European Portuguese", "Portugu\u00eas (Portugal)"),
    @("ru", "Russian", "\u0420\u0443\u0441\u0441\u043a\u0438\u0439"),
    @("ar", "Arabic", "\u0627\u0644\u0639\u0631\u0628\u064a\u0629"),
    @("hi", "Hindi", "\u0939\u093f\u0928\u094d\u0926\u0940"), @("ta", "Tamil", "\u0ba4\u0bae\u0bbf\u0bb4\u0bcd"),
    @("ms", "Malay", "Bahasa Melayu"), @("id", "Indonesian", "Bahasa Indonesia"),
    @("th", "Thai", "\u0e44\u0e17\u0e22"), @("vi", "Vietnamese", "Ti\u1ebfng Vi\u1ec7t")
)
$script:AppLanguage = ""
function Select-AppLanguage {
    if ($FromLauncher) { return }
    # A re-run keeps the language already saved (no question).
    if (Test-Path (Join-Path $InstallDir "Amadeus-Project\backend\language.txt")) { return }
    # No one typing (scripted runs, the project's tests): English, changeable in Settings.
    try { if ([Console]::IsInputRedirected) { return } } catch { return }
    try {
        Log ""
        Log "  Which language should Amadeus show (her page and the translation of her replies)?" "Cyan"
        for ($i = 0; $i -lt $InstallLanguages.Count; $i++) {
            $row = $InstallLanguages[$i]; $own = [regex]::Unescape($row[2])
            $label = if ($own -eq $row[1]) { $own } else { $own + "  (" + $row[1] + ")" }
            Write-Host ("  {0,2}) {1}" -f ($i + 1), $label)
        }
        $valid = 1..$InstallLanguages.Count | ForEach-Object { [string]$_ }
        $a = ""
        for ($t = 0; $t -lt 10; $t++) {
            $a = ([string](Read-Host "  Type a number and press Enter (just Enter = English)")).Trim()
            if (-not $a) { $a = "1" }
            if ($valid -contains $a) { break }
        }
        if (-not ($valid -contains $a)) { $a = "1" }
        $script:AppLanguage = $InstallLanguages[[int]$a - 1][0]
        Log ("  (language: " + $script:AppLanguage + ")")
    } catch { $script:AppLanguage = "" }
}
function Save-AppLanguage($proj){
    $path = Join-Path $proj "backend\language.txt"
    if (-not $script:AppLanguage -or (Test-Path $path) -or -not (Test-Path (Join-Path $proj "backend"))) { return }
    $names = ($InstallLanguages | ForEach-Object { $_[0] + " " + $_[1] }) -join ", "
    $text = $script:AppLanguage + "`n# Amadeus display language: change the code on the first line, save,`n" +
            "# then refresh the Amadeus page. Unknown or empty = English.`n# " + $names + "`n"
    try { [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false)) } catch {}
}

function Die($msg, $extraFile = $null){
    Stop-InstallRun
    Undo-InstallUpdate
    Log "" "Red"; Log ("INSTALL STOPPED: " + $msg) "Red"
    Log ("Need help? Ask on our Discord: " + $DiscordHelpUrl + " - and send the file " + $LogPath + ".") "Yellow"
    if ($extraFile -and (Test-Path $extraFile)) {
        Log ("  (and this one too: " + $extraFile + ")") "Yellow"
    }
    Copy-InstallLogToProject (Join-Path $InstallDir "Amadeus-Project")
    if (-not $FromLauncher) { Read-Host "Press Enter to close this window" | Out-Null }
    exit 1
}
# The installer's log, copied into the app's logs folder so it stays with her
# other logs (the launcher keeps the copy up to date on start). A problem
# copying it never stops the install.
function Copy-InstallLogToProject($proj){
    if (-not $LogPath -or -not (Test-Path $LogPath)) { return }
    if (-not $proj -or -not (Test-Path $proj)) { return }
    try {
        $logsDir = Join-Path $proj "logs"
        $destination = Join-Path $logsDir 'install_log.txt'
        Assert-OrdinaryPath $LogPath
        Assert-OrdinaryPath $destination
        if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory -Path $logsDir -Force | Out-Null }
        Copy-Item -LiteralPath $LogPath -Destination $destination -Force
        Log ("  Install log also copied to: " + $destination)
    } catch { }
}

# Install-history tunables.
$InstallHistoryLimit = 10
$InstallHistoryItems = 8
$InstallHistoryPattern = '^install_log_\d{4}-\d{2}-\d{2}_\d{6}\.txt$'

function Get-InstallHistoryDirectory {
    if (Test-Path -LiteralPath (Join-Path $proj '.git') -PathType Container) {
        return (Join-Path $proj 'logs\install-history')
    }
    return (Join-Path $InstallDir 'downloads\.install-history')
}

function Complete-InstallHistory($result){
    $marker = Join-Path $InstallDir 'downloads\.install-run'
    Assert-OrdinaryPath $marker
    Assert-OrdinaryPath $LogPath
    if (-not ([IO.File]::Exists($marker) -and [IO.File]::Exists($LogPath))) { return }
    $run = [IO.File]::ReadAllLines($marker)
    $stamp, $version, $kind = $run[0], $run[1], $run[2]
    if ($stamp -notmatch '^\d{4}-\d{2}-\d{2}_\d{6}$') { throw "The install history date is invalid." }
    $folder = Get-InstallHistoryDirectory
    $staged = Join-Path $InstallDir 'downloads\.install-history'
    $history = Join-Path $folder 'install-history.txt'
    $archived = Join-Path $folder "install_log_$stamp.txt"
    Assert-OrdinaryPath $history
    Assert-OrdinaryPath $archived
    Assert-OrdinaryPath $staged
    New-Item -ItemType Directory -Path $folder -Force -ErrorAction Stop | Out-Null
    if ($folder -ne $staged -and [IO.Directory]::Exists($staged)) {
        foreach ($file in (Get-ChildItem -LiteralPath $staged -File | Where-Object Name -Match $InstallHistoryPattern)) {
            $destination = Join-Path $folder $file.Name
            Assert-OrdinaryPath $file.FullName
            Assert-OrdinaryPath $destination
            Copy-Item -LiteralPath $file.FullName -Destination $destination -Force -ErrorAction Stop
            Remove-Item -LiteralPath $file.FullName -ErrorAction Stop
        }
        $stagedHistory = Join-Path $staged 'install-history.txt'
        Assert-OrdinaryPath $stagedHistory
        if ([IO.File]::Exists($stagedHistory)) {
            $prior = if ([IO.File]::Exists($history)) { [IO.File]::ReadAllLines($history) }
            $lines = @([IO.File]::ReadAllLines($stagedHistory) | Where-Object { $_ -cnotin $prior })
            if ($lines.Count) { [IO.File]::AppendAllLines($history, [string[]]$lines, $Utf8NoBom) }
            Remove-Item -LiteralPath $stagedHistory -ErrorAction Stop
        }
        if (-not @(Get-ChildItem -LiteralPath $staged -Force).Count) { [IO.Directory]::Delete($staged) }
    }
    Copy-Item -LiteralPath $LogPath -Destination $archived -Force -ErrorAction Stop
    # Unique first, then the cap (Select-Object -Unique -First caps BEFORE dropping repeats).
    $all = @([IO.File]::ReadLines($LogPath) | ForEach-Object {
        if ($_ -match '(Removed:|Left to remove:|Kept:) ([^(]+)') { "$($Matches[1]) $($Matches[2].Trim())" }
    } | Select-Object -Unique)
    $items = @($all | Select-Object -First $InstallHistoryItems)
    $summary = if ($items.Count) { $items -join ', ' } else { 'no outside cleanup reported' }
    if ($all.Count -gt $items.Count) { $summary += ", and $($all.Count - $items.Count) more (see the log)" }
    $when = [datetime]::ParseExact($stamp, 'yyyy-MM-dd_HHmmss', [Globalization.CultureInfo]::InvariantCulture)
    $key = "$($when.ToString('yyyy-MM-dd HH:mm:ss')) | $version | $kind |"
    if (-not [IO.File]::Exists($history) -or -not (Select-String -LiteralPath $history -SimpleMatch $key -Quiet)) {
        [IO.File]::AppendAllLines($history, [string[]]@("$key $result | $summary"), $Utf8NoBom)
    }
    Get-ChildItem -LiteralPath $folder -File | Where-Object Name -Match $InstallHistoryPattern |
        Sort-Object Name -Descending | Select-Object -Skip $InstallHistoryLimit | ForEach-Object {
            Assert-OrdinaryPath $_.FullName
            Remove-Item -LiteralPath $_.FullName -ErrorAction Stop
        }
    if ($folder -ne $staged) {
        $latest = Join-Path $proj 'logs\install_log.txt'
        Assert-OrdinaryPath $latest
        Copy-Item -LiteralPath $LogPath -Destination $latest -Force -ErrorAction Stop
    }
    Remove-Item -LiteralPath $marker -ErrorAction Stop
}

function Start-InstallHistory {
    $marker = Join-Path $InstallDir 'downloads\.install-run'
    Assert-OrdinaryPath $marker
    Assert-OrdinaryPath $LogPath
    if ([IO.File]::Exists($marker)) { Complete-InstallHistory 'interrupted' }
    $folder = Get-InstallHistoryDirectory
    $staged = Join-Path $InstallDir 'downloads\.install-history'
    $indexes = @((Join-Path $folder 'install-history.txt'), (Join-Path $staged 'install-history.txt') |
        Select-Object -Unique | Where-Object { Assert-OrdinaryPath $_; [IO.File]::Exists($_) })
    $time = Get-Date
    do {
        $stamp = $time.ToString('yyyy-MM-dd_HHmmss')
        # The index still reserves timestamps after an archive has been trimmed.
        $key = '^' + $time.ToString('yyyy-MM-dd HH:mm:ss') + ' \|'
        $time = $time.AddSeconds(1)
    } while ((Test-Path -LiteralPath (Join-Path $folder "install_log_$stamp.txt")) -or
             (Test-Path -LiteralPath (Join-Path $staged "install_log_$stamp.txt")) -or
             ($indexes.Count -and (Select-String -LiteralPath $indexes -Pattern $key -Quiet)))
    $kind = if (Test-Path -LiteralPath (Join-Path $proj '.git')) { 'update' } else { 'fresh' }
    New-Item -ItemType Directory -Path (Split-Path $marker -Parent) -Force -ErrorAction Stop | Out-Null
    [IO.File]::WriteAllText($LogPath, "", $Utf8NoBom)
    $lines = @($stamp, $InstallerVersion, $kind, "") -join [Environment]::NewLine
    Set-AtomicBytes $marker ($Utf8NoBom.GetBytes($lines))
    $script:InstallHistoryStarted = $true
    $script:InstallOutcome = 'failed'
}

function Mark-RepairHistory {
    $marker = Join-Path $InstallDir 'downloads\.install-run'
    Assert-OrdinaryPath $marker
    $run = [IO.File]::ReadAllLines($marker)
    $stamp, $version = $run[0], $run[1]
    $lines = @($stamp, $version, 'repair', "") -join [Environment]::NewLine
    Set-AtomicBytes $marker ($Utf8NoBom.GetBytes($lines))
}

function Refresh-Path($legacyTools = @(), $checkoutPaths = @()){
    $m = [Environment]::GetEnvironmentVariable("Path","Machine")
    $u = [Environment]::GetEnvironmentVariable("Path","User")
    $env:Path = "$m;$u;$InitialPath"
    # Amadeus' own portable programs (v4.13) are on no saved PATH: add them.
    $toolPaths = @()
    foreach ($base in (@($ToolsDir) + @($script:KeptToolRoots) + @($legacyTools) | Where-Object { $_ } | Select-Object -Unique)) {
        foreach ($sub in @("node", "git\cmd", "git-lfs", "ffmpeg\bin")) {
            $dir = Join-Path $base $sub
            if (Test-Path -LiteralPath $dir) { $toolPaths += $dir }
        }
    }
    $systemPath = $env:Path -split ';' | Where-Object {
        $entry = $_.Trim().Trim('"')
        $entry -and -not ($ExcludedToolRoots | Where-Object {
            try { (Test-SamePath $entry $_) -or (Test-PathUnder $entry $_) } catch { $false }
        } | Select-Object -First 1)
    }
    $env:Path = ($toolPaths + @($checkoutPaths) + @($systemPath)) -join ";"
}

function Start-InstallScratch($layout){
    $folders = @{
        TEMP = $layout.Temp; TMP = $layout.Temp; TMPDIR = $layout.Temp
        PIP_CACHE_DIR = Join-Path $layout.Cache "pip"
        UV_CACHE_DIR = Join-Path $layout.Cache "uv"
        npm_config_cache = Join-Path $layout.Cache "npm"
    }
    $downloads = Split-Path $layout.Scratch -Parent
    Assert-OrdinaryPath $downloads
    New-Item -ItemType Directory -Path $downloads -Force -ErrorAction Stop | Out-Null
    New-Item -ItemType Directory -Path $layout.Scratch -ErrorAction Stop | Out-Null
    New-Item -ItemType File -Path (Join-Path $layout.Scratch ".amadeus-installer") -ErrorAction Stop | Out-Null
    $script:ScratchEnvironment = @{}
    foreach ($name in @($folders.Keys) + @("CONDA_PKGS_DIRS", "CONDA_ALLOW_SOFTLINKS", "CONDA_REGISTER_ENVS")) {
        $script:ScratchEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
    }
    foreach ($name in $folders.Keys) {
        New-Item -ItemType Directory -Path $folders[$name] -Force -ErrorAction Stop | Out-Null
        [Environment]::SetEnvironmentVariable($name, $folders[$name], "Process")
    }
}

function Get-InstallerPython {
    $suffixFile = Join-Path $proj '.runtime\env_suffix.txt'
    Assert-OrdinaryPath $suffixFile
    $saved = if ([IO.File]::Exists($suffixFile)) { [IO.File]::ReadAllText($suffixFile).Trim() }
    $suffix = if ($saved -match '^-[A-Za-z0-9_]+$') { $saved } else { "" }
    $choices = @(
        Join-Path $Layout.Runtime '.update-python\python.exe'
        Join-Path (Join-Path $Layout.Envs "amadeus$suffix") 'python.exe'
        Read-RuntimePath $proj 'app_python.txt'
        Join-Path $Layout.Conda 'python.exe'
        Join-Path $DefaultCondaDir 'python.exe'
        Join-Path $LegacyCondaDir 'python.exe'
        Get-CondaCandidates $Layout.Conda $LegacyCondaDir $proj | ForEach-Object {
            Join-Path (Split-Path (Split-Path $_ -Parent) -Parent) 'python.exe'
        }
        (Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    )
    foreach ($candidate in ($choices | Where-Object { $_ } | Select-Object -Unique)) {
        try {
            Assert-OrdinaryPath $candidate
            if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
            & $candidate -I -S -B -c 'import argparse, ctypes, shutil, subprocess, sys; sys.exit(sys.version_info < (3, 9))' 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        } catch {}
    }
}

function Invoke-InstallState([string[]]$arguments){
    $helper = Join-Path $Layout.Runtime '.update-recovery.py'
    $python = Join-Path $Layout.Runtime '.update-python\python.exe'
    Assert-OrdinaryPath $helper
    Assert-OrdinaryPath $python
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { $python = Get-InstallerPython }
    if (-not $python) { throw "Could not find Python to recover the previous install." }
    $messages = @(& $python -I -S -B $helper @arguments 2>&1)
    $code = $LASTEXITCODE
    foreach ($line in $messages) { Log "$line" "Yellow" }
    if ($code -ne 0) { throw "The installer recovery checkpoint could not be processed." }
}

function Start-PartReplacement($path){
    Invoke-InstallState @('stage', $InstallDir, $path)
    return ($path + '.amadeus-update-new')
}

function Complete-PartReplacement($path){
    Invoke-InstallState @('swap', $InstallDir, $path)
}

function Save-UpdateRecoveryHelper($git, $proj, $target){
    $helper = Join-Path $Layout.Runtime '.update-recovery.py'
    $src = @(& $git -C $proj show "$($target):scripts/installer_state.py")
    if ($LASTEXITCODE -ne 0 -or -not $src.Count) { throw "The update does not contain its recovery helper." }
    Set-AtomicBytes $helper ($Utf8NoBom.GetBytes(($src -join [Environment]::NewLine) + [Environment]::NewLine))
}

function Begin-InstallUpdate {
    $git = Resolve-Exe 'git'
    $python = Get-InstallerPython
    if (-not $git -or -not $python) { throw "Could not start the update recovery checkpoint." }
    $helper = Join-Path $Layout.Runtime '.update-recovery.py'
    if (-not $script:RepairProjectFiles) { Save-UpdateRecoveryHelper $git $proj $updateRevision }
    $repair = @(& $git -C $proj show "$($updateRevision):scripts/runtime_repair.py")
    if ($LASTEXITCODE -ne 0 -or -not $repair.Count) { throw "The update does not contain its prefix repair helper." }
    $script:RuntimeRepairHelper = Join-Path $Layout.Runtime '.update-prefix-repair.py'
    Set-AtomicBytes $RuntimeRepairHelper ($Utf8NoBom.GetBytes(($repair -join [Environment]::NewLine) + [Environment]::NewLine))
    # A Windows process cannot reliably replace the prefix it is running from.
    & $python -I -S -B $helper prepare-python $InstallDir
    if ($LASTEXITCODE -ne 0) { throw "Could not prepare the update recovery interpreter." }
    $script:UpdateTransaction = $true
    $arguments = @('begin', $InstallDir, "$PID", $git, "$updateRevision")
    if ($script:RepairProjectFiles) { $arguments += 'repair' }
    Invoke-InstallState $arguments
}

function Undo-InstallUpdate {
    if (-not $script:UpdateTransaction) { return }
    $script:UpdateTransaction = $false
    try { Invoke-InstallState @('recover', $InstallDir, "$PID") }
    catch { Log "Update recovery will resume before the next start. $($_.Exception.Message)" "Red" }
}

function Stop-InstallRun {
    if (-not $script:ScratchEnvironment) { return }
    if ($script:DownloadsStarted) {
        Stop-BackgroundDownloads  # the resumable model files stay
        $script:DownloadsStarted = $false
    }
    foreach ($name in $script:ScratchEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $script:ScratchEnvironment[$name], "Process")
    }
    $script:ScratchEnvironment = $null
    Clear-InstallScratchDirectory $Layout.Scratch $TempCleanupAttempts
}

function Clear-InstallScratchDirectory($dir, [int]$attempts){
    for ($attempt = 1; $attempt -le $attempts; $attempt++) {
        try {
            Assert-OrdinaryPath $dir
            $marker = Join-Path $dir ".amadeus-installer"
            Assert-OrdinaryPath $marker
            if (Test-Path -LiteralPath $marker -PathType Leaf -ErrorAction Stop) {
                Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction Stop
            }
            return
        } catch {
            if ($attempt -eq $attempts) {
                Log ("  Could not clear temporary files in " + $dir + ".") "Yellow"
                return
            }
            Start-Sleep -Seconds $TempCleanupRetrySeconds
        }
    }
}

# v4.13.1: a Node.js found on the PC is used only when it can run her web
# page - version 20 or newer and not the 32-bit build. Returns $null when it
# is fine, else a short reason for the log. (2026-11-08, a tester: an old
# 32-bit Node.js in "Program Files (x86)" was accepted; its npm 6 opened a
# bare command prompt instead of starting the web page, so every start
# ended with "WebUI did not become ready".)
function Get-NodeProblem($nodeExe){
    if (-not $nodeExe) { return "it was not found" }
    $out = ""
    try { $out = (& $nodeExe -p "process.versions.node + ' ' + process.arch" 2>$null | Out-String).Trim() } catch { $out = "" }
    if ($out -notmatch '^(\d+)\.\d+\.\d+ (\S+)$') { return "it does not run" }
    $major = [int]$Matches[1]
    $arch = $Matches[2]
    if ($major -lt 20) { return ("its version " + ($out -split ' ')[0] + " is too old (20 or newer is needed)") }
    if ($arch -eq "ia32") { return "it is the 32-bit version" }
    return $null
}

# Which Node.js her web page's parts (frontend\node_modules) were set up
# with: main version + processor type, e.g. "node24 x64". Some of those
# parts are made for one exact Node.js type, so a change means setting them
# up again. $null when node does not run.
function Get-NodeId($nodeExe){
    $out = ""
    try { $out = (& $nodeExe -p "'node' + process.versions.node.split('.')[0] + ' ' + process.arch" 2>$null | Out-String).Trim() } catch { $out = "" }
    if ($out -match '^node\d+ \S+$') { return $out }
    return $null
}

# v4.13.4: an existing Miniconda must be new enough. Below 4.9 conda has no
# `conda run --no-capture-output`, which starts her voice engine - it never
# worked with Amadeus. Below 23.10 (the first with the fast "libmamba" solver
# as standard) it is used only by an install that already has its Python
# environments there and works; a NEW install gets Amadeus' own copy, the
# same way as an old Node.js (Get-NodeProblem).
$CondaMinWorking = [version]"4.9"
$CondaMinNew     = [version]"23.10"

# "conda 24.11.3" -> [version] 24.11, or $null when it does not run.
function Get-CondaVersion($condaExe){
    if (-not (Test-Path -LiteralPath $condaExe -PathType Leaf)) { return $null }
    $out = ""
    try { $out = (& $condaExe --version 2>&1 | Out-String).Trim() } catch { $out = "" }
    if ($out -match 'conda\s+(\d+)\.(\d+)') { return [version]($Matches[1] + "." + $Matches[2]) }
    return $null
}

# $null when that conda can be used, else a short reason for the log.
function Get-CondaProblem($ver, [bool]$hasAmadeusEnvs){
    if (-not $ver) { return "it does not run" }
    if ($ver -lt $CondaMinWorking) { return ("its version " + [string]$ver + " is too old (" + [string]$CondaMinNew + " or newer is needed)") }
    if ($ver -lt $CondaMinNew -and -not $hasAmadeusEnvs) { return ("its version " + [string]$ver + " is too old for a new install (" + [string]$CondaMinNew + " or newer is needed)") }
    return $null
}

# Does that conda already hold Amadeus' Python environments (an earlier,
# working install)? Its own envs folder, or the per-user one conda uses when
# its folder is not writable.
function Test-CondaHasAmadeusEnvs($condaRoot){
    foreach ($dir in @($Layout.Envs, (Join-Path $condaRoot "envs"), (Join-Path $env:USERPROFILE ".conda\envs"))) {
        if (-not (Test-Path -LiteralPath $dir)) { continue }
        foreach ($e in @(Get-ChildItem -LiteralPath $dir -Directory -Filter "amadeus*" -ErrorAction SilentlyContinue)) {
            if (Test-Path (Join-Path $e.FullName "python.exe")) { return $true }
        }
    }
    return $false
}

function Get-CondaCandidates($ownDir, $legacyDir, $proj){
    $defaultDir = Join-Path $env:USERPROFILE "miniconda3"
    $spots = @($legacyDir, $defaultDir,
        (Join-Path $env:LOCALAPPDATA "miniconda3"),
        (Join-Path $env:LOCALAPPDATA "Continuum\miniconda3"),
        (Join-Path $env:ProgramData "miniconda3"),
        (Join-Path $env:USERPROFILE "anaconda3"),
        (Join-Path $env:USERPROFILE "miniforge3"))
    $paths = @((Join-Path $ownDir "Scripts\conda.exe"), (Read-RuntimePath $proj "conda_exe.txt"))
    $paths += @($spots | ForEach-Object { Join-Path $_ "Scripts\conda.exe" })
    $paths += @($env:CONDA_EXE, (Resolve-Exe "conda.exe"))
    return @($paths | Where-Object { $_ -and [IO.Path]::IsPathRooted($_) -and (Test-Path -LiteralPath $_ -PathType Leaf) } | Select-Object -Unique)
}

function Get-InstallCondaCandidates {
    Get-CondaCandidates $Layout.Conda $LegacyCondaDir $proj | Where-Object {
        -not $preferOwnConda -or (Test-PathUnder $_ $Layout.Conda)
    }
}

function Find-UsableConda($candidates){
    foreach ($exe in $candidates) {
        $found = Split-Path (Split-Path $exe -Parent) -Parent
        $foundVer = Get-CondaVersion $exe
        Write-LogOnly ("  Existing conda: " + $exe + " version " + $foundVer)
        $condaProblem = Get-CondaProblem $foundVer (Test-CondaHasAmadeusEnvs $found)
        if (-not $condaProblem) { return $exe }
        Log ("  Amadeus could not use Miniconda at " + $found + " because " + $condaProblem + ".") "Yellow"
    }
}

# Install Miniconda (Anaconda's official "-latest" download) into $dest, for
# this user only, without registering the private copy or adding shortcuts.
# The silent installer wants /D= LAST and WITHOUT quotes (also with spaces).
# Returns $true when $dest\Scripts\conda.exe is there afterwards.
function Get-MinicondaArgs($dest){ return ("/S /InstallationType=JustMe /NoRegistry=1 /RegisterPython=0 /AddToPath=0 /NoShortcuts=1 /D=" + $dest) }
function Install-MinicondaDirect($dest, $failureColor = "Red"){
    $mcUrl = "https://repo.anaconda.com/miniconda/Miniconda3-latest-Windows-x86_64.exe"
    $mcExe = Join-Path $env:TEMP "Miniconda3-latest-Windows-x86_64.exe"
    try {
        Log "  Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)..."
        Log ("  from: " + $mcUrl)
        for ($attempt = 1; $attempt -le $MinicondaDownloadAttempts; $attempt++) {
            try {
                Invoke-WebRequest $mcUrl -OutFile $mcExe -UseBasicParsing -TimeoutSec $MinicondaDownloadTimeoutSeconds -ErrorAction Stop
                break
            } catch {
                if ($attempt -eq $MinicondaDownloadAttempts) { throw }
                Log "  The Miniconda download was interrupted. Trying again shortly..." "Yellow"
                Start-Sleep -Seconds $DownloadRetryDelaySeconds
            }
        }
        Log ("  Installing Miniconda into " + $dest + " ...")
        New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent) -ErrorAction Stop | Out-Null
        Start-Process -Wait -WindowStyle Hidden $mcExe -ArgumentList (Get-MinicondaArgs $dest) -ErrorAction Stop
    } catch {
        Log ("  Miniconda download/install failed: " + $_.Exception.Message) $failureColor
    } finally {
        Remove-Item $mcExe -Force -ErrorAction SilentlyContinue
    }
    return [bool](Get-CondaVersion (Join-Path $dest "Scripts\conda.exe"))
}

# Prove a folder is a COMPLETE clone by checking that these files exist inside it.
function Test-Complete($dest, $markers){
    foreach ($m in $markers) { if (-not (Test-Path (Join-Path $dest $m))) { return $false } }
    return $true
}

# Download a git repo, but skip it if already complete, and clean up any
# half-finished folder from an interrupted previous attempt before retrying.
# v2.1 (2026-10): the project's published history was rewritten once (to
# take personal details out of old commits), so an existing install can no
# longer fast-forward. Move it onto the new history ONLY when the copy holds
# nothing of the user's own: every commit it has that the new branch lacks
# was published by this project, and the two still share the original
# project's history. The personal settings files (pattern $personalRx) keep
# the user's version. Returns $true when moved. Run inside the project folder.
function Test-RewrittenHistory($proj, $target){
    $git = Resolve-Exe 'git'
    & $git -C $proj merge-base HEAD $target 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { return $false }
    $authors = & $git -C $proj log --format=%an "$target..HEAD" 2>$null
    return ($LASTEXITCODE -eq 0 -and -not ($authors | Where-Object { $_ -notin @("cmh95209", "Amadeus Local Build") }))
}

# A failed download (Git LFS "[404] Object does not exist on the server", no network) is not a local change.
$DownloadFailedText = "A download failed: check your internet connection and run the update again (nothing was changed)."
$script:ProjectGitErrors = ""
function Test-DownloadFailure($text){
    return ([string]$text -match '(?i)smudge error|error downloading|object does not exist on the server|\[[45]\d\d\]|could not resolve host|unable to access|failed to connect|connection (timed out|refused|reset)|operation timed out|network is unreachable|external filter .*failed|batch response|rpc failed|early eof|tls handshake')
}

function Move-ToRewrittenHistory($target, $personalRx){
    if (-not (Test-RewrittenHistory (Get-Location).ProviderPath $target)) { return $false }
    $saved = @{}
    foreach ($f in (& git diff --name-only HEAD 2>$null | Where-Object { $_ -match $personalRx })) {
        $saved[$f] = [IO.File]::ReadAllBytes((Join-Path (Get-Location) $f))
        & git checkout -- $f 2>$null | Out-Null
    }
    $script:ProjectGitErrors += (& git reset --keep $target 2>&1 | Out-String)
    $ok = ($LASTEXITCODE -eq 0)
    foreach ($f in $saved.Keys) { [IO.File]::WriteAllBytes((Join-Path (Get-Location) $f), $saved[$f]) }
    return $ok
}

# ---------- new default personality + voice rules (v3.0) ----------
# On an update, right after the A/B question: when a NEWER version is coming
# (this copy's commit differs from the newest one) and her personality or
# voice rules differ from that version's defaults, the user is asked whether
# to replace them (Y: the current ones go to Amadeus-Project\backups\ first;
# N: kept - Settings still offers the new default with one click). Applied in
# step 3, only after the update really happened. The texts are compared like
# the app does (backend/defaults_refresh.py normalize: line ends, trailing
# spaces, outer blank lines).
$DefaultsFiles = @(
    @{ name = "personality"; label = "her personality"; user = "backend\data\personality.txt" },
    @{ name = "voice"; label = "her voice rules"; user = "backend\data\voice_ja.txt" }
)

function ConvertTo-NormalText($text){
    if ($null -eq $text) { return $null }
    $lines = (($text -replace "`r`n", "`n") -split "`n") | ForEach-Object { $_.TrimEnd() }
    return ($lines -join "`n").Trim()
}

# A file of a commit as UTF-8 text, or $null (raw bytes: PowerShell's own
# reading of a program's output would garble her Japanese lines).
function Get-GitFileText($dir, $spec){
    $git = Resolve-Exe "git"
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $git
        $psi.Arguments = Join-ProcessArgs @("-C", $dir, "show", $spec)
        $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true; $psi.CreateNoWindow = $true
        $p = [System.Diagnostics.Process]::Start($psi)
        $ms = New-Object System.IO.MemoryStream
        $p.StandardOutput.BaseStream.CopyTo($ms)
        $p.StandardError.ReadToEnd() | Out-Null
        $p.WaitForExit()
        if ($p.ExitCode -ne 0) { return $null }
        return (New-Object System.Text.UTF8Encoding $false).GetString($ms.ToArray())
    } catch { return $null }
}

# The new version's default for one file: the personality's default file,
# and the voice rules' DEFAULT_VOICE_BLOCK inside ja_voice.py.
function Get-NewDefaultText($proj, $rev, $name){
    if ($name -eq "personality") { return (Get-GitFileText $proj ($rev + ":backend/data/personality.default.txt")) }
    $code = Get-GitFileText $proj ($rev + ":backend/ja_voice.py")
    if (-not $code) { return $null }
    $m = [regex]::Match($code, 'DEFAULT_VOICE_BLOCK = r"""(.*?)"""', [System.Text.RegularExpressions.RegexOptions]::Singleline)
    if (-not $m.Success) { return $null }
    return $m.Groups[1].Value
}

# The project moved from cmh95209/Amadeus-Project to cmh95209/Amadeus-L
# (2026-11-21). Installs made before that remember the old address in their
# 'fork' (and first-clone 'origin') remote. GitHub forwards it, but an update
# switches them to the new one. Any other address is left alone.
function Update-MovedRemotes($gitExe, $proj){
    foreach ($remote in @("fork", "origin")) {
        $url = (& $gitExe -C $proj config --get-all "remote.$remote.url" 2>$null | Select-Object -First 1 | Out-String).Trim()
        if ($url -match '^https://github\.com/cmh95209/Amadeus-Project(\.git)?/?$') {
            Invoke-Tool "Updating the Amadeus Git remote" $gitExe @("-C", $proj, "remote", "set-url", $remote, $ForkUrl) -LogOnly
        }
    }
}

function Get-ProjectUpdateTarget($proj){
    $git = Resolve-Exe 'git'
    if ($git -eq 'git') { return }
    if (-not $Source) {
        Invoke-Tool 'Adding the Amadeus Git remote' $git @('-C', $proj, 'remote', 'add', 'fork', $ForkUrl) -LogOnly
        Update-MovedRemotes $git $proj
    }
    if ($Source -or ($FromLauncher -and $Branch -ne 'main')) {
        $remote = if ($Source) { $ForkUrl } else { 'fork' }
        $target = 'FETCH_HEAD'
        Invoke-Tool 'Fetching the Amadeus update' $git @('-C', $proj, 'fetch', $remote, "refs/heads/$Branch") -LogOnly
    } else {
        $target = "fork/$Branch"
        Invoke-Tool 'Fetching the Amadeus update' $git @('-C', $proj, 'fetch', 'fork', $Branch) -LogOnly
    }
    if ($LASTEXITCODE -eq 0) { return $target }
}

function Get-ProjectRevision($proj, $ref){
    $git = Resolve-Exe 'git'
    $value = (& $git -C $proj rev-parse --verify ($ref + '^{commit}') 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $value -match '^(?:[0-9a-f]{40}|[0-9a-f]{64})$') { return $value }
}

# The user has a file of their own where the update brings a new one.
function Test-ProjectUpdateClash($git, $proj, $target){
    foreach ($name in @(& $git -C $proj -c core.quotePath=false diff --name-only --no-renames --diff-filter=A HEAD $target 2>$null)) {
        if ($name -and (Test-Path -LiteralPath (Join-Path $proj $name.Trim('"')))) { return $true }
    }
    return $false
}

function Get-ProjectUpdateDecision($proj, $target, [switch]$AllowRepair){
    # App settings may be dirty. Other tracked edits must stay with their checkout.
    $personal = "(^|/)((llm_server|llm_model|personality|api_key|chatgpt_model|chatgpt_reasoning)\.txt|chatgpt_(auth|settings)\.json|memory_bridge\.secret)$"
    $decision = @{ Action = 'skip'; Reason = 'Could not check the existing Amadeus checkout.'; Personal = $personal; Repair = $false }
    if (-not (Test-Path -LiteralPath (Join-Path $proj '.git'))) {
        $decision.Reason = 'This project has no Git checkout to update.'
        return $decision
    }
    $git = Resolve-Exe 'git'
    if ($git -eq 'git') {
        $decision.Reason = 'Git is needed to check this existing project before updating it.'
        return $decision
    }
    $current = (& $git -C $proj rev-parse --abbrev-ref HEAD 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $current) { return $decision }
    $sameBranch = $current -eq $Branch -or ($FromLauncher -and $Branch -ne 'main' -and $current -eq 'main')
    $switchBranch = -not $sameBranch -and ($current -eq $LegacyBranch -or
        ($current -eq 'HEAD' -and $Branch -eq 'main' -and (& $git -C $proj describe --tags --exact-match HEAD 2>$null) -match '^v\d'))
    if (-not ($sameBranch -or $switchBranch)) {
        $decision.Reason = "This folder is on branch '$current'. The requested update is on '$Branch'."
        return $decision
    }
    $status = & $git -C $proj status --porcelain --untracked-files=no --ignore-submodules=none 2>$null
    if ($LASTEXITCODE -ne 0) { return $decision }
    # A missing file does not stop Git. The repair already tried to put it back.
    if (-not $AllowRepair) { $status = $status | Where-Object { $_ -notmatch '^ D ' } }
    if (($AllowRepair -and $target -and (Test-ProjectUpdateClash $git $proj $target)) -or
        ($status | Where-Object { $_ -notmatch '^[ MADT][ MADT] ' -or $_ -match '^AA|^DD' -or $_.Substring(3).Trim('"') -notmatch $personal })) {
        $decision.Reason = 'This folder has unsaved local changes.'
        if (-not ($AllowRepair -and $target)) { return $decision }
        try {
            Save-UpdateRecoveryHelper $git $proj $target
            Invoke-InstallState @('check-dirty', $InstallDir, $git, 'HEAD', $target)
            $decision.Repair = $true
        } catch {
            Log $_.Exception.Message "Yellow"
            return $decision
        }
    }
    if (-not $target) {
        $decision.Reason = 'Could not fetch the Amadeus update.'
        return $decision
    }
    if (-not $switchBranch) {
        & $git -C $proj merge-base --is-ancestor HEAD $target 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $decision.Action = 'fast-forward'; return $decision }
        & $git -C $proj merge-base --is-ancestor $target HEAD 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $decision.Reason = 'This folder is ahead of the requested revision.'
            return $decision
        }
    }
    if (Test-RewrittenHistory $proj $target) {
        $decision.Action = if ($switchBranch) { 'switch' } else { 'rewritten-history' }
    } else { $decision.Reason = 'Could not fast-forward this project. It has commits of its own or no shared history.' }
    return $decision
}

function Test-ProjectUpdateBeforeMigration($proj, $target, [switch]$AllowRepair){
    $decision = Get-ProjectUpdateDecision $proj $target -AllowRepair:$AllowRepair
    if ($decision.Action -ne 'skip') {
        if ($AllowRepair) { $script:RepairProjectFiles = $decision.Repair }
        return $true
    }
    Step 3 "Checking the Amadeus project"
    Log ("  " + $decision.Reason) "Yellow"
    Log "The update did not apply. Her program files stay where they are."
    Copy-InstallLogToProject $proj
    return $false
}

# The labels of the files a coming update would change, or @() (no install
# yet, already the newest version, the check failed, or nothing differs).
function Get-DefaultsToOffer($proj, $target){
    if (-not (Test-Path (Join-Path $proj ".git"))) { return @() }
    Refresh-Path @($recordedTools, $Layout.LegacyTools)   # Amadeus' own portable git, when that is the one this PC has
    if (-not $target) { $target = Get-ProjectUpdateTarget $proj }
    if (-not $target) { return @() }
    $git = Resolve-Exe "git"
    $head = (& $git -C $proj rev-parse HEAD 2>$null | Out-String).Trim()
    $newest = (& $git -C $proj rev-parse $target 2>$null | Out-String).Trim()
    if (-not $newest -or $head -eq $newest) { return @() }
    $offer = @()
    foreach ($f in $DefaultsFiles) {
        $path = Join-Path $proj $f.user
        if (-not (Test-Path -LiteralPath $path)) { continue }
        $new = Get-NewDefaultText $proj $newest $f.name
        if ($null -eq $new) { continue }
        $mine = [IO.File]::ReadAllText($path, (New-Object System.Text.UTF8Encoding $false))
        if ((ConvertTo-NormalText $mine) -ne (ConvertTo-NormalText $new)) { $offer += $f.label }
    }
    return $offer
}

# The question (after the A/B one). $true = replace them in step 3.
function Confirm-NewDefaults($proj, $target){
    if ($FromLauncher) { return $false }
    $offer = @(Get-DefaultsToOffer $proj $target)
    if ($offer.Count -eq 0) { return $false }
    Log ""
    Log "  ============================================================" "Cyan"
    Log ("   IMPORTANT: this update brings new versions of " + ($offer -join " and ")) "Cyan"
    Log "   with lots of improvements." "Cyan"
    Log "" "Cyan"
    Log "   If you choose Y, your current versions are REPLACED by the" "Cyan"
    Log "   new defaults. They are saved first in a new folder inside" "Cyan"
    Log ("     " + (Join-Path $proj "backups")) "Cyan"
    Log "   (copy anything you want back from there)." "Cyan"
    Log "" "Cyan"
    Log "   Choose N to keep your own versions. You can still switch to" "Cyan"
    Log "   the new defaults later in Settings, with one click." "Cyan"
    Log "  ============================================================" "Cyan"
    return ((Read-Answer "Replace them with the new defaults? Type Y (yes) or N (no, keep mine)" @("Y","N")) -eq "Y")
}

# Step 3, after the update: save the current files, then put the new
# defaults in place (the voice rules are removed - the app rebuilds them from
# its new default, closeness levels included, when she starts).
function Apply-NewDefaults($proj){
    $stamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
    $dir = Join-Path $proj ("backups\" + $stamp)
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $saved = @()
    foreach ($f in $DefaultsFiles) {
        $path = Join-Path $proj $f.user
        if (Test-Path -LiteralPath $path) {
            Copy-Item -LiteralPath $path -Destination (Join-Path $dir (Split-Path $f.user -Leaf)) -Force
            $saved += (Split-Path $f.user -Leaf)
        }
    }
    $note = "Saved by the Amadeus installer on " + (Get-Date) + " before her new defaults were put in place.`r`n`r`n" +
            "  personality.txt -> backend\data\personality.txt  (her personality)`r`n" +
            "  voice_ja.txt    -> backend\data\voice_ja.txt     (her voice rules)`r`n`r`n" +
            "To go back to your version: close Amadeus, copy the file back to that place, start Amadeus again.`r`n" +
            "(Or copy just the parts you want into her Settings - Personality and mood.)`r`n"
    Write-Utf8File (Join-Path $dir "README.txt") $note
    $default = Join-Path $proj "backend\data\personality.default.txt"
    if (Test-Path -LiteralPath $default) { Copy-Item -LiteralPath $default -Destination (Join-Path $proj "backend\data\personality.txt") -Force }
    Remove-Item -LiteralPath (Join-Path $proj "backend\data\voice_ja.txt") -Force -ErrorAction SilentlyContinue
    Log ("  Her new default personality and voice rules are in place. Your previous versions (" + ($saved -join ", ") + ") are in: " + $dir) "Green"
}

# $shallow (v4.13): only the latest version, not the whole history (the
# project: ~24 MB instead of ~186 MB). Updates still work - a later fetch
# brings just the new commits on top.
function Ensure-Clone($url, $dest, $branch, $markers, $shallow = $false){
    $leaf = Split-Path $dest -Leaf
    if (Test-Complete $dest $markers) { Log ("  Already have " + $leaf + " - skipping download.") "Yellow"; return }
    $target = $dest
    $staging = $script:UpdateTransaction -and $leaf -eq 'GPT-SoVITS'
    if ($staging) { $dest = Start-PartReplacement $target }
    elseif (Test-Path $dest) {
        Log ("  Found an incomplete " + $leaf + " folder from a previous attempt - removing it.") "Yellow"
        Remove-Item -Recurse -Force $dest -ErrorAction SilentlyContinue
        if (Test-Path $dest) { throw ("Could not remove the old " + $leaf + " folder. Close any program using it and run the installer again.") }
    }
    $gitArgs = @('-c', 'filter.lfs.process=git-lfs filter-process', '-c', 'filter.lfs.required=true', 'clone', '--progress')
    if ($branch) { $gitArgs += @("-b", $branch) }
    if ($shallow -and -not (Test-Path -LiteralPath $url)) { $gitArgs += @("--depth", "1") }   # a local -Source copies anyway
    Invoke-Tool ("Downloading " + $leaf) (Resolve-Exe "git") ($gitArgs + @($url, $dest))
    if ($LASTEXITCODE -ne 0) { throw ("Could not download " + $leaf + ". Check your internet connection, then run the installer again.`n" + (Get-ToolTail)) }
    if (-not (Test-Complete $dest $markers)) { throw ("Downloaded " + $leaf + " but it looks incomplete. Run the installer again to retry.") }
    if ($staging) { Complete-PartReplacement $target }
    Log ("  Downloaded " + $leaf + ".") "Green"
}

# Put the voice engine copy on the tested version ($GptSovitsCommit) - a
# fresh download AND an existing install made by an older installer (which
# took whatever upstream had published that day). The switch discards the
# copy's changed files: this project's voice patches (re-applied right after,
# in Step 4) and the engine's own settings file, which goes back to the
# tested original (a newer engine adds entries the tested one does not
# know). Downloaded model files are not tracked by git and stay untouched.
function Set-GptSovitsVersion($dest, $commit){
    $git = Resolve-Exe "git"
    $head = (& $git -C $dest rev-parse HEAD 2>$null | Out-String).Trim()
    if ($head -eq $commit) { Log "  Voice engine is on the tested version." "Green"; return }
    Log ("  Switching the voice engine to the tested version (" + $commit.Substring(0, 7) + ")...") "Yellow"
    & $git -C $dest cat-file -e ($commit + "^{commit}") 2>$null
    if ($LASTEXITCODE -ne 0) {
        Invoke-Tool "Fetching the tested voice engine version" $git @("-C", $dest, "fetch", "--progress", "origin", $commit)
        if ($LASTEXITCODE -ne 0) { throw ("Could not download the tested voice engine version. Check your internet connection, then run the installer again.`n" + (Get-ToolTail)) }
    }
    Invoke-Tool "Switching the voice engine version" $git @("-C", $dest, "checkout", "--force", "--quiet", $commit)
    $now = (& $git -C $dest rev-parse HEAD 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $now -ne $commit) { throw ("Could not switch the voice engine to its tested version.`n" + (Get-ToolTail)) }
    Log ("  Voice engine switched to the tested version (was " + $(if ($head) { $head.Substring(0, [Math]::Min(7, $head.Length)) } else { "unknown" }) + ").") "Green"
}

# The folder of a named conda environment, read from `conda env list` lines
# ("name  [*]  path"; the path may hold spaces), or $null.
function Find-EnvPathIn($lines, $name){
    foreach ($line in @($lines)) {
        $m = [regex]::Match([string]$line, '^(\S+)\s+(?:\*\s+)?(\S.*?)\s*$')
        if ($m.Success -and $m.Groups[1].Value -eq $name -and $m.Groups[2].Value -ne '*') { return $m.Groups[2].Value }
    }
    return $null
}
function Get-EnvPath($name){
    $target = Get-EnvPrefix $name
    if (Test-Path -LiteralPath $target) { return $target }
}

function Get-EnvSelector($name){
    return @("-p", (Get-EnvPrefix $name))
}

function Read-RuntimePath($proj, $file){
    $record = Join-Path $proj (".runtime\" + $file)
    if (-not (Test-Path -LiteralPath $record -PathType Leaf)) { return }
    $encoding = [Text.Encoding]::UTF8
    if ($file -eq "app_python.txt") {
        $cp = [Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage
        try { $cp = [int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage' -ErrorAction Stop).OEMCP } catch {}
        if ($cp -gt 0) { $encoding = [Text.Encoding]::GetEncoding($cp) }
    }
    try {
        $path = [IO.File]::ReadAllText($record, $encoding).Trim()
        if (Test-InstallDirOk $path) { return [IO.Path]::GetFullPath($path) }
    } catch { return }
}

function Test-UnsharedLegacyEnv($path){
    try { Assert-OrdinaryPath $path } catch { return $false }
    if ($path -match '\\runtime\\envs\\[^\\]+$' -and -not (Test-PathUnder $path $Layout.Envs)) { return $false }
    return $true
}

function Find-LegacyEnvPath($name, $recorded){
    $target = Join-Path $Layout.Envs $name
    $paths = @($legacyEnvPaths | Where-Object {
        (Split-Path $_ -Leaf) -eq $name -and (Test-InstallDirOk $_) -and (Test-UnsharedLegacyEnv $_) -and
            -not (Test-SamePath $_ $target) -and (Test-Path -LiteralPath (Join-Path $_ 'python.exe') -PathType Leaf)
    } | Select-Object -Unique)
    if ($recorded -and $recorded -in $paths) { return $recorded }
    if ($paths.Count -eq 1) { return $paths[0] }
    return $null
}

# An environment works when its own Python runs and has pip. One left
# half-built by an install that stopped is listed by name but is empty
# ("'pip' is not recognized" - 2026-11 tester report).
function Test-EnvWorks($path){
    if (-not $path) { return $false }
    $py = Join-Path $path "python.exe"
    if (-not (Test-Path $py)) { return $false }
    $out = & $py -m pip --version 2>&1 | Out-String
    return ($LASTEXITCODE -eq 0 -and $out -match 'pip \d')
}

# Remove an environment's folder (conda's own remove first; then the folder
# itself, only when it carries the environment's name). $true when gone.
function Remove-EnvFolder($name, $path){
    $selector = if ($path) { @("-p", $path) } else { @(Get-EnvSelector $name) }
    Invoke-Tool ("Removing the Python environment '" + $name + "'") $conda (@("env", "remove") + $selector + @("-y"))
    if ($path -and (Test-Path $path) -and (Split-Path $path -Leaf) -eq $name) { Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction SilentlyContinue }
    return (-not ($path -and (Test-Path $path)))
}

# conda's whole output (all lines - the damaged-package names can be more
# than the last 15 lines Get-ToolTail keeps).
function Invoke-CondaCreate($name, $py, $prefix){
    $selector = if ($prefix) { @('-p', $prefix) } else { @(Get-EnvSelector $name) }
    Invoke-Tool ("Creating the Python environment '" + $name + "'") $conda (@("create") + $selector + @(("python=" + $py), "-y"))
    return @($script:LastToolLines)
}

# Create a conda environment only if it does not already exist (safe to
# re-run); a broken one with that name is removed and built again - also a
# folder left by a create that failed halfway, which conda no longer lists
# but which blocks the next create ("prefix already exists").
function Ensure-Env($name, $py="3.10"){
    $path = Get-EnvPath $name
    $left = Join-Path $Layout.Envs $name
    if ($path) {
        if (Test-EnvWorks $path) { Log ("  Reusing the '" + $name + "' Python environment at " + $path + ".") "Green"; return }
        Log ("  Python environment '" + $name + "' is broken (no working Python inside - probably left by an earlier install that stopped). Rebuilding it...") "Yellow"
        if (-not $script:UpdateTransaction -and -not (Remove-EnvFolder $name $path)) { throw ("Could not remove the broken '" + $name + "' Python environment (" + $path + "). Close any program using it, delete that folder, then run the installer again.") }
    }
    $stage = if ($script:UpdateTransaction) { Start-PartReplacement $left }
    $out = Invoke-CondaCreate $name $py $stage
    $ok = ($LASTEXITCODE -eq 0)
    if (-not $ok -and $CondaScratchPkgs -and (Repair-CondaCache $out $CondaScratchPkgs)) {
        if ($stage) { Remove-MoveDirectory $stage }
        else { Remove-EnvFolder $name $left | Out-Null } # what the failed try left behind
        $out = Invoke-CondaCreate $name $py $stage
        $ok = ($LASTEXITCODE -eq 0)
    }
    if (-not $ok) {
        if (@(Find-CorruptPackageDirs $out).Count) {
            throw ("Miniconda reported damaged downloads. See the failed packages in the install log, then run the installer again.`n" + (Get-ToolTail))
        }
        throw ("Could not create the '" + $name + "' Python environment.`n" + (Get-ToolTail))
    }
    if ($stage) {
        Invoke-RuntimeRepair @('rebase', $stage, $stage, $left)
        Complete-PartReplacement $left
        if (-not (Test-EnvWorks $left)) { throw "The rebuilt environment did not work at $left." }
    }
    Log ("  Python environment '" + $name + "' " + $(if ($path) { "rebuilt." } else { "created." })) "Green"
}
# Package folders in Miniconda's download cache that conda named as damaged
# ("CondaVerificationError: The package for tzdata located at <folder>
# appears to be corrupted" - files missing, usually from an earlier install
# that stopped halfway or from antivirus). Only folders inside a "pkgs"
# folder count, so nothing else can ever be picked.
function Find-CorruptPackageDirs($lines, $cacheRoot){
    $text = (@($lines) | ForEach-Object { [string]$_ }) -join "`n"
    $dirs = @()
    foreach ($m in [regex]::Matches($text, 'located at\s+([^\r\n]+?)\s+appears to be corrupted')) {
        $d = $m.Groups[1].Value.Trim()
        if (-not [IO.Path]::IsPathRooted($d) -or (Split-Path $d -Leaf) -in @('.', '..')) { continue }
        $parent = Split-Path $d -Parent
        $allowed = if ($cacheRoot) {
            [IO.Path]::GetFullPath($parent).TrimEnd('\') -eq [IO.Path]::GetFullPath($cacheRoot).TrimEnd('\')
        } else { (Split-Path $parent -Leaf) -eq 'pkgs' }
        if ($allowed -and $dirs -notcontains $d) { $dirs += $d }
    }
    return $dirs        # callers wrap it in @() - a list of 0 or 1 stays a list
}

# Delete the damaged package folders (and their downloaded files) so conda
# downloads them again, then empty the rest of the cache. Programs already
# installed keep working - they have their own copies. Returns $true when
# conda's output named damaged packages (worth one more try), else $false.
function Repair-CondaCache($lines, $cacheRoot){
    $dirs = @(Find-CorruptPackageDirs $lines $cacheRoot)
    if ($dirs.Count -eq 0) { return $false }
    Log ("  Miniconda's download cache is damaged (" + $dirs.Count + " package(s) with missing files - usually an earlier install that stopped halfway, or antivirus). Clearing it and downloading them again...") "Yellow"
    foreach ($d in $dirs) {
        Log ("    removing " + $d) "DarkGray"
        Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue
        foreach ($ext in ".conda", ".tar.bz2") { Remove-Item -LiteralPath ($d + $ext) -Force -ErrorAction SilentlyContinue }
    }
    & $conda clean --all -y 2>&1 | Out-Null
    return $true
}

# Find Python in the selected environment. Callers can use conda run if
# conda knows the environment but the executable cannot be found directly.
function Env-Python($name){
    $e = Get-EnvPath $name
    if ($e -and (Test-Path -LiteralPath (Join-Path $e "python.exe"))) { return (Join-Path $e "python.exe") }
}

# v4.13.3: write down WHERE this install's Python and conda are, inside the
# project (.runtime\app_python.txt, .runtime\conda_exe.txt), so
# start_windows.bat, check_amadeus.bat and the launcher never have to guess.
# (2026-11-08, a tester: "Amadeus's Python (conda env "amadeus") could not be
# found" - the installer finds conda in more places, e.g. an all-users
# C:\ProgramData\miniconda3 whose environments may even land in
# %USERPROFILE%\.conda\envs, than the start script used to look in.)
# app_python.txt is read by a .bat file, so it is saved in the console's own
# code page (OEM) - a user name with accents or Japanese stays readable.
# The remaining paths and the version are read as UTF-8 without a BOM.
function Save-RuntimePaths($proj, $appPy, $condaExe, $voicePy, $cmPy, $tools, $hfHome, $version = $InstallerVersion){
    $rt = Join-Path $proj ".runtime"
    $previous = [ordered]@{}
    try {
        Assert-OrdinaryPath $rt
        New-Item -ItemType Directory -Force -Path $rt -ErrorAction Stop | Out-Null
        $utf8 = New-Object System.Text.UTF8Encoding $false
        $records = [ordered]@{
            "app_python.txt" = $null
            "conda_exe.txt" = $condaExe
            "voice_python.txt" = $voicePy
            "cm_python.txt" = $cmPy
            "tools_dir.txt" = $tools
            "hf_home.txt" = $hfHome
            "version.txt" = $version
        }
        $oem = $utf8
        if ($appPy -and (Test-Path -LiteralPath $appPy)) {
            # The console code page Windows really uses (the registry value -
            # 65001 when "Use Unicode UTF-8" is on, which .NET's culture
            # setting does not show), without a byte-order mark.
            $cp = 0
            try { $cp = [int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage' -ErrorAction Stop).OEMCP } catch {}
            if ($cp -le 0) { $cp = [Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage }
            $oem = if ($cp -eq 65001) { New-Object System.Text.UTF8Encoding $false } else { [Text.Encoding]::GetEncoding($cp) }
            $records["app_python.txt"] = $appPy
        }
        foreach ($file in $records.Keys) {
            $value = $records[$file]
            if (-not $value) { continue }
            if ($file -in @("conda_exe.txt", "voice_python.txt", "cm_python.txt") -and -not (Test-Path -LiteralPath $value -PathType Leaf)) { continue }
            $path = Join-Path $rt $file
            Assert-OrdinaryPath $path
            $previous[$path] = if ([IO.File]::Exists($path)) { ,([IO.File]::ReadAllBytes($path)) } else { $null }
            $encoding = if ($file -eq "app_python.txt") { $oem } else { $utf8 }
            Set-AtomicBytes $path ($encoding.GetBytes([string]$value))
        }
        Write-LogOnly ("  Saved the program folders in " + $rt + ".")
    } catch {
        foreach ($path in $previous.Keys) {
            try {
                if ($null -eq $previous[$path]) { [IO.File]::Delete($path) }
                else { Set-AtomicBytes $path $previous[$path] }
            } catch { Write-LogOnly ("  Could not restore " + $path + ": " + $_) }
        }
        throw
    }
}

# Run pip inside one of the toolboxes. Prefers the toolbox's own Python
# (no middleman); uses the helper route only as a fallback. $pipArgs is
# everything pip should receive, e.g. @("install", "Flask") or
# @("uninstall", "-y", "torch"). Runs through Invoke-Tool (full output in the
# log + $extraLog, one progress line on screen). Install/download commands get
# pip's "raw" progress mode (download percentages the progress line can
# show); a pip too old to know it is simply asked again without it.
function Invoke-PipInEnv($name, $pipArgs, $label = "pip", $extraLog = ""){
    $pipArgs = @($pipArgs)
    $withRaw = $pipArgs
    if ($pipArgs.Count -gt 0 -and $pipArgs[0] -in @("install", "download")) {
        $withRaw = @($pipArgs[0], "--progress-bar", "raw") + @($pipArgs | Select-Object -Skip 1)
    }
    $py = Env-Python $name
    if ($py) { $exe = $py; $pre = @("-m", "pip") } else { $exe = $conda; $pre = @("run") + @(Get-EnvSelector $name) + @("pip") }
    Invoke-Tool $label $exe ($pre + $withRaw) $extraLog
    if ($LASTEXITCODE -ne 0 -and $withRaw.Count -ne $pipArgs.Count -and
        (Get-ToolTail) -match "no such option|invalid choice|unrecognized arguments") {
        Invoke-Tool ($label + " (again, plain progress)") $exe ($pre + $pipArgs) $extraLog
    }
}

# ============================================================================
#  Built-in local model: hardware check (read-only - it only LOOKS at the PC)
# ============================================================================
# Which Gemma 4 model and settings this PC gets. This is an exact copy of
# scripts/local_llm_tiers.json (the installer runs before the project is
# downloaded, so it carries its own); the project's tests keep them identical.
# >>> TIER TABLE (copy of scripts/local_llm_tiers.json)
$TierTableJson = @'
{
  "version": 5,
  "about": "Built-in local model: which Gemma 4 model and settings each PC gets (v5, 2026-10-21: 12B QAT for 12 GB+, 12B Q3_K_M for 8-11 GB; 6-7 GB cards may choose the same 12B Q3_K_M after a NOTICE (part of it runs on the processor - slow); no built-in model under 6 GB - the smaller files did not sound like her; 2026-10-22: 12-15 GB cards run her voice on the card too - 12B 7.4 + voice 1.8 GiB measured). scripts/install_windows.ps1 carries an exact copy (between its TIER TABLE markers) because it runs before the project is downloaded; tests/test_llm_tiers.py keeps the two identical. history_default = the conversation memory she starts with (tokens; the context must hold it + about 10,000 for her character and reply). vram_need_gb = graphics memory the tier needs (model + conversation memory + working buffers, + about 2 GB when her voice runs on the card), used by the launcher's free-memory check. mmproj = the model's own vision file, downloaded next to it and loaded with the model so she can see pictures (2026-10-26: under 16 GB it runs on the processor; vram_need_gb includes the picture working space: +0.1 GB under 16 GB, +0.5 GB on 16 GB+). native_cc (per CUDA build) = the card compute capabilities for which that build contains native (SASS) machine code, measured from the official b13368 archives; a CUDA build may also be picked when the driver reports a lower CUDA version than the build needs, as long as the card's compute capability is in its native_cc list (CUDA minor-version compatibility).",
  "dedicated_card_min_gb": 2,
  "voice_on_cpu_min_ram_gb": 16,
  "disk_headroom_gb": 2,
  "models": {
    "12B": {
      "label": "Gemma 4 12B (QAT)",
      "repo": "unsloth/gemma-4-12b-it-qat-GGUF",
      "revision": "980b060c40a8539ac159e0501a3e0f66a6365af3",
      "file": "gemma-4-12B-it-qat-UD-Q4_K_XL.gguf",
      "bytes": 6716356800,
      "sha256": "90fd44e29e0d7cffeb0fd00dc73cfdab9ed0b0e95306ecf7821ea634c940c370",
      "mmproj": {"file": "mmproj-F16.gguf", "save_as": "gemma-4-12B-it-qat-mmproj-F16.gguf", "bytes": 175115840, "sha256": "ecc4e93128da8363b7dbf2193eab98cf1142353f52ceaa0c95c0872997aaadd3"}
    },
    "12B-Q3": {
      "label": "Gemma 4 12B (3-bit, for 8 GB cards)",
      "repo": "unsloth/gemma-4-12b-it-GGUF",
      "revision": "fc034cfff751157913579611efad8462ac1be606",
      "file": "gemma-4-12b-it-Q3_K_M.gguf",
      "bytes": 5693872960,
      "sha256": "dbf58f4c413b82b27106867eb42f7087e4172a172f6f201e2e11598a6582e504",
      "mmproj": {"file": "mmproj-F16.gguf", "save_as": "gemma-4-12b-it-mmproj-F16.gguf", "bytes": 175115840, "sha256": "91f086971e56d7a7d8d39e271873fccdb49541bd259d6e02c401a4f1cb7a219e"}
    }
  },
  "llama_cpp": {
    "release": "b13368",
    "builds": {
      "cuda-13.5": {
        "min_nvidia_driver": 580,
        "native_cc": ["8.6", "8.9", "10.3", "12.0", "12.1"],
        "files": [
          {"name": "llama-b13368-bin-win-cuda-13.5-x64.zip", "bytes": 229711961, "sha256": "587ec596e095bfdfa796197e47a8cd7116e580bf654d853f46fa5dd6e4efe70e"},
          {"name": "cudart-llama-bin-win-cuda-13.5-x64.zip", "bytes": 426314199, "sha256": "c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba"}
        ]
      },
      "cuda-12.4": {
        "min_nvidia_driver": 525,
        "native_cc": ["8.6", "8.9"],
        "files": [
          {"name": "llama-b13368-bin-win-cuda-12.4-x64.zip", "bytes": 389543210, "sha256": "3295675782a69300436556f588fc56c3bd09200c6c9a259aca1114c0bcd56654"},
          {"name": "cudart-llama-bin-win-cuda-12.4-x64.zip", "bytes": 391443627, "sha256": "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"}
        ]
      },
      "vulkan": {
        "files": [
          {"name": "llama-b13368-bin-win-vulkan-x64.zip", "bytes": 30696248, "sha256": "77549767d85ad0fa04d8c5823394baad7b24ee032e2f444b065c65d51e125a07"}
        ]
      },
      "metal-arm64": {
        "files": [
          {"name": "llama-b13368-bin-macos-arm64.tar.gz", "bytes": 17629551, "sha256": "615d610946ca893197d29d6fe4fced29db4a65aafc06c6883617902cdf8b066c"}
        ]
      }
    }
  },
  "mac": {
    "about": "Macs with an Apple chip (2026-11-07, MH: 16 GB and up). The chip shares ONE memory between processor and graphics (macOS lets graphics use about two thirds of it), so the tier follows the Mac's memory. Her voice runs on the chip's accelerator (mps) in the same memory; memory_need_gb = model + conversation memory + pictures + her voice, for the logs. Intel Macs and Macs under 16 GB get option B. scripts/install_macos.sh carries an exact copy (between its MAC TIER TABLE markers); tests/test_llm_tiers.py keeps the two equal.",
    "build": "metal-arm64",
    "labels": {"12B-Q3": "Gemma 4 12B (3-bit)"},
    "min_ram_gb": 16,
    "tiers": [
      {"id": "mac-16", "min_ram_gb": 16, "model": "12B-Q3", "context": 16384, "kv_cache": "q4_0", "history_default": 6000,  "memory_need_gb": 8.5},
      {"id": "mac-24", "min_ram_gb": 24, "model": "12B",    "context": 24576, "kv_cache": "q8_0", "history_default": 14000, "memory_need_gb": 11.6},
      {"id": "mac-32", "min_ram_gb": 32, "model": "12B",    "context": 32768, "kv_cache": "f16",  "history_default": 22000, "memory_need_gb": 13.0},
      {"id": "mac-48", "min_ram_gb": 48, "model": "12B",    "context": 49152, "kv_cache": "f16",  "history_default": 32000, "memory_need_gb": 13.5}
    ]
  },
  "linux": {
    "about": "Linux PCs (2026-11-08, MH: install_linux.sh v1.0). The PC tiers above apply (the same rules as Windows: chosen by the graphics card's memory; her voice on NVIDIA cards only). Only llama.cpp's builds differ: the Linux (ubuntu) builds of the same release, the newest CUDA build the NVIDIA driver can run (CUDA 13.x needs driver 580+, 12.8 needs 570+; a build that contains native code for the card's compute capability - its native_cc list - may also run on a driver whose reported CUDA version is lower, CUDA minor-version compatibility), else Vulkan (AMD / Intel / older NVIDIA drivers). An NVIDIA build is two archives: llama.cpp + NVIDIA's runtime files, unpacked into one folder. scripts/install_linux.sh carries an exact copy (between its LINUX TIER TABLE markers); tests/test_llm_tiers.py keeps the two equal.",
    "builds": {
      "cuda-13.5": {
        "min_nvidia_driver": 580,
        "native_cc": ["8.6", "8.9", "10.3", "12.0", "12.1"],
        "files": [
          {"name": "llama-b13368-bin-ubuntu-cuda-13.5-x64.tar.gz", "bytes": 227579048, "sha256": "5e02a5c20816617e12a1a80bccb28adb796effd60a277280bedece458d7f3ebd"},
          {"name": "cudart-llama-b13368-bin-ubuntu-cuda-13.5-x64.tar.gz", "bytes": 444080035, "sha256": "23b3f4a151e762dc15690450a4504b6d0e32cce441a6b6fbe9ae9c5cb3cb875d"}
        ]
      },
      "cuda-12.8": {
        "min_nvidia_driver": 570,
        "native_cc": ["8.6", "8.9", "12.0"],
        "files": [
          {"name": "llama-b13368-bin-ubuntu-cuda-12.8-x64.tar.gz", "bytes": 242645820, "sha256": "ded84158a9ea5af84349398dee449a17ab266584a2aa77ddfd1cf8dd7729cf82"},
          {"name": "cudart-llama-b13368-bin-ubuntu-cuda-12.8-x64.tar.gz", "bytes": 594379620, "sha256": "c9bd3c9415eecbd5295e160845264d153e6715977be83b3469130d2900f5bc22"}
        ]
      },
      "vulkan": {
        "files": [
          {"name": "llama-b13368-bin-ubuntu-vulkan-x64.tar.gz", "bytes": 29003767, "sha256": "cf3808175fe69d93f2b5283a9585638603cb61a7b4e6bb7e03fc2f8994ebddd5"}
        ]
      }
    }
  },
  "tiers": [
    {"id": "6-7",      "min_vram_gb": 6,  "model": "12B-Q3",  "context": 16384, "kv_cache": "q4_0", "voice_device": "cpu",  "history_default": 6000,  "vram_need_gb": 4.6,  "warning": true},
    {"id": "8-11",     "min_vram_gb": 8,  "model": "12B-Q3",  "context": 16384, "kv_cache": "q4_0", "voice_device": "cpu",  "history_default": 6000,  "vram_need_gb": 6.5,  "warning": false},
    {"id": "12-15",    "min_vram_gb": 12, "model": "12B",     "context": 24576, "kv_cache": "q8_0", "voice_device": "cuda", "history_default": 14000, "vram_need_gb": 9.6,  "warning": false},
    {"id": "16-23",    "min_vram_gb": 16, "model": "12B",     "context": 32768, "kv_cache": "f16",  "voice_device": "cuda", "history_default": 22000, "vram_need_gb": 11.0, "warning": false},
    {"id": "24-plus",  "min_vram_gb": 24, "model": "12B",     "context": 49152, "kv_cache": "f16",  "voice_device": "cuda", "history_default": 32000, "vram_need_gb": 11.5, "warning": false}
  ]
}
'@
# <<< TIER TABLE
$TierTable = $TierTableJson | ConvertFrom-Json

# Nearest whole GB, halves rounded up (PowerShell's own rounding would turn
# 8.5 into 8). Cards report a little under their label - an RTX 5090 says
# 32607 MiB = 31.8 GB - so a plain comparison would drop every card a tier.
function Round-Gb([double]$gb){ return [int][math]::Floor($gb + 0.5) }

# The biggest separate graphics card, or $null. NVIDIA: nvidia-smi (exact
# memory + driver version). Others: Windows' own record of each display
# adapter in the registry - its 64-bit memory value, because the usual
# Windows figure (Win32_VideoController.AdapterRAM) stops at 4 GB. Built-in
# graphics report little or no memory of their own (they borrow normal
# memory) and so count as "no card".
# The newest CUDA version this PC's NVIDIA driver can run: nvidia-smi's own
# header line "CUDA Version: X.Y" (newer drivers write "CUDA UMD Version").
# That is what decides whether a CUDA 13.x build will actually run (a CUDA
# 13.5 build on a driver that stops at 13.0 crashes at first GPU use).
# "" when nvidia-smi is missing or can't say (then the driver number alone
# decides - and no 13.x build is picked).
function Get-NvidiaCudaVersion {
    if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) { return "" }
    try {
        $hdr = (& nvidia-smi 2>$null | Out-String)
        if ($hdr -match 'CUDA UMD Version:\s*(\d+\.\d+)') { return $Matches[1] }
        if ($hdr -match 'CUDA Version:\s*(\d+\.\d+)') { return $Matches[1] }
    } catch {}
    return ""
}

function Get-GraphicsCard {
    $best = $null
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
        try {
            # compute_cap first; a driver too old for the field errors, then
            # the same query without it (the card then counts as not native
            # to any build - see Select-LlamaBuild).
            $q = & nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader,nounits 2>$null
            if (-not $q) { $q = & nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>$null }
            foreach ($line in $q) {
                $p = $line -split ',\s*'
                if ($p.Count -ge 3 -and $p[1].Trim() -match '^\d+$') {
                    $gb = Round-Gb ([double]$p[1].Trim() / 1024)
                    $cc = ""
                    if ($p.Count -ge 4 -and $p[3].Trim() -match '^\d+(\.\d+)?$') { $cc = $p[3].Trim() }
                    if (-not $best -or $gb -gt $best.vram_gb) {
                        $best = [pscustomobject]@{ vendor = "nvidia"; name = $p[0].Trim(); vram_gb = $gb; driver = $p[2].Trim(); cuda = (Get-NvidiaCudaVersion); cc = $cc }
                    }
                }
            }
        } catch {}
    }
    if ($best) { return $best }
    # The registry also keeps records of cards that were REMOVED (a PC can
    # still list a card it no longer has), so only adapters Windows reports as
    # present right now count. If Windows won't list them, all records count.
    $present = $null
    try { $present = @(Get-CimInstance Win32_VideoController -ErrorAction Stop | ForEach-Object { [string]$_.Name }) } catch {}
    $classKey = "HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    foreach ($k in (Get-ChildItem $classKey -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' })) {
        $props = Get-ItemProperty $k.PSPath -ErrorAction SilentlyContinue
        if (-not $props) { continue }
        $name = [string]$props.DriverDesc
        if ($present -and ($present -notcontains $name)) { continue }
        $bytes = [double]0
        $q = $props.'HardwareInformation.qwMemorySize'
        if ($q) { $bytes = [double]$q }
        else {
            $m = $props.'HardwareInformation.MemorySize'
            if ($m -is [byte[]] -and $m.Length -ge 4) { $bytes = [double][BitConverter]::ToUInt32($m, 0) }
            elseif ($m) { $bytes = [double]$m }
        }
        $who = ($name + " " + [string]$props.ProviderName)
        # An NVIDIA card that nvidia-smi could not report has a missing or
        # broken driver: neither llama.cpp's CUDA build nor the voice
        # engine's CUDA PyTorch (installed only when nvidia-smi works) can
        # use it, so it is treated like any other card (Vulkan build).
        if     ($who -match 'NVIDIA')              { $vendor = "nvidia-unverified" }
        elseif ($who -match 'AMD|ATI|Radeon')      { $vendor = "amd" }
        elseif ($who -match 'Intel')               { $vendor = "intel" }
        else { continue }
        $gb = Round-Gb ($bytes / 1GB)
        if (-not $best -or $gb -gt $best.vram_gb) {
            $best = [pscustomobject]@{ vendor = $vendor; name = $name; vram_gb = $gb; driver = [string]$props.DriverVersion; cuda = ""; cc = "" }
        }
    }
    if ($best -and $best.vram_gb -lt $TierTable.dedicated_card_min_gb) { return $null }
    return $best
}

# Normal memory (RAM) in whole GB, or -1 when Windows won't say.
function Get-RamGb {
    try {
        $sum = (Get-CimInstance Win32_PhysicalMemory -ErrorAction Stop | Measure-Object Capacity -Sum).Sum
        if ($sum -gt 0) { return (Round-Gb ($sum / 1GB)) }
    } catch {}
    try { return (Round-Gb ((Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).TotalPhysicalMemory / 1GB)) } catch {}
    return -1
}

# Free space (GB, one decimal) on the drive that holds $path.
function Get-FreeDiskGb($path){
    try {
        $root = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($path))
        $free = (New-Object IO.DriveInfo $root).AvailableFreeSpace
        return [math]::Floor($free / 1GB * $DiskDisplayScale) / $DiskDisplayScale
    } catch { return -1 }
}

# The voice engine's graphics-card PyTorch (CUDA 12.8 build) only runs on
# cards of generation ("compute capability") 7.5 or newer = RTX 20 / GTX 16
# series onwards (its arch list: sm_75 .. sm_120, checked 2026-10-31 on
# torch 2.11.0+cu128). Older cards (GTX 10 series and before) still report
# "CUDA available", then fail on the first real calculation.
$VoiceMinComputeCap = 7.5

# The first NVIDIA card as nvidia-smi reports it (the voice engine uses the
# first card): name, memory (MiB), driver, generation - or $null. $lines is
# the output of the query below; a driver too old for the compute_cap field
# answers with an error line, so that query is repeated without it.
function ConvertFrom-NvidiaQuery($lines){
    foreach ($line in @($lines)) {
        $p = ([string]$line) -split ',\s*'
        if ($p.Count -lt 3 -or $p[1].Trim() -notmatch '^\d+$') { continue }
        $cap = $null
        if ($p.Count -ge 4 -and $p[3].Trim() -match '^\d+(\.\d+)?$') { $cap = [double]::Parse($p[3].Trim(), [Globalization.CultureInfo]::InvariantCulture) }
        return [pscustomobject]@{ name = $p[0].Trim(); vram_mb = [int]$p[1].Trim(); driver = $p[2].Trim(); compute_cap = $cap }
    }
    return $null
}
function Get-NvidiaCardDetails {
    if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) { return $null }
    try {
        $card = ConvertFrom-NvidiaQuery (& nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader,nounits 2>$null)
        if (-not $card) { $card = ConvertFrom-NvidiaQuery (& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>$null) }
        return $card
    } catch { return $null }
}

# Which PyTorch the voice engine gets: "cuda" (graphics card) or "cpu"
# (processor). An unknown generation keeps "cuda" - step 7's real test
# catches a card that cannot run it.
function Select-VoiceTorchBuild($hasGpu, $computeCap){
    if (-not $hasGpu) { return "cpu" }
    if ($null -ne $computeCap -and [double]$computeCap -lt $VoiceMinComputeCap) { return "cpu" }
    return "cuda"
}

# The decision for this hardware - the same rules as scripts/llm_tiers.py
# (choose); the project's tests run both on the same inputs.
function Select-LlamaBuild($vendor, $driver, $cudaVersion = "", $cc = ""){
    # The newest CUDA build this card can run. A CUDA build is picked only
    # when the driver runs it: the driver-number check (min_nvidia_driver)
    # applies, and EITHER
    #   (a) the CUDA version the driver supports - the "CUDA (UMD) Version"
    #       line of nvidia-smi's header (a CUDA 13.5 build on a driver that
    #       stops at 13.0 crashes at first GPU use) - is >= the build's
    #       CUDA version,
    #   or (b) the card's compute capability ($cc) is one of the build's
    #       NATIVE architectures (the table's native_cc: real GPU code for
    #       that card, which CUDA's minor-version compatibility runs even on
    #       a driver that stops at an older 13.x). A card whose compute
    #       capability we cannot read counts as not native.
    # When the CUDA version can't be read and no build has the card
    # natively, the old driver-number rule still applies, but 13.x builds
    # are left out (a driver we can't verify). Else Vulkan (AMD, Intel, an
    # old or unreadable NVIDIA driver). Same as pick_build in
    # scripts/llm_tiers.py.
    if ($vendor -eq "nvidia") {
        $major = 0
        $head = ([string]$driver).Trim().Split(".")[0]
        if ($head -match '^\d+$') { $major = [int]$head }
        $have = ""
        $hv = ([string]$cudaVersion).Trim()
        if ($hv -match '^\d+(\.\d+)?$') { $have = $hv }
        $ccv = ([string]$cc).Trim()
        $eligible = @()
        foreach ($p in $TierTable.llama_cpp.builds.PSObject.Properties) {
            $bver = ""
            if ($p.Name -match '^cuda-(\d+(?:\.\d+)?)$') { $bver = $Matches[1] }
            if ($bver -eq "") { continue }
            if ($null -eq $p.Value.min_nvidia_driver -or $major -lt [int]$p.Value.min_nvidia_driver) { continue }
            $runs = ($have -ne "" -and ([version]$have) -ge ([version]$bver))
            if (-not $runs -and $ccv -ne "") {
                if (@($p.Value.native_cc) -contains $ccv) { $runs = $true }
            }
            if ($runs) { $eligible += [pscustomobject]@{ name = $p.Name; cuda = $bver } }
        }
        if ($have -eq "") {
            # CUDA version unreadable: the old driver-number rule, minus 13.x.
            foreach ($p in $TierTable.llama_cpp.builds.PSObject.Properties) {
                $bver = ""
                if ($p.Name -match '^cuda-(\d+(?:\.\d+)?)$') { $bver = $Matches[1] }
                if ($bver -eq "" -or $bver -like "13*") { continue }
                if ($null -eq $p.Value.min_nvidia_driver -or $major -lt [int]$p.Value.min_nvidia_driver) { continue }
                if (-not @($eligible | ForEach-Object { $_.name }) -contains $p.Name) {
                    $eligible += [pscustomobject]@{ name = $p.Name; cuda = $bver }
                }
            }
        }
        if ($eligible.Count -gt 0) {
            return (($eligible | Sort-Object { [version]$_.cuda } -Descending | Select-Object -First 1).name)
        }
    }
    return "vulkan"
}

# Everything option A downloads: model + llama.cpp files (bytes).
function Get-LlmDownloadBytes($modelKey, $build){
    $m = $TierTable.models.$modelKey
    $total = [double]$m.bytes
    if ($m.mmproj) { $total += [double]$m.mmproj.bytes }
    foreach ($f in $TierTable.llama_cpp.builds.$build.files) { $total += [double]$f.bytes }
    return $total
}

function Select-LlmTier($vendor, [int]$vramGb, [int]$ramGb, $driver = "", $cuda = "", $cc = ""){
    if (-not $vendor -or $vramGb -lt $TierTable.dedicated_card_min_gb) {
        return [pscustomobject]@{ offered = $false; reason = "no_card" }
    }
    $tier = $null
    foreach ($t in ($TierTable.tiers | Sort-Object min_vram_gb)) { if ($vramGb -ge $t.min_vram_gb) { $tier = $t } }
    # A separate card, but smaller than the smallest tier (8 GB since tiers
    # v5): the models that fit did not sound like her.
    if (-not $tier) { return [pscustomobject]@{ offered = $false; reason = "small_card" } }
    # Her voice engine can use only NVIDIA cards; on any other card it runs
    # on the processor, which needs plenty of normal memory.
    $voice = if ($vendor -eq "nvidia") { $tier.voice_device } else { "cpu" }
    if ($voice -eq "cpu" -and $ramGb -ge 0 -and $ramGb -lt $TierTable.voice_on_cpu_min_ram_gb) {
        return [pscustomobject]@{ offered = $false; reason = "low_ram" }
    }
    return [pscustomobject]@{
        offered = $true; reason = ""; tier = $tier.id; model = $tier.model
        context = [int]$tier.context; kv_cache = $tier.kv_cache; voice_device = $voice
        history_default = [int]$tier.history_default
        vram_need_gb = [double]$tier.vram_need_gb
        warning = [bool]$tier.warning; build = (Select-LlamaBuild $vendor $driver $cuda $cc)
    }
}

# Look at the PC (honouring the -Simulate* test options) and decide.
function Invoke-HardwareCheck($dir){
    $card = Get-GraphicsCard
    $ram  = Get-RamGb
    $simulated = $false
    if ($SimulateVramGB -ge 0) {
        $simulated = $true
        if ($SimulateVramGB -lt $TierTable.dedicated_card_min_gb) { $card = $null }
        elseif ($card) { $card = [pscustomobject]@{ vendor = $card.vendor; name = $card.name + " (pretending " + $SimulateVramGB + " GB)"; vram_gb = $SimulateVramGB; driver = $card.driver; cuda = [string]$card.cuda; cc = [string]$card.cc } }
        else { $card = [pscustomobject]@{ vendor = "nvidia"; name = "(pretend NVIDIA card, " + $SimulateVramGB + " GB)"; vram_gb = $SimulateVramGB; driver = ""; cuda = ""; cc = "" } }
    }
    if ($SimulateRamGB -ge 0) { $simulated = $true; $ram = $SimulateRamGB }
    $vendor = $null; $vram = 0; $driver = ""; $cudaVer = ""; $ccVer = ""
    if ($card) { $vendor = $card.vendor; $vram = [int]$card.vram_gb; $driver = $card.driver; $cudaVer = [string]$card.cuda; $ccVer = [string]$card.cc }
    $choice = Select-LlmTier $vendor $vram $ram $driver $cudaVer $ccVer
    $model = $null; $dlGb = 0
    if ($choice.offered) {
        $model = $TierTable.models.($choice.model)
        $dlGb = [math]::Ceiling((Get-LlmDownloadBytes $choice.model $choice.build) / 1GB * 10) / 10
    }
    return [pscustomobject]@{
        card = $card; ram_gb = $ram; disk_free_gb = (Get-FreeDiskGb $dir)
        simulated = $simulated; choice = $choice; model = $model; download_gb = $dlGb
    }
}

# Plain-language summary lines of a hardware check (for the screen + log).
function Format-HardwareCheck($hw){
    $lines = @()
    if ($hw.card) {
        $extra = ""
        if ($hw.card.driver) { $extra += ", driver " + $hw.card.driver }
        if ($hw.card.cuda) { $extra += ", CUDA " + $hw.card.cuda }
        if ($hw.card.cc) { $extra += ", generation " + $hw.card.cc }
        $lines += ("  Graphics card : " + $hw.card.name + " - " + $hw.card.vram_gb + " GB graphics memory" + $extra)
    }
    else          { $lines += "  Graphics card : none found (only built-in graphics)" }
    $lines += ("  Normal memory : " + $(if ($hw.ram_gb -ge 0) { [string]$hw.ram_gb + " GB" } else { "unknown" }))
    $lines += ("  Free disk     : " + $hw.disk_free_gb + " GB")
    if ($hw.choice.offered) {
        $lines += ("  Local model   : " + $hw.model.label + " (" + $hw.download_gb + " GB download, with its helper program)")
        $lines += ("  Settings      : " + $hw.choice.context + " context, " + $hw.choice.kv_cache + " memory, voice on the " + $(if ($hw.choice.voice_device -eq "cpu") { "processor" } else { "graphics card" }) + ", " + $hw.choice.build + " build")
        if ($hw.choice.warning) { $lines += "  (Under 8 GB of graphics memory: part of her model runs on the processor - slow.)" }
    } elseif ($hw.choice.reason -eq "no_card") {
        $lines += "  Local model   : not offered - no separate graphics card (option B only)"
    } elseif ($hw.choice.reason -eq "small_card") {
        $lines += ("  Local model   : not offered - her built-in model needs a graphics card with at least " + (($TierTable.tiers | ForEach-Object { $_.min_vram_gb } | Measure-Object -Minimum).Minimum) + " GB (option B only)")
    } else {
        $lines += "  Local model   : not offered - her voice would run on the processor, which needs 16 GB of normal memory (option B only)"
    }
    if ($hw.simulated) { $lines += "  (TEST: pretend hardware values in use)" }
    return $lines
}

# ============================================================================
#  Built-in local model: the A/B question, the downloads, the settings file
# ============================================================================
# The model and its helper program live NEXT TO the project folder, not in
# it: a broken project folder is deleted and re-downloaded (Ensure-Clone),
# which must never take a 4-17 GB model with it.
$ModelsDir     = Join-Path $InstallDir "models"
$LlmChoiceFile = Join-Path $ModelsDir "local_llm_choice.json"
$DownloadRetryDelaySeconds = 15

# Ask until the answer is one of $valid (upper-cased). Gives up after many
# empty/invalid answers so a closed input can never loop forever.
function Read-Answer($prompt, $valid){
    if ($FromLauncher) { throw "An installer question was reached during an automatic update." }
    for ($i = 0; $i -lt 20; $i++) {
        $a = Read-Host $prompt
        if ($null -eq $a) { $a = "" }
        $a = $a.Trim().ToUpper()
        if ($valid -contains $a) { Log ("  (answer: " + $a + ")"); return $a }
        Log ("  Please type one of: " + ($valid -join ", ")) "Yellow"
    }
    Die "No answer was given."
}

function Write-Utf8File($path, $text){
    New-Item -ItemType Directory -Force -Path (Split-Path $path -Parent) | Out-Null
    [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false))
}

function New-CustomChoice($mode = "custom"){ return [pscustomobject]@{ mode = $mode; chosen = (Get-Date -Format s) } }

# Option A on this PC: show what was found, then confirm (or fall back to B).
function Confirm-LocalModel($hw){
    Log ""
    Format-HardwareCheck $hw | ForEach-Object { Log $_ }
    Log ""
    if (-not $hw.choice.offered) {
        if ($hw.choice.reason -eq "no_card") {
            Log "  A local model needs a separate graphics card. On this PC she would think far too slowly, so Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server)." "Yellow"
        } elseif ($hw.choice.reason -eq "small_card") {
            $minGb = ($TierTable.tiers | ForEach-Object { $_.min_vram_gb } | Measure-Object -Minimum).Minimum
            Log ("  Her built-in model needs a graphics card with at least " + $minGb + " GB of its own memory (this one has " + $hw.card.vram_gb + " GB). The smaller models that would fit don't sound like her, so Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server).") "Yellow"
        } else {
            Log ("  On this PC her voice has to run on the processor, which needs at least " + $TierTable.voice_on_cpu_min_ram_gb + " GB of normal memory (this PC has " + $hw.ram_gb + " GB). So Amadeus will use option B: you connect a model yourself (a cloud service such as OpenRouter, or your own model server).") "Yellow"
        }
        if (-not $FromLauncher) { Read-Host "Press Enter to continue with option B" | Out-Null }
        return (New-CustomChoice)
    }
    if ($hw.choice.warning) {
        Log ("  " + "NOTICE: this graphics card has less than 8 GB of its own memory. Her built-in model does not fully fit, so part of it runs on the processor. Expect slow replies and a noticeably worse experience (slower still with games or other programs open). For the experience Amadeus is meant to have, choose option B and connect a cloud model (e.g. OpenRouter).") "Cyan"
        if ((Read-Answer "Type A to install the local model anyway, or B for option B" @("A","B")) -eq "B") { return (New-CustomChoice) }
    }
    $q = "Download " + $hw.model.label + " (" + $hw.download_gb + " GB) while everything else installs? Type Y (yes) or B (do it myself instead)"
    if ((Read-Answer $q @("Y","B")) -eq "B") { return (New-CustomChoice) }
    $c = $hw.choice
    return [pscustomobject]@{
        mode = "builtin"; model = $c.model; tier = $c.tier; build = $c.build
        context = $c.context; kv_cache = $c.kv_cache; voice_device = $c.voice_device
        history_default = $c.history_default; vram_need_gb = $c.vram_need_gb
        simulated = [bool]$hw.simulated; chosen = (Get-Date -Format s)
    }
}

# A kept option-A choice takes this installer's settings for the same model
# on this PC (context, memory, ...): a newer tier table can change them.
# Every result carries kept = $true, so the settings writer knows the mode
# the app uses now wins over this remembered answer. (A new object in every
# branch: locked-down PowerShell cannot add a property to an existing one.)
function Update-KeptChoice($prev, $hw){
    if ($prev.mode -eq "builtin" -and $hw.choice.offered -and $hw.choice.model -eq $prev.model) {
        $c = $hw.choice
        return [pscustomobject]@{
            mode = "builtin"; model = $c.model; tier = $c.tier; build = $c.build
            context = $c.context; kv_cache = $c.kv_cache; voice_device = $c.voice_device
            history_default = $c.history_default; vram_need_gb = $c.vram_need_gb
            simulated = [bool]$hw.simulated; chosen = $prev.chosen; kept = $true
        }
    }
    if ($prev.mode -eq "builtin") {
        # A model this PC no longer runs (or that is gone from the table):
        # the settings the user picked, recorded in the saved choice.
        return [pscustomobject]@{
            mode = "builtin"; model = $prev.model; tier = $prev.tier; build = $prev.build
            context = $prev.context; kv_cache = $prev.kv_cache; voice_device = $prev.voice_device
            history_default = $prev.history_default; vram_need_gb = $prev.vram_need_gb
            simulated = [bool]$prev.simulated; chosen = $prev.chosen; kept = $true
        }
    }
    # Options B and C: nothing to refresh.
    return [pscustomobject]@{ mode = $prev.mode; chosen = $prev.chosen; kept = $true }
}

# What mode the app uses NOW: its own setting (backend\data\local_llm.json
# of the project this installer updates), which the user can change in
# Settings at any time. "" when the project or the file is not there yet
# (a first install) or the file is unreadable.
function Get-AppLlmMode($proj){
    $cfg = Join-Path $proj "backend\data\local_llm.json"
    if (-not (Test-Path $cfg)) { return "" }
    try {
        $m = (Get-Content $cfg -Raw | ConvertFrom-Json).mode
        if ($m -in @("builtin", "custom", "chatgpt")) { return $m }
    } catch {}
    return ""
}

# STEP 0: the very first question, before anything is downloaded. The
# answer is saved next to the project, so a re-run only asks "keep it?".
function Invoke-LlmChoice($hw){
    Step 0 "How should Amadeus think?"
    if (Test-Path $LlmChoiceFile) {
        $prev = $null
        try { $prev = Get-Content $LlmChoiceFile -Raw | ConvertFrom-Json } catch {}
        if ($prev -and ($prev.mode -in @("custom", "chatgpt") -or ($prev.mode -eq "builtin" -and $TierTable.models.($prev.model)))) {
            if ($FromLauncher) { return (Update-KeptChoice $prev $hw) }
            if ($prev.mode -eq "builtin") { $desc = "A) her built-in local model - " + $TierTable.models.($prev.model).label }
            elseif ($prev.mode -eq "chatgpt") { $desc = "C) use your ChatGPT plan (Plus or Pro)" }
            else { $desc = "B) you connect a model yourself" }
            Log ("  Last time you chose: " + $desc)
            # What the app uses NOW: if the user switched the mode in
            # Settings since the last install, say so (the app's mode wins).
            $appMode = Get-AppLlmMode (Join-Path $InstallDir "Amadeus-Project")
            $expectedMode = if ($prev.mode -eq "chatgpt") { "custom" } else { $prev.mode }
            if ($appMode -and $appMode -ne $expectedMode) {
                if ($appMode -eq "custom") {
                    Log "  In the app you switched to your own model since - that stays. (The built-in model is still kept up to date, so you can switch back in Settings.)"
                } elseif ($appMode -eq "chatgpt") {
                    Log "  In the app you switched to ChatGPT since - that stays."
                } else {
                    Log "  In the app you switched to her built-in model since - that stays."
                }
            }
            if ((Read-Answer "Keep that choice? Type Y (yes) or N (choose again)" @("Y","N")) -eq "Y") {
                $kept = Update-KeptChoice $prev $hw
                Write-Utf8File $LlmChoiceFile ($kept | ConvertTo-Json -Depth 4)
                return $kept
            }
        }
    }
    if ($FromLauncher) { return [pscustomobject]@{ mode = "custom"; kept = $true } }
    Log "  How should Amadeus think?" "Cyan"
    Log "    A) Install and set up a local model automatically (private, runs on this PC, no account needed)"
    Log "    B) I'll do it myself (choose this if using a cloud model or your own local model)"
    Log "    C) Use my ChatGPT plan (Plus or Pro) - no model download, you sign in inside the app"
    $answer = Read-Answer "Type A, B or C" @("A","B","C")
    if ($answer -eq "A") { $choice = Confirm-LocalModel $hw }
    elseif ($answer -eq "C") { $choice = New-CustomChoice "chatgpt" }
    else { $choice = New-CustomChoice }
    Write-Utf8File $LlmChoiceFile ($choice | ConvertTo-Json -Depth 4)
    if ($choice.mode -eq "builtin") { Log ("  Chosen: " + $TierTable.models.($choice.model).label + " - it downloads in the background while everything else installs.") "Green" }
    elseif ($choice.mode -eq "chatgpt") { Log "  Chosen: option C - sign in with ChatGPT in Settings after the install." "Green" }
    else { Log "  Chosen: option B - you connect a model yourself in Settings after the install." "Green" }
    return $choice
}

# SHA-256 via .NET directly (no PowerShell module needed - Get-FileHash lives
# in a module that fails to load in some mixed PowerShell 5/7 setups).
function Get-Sha256($path){
    $stream = [IO.File]::OpenRead($path)
    try {
        $sha = [Security.Cryptography.SHA256]::Create()
        return ([BitConverter]::ToString($sha.ComputeHash($stream)) -replace '-', '').ToLower()
    } finally { $stream.Dispose() }
}

# Download one file and prove it is the official one (size + SHA-256). Safe
# to re-run: a finished, checked file is skipped (a small ".verified" note
# next to it saves re-checking 17 GB every time); a half-finished ".part"
# continues where it stopped; a damaged download is deleted. Uses Windows'
# own curl.exe (progress bar + resume); without it, PowerShell's downloader
# (no resume).
function Get-VerifiedFile($url, $dest, [double]$bytes, $sha256, $label){
    $marker = $dest + ".verified"
    $stamp  = $sha256 + " " + [string][int64]$bytes
    if ((Test-Path -LiteralPath $dest) -and (Test-Path -LiteralPath $marker) -and
        ((Get-Content -LiteralPath $marker -Raw).Trim() -eq $stamp) -and ((Get-Item -LiteralPath $dest).Length -eq $bytes)) {
        Log ("  Already have " + $label + " (checked) - skipping.") "Yellow"; return
    }
    New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent) | Out-Null
    $part = $dest + ".part"
    if (Test-Path -LiteralPath $dest) {
        # Present but not yet checked (e.g. an interrupted check): check it now.
        if ((Get-Item -LiteralPath $dest).Length -eq $bytes -and (Get-Sha256 $dest) -eq $sha256) {
            Set-Content -LiteralPath $marker -Value $stamp -NoNewline -Encoding ascii
            Log ("  Already have " + $label + " (checked) - skipping.") "Yellow"; return
        }
        Move-Item -LiteralPath $dest -Destination $part -Force
    }
    $gb = [math]::Round($bytes / 1GB, 2)
    if ((Test-Path -LiteralPath $part) -and (Get-Item -LiteralPath $part).Length -eq $bytes) {
        Write-LogOnly ("  " + $label + ": already downloaded in the background, from " + $url)
    } else {
        Log ("  Downloading " + $label + " (" + $gb + " GB)...")
        Log ("  from: " + $url)
    }
    $curl = Join-Path $env:SystemRoot "System32\curl.exe"
    for ($try = 1; $try -le 4; $try++) {
        if ((Test-Path -LiteralPath $part) -and (Get-Item -LiteralPath $part).Length -gt $bytes) { Remove-Item -LiteralPath $part -Force }
        if ((Test-Path -LiteralPath $part) -and (Get-Item -LiteralPath $part).Length -eq $bytes) { break }
        if (Test-Path $curl) {
            & $curl -L --fail --retry 5 --retry-delay 10 --connect-timeout 30 -C - --progress-bar -o $part $url
            $have = if (Test-Path -LiteralPath $part) { (Get-Item -LiteralPath $part).Length } else { 0 }
            Write-LogOnly ("  download attempt " + $try + " (" + $label + "): curl exit " + $LASTEXITCODE + ", " + $have + " of " + [int64]$bytes + " bytes")
        } else {
            try { Invoke-WebRequest $url -OutFile $part -UseBasicParsing -TimeoutSec 86400 } catch { Log ("  " + $_.Exception.Message) "Yellow" }
        }
        if ((Test-Path -LiteralPath $part) -and (Get-Item -LiteralPath $part).Length -eq $bytes) { break }
        if ($try -lt 4) { Log "  The download was interrupted - trying again shortly (it continues where it stopped)..." "Yellow"; Start-Sleep -Seconds $DownloadRetryDelaySeconds }
    }
    if (-not (Test-Path -LiteralPath $part) -or (Get-Item -LiteralPath $part).Length -ne $bytes) {
        throw ("Could not download " + $label + " right now. Check your internet connection, then run the installer again - it continues where it stopped.")
    }
    Log "  Checking the downloaded file (about a minute for the big ones)..."
    $got = Get-Sha256 $part
    Write-LogOnly ("  checksum " + $label + ": " + $got + $(if ($got -eq $sha256) { " (matches)" } else { " (EXPECTED " + $sha256 + ")" }))
    if ($got -ne $sha256) {
        Remove-Item -LiteralPath $part -Force
        throw ($label + " was downloaded but is damaged (its checksum does not match the official one), so it was deleted. Run the installer again to download it fresh.")
    }
    Move-Item -LiteralPath $part -Destination $dest -Force
    Set-Content -LiteralPath $marker -Value $stamp -NoNewline -Encoding ascii
    Log ("  " + $label + " downloaded and checked.") "Green"
}

# Unpack a zip into $dir (overwriting), with .NET's zip reader: much faster
# than Expand-Archive on Windows PowerShell, and needs no module. Entries
# that would land outside $dir are refused.
function Expand-ZipFile($zip, $dir){
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $root = [IO.Path]::GetFullPath($dir).TrimEnd('\') + '\'
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        foreach ($e in $archive.Entries) {
            $target = [IO.Path]::GetFullPath((Join-Path $root $e.FullName))
            if (-not $target.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { throw ("Unsafe path in " + $zip + ": " + $e.FullName) }
            if ($e.FullName.EndsWith('/') -or $e.FullName.EndsWith('\')) { New-Item -ItemType Directory -Force -Path $target | Out-Null; continue }
            New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
            [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $target, $true)
        }
    } finally { $archive.Dispose() }
}

# Download + unpack one llama.cpp build into models\llama.cpp\<release>-<build>\
# and prove its server program starts. Returns the path to llama-server.exe.
function Install-LlamaBuild($build){
    $rel  = $TierTable.llama_cpp.release
    $dir  = Join-Path $ModelsDir ("llama.cpp\" + $rel + "-" + $build)
    $done = Join-Path $dir "install_complete.txt"
    $installed = Get-InstalledLlamaExe $build
    if ($installed) {
        Log ("  Already have llama.cpp " + $rel + " (" + $build + ") - skipping.") "Yellow"
        return $installed
    }
    $dl = Join-Path $ModelsDir "downloads"
    foreach ($f in $TierTable.llama_cpp.builds.$build.files) {
        # v4.13.2: a failed DOWNLOAD is marked as such, so the caller keeps
        # this build instead of switching to Vulkan (Install-LlamaWithFallback).
        try {
            Get-VerifiedFile ("https://github.com/ggml-org/llama.cpp/releases/download/" + $rel + "/" + $f.name) (Join-Path $dl $f.name) $f.bytes $f.sha256 ("llama.cpp " + $f.name)
        } catch {
            $e = New-Object System.Exception($_.Exception.Message)
            $e.Data["amadeus_kind"] = "download"
            throw $e
        }
    }
    if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Log ("  Unpacking llama.cpp (" + $build + ")...")
    foreach ($f in $TierTable.llama_cpp.builds.$build.files) { Expand-ZipFile (Join-Path $dl $f.name) $dir }
    $found = Get-ChildItem -LiteralPath $dir -Recurse -Filter "llama-server.exe" | Select-Object -First 1
    if (-not $found) { throw ("The llama.cpp download (" + $build + ") has no llama-server.exe.") }
    # Smoke test: the program must start (catches a missing runtime file or
    # a driver that cannot load the CUDA build).
    $ver = & $found.FullName --version 2>&1 | Out-String
    Write-LogOnly ("  llama-server --version (exit " + $LASTEXITCODE + "): " + $ver.Trim())
    if ($LASTEXITCODE -ne 0) { throw ("llama.cpp (" + $build + ") would not start on this PC: " + $ver.Trim()) }
    Set-Content -LiteralPath $done -Value $found.FullName -NoNewline -Encoding utf8
    foreach ($f in $TierTable.llama_cpp.builds.$build.files) {
        Remove-Item -LiteralPath (Join-Path $dl $f.name), (Join-Path $dl ($f.name + ".verified")) -Force -ErrorAction SilentlyContinue
    }
    Log ("  llama.cpp " + $rel + " (" + $build + ") ready.") "Green"
    return $found.FullName
}

function Get-HfUrl($m, $file){ return ("https://huggingface.co/" + $m.repo + "/resolve/" + $m.revision + "/" + $file + "?download=true") }

# The app's built-in-model settings: backend\data\local_llm.json. Written
# even when a download failed (model_ok/server_ok false), so the app knows
# the model is missing instead of silently falling back to something else.
# Option B (v4.13): on a PC with a graphics card, the same file is written
# with mode "custom" - llama.cpp is installed, so the user can switch to
# Built-in later with a GGUF of their own. Option B without a card: an old
# file is kept, but switched to "custom".
# What the user changed in the app survives a re-run: the model file they
# picked in Settings (selected_file, while it still exists) and their
# conversation memory number for the built-in model (history_budget).
# A KEPT choice (the user answered Y to "keep it?"): the mode the app
# uses NOW wins over the remembered answer - the user may have switched
# it in Settings since the last install (all other fields are still
# updated). A fresh choice always sets the mode from the answer.
function Write-LocalLlmConfig($proj, $choice, $exe, $serverOk, $modelPath, $modelOk){
    $cfg = Join-Path $proj "backend\data\local_llm.json"
    $old = $null
    if (Test-Path $cfg) { try { $old = Get-Content $cfg -Raw -Encoding UTF8 | ConvertFrom-Json } catch {} }
    # Only in-app sign-in can set ChatGPT mode. A kept choice keeps it (other fields still refresh).
    if ($choice.mode -ne "builtin" -and -not $choice.model) {
        if ($FromLauncher -and $choice.kept) { return }
        if ($old -and $choice.kept -and $old.mode -eq "chatgpt") { return }
        if ($old) { try { $old.mode = "custom"; Write-Utf8File $cfg ($old | ConvertTo-Json -Depth 4) } catch {} }
        elseif ($choice.mode -eq "chatgpt") { Write-Utf8File $cfg (@{ mode = "custom" } | ConvertTo-Json) }
        return
    }
    $m = $TierTable.models.($choice.model)
    $mode = if ($choice.mode -eq "builtin") { "builtin" } else { "custom" }
    if ($choice.kept -and $old -and ($old.mode -in @("builtin", "custom", "chatgpt"))) { $mode = $old.mode }
    $data = [ordered]@{
        mode = $mode
        model = $choice.model; model_label = $m.label
        model_file = $modelPath; model_ok = [bool]$modelOk
        server_exe = $exe; server_ok = [bool]$serverOk
        llama_release = $(if ($script:KeptLlamaRelease) { $script:KeptLlamaRelease } else { $TierTable.llama_cpp.release }); build = $choice.build
        tier = $choice.tier; context = [int]$choice.context; kv_cache = $choice.kv_cache
        voice_device = $choice.voice_device; gpu_layers = 999; port = 8091
        history_default = [int]$choice.history_default; vram_need_gb = [double]$choice.vram_need_gb
        simulated = [bool]$choice.simulated; written = (Get-Date -Format s); installer = $InstallerVersion
    }
    if ($old -and $old.selected_file -and (Test-Path -LiteralPath ([string]$old.selected_file))) { $data.selected_file = [string]$old.selected_file }
    if ($old -and $old.history_budget) { $data.history_budget = [int]$old.history_budget }
    Write-Utf8File $cfg ($data | ConvertTo-Json -Depth 4)
    Log ("  Built-in model settings saved: " + $cfg)
}

# llama.cpp for this PC's build, falling back to the general Vulkan build
# when the CUDA one cannot be installed or started. Returns the path to
# llama-server.exe, or "" (the reason is logged); $choice.build is updated.
# v4.13.2: NOT when the CUDA build only failed to DOWNLOAD (2026-11-08, a
# tester with an RTX 3080 Ti during a GitHub outage: every download said
# 504, and the installer went on to Vulkan - had GitHub come back between
# the two, an NVIDIA card would have quietly got the slower Vulkan build).
# The choice stays CUDA; running the installer again fetches it (the build
# is decided from the graphics card on every run, never from a fallback).
function Install-LlamaWithFallback($choice){
    try { return (Install-LlamaBuild $choice.build) }
    catch {
        Log ("  " + $_.Exception.Message) "Yellow"
        if ($_.Exception.Data["amadeus_kind"] -eq "download") {
            Log ("  The " + $choice.build + " version of llama.cpp (the right one for this PC) could not be downloaded right now. Run the installer again later - it continues where it stopped.") "Yellow"
            return ""
        }
        if ($choice.build -ne "vulkan") {
            Log "  Trying the general (Vulkan) version of llama.cpp instead..." "Yellow"
            try { $exe = Install-LlamaBuild "vulkan"; $choice.build = "vulkan"; return $exe } catch { Log ("  " + $_.Exception.Message) "Red" }
        }
    }
    return ""
}

# An update brings a newer llama.cpp. When that one cannot be installed right
# now (a failed download), the older one this Amadeus already uses stays in
# use: returns its llama-server.exe, or "" when there is none that works.
$script:KeptLlamaRelease = ""
function Get-KeptLlama($proj, $choice){
    $script:KeptLlamaRelease = ""
    $cfg = Join-Path $proj "backend\data\local_llm.json"
    if (-not (Test-Path -LiteralPath $cfg)) { return "" }
    try { $old = Get-Content -LiteralPath $cfg -Raw -Encoding UTF8 | ConvertFrom-Json } catch { return "" }
    $rel = [string]$old.llama_release; $exe = [string]$old.server_exe
    if (-not $old.server_ok -or -not $rel -or $rel -eq $TierTable.llama_cpp.release -or -not $old.build) { return "" }
    if (-not $exe -or -not (Test-Path -LiteralPath $exe -PathType Leaf)) { return "" }
    $script:KeptLlamaRelease = $rel
    $choice.build = [string]$old.build
    Log ("  Her model keeps running with the llama.cpp you already have (" + $rel + "). Run the installer again later to get the newer one.") "Yellow"
    return $exe
}

# The last install step for option A: helper program + model. A
# failed download never stops the install - the summary says what to do.
# Returns $true when everything she needs is in place.
function Install-BuiltinLlm($proj, $choice){
    $m = $TierTable.models.($choice.model)
    $modelPath = Join-Path $ModelsDir $m.file
    $exe = ""; $serverOk = $false; $modelOk = $false
    if ($SkipLlmDownload) {
        Log "  (TEST: -SkipLlmDownload - nothing is downloaded; the settings file is written as 'missing'.)" "Magenta"
    } else {
        $exe = Install-LlamaWithFallback $choice
        if (-not $exe) { $exe = Get-KeptLlama $proj $choice }
        $serverOk = [bool]$exe
        try { Get-VerifiedFile (Get-HfUrl $m $m.file) $modelPath $m.bytes $m.sha256 $m.label; $modelOk = $true }
        catch { Log ("  " + $_.Exception.Message) "Red" }
        # Her vision file: lets her built-in model see the pictures and video
        # frames you show her. A failed download never stops the install.
        if ($m.mmproj) {
            try { Get-VerifiedFile (Get-HfUrl $m $m.mmproj.file) (Join-Path $ModelsDir $m.mmproj.save_as) $m.mmproj.bytes $m.mmproj.sha256 ($m.label + " - vision file") }
            catch { Log ("  Vision file not downloaded - she works, but cannot see pictures or videos until you run the installer again: " + $_.Exception.Message) "Yellow" }
        }
    }
    Write-LocalLlmConfig $proj $choice $exe $serverOk $modelPath $modelOk
    return ($serverOk -and $modelOk)
}

# Option B on a PC with a graphics card (2026-10-18): install llama.cpp
# too (no model), so the user can run a GGUF of their own later - Settings
# -> Connection -> Built-in, with this PC's tier settings. Her intro tells
# DIY users they can. A cloud-only user pays ~0.6 GB (NVIDIA) / 33 MB.
function Install-LocalModelRunner($proj, $choice, $hw){
    $c = $hw.choice
    $run = [pscustomobject]@{
        mode = "custom"; model = $c.model; tier = $c.tier; build = $c.build
        context = $c.context; kv_cache = $c.kv_cache; voice_device = $c.voice_device
        history_default = $c.history_default; vram_need_gb = $c.vram_need_gb
        simulated = [bool]$hw.simulated; kept = [bool]$choice.kept
    }
    $m = $TierTable.models.($c.model)
    $modelPath = Join-Path $ModelsDir $m.file
    New-Item -ItemType Directory -Force -Path $ModelsDir | Out-Null
    $exe = ""
    if ($SkipLlmDownload) { Log "  (TEST: -SkipLlmDownload - llama.cpp is not downloaded.)" "Magenta" }
    else {
        $exe = Install-LlamaWithFallback $run
        if (-not $exe) { $exe = Get-KeptLlama $proj $run }
    }
    # Her own tier model, if an earlier option-A install left it (checked).
    $modelOk = (Test-Path -LiteralPath $modelPath) -and (Test-Path -LiteralPath ($modelPath + ".verified"))
    Write-LocalLlmConfig $proj $run $exe ([bool]$exe) $modelPath $modelOk
    return [bool]$exe
}

# ---------- the big downloads start in the background (v4.13) ----------
# Her voice files (~1.2 GB), her model (4-7 GB), its vision file and
# llama.cpp used to download one after another, late in the install, after
# ~10 minutes of installing that mostly keeps the processor busy, not the
# internet. They now start right after the A/B question, in Windows' own
# curl.exe without a window, into the same ".part" files Get-VerifiedFile
# uses: when the install reaches the step that needs them, Get-VerifiedFile
# finds them finished (or half-finished, and continues them) and checks
# each one exactly as before. Two separate downloads ("voice" and "model"),
# so the voice step never waits for the much bigger model. Safe if anything
# goes wrong: a download that fails or is cut off is simply resumed then;
# a re-run first stops a background download an earlier run left behind.
# Her memory's search model (~1.2 GB) also downloads in the background,
# right after her memory is set up (it used to come at her first start).
function Get-BgPidFile($name){ return (Join-Path $ModelsDir ("downloads\background_" + $name + ".pid")) }

# Every file the chosen option downloads at its local-model step:
# [url, dest, bytes, sha256]. Option A: llama.cpp + model + vision file;
# option B on a PC with a graphics card: llama.cpp only.
function Get-LocalLlmFiles($choice, $hw){
    $files = @()
    $build = $null
    if ($choice.mode -eq "builtin") { $build = $choice.build }
    elseif ($hw.choice.offered) { $build = $hw.choice.build }
    if (-not $build) { return $files }
    $rel = $TierTable.llama_cpp.release
    if (-not (Test-LlamaInstalled $build)) {
        foreach ($f in $TierTable.llama_cpp.builds.$build.files) {
            $files += ,@(("https://github.com/ggml-org/llama.cpp/releases/download/" + $rel + "/" + $f.name),
                         (Join-Path $ModelsDir ("downloads\" + $f.name)), $f.bytes, $f.sha256)
        }
    }
    if ($choice.mode -eq "builtin") {
        $m = $TierTable.models.($choice.model)
        $files += ,@((Get-HfUrl $m $m.file), (Join-Path $ModelsDir $m.file), $m.bytes, $m.sha256)
        if ($m.mmproj) {
            $files += ,@((Get-HfUrl $m $m.mmproj.file), (Join-Path $ModelsDir $m.mmproj.save_as), $m.mmproj.bytes, $m.mmproj.sha256)
        }
    }
    # Already downloaded and checked: nothing to fetch.
    return @($files | Where-Object {
        $marker = $_[1] + ".verified"
        -not ((Test-Path -LiteralPath $_[1]) -and (Test-Path -LiteralPath $marker) -and
              ((Get-Content -LiteralPath $marker -Raw).Trim() -eq ($_[3] + " " + [string][int64]$_[2])))
    })
}

# Her voice: ONLY the files the engine loads for her (its "v2" setup -
# tested 2026-10-24: she speaks with exactly these). The engine's model page
# holds every engine version (~6.5 GB, and the old full download left a
# ~13 GB copy in the temp folder). Pinned to one version of that page, each
# file checked against its published checksum.
$VoiceRepoUrl = "https://huggingface.co/lj1995/GPT-SoVITS/resolve/8f8857563c040d542de108a2c18b0425abd6c9c5/"
$VoiceFileTable = @(
    @("chinese-roberta-wwm-ext-large/config.json", 963, "3d57de2fd7e80d0e5c8ff194f0bbb6baa10df7e43fc262a0cc71298a78b0a3e5"),
    @("chinese-roberta-wwm-ext-large/tokenizer.json", 268962, "173796956820ea27bd14f76bf28162607ff4254807e2948253eb5b46f5bb643b"),
    @("chinese-roberta-wwm-ext-large/pytorch_model.bin", 651225145, "e53a693acc59ace251d143d068096ae0d7b79e4b1b503fa84c9dcf576448c1d8"),
    @("chinese-hubert-base/config.json", 1449, "c3e5060a1277e0f078cc6be9da4528a605dba6ece93018981fe2c820e5c7b103"),
    @("chinese-hubert-base/preprocessor_config.json", 212, "dcd684124d06722947939d41ea6ae58dbf10968c60a11a29f23ddc602c64a29b"),
    @("chinese-hubert-base/pytorch_model.bin", 188811417, "24164f129c66499d1346e2aa55f183250c223161ec2770c0da3d3b08cf432d3c"),
    @("gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt", 155315150, "732f94e63b148066e24c7f9d2637f3374083e637635f07fbdb695dee20ddbe1f"),
    @("gsv-v2final-pretrained/s2G2333k.pth", 106035259, "924fdccaa3c574bf139c25c9759aa1ed3b3f99e19a7c529ee996c2bc17663695")
)
# Her voice's language detector (optional: the engine downloads it itself
# the first time she speaks if it is missing).
$VoiceLidFile = @("https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.bin", "fast_langdetect/lid.176.bin", 131266198, "7e69ec5451bc261cc7844e49e4792a85d7f09c06789ec800fc4a44aec362764e")

# [url, staging dest, bytes, sha256, final path] for each voice file not in
# place yet. They download into <install folder>\downloads\voice (the voice
# engine's folder may not exist yet, and an incomplete one is re-downloaded
# whole) and move into pretrained_models at the voice step.
function Get-VoiceFiles {
    $pm = Join-Path $InstallDir "Amadeus-Project\GPT-SoVITS\GPT_SoVITS\pretrained_models"
    $stage = Join-Path $InstallDir "downloads\voice"
    $files = @()
    foreach ($v in @($VoiceFileTable) + ,$VoiceLidFile) {
        $rel = $v[0]; $url = $VoiceRepoUrl + $rel; $bytes = $v[1]; $sha = $v[2]
        if ($v.Count -eq 4) { $url = $v[0]; $rel = $v[1]; $bytes = $v[2]; $sha = $v[3] }
        $rel = $rel.Replace('/', '\')
        $files += ,@($url, (Join-Path $stage $rel), $bytes, $sha, (Join-Path $pm $rel))
    }
    # Already in place (an earlier install): nothing to fetch.
    return @($files | Where-Object { -not ((Test-Path -LiteralPath $_[4]) -and (Get-Item -LiteralPath $_[4]).Length -eq $_[2]) })
}

# A background download (or memory model fetch) an earlier, stopped run
# left behind: stop it, so two downloads never write the same file. Its
# ".part" files stay, to resume.
function Stop-BackgroundDownloads {
    $dir = Join-Path $ModelsDir "downloads"
    foreach ($pf in @(Get-ChildItem -LiteralPath $dir -Filter "background_*.pid" -ErrorAction SilentlyContinue)) {
        $id = 0
        try { $id = [int](Get-Content -LiteralPath $pf.FullName -Raw).Trim() } catch {}
        if ($id) {
            $p = Get-Process -Id $id -ErrorAction SilentlyContinue
            if ($p -and $p.ProcessName -in @("curl", "python")) { try { $p.Kill(); $p.WaitForExit(5000) | Out-Null } catch {} }
        }
        Remove-Item -LiteralPath $pf.FullName -Force -ErrorAction SilentlyContinue
    }
}

# Start one hidden background program; its process id goes to the pid file.
function Start-Hidden($name, $exe, [string[]]$argv, $childEnv){
    $pidFile = Get-BgPidFile $name
    New-Item -ItemType Directory -Force -Path (Split-Path $pidFile -Parent) | Out-Null
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $psi.Arguments = Join-ProcessArgs $argv
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    if ($childEnv) {
        foreach ($key in $childEnv.Keys) { $psi.EnvironmentVariables[$key] = $childEnv[$key] }
    }
    # A neutral folder: the installer's own current folder can be the app's
    # backend, whose files (memory.py, api.py, ...) Python would load first.
    $psi.WorkingDirectory = Split-Path $pidFile -Parent
    $p = [Diagnostics.Process]::Start($psi)
    Set-Content -LiteralPath $pidFile -Value $p.Id -NoNewline -Encoding ascii
    return $p
}

# One background curl for a list of [url, dest, bytes, ...] files.
function Start-BgCurl($name, $files, $label){
    $todo = @()
    foreach ($f in @($files)) {
        if (Test-Path -LiteralPath $f[1]) { continue }          # unchecked file: Get-VerifiedFile decides
        $part = $f[1] + ".part"
        if ((Test-Path -LiteralPath $part) -and (Get-Item -LiteralPath $part).Length -ge $f[2]) { continue }
        New-Item -ItemType Directory -Force -Path (Split-Path $f[1] -Parent) | Out-Null
        $todo += ,$f
    }
    if ($todo.Count -eq 0) { return }
    $argv = @("-L", "--fail", "--retry", "5", "--retry-delay", "10", "--connect-timeout", "30", "-C", "-",
              "-s", "-S", "--stderr", (Join-Path $ModelsDir ("downloads\background_" + $name + ".log")))
    foreach ($f in $todo) { $argv += @("-o", ($f[1] + ".part"), $f[0]) }
    try {
        $p = Start-Hidden $name (Join-Path $env:SystemRoot "System32\curl.exe") $argv
        $gb = [math]::Round((($todo | ForEach-Object { [double]$_[2] }) | Measure-Object -Sum).Sum / 1GB, 1)
        Log ("  " + $label + " (" + $gb + " GB) start downloading in the background now, while everything else installs.") "Green"
        Write-LogOnly ("  background download '" + $name + "' (curl pid " + $p.Id + "): " + (($todo | ForEach-Object { Split-Path $_[1] -Leaf }) -join ", "))
    } catch {
        Write-LogOnly ("  background download '" + $name + "' not started (" + $_.Exception.Message + ") - its step downloads the files.")
    }
}

function Start-BackgroundDownloads($choice, $hw){
    if (-not (Test-Path (Join-Path $env:SystemRoot "System32\curl.exe"))) { return }   # each step downloads its files as before
    Stop-BackgroundDownloads
    Start-BgCurl "voice" @(Get-VoiceFiles) "Her voice files"
    if (-not $SkipLlmDownload) {
        $label = if ($choice.mode -eq "builtin") { "Her model files" } else { "llama.cpp (to run a model of your own later)" }
        Start-BgCurl "model" @(Get-LocalLlmFiles $choice $hw) $label
    }
}

# When a step needs them: let a still-running background download finish
# (showing its progress), then Get-VerifiedFile checks every file as before.
# Without a file list (her memory's model) it shows the time waited.
function Wait-Background($name, $files, $activity){
    $pidFile = Get-BgPidFile $name
    if (-not (Test-Path -LiteralPath $pidFile)) { return }
    $id = 0
    try { $id = [int](Get-Content -LiteralPath $pidFile -Raw).Trim() } catch {}
    $p = if ($id) { Get-Process -Id $id -ErrorAction SilentlyContinue } else { $null }
    if ($p -and $p.ProcessName -in @("curl", "python") -and -not $p.HasExited) {
        $files = @($files)
        $total = (($files | ForEach-Object { [double]$_[2] }) | Measure-Object -Sum).Sum
        Log ("  " + $activity + " - still going in the background, waiting for it to finish...")
        $ProgressPreference = "Continue"
        $started = Get-Date
        while (-not $p.HasExited) {
            if ($total -gt 0) {
                $have = 0.0
                foreach ($f in $files) {
                    foreach ($path in @($f[1], ($f[1] + ".part"))) {
                        if (Test-Path -LiteralPath $path) { $have += (Get-Item -LiteralPath $path).Length; break }
                    }
                }
                $pct = [int][math]::Min(100, 100 * $have / $total)
                Write-Progress -Id 2 -ParentId 1 -Activity $activity -Status ("{0:N1} of {1:N1} GB" -f ($have / 1GB), ($total / 1GB)) -PercentComplete $pct
            } else {
                Write-Progress -Id 2 -ParentId 1 -Activity $activity -Status ("{0} s" -f [int]((Get-Date) - $started).TotalSeconds)
            }
            Start-Sleep -Seconds 2
        }
        Write-Progress -Id 2 -ParentId 1 -Activity $activity -Completed
        Write-LogOnly ("  background '" + $name + "' finished")
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
}

# Her memory's search model (Qwen3-Embedding-0.6B, ~1.2 GB): fetched into
# the usual model cache by her memory's own Python, in the background, right
# after her memory is set up. Not fatal: she fetches it at her first start
# if this could not finish.
$EmbedModel = "Qwen/Qwen3-Embedding-0.6B"
$EmbedCacheFolder = "hub\models--Qwen--Qwen3-Embedding-0.6B"
function Get-HfHome {
    if ($script:OutsideHfHome) { return $script:OutsideHfHome }
    return $Layout.HfHome
}
function Test-EmbedModelCached($homeDir = (Get-HfHome)){
    return (Test-EmbedModelFolder (Join-Path $homeDir $EmbedCacheFolder))
}
function Test-EmbedModelFolder($folder){
    $snap = Join-Path $folder "snapshots"
    foreach ($dir in (Get-ChildItem -LiteralPath $snap -Directory -ErrorAction SilentlyContinue)) {
        if ((Test-Path -LiteralPath (Join-Path $dir.FullName "model.safetensors") -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $dir.FullName "config.json") -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $dir.FullName "tokenizer.json") -PathType Leaf)) { return $true }
    }
    return $false
}
function Find-CachedEmbedFolder($recordedHome, [switch]$External){
    $folders = @()
    if ($recordedHome) { $folders += Join-Path $recordedHome $EmbedCacheFolder }
    foreach ($hub in @($env:HF_HUB_CACHE, $env:HUGGINGFACE_HUB_CACHE)) {
        if (Test-InstallDirOk $hub) { $folders += Join-Path $hub (Split-Path $EmbedCacheFolder -Leaf) }
    }
    $xdgHome = if (Test-InstallDirOk $env:XDG_CACHE_HOME) { Join-Path $env:XDG_CACHE_HOME "huggingface" }
    foreach ($homeDir in @($env:HF_HOME, $xdgHome, (Join-Path $env:USERPROFILE ".cache\huggingface"))) {
        if (Test-InstallDirOk $homeDir) { $folders += Join-Path $homeDir $EmbedCacheFolder }
    }
    foreach ($folder in ($folders | Select-Object -Unique)) {
        if ($External -and -not (Test-ExternalCleanupPath $folder)) { continue }
        if (Test-EmbedModelFolder $folder) { return $folder }
    }
}
function Start-EmbedModelDownload($venv){
    if (Test-EmbedModelCached) { return }
    $py = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $py -PathType Leaf)) { return }
    # A small script (isolated mode: no current folder on Python's path) that
    # writes any error to a log, so a failure is never silent.
    $dl = Join-Path $ModelsDir "downloads"
    New-Item -ItemType Directory -Force -Path $dl | Out-Null
    $script = Join-Path $env:TEMP "fetch_memory_model.py"
    $errLog = Join-Path $dl "background_memory.log"
    Remove-Item -LiteralPath $errLog -Force -ErrorAction SilentlyContinue
    Write-Utf8File $script ("import sys, traceback`r`ntry:`r`n    from huggingface_hub import snapshot_download`r`n    snapshot_download('" + $EmbedModel + "')`r`nexcept Exception:`r`n    open(sys.argv[1], 'w', encoding='utf-8').write(traceback.format_exc())`r`n    sys.exit(1)`r`n")
    try {
        $hfHome = Get-HfHome
        $hub = Join-Path $hfHome "hub"
        $hfEnv = @{ HF_HOME = $hfHome; HF_XET_CACHE = Join-Path $Layout.Cache "hf-xet";
            HF_HUB_CACHE = $hub; HUGGINGFACE_HUB_CACHE = $hub }
        $p = Start-Hidden "memory" $py @("-I", $script, $errLog) $hfEnv
        Log "  Her memory's search model (about 1.2 GB) starts downloading in the background now." "Green"
        Write-LogOnly ("  background download 'memory' (python pid " + $p.Id + "): " + $EmbedModel)
    } catch {
        Write-LogOnly ("  memory model download not started (" + $_.Exception.Message + ") - she fetches it at her first start.")
    }
}
function Wait-EmbedModelDownload {
    $script = Join-Path $env:TEMP "fetch_memory_model.py"
    if (-not (Test-Path -LiteralPath $script)) { return }   # never started (no memory, or already cached)
    Wait-Background "memory" @() "Downloading her memory's search model"
    $errLog = Join-Path $ModelsDir "downloads\background_memory.log"
    if (Test-Path -LiteralPath $errLog) { Write-LogOnly ("  memory model download error: " + (Get-Content -LiteralPath $errLog -Raw)) }
    if (Test-EmbedModelCached) { Log "  Her memory's search model is in place." "Green" }
    else { Log "  Her memory's search model could not be downloaded right now - she fetches it at her first start." "Yellow" }
    Remove-Item -LiteralPath $script -Force -ErrorAction SilentlyContinue
}

function Get-InstalledLlamaExe($build){
    $done = Join-Path $ModelsDir ("llama.cpp\" + $TierTable.llama_cpp.release + "-" + $build + "\install_complete.txt")
    if (-not (Test-Path -LiteralPath $done -PathType Leaf)) { return }
    $dir = Split-Path $done -Parent
    $exe = [IO.File]::ReadAllText($done).Trim()
    if ($exe -and (Test-InstallDirOk $exe) -and (Test-PathUnder $exe $dir) -and (Test-Path -LiteralPath $exe -PathType Leaf)) {
        return $exe
    }
    $localExe = Get-ChildItem -LiteralPath $dir -Recurse -Filter "llama-server.exe" -File | Select-Object -First 1
    if ($localExe) { return $localExe.FullName }
}
function Test-LlamaInstalled($build){ return [bool](Get-InstalledLlamaExe $build) }

$SpeechRev = "536b0662742c02347bc0e980a01041f333bce120"
$SpeechSubdir = "speech\faster-whisper-small"
$SpeechFiles = @(
    @("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    @("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    @("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    @("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"))
$ToolMarkers = [ordered]@{
    git = @("git\cmd\git.exe"); 'git-lfs' = @("git-lfs\git-lfs.exe"); node = @("node\node.exe")
    ffmpeg = @("ffmpeg\bin\ffmpeg.exe", "ffmpeg\bin\ffprobe.exe"); speech = @()
}
function Test-SpeechFiles($dir){
    foreach ($file in $SpeechFiles) {
        $item = Get-Item -LiteralPath (Join-Path $dir $file[0]) -ErrorAction SilentlyContinue
        if (-not $item -or $item.PSIsContainer -or $item.Length -ne $file[1]) { return $false }
    }
    return $true
}
function Test-ToolPart($base, $part){
    if ($part -eq "speech") { return (Test-SpeechFiles (Join-Path $base $SpeechSubdir)) }
    foreach ($marker in $ToolMarkers[$part]) {
        if (-not (Test-Path -LiteralPath (Join-Path $base $marker) -PathType Leaf)) { return $false }
    }
    if ($part -eq "node") { return (-not (Get-NodeProblem (Join-Path $base ($ToolMarkers.node[0])))) }
    return $true
}
function Test-FfmpegPair { return [bool]((Get-Command ffmpeg -ErrorAction SilentlyContinue) -and (Get-Command ffprobe -ErrorAction SilentlyContinue)) }

# The local-model step for whichever option was chosen. Returns $true
# when option A's model is ready (option B: when llama.cpp is in place).
function Install-LocalLlm($proj, $choice, $hw){
    Wait-Background "model" @(Get-LocalLlmFiles $choice $hw) "Downloading her model"
    if ($choice.mode -eq "builtin") { return (Install-BuiltinLlm $proj $choice) }
    if ($hw.choice.offered) { return (Install-LocalModelRunner $proj $choice $hw) }
    Write-LocalLlmConfig $proj $choice "" $false "" $false   # switches an earlier option-A install off
    return $false
}

# The last question: start Amadeus right away? The installer runs as
# administrator, and a program it starts directly would run as administrator
# too (and so would the browser she opens). Windows Explorer starts her
# instead - as the normal user, exactly like a double-click on the file.
function Offer-StartAmadeus($proj){
    $ProgressPreference = "Continue"
    Write-Progress -Id 1 -Activity "Installing Amadeus" -Completed
    if ($FromLauncher) { return }
    $bat = Join-Path $proj "start_windows.bat"
    if (-not (Test-Path $bat)) { Read-Host "Press Enter to close this window" | Out-Null; return }
    Log ""
    if ((Read-Answer "Start Amadeus now? Type Y (yes) or N (no, I'll start it later)" @("Y","N")) -eq "Y") {
        try {
            Start-Process -FilePath (Join-Path $env:SystemRoot "explorer.exe") -ArgumentList ('"' + $bat + '"')
            Log "  Amadeus is starting in her own window (the first start takes a little longer). You can close this one." "Green"
        } catch {
            Log ("  Could not start her from here (" + $_.Exception.Message + "). Double-click start_windows.bat instead.") "Yellow"
        }
    } else {
        Log ("  To start her later, double-click: " + $bat)
    }
    Read-Host "Press Enter to close this window" | Out-Null
}

function Get-MemoryVenvPaths($proj){
    $base = Join-Path $proj "memory_sidecar"
    return @( (Join-Path $base "venv"), (Join-Path $base ".venv_installed") )
}

function Get-ActiveMemoryVenvPaths($proj){
    # Match the launcher's priority for the venv inside the current runtime.
    $venv = Read-RuntimePath $proj "cm_venv.txt"
    $record = Join-Path $proj ".runtime\cm_venv.txt"
    $runtimeVenv = Join-Path $Layout.Envs "$EnvCm-venv"
    if (Test-Path -LiteralPath $runtimeVenv -PathType Container) {
        $marker = if (Test-SamePath $venv $runtimeVenv) { $record } else { Join-Path $runtimeVenv ".venv_installed" }
        return @($runtimeVenv, $marker)
    }
    if ($venv -and (Test-Path -LiteralPath (Join-Path $venv "Scripts\python.exe") -PathType Leaf)) {
        return @($venv, $record)
    }
    Get-MemoryVenvPaths $proj
}

function Restore-MemoryVenv($paths, [bool]$keepNew){
    foreach ($path in $paths) {
        $backup = $path + ".before-amadeus-move"
        if (-not (Test-Path -LiteralPath $backup)) { continue }
        Assert-OrdinaryPath $backup
        Assert-OrdinaryPath $path
        if ($keepNew) { Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction Stop }
        else {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction Stop }
            Move-Item -LiteralPath $backup -Destination $path -ErrorAction Stop
        }
    }
}


function Test-PathUnder($path, $root){
    return [IO.Path]::GetFullPath($path).StartsWith(
        [IO.Path]::GetFullPath($root).TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)
}

function Assert-OrdinaryPath($path){
    for ($dir = [IO.Path]::GetFullPath($path); $dir; $dir = [IO.Path]::GetDirectoryName($dir)) {
        $item = Get-Item -LiteralPath $dir -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw ("This migration path points elsewhere: " + $dir)
        }
    }
}

function Get-TreeManifest($root, $dir = $root, [bool]$shared = $false){
    foreach ($item in (Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)) {
        $link = [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
        $length = $item.Length
        $source = $item.FullName
        if ($link) {
            if (-not $shared -or $item.PSIsContainer -or -not $item.Target) {
                throw ("This migration path points elsewhere: " + $source)
            }
            # HF snapshots can link to blobs in this same model folder.
            $source = [string]@($item.Target)[0]
            if (-not [IO.Path]::IsPathRooted($source)) { $source = Join-Path $item.DirectoryName $source }
            $source = [IO.Path]::GetFullPath($source)
            if (-not (Test-PathUnder $source $root)) { throw ("Model link leaves its cache folder: " + $item.FullName) }
            Assert-OrdinaryPath $source
            $length = (Get-Item -LiteralPath $source -ErrorAction Stop).Length
        }
        [pscustomobject]@{
            Relative = $item.FullName.Substring($root.Length).TrimStart('\')
            Directory = $item.PSIsContainer; Bytes = $length; Source = $source
        }
        if ($item.PSIsContainer) { Get-TreeManifest $root $item.FullName $shared }
    }
}

function Copy-VerifiedTree($stage, $manifest){
    New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
    foreach ($entry in $manifest) {
        $dest = Join-Path $stage $entry.Relative
        if ($entry.Directory) { New-Item -ItemType Directory -Path $dest -ErrorAction Stop | Out-Null }
        else { [IO.File]::Copy($entry.Source, $dest) }
    }
    $copied = @(Get-TreeManifest $stage)
    if ($copied.Count -ne $manifest.Count) { throw ("The copied tree has a different number of files: " + $stage) }
    foreach ($file in ($manifest | Where-Object { -not $_.Directory })) {
        $item = Get-Item -LiteralPath (Join-Path $stage $file.Relative) -ErrorAction Stop
        if ($item.PSIsContainer -or $item.Length -ne $file.Bytes) {
            throw ("The copied file is the wrong size: " + $item.FullName)
        }
    }
}

function Set-AtomicBytes($path, [byte[]]$bytes){
    $tmp = $path + ".amadeus-rewrite"
    Assert-OrdinaryPath $path
    Assert-OrdinaryPath $tmp
    [IO.File]::WriteAllBytes($tmp, $bytes)
    if ([IO.File]::Exists($path)) { [IO.File]::Replace($tmp, $path, [NullString]::Value) }
    else { [IO.File]::Move($tmp, $path) }
}

function New-RuntimeMove($part, $from, $to, $mode){
    if (-not $mode) {
        $mode = if ((Get-InstallDrive $from) -eq (Get-InstallDrive $to)) { "rename" } else { "copy" }
    }
    return [pscustomobject]@{ Part = $part; From = [IO.Path]::GetFullPath($from).TrimEnd('\')
        To = [IO.Path]::GetFullPath($to).TrimEnd('\'); Mode = $mode; Phase = "prepare" }
}

# An update that finds her tools outside her folder asks whether to move them in (MH 2026-12-01). "N" keeps
# every old part where it is and updates her in place (Use-OutsideTools); a part that is missing or broken is
# then set up inside her folder, never outside. The answer is remembered for in-app updates, which cannot ask.
$MigrateAnswerFile = "migrate_tools.txt"
$script:KeepOutside = $false
$script:OutsideEnvs = @{}
$script:OutsideToolDirs = @{}
$script:KeptToolRoots = @()
$script:OutsideHfHome = $null
# Leftovers outside her folder are removed only after a "yes": this run's Y to the move question, a saved Y when
# nothing of hers is outside any more, or a Y to "Remove them?" (MH 2026-12-02).
$script:RemoveAgreed = $false

function Get-SavedMigrateAnswer {
    $file = Join-Path $proj (".runtime\" + $MigrateAnswerFile)
    try {
        Assert-OrdinaryPath $file
        if ([IO.File]::Exists($file)) { return ([IO.File]::ReadAllText($file)).Trim().ToLower() }
    } catch {}
    return ""
}

function Save-MigrateAnswer($answer){
    $file = Join-Path $proj (".runtime\" + $MigrateAnswerFile)
    try {
        Assert-OrdinaryPath $file
        New-Item -ItemType Directory -Force -Path (Split-Path $file -Parent) -ErrorAction Stop | Out-Null
        Set-AtomicBytes $file ($Utf8NoBom.GetBytes($answer))
    } catch { Write-LogOnly ("  could not save the move answer: " + $_) }
}

# Her environments that an earlier version left outside her folder and that still work.
function Get-OutsideEnv($part){
    $records = @{ app = "app_python.txt"; cm = "cm_python.txt"; voice = "voice_python.txt" }
    $name = $EnvNames[$part]
    # Her own working env inside her folder wins: an old copy outside is then only a leftover, never "hers"
    # (an in-app update after a fresh install's "N" must not switch her to it, MH 2026-12-02).
    if (Test-EnvWorks (Join-Path $Layout.Envs $name)) { return }
    $paths = @()
    $recorded = Read-RuntimePath $proj $records[$part]
    if ($recorded -and (Split-Path $recorded -Leaf) -eq "python.exe") { $paths += Split-Path $recorded -Parent }
    foreach ($exe in @($candidates)) {
        $paths += Join-Path (Join-Path (Split-Path (Split-Path $exe -Parent) -Parent) "envs") $name
    }
    $paths += Join-Path $env:USERPROFILE (".conda\envs\" + $name)
    foreach ($path in $paths) {
        if (-not $path -or (Test-PathUnder $path $Layout.Runtime) -or (Split-Path $path -Leaf) -ne $name) { continue }
        try { Assert-OrdinaryPath $path } catch { continue }
        if (Test-EnvWorks $path) { return [IO.Path]::GetFullPath($path).TrimEnd('\') }
    }
}

function Get-OutsideParts($moves){
    $parts = @($moves | ForEach-Object { $_.Part })
    foreach ($part in @("app", "cm", "voice")) { if ((Get-OutsideEnv $part) -and $part -notin $parts) { $parts += $part } }
    return @($parts | Select-Object -Unique)
}

function Confirm-MoveToolsIn($parts){
    $saved = Get-SavedMigrateAnswer
    if ($FromLauncher) {
        # An in-app update cannot ask: it keeps the last answer; without one nothing is moved.
        $answer = if ($saved -eq "yes") { "Y" } else { "N" }
        Log ("  Her tools outside her folder: using your last answer (" + $answer + ").") "Cyan"
    } else {
        $default = if ($saved -eq "no") { "N" } else { "Y" }
        Log ""
        Log ("  Amadeus found her tools from an earlier version outside her folder (" + ($parts -join ", ") + ").") "Yellow"
        Log "  Y = move them into the Amadeus folder and remove the old programs Amadeus put on this PC." "Yellow"
        Log "  N = leave everything where it is (nothing is moved or removed); she is updated in place." "Yellow"
        $answer = Read-Answer ("Move her tools into the Amadeus folder? (Y/N, Enter = " + $default + ")") @("Y", "N", "")
        if (-not $answer) { $answer = $default }
    }
    Save-MigrateAnswer $(if ($answer -eq "Y") { "yes" } else { "no" })
    return ($answer -eq "Y")
}

# A fresh install that finds an earlier, deleted Amadeus's leftovers asks before removing them (MH 2026-12-01).
# Enter = Y; no answer (closed input, an update from the app) = N: everything stays.
function Confirm-RemoveOldLeftovers {
    if ($FromLauncher) {
        Log "  Old Amadeus tools from an earlier install were found in your user folder; they stay (nobody could be asked)."
        return $false
    }
    Log ""
    for ($i = 0; $i -lt 20; $i++) {
        $a = Read-Host "Old Amadeus tools from an earlier install were found in your user folder. Remove them? (Y/N, Enter = Y)"
        if ($null -eq $a) { Log "  (no answer: the old tools stay)"; return $false }
        $a = $a.Trim().ToUpper()
        if ($a -in @("", "Y")) { Log "  (answer: Y)"; return $true }
        if ($a -eq "N") { Log "  (answer: N - the old tools stay)"; return $false }
        Log "  Please type one of: Y, N" "Yellow"
    }
    return $false
}

# "N": every old part that works is used where it is; nothing is moved.
function Use-OutsideTools($moves){
    $script:KeepOutside = $true
    foreach ($part in @("app", "cm", "voice")) {
        $path = Get-OutsideEnv $part
        if ($path) { $script:OutsideEnvs[$EnvNames[$part]] = $path; Log ("  Keeping " + $EnvNames[$part] + " at " + $path + ".") }
    }
    foreach ($move in $moves) {
        if ($ToolMarkers.Contains($move.Part) -and (Test-ToolPart (Split-Path $move.From -Parent) $move.Part)) {
            $script:OutsideToolDirs[$move.Part] = $move.From
            $script:KeptToolRoots += Split-Path $move.From -Parent
        } elseif ($move.Part -eq "embed") {
            $script:OutsideHfHome = Split-Path (Split-Path $move.From -Parent) -Parent
        }
    }
    $script:KeptToolRoots = @($script:KeptToolRoots | Select-Object -Unique)
}

function Get-EnvPrefix($name){
    if ($script:OutsideEnvs.ContainsKey($name)) { return $script:OutsideEnvs[$name] }
    return (Join-Path $Layout.Envs $name)
}

function Get-ToolDir($part){
    if ($script:OutsideToolDirs.ContainsKey($part)) { return $script:OutsideToolDirs[$part] }
    return (Join-Path $ToolsDir $part)
}

function Save-MoveJournal($move, $phase){
    $move.Phase = $phase
    Set-AtomicBytes $MoveJournal ($Utf8NoBom.GetBytes(($move | ConvertTo-Json -Compress)))
}

function Remove-MoveDirectory($path){
    Assert-OrdinaryPath $path
    if ([IO.Directory]::Exists($path)) { Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction Stop }
}

function Get-RuntimeLinkRecords {
    $record = Join-Path $Layout.Runtime 'env_links.txt'
    Assert-OrdinaryPath $record
    if (-not [IO.File]::Exists($record)) { return }
    $lines = [IO.File]::ReadAllLines($record)
    if ($lines.Length % 2) { throw "Invalid runtime link record at $record." }
    for ($i = 0; $i -lt $lines.Length; $i += 2) {
        [pscustomobject]@{ From = $lines[$i]; To = $lines[$i + 1] }
    }
}

function Test-RecordedRuntimeLink($from, $to){
    $item = Get-Item -LiteralPath $from -Force -ErrorAction SilentlyContinue
    if (-not $item -or $item.LinkType -ne 'Junction') { return $false }
    $target = [string](@($item.Target)[0])
    if (-not $target -or ($to -and -not (Test-SamePath $target $to))) { return $false }
    return (Test-RuntimeLinkRecord $from $target)
}

function Test-RuntimeLinkRecord($from, $to){
    foreach ($link in (Get-RuntimeLinkRecords)) {
        if ((Test-SamePath $from $link.From) -and (Test-SamePath $to $link.To)) { return $true }
    }
    return $false
}

function Test-RuntimeLinkMove($move){
    return ($move.Validated -and $move.Mode -in @('rename', 'copy') -and
        -not (Test-SamePath $move.From $InstallDir) -and -not (Test-PathUnder $move.From $InstallDir))
}

function Set-RuntimeLink($move){
    if (Test-RecordedRuntimeLink $move.From $move.To) { return }
    Assert-OrdinaryPath $move.From
    if (Get-Item -LiteralPath $move.From -Force -ErrorAction SilentlyContinue) {
        throw "The old runtime path is in use: $($move.From)"
    }
    $record = Join-Path $Layout.Runtime 'env_links.txt'
    if (-not (Test-RuntimeLinkRecord $move.From $move.To)) {
        $lines = @(Get-RuntimeLinkRecords | ForEach-Object { $_.From; $_.To }) + @($move.From, $move.To)
        Set-AtomicBytes $record ($Utf8NoBom.GetBytes(($lines -join [Environment]::NewLine) + [Environment]::NewLine))
    }
    New-Item -ItemType Junction -Path $move.From -Value $move.To -ErrorAction Stop | Out-Null
}

function Assert-MovePaths($move){
    if ($move.Mode -notin @("rename", "copy", "shared", "repair") -or
        $move.Phase -notin @("prepare", "moving", "restoring", "committed")) { throw "Invalid runtime move journal." }
    $expected = switch ($move.Part) {
        app { Join-Path $Layout.Envs $EnvApp }
        cm { Join-Path $Layout.Envs $EnvCm }
        voice { Join-Path $Layout.Envs $EnvVoice }
        conda { $Layout.Conda }
        embed { Join-Path $Layout.HfHome $EmbedCacheFolder }
        memory {
            $runtimeVenv = Join-Path $Layout.Envs "$EnvCm-venv"
            if (Test-SamePath $move.To $runtimeVenv) { $runtimeVenv } else { $memoryPaths[0] }
        }
        default { if ($ToolMarkers.Contains($move.Part)) { Join-Path $Layout.Tools $move.Part } }
    }
    if (-not (Test-InstallDirOk $move.From) -or -not (Test-SamePath $expected $move.To) -or
        (Test-SamePath $move.From $move.To) -or (Test-PathUnder $move.To $move.From) -or
        (Test-PathUnder $move.From $move.To) -or
        ($move.Mode -ne "repair" -and (Test-PathUnder $move.From $proj)) -or
        ($move.Part -eq "embed" -and $move.Mode -ne "shared") -or
        ($move.Part -eq "memory" -and $move.Mode -ne "repair") -or
        ($move.Mode -ne "repair" -and (Split-Path $move.From -Leaf) -ne (Split-Path $move.To -Leaf))) {
        throw "Invalid source or destination in the runtime move journal."
    }
    if ($move.Part -eq "conda" -and $move.Mode -ne "repair" -and
        -not ((Test-SamePath $move.From $LegacyCondaDir) -or (Test-SamePath $move.From $DefaultCondaDir))) {
        throw "The runtime move journal points to an unexpected Miniconda folder."
    }
    Assert-OrdinaryPath $move.To
    if ($move.Mode -ne "repair") {
        Assert-OrdinaryPath (Split-Path $move.From -Parent)
        if (-not ($move.Phase -eq 'committed' -and (Test-RuntimeLinkMove $move) -and
            (Test-RecordedRuntimeLink $move.From $move.To))) { Assert-OrdinaryPath $move.From }
    }
}

# Use the original bytes for rollback and replace the file entry, since conda
# may have hardlinked the old file into an external package cache.
function Invoke-RuntimeRepair([string[]]$arguments){
    $helper = if ($RuntimeRepairHelper) { $RuntimeRepairHelper } else { Join-Path $proj 'scripts\runtime_repair.py' }
    Assert-OrdinaryPath $helper
    $python = Get-InstallerPython
    if (-not $python) { throw "Could not find Python to repair the runtime paths." }
    & $python -I -S -B $helper @arguments
    if ($LASTEXITCODE -ne 0) { throw "The runtime prefix repair failed." }
}

function Update-PrefixFile($root, $file, $backupDir, $from, $to){
    $backup = Join-Path $backupDir $file.Substring($root.Length).TrimStart('\')
    Invoke-RuntimeRepair @('file', $file, $from, $to, $backup)
}

function Update-PythonPrefix($root, $backup, $from, $to){
    Invoke-RuntimeRepair @('prefix', $root, $from, $to, $backup)
}

function Get-MemoryVenvHome($venv){
    $cfg = Join-Path $venv "pyvenv.cfg"
    if (Test-Path -LiteralPath $cfg -PathType Leaf) {
        Assert-OrdinaryPath $cfg
        $match = [regex]::Match([IO.File]::ReadAllText($cfg), '(?m)^home\s*=\s*([^\r\n]+)')
        if ($match.Success -and (Test-InstallDirOk $match.Groups[1].Value.Trim())) { return $match.Groups[1].Value.Trim() }
    }
}

function Restore-MoveFiles($root, $backup){
    if (-not [IO.Directory]::Exists($backup)) { return }
    foreach ($file in (Get-ChildItem -LiteralPath $backup -File -Recurse -ErrorAction Stop)) {
        if ($file.Name.EndsWith(".amadeus-rewrite")) { continue }
        $path = Join-Path $root $file.FullName.Substring($backup.Length).TrimStart('\')
        Set-AtomicBytes $path ([IO.File]::ReadAllBytes($file.FullName))
    }
}

function Complete-RuntimeMove($move, [bool]$preserveSource){
    $leaveLink = -not $preserveSource -and (Test-RuntimeLinkMove $move)
    $retired = $null
    if ($move.Mode -eq 'copy') {
        $retired = $move.From + '.amadeus-moved'
        Assert-OrdinaryPath $retired
        if ($preserveSource) {
            if (-not [IO.Directory]::Exists($move.From) -and [IO.Directory]::Exists($retired)) {
                [IO.Directory]::Move($retired, $move.From)
            }
        } elseif ([IO.Directory]::Exists($move.From) -and
            -not ($leaveLink -and (Test-RecordedRuntimeLink $move.From $move.To))) {
            if ($leaveLink -and $move.SourceDetached) {
                throw "The old runtime path is in use: $($move.From)"
            }
            [IO.Directory]::Move($move.From, $retired)
        }
        if ($leaveLink -and -not $move.SourceDetached) {
            $move | Add-Member -NotePropertyName SourceDetached -NotePropertyValue $true
            Save-MoveJournal $move 'committed'
        }
    }
    if ($leaveLink) {
        try { Set-RuntimeLink $move }
        catch {
            # Keep the rollback copy until the old path points at the verified component.
            if (-not (Get-Item -LiteralPath $move.From -Force -ErrorAction SilentlyContinue)) {
                Save-MoveJournal $move 'moving'
                Repair-MoveJournal
            }
            throw
        }
    }
    if ($retired -and -not $preserveSource) { Remove-MoveDirectory $retired }
    $python = Join-Path $move.To "python.exe"
    switch ($move.Part) {
        app { Save-RuntimePaths $proj $python $null $null $null $null $null "" }
        cm { Save-RuntimePaths $proj $null $null $null $python $null $null "" }
        voice { Save-RuntimePaths $proj $null $null $python $null $null $null "" }
        conda { Save-RuntimePaths $proj $null (Join-Path $move.To "Scripts\conda.exe") $null $null $null $null "" }
    }
    if ($move.Mode -ne "repair" -and -not $move.UpdateCopy) { Remove-MoveDirectory ($move.To + ".amadeus-previous") }
}

function Repair-MoveJournal {
    if (-not (Test-Path -LiteralPath $MoveJournal -PathType Leaf)) { return }
    Assert-OrdinaryPath $MoveJournal
    $move = [IO.File]::ReadAllText($MoveJournal) | ConvertFrom-Json -ErrorAction Stop
    Assert-MovePaths $move
    $stage = $move.To + ".amadeus-moving"
    $previous = $move.To + ".amadeus-previous"
    if ($move.Phase -eq "committed" -and $move.Mode -eq "rename" -and -not $move.Validated -and
        -not [IO.Directory]::Exists($move.From)) {
        Save-MoveJournal $move "moving"
    }
    if ($move.Phase -eq "committed") {
        if (-not [IO.Directory]::Exists($move.To)) { throw ("The verified migration destination disappeared: " + $move.To) }
        # Older journals may describe a shared source selected by name.
        $preserveSource = $script:UpdateTransaction -or ($move.Mode -eq 'copy' -and (
            -not $move.Validated -or
            ($move.Part -eq 'conda' -and -not (Test-SamePath $move.From $LegacyCondaDir))))
        Complete-RuntimeMove $move $preserveSource
    } else {
        if ($move.Phase -eq "moving") {
            if ($move.Mode -eq 'copy' -and (Test-RuntimeLinkMove $move)) {
                $retired = $move.From + '.amadeus-moved'
                Assert-OrdinaryPath $retired
                if ([IO.Directory]::Exists($retired)) {
                    [IO.Directory]::Move($retired, $move.From)
                }
            }
            if ([IO.Directory]::Exists($move.To)) {
                Restore-MoveFiles $move.To (Join-Path $MoveBackups "prefix")
                if ($move.Mode -eq "rename") { [IO.Directory]::Move($move.To, $move.From) }
                elseif ($move.Mode -ne "repair") { Remove-MoveDirectory $move.To }
            }
            if ($move.Mode -eq "rename" -and -not [IO.Directory]::Exists($move.From)) {
                throw ("Could not restore the original migration source: " + $move.From)
            }
            $memoryPath = if ($move.MemoryVenv) { $move.MemoryVenv } else { $memoryPaths[0] }
            if (-not ((Test-SamePath $memoryPath $memoryPaths[0]) -or (Test-SamePath $memoryPath $runtimeMemoryVenv))) {
                throw "The runtime move journal points to an unexpected memory environment."
            }
            Restore-MoveFiles $memoryPath (Join-Path $MoveBackups "memory")
            Save-MoveJournal $move "restoring"
        }
        if ($move.Mode -ne "repair") {
            Remove-MoveDirectory $stage
            Assert-OrdinaryPath $previous
            if ([IO.Directory]::Exists($previous)) { [IO.Directory]::Move($previous, $move.To) }
        }
    }
    Remove-MoveDirectory $MoveBackups
    Remove-Item -LiteralPath $MoveJournal -Force -ErrorAction Stop
}

function Invoke-RuntimeMove($move){
    try {
        Assert-MovePaths $move
        if ($script:UpdateTransaction -and $move.Mode -ne 'repair') {
            $move.Mode = 'shared'
            Invoke-InstallState @('move', $InstallDir, $move.Part, $move.From, $move.To, $move.Mode)
            $move | Add-Member -NotePropertyName UpdateCopy -NotePropertyValue $true -Force
        }
        if ($move.Part -eq 'conda' -and $move.Mode -ne 'repair' -and
            (-not (Test-SamePath $move.From $LegacyCondaDir) -or
                -not (Test-CondaEnvsEmpty $move.From))) {
            throw 'The old Conda base is in use.'
        }
        $stage = $move.To + ".amadeus-moving"
        $previous = $move.To + ".amadeus-previous"
        if ((Test-Path -LiteralPath $MoveJournal) -or (Test-Path -LiteralPath $MoveBackups) -or
            (Test-Path -LiteralPath $stage) -or (Test-Path -LiteralPath $previous) -or
            ($move.Mode -eq "copy" -and (Test-Path -LiteralPath ($move.From + ".amadeus-moved")))) {
            throw "Could not start a runtime move because its staging files are in use."
        }
        $repairMemory = $null
        if ($move.Part -eq "cm") {
            $active = (Get-ActiveMemoryVenvPaths $proj)[0]
            if (((Test-SamePath $active $memoryPaths[0]) -or (Test-SamePath $active $runtimeMemoryVenv)) -and
                (Test-SamePath (Get-MemoryVenvHome $active) $move.From)) {
                Assert-OrdinaryPath $active
                $repairMemory = $active
                $move | Add-Member -NotePropertyName MemoryVenv -NotePropertyValue $active -Force
            }
        }
        Save-MoveJournal $move "prepare"
        if ($move.Mode -ne "repair") {
            New-Item -ItemType Directory -Path (Split-Path $move.To -Parent) -Force -ErrorAction Stop | Out-Null
            if ([IO.Directory]::Exists($move.To)) { [IO.Directory]::Move($move.To, $previous) }
        }
        Save-MoveJournal $move "moving"
        if ($move.Mode -eq "rename") { [IO.Directory]::Move($move.From, $move.To) }
        elseif ($move.Mode -ne "repair") {
            if ($move.Part -eq "embed") {
                $helper = Join-Path $proj 'scripts\installer_cleanup.py'
                Assert-OrdinaryPath $helper
                Assert-OrdinaryPath $amPy
                $output = & $amPy -I -S -B $helper --copy-embedder $move.From $stage 2>&1
                if ($LASTEXITCODE -ne 0) { throw ("Could not verify the memory model copy: " + ($output -join " ")) }
            } else {
                Copy-VerifiedTree $stage @(Get-TreeManifest $move.From)
            }
            [IO.Directory]::Move($stage, $move.To)
        }
        if ($move.Part -in @("app", "cm", "voice", "conda")) {
            Update-PythonPrefix $move.To (Join-Path $MoveBackups "prefix") $move.From $move.To
        }
        if ($move.Part -eq "memory") {
            Update-PrefixFile $move.To (Join-Path $move.To "pyvenv.cfg") (Join-Path $MoveBackups "prefix") $move.From $cmTarget
        }
        if ($repairMemory) {
            $cfg = Join-Path $repairMemory "pyvenv.cfg"
            $backup = Join-Path $MoveBackups "memory"
            Update-PrefixFile $repairMemory $cfg $backup $move.From $move.To
            if ($move.Mode -eq "repair" -and (Test-SamePath $repairMemory $memoryPaths[0])) {
                $oldInstall = Split-Path (Split-Path (Split-Path $move.From -Parent) -Parent) -Parent
                $oldVenv = Join-Path $oldInstall "Amadeus-Project\memory_sidecar\venv"
                Update-PrefixFile $repairMemory $cfg $backup $oldVenv $repairMemory
                Update-PythonPrefix $repairMemory $backup $oldVenv $repairMemory
            }
        }
        if (-not (Test-MovedPart $move $repairMemory)) { throw ("Smoke test failed for " + $move.To) }
        $move | Add-Member -NotePropertyName Validated -NotePropertyValue $true -Force
        Save-MoveJournal $move "committed"
    } catch {
        Log ("  Could not relocate " + $move.From + ": " + $_.Exception.Message) "Yellow"
        Repair-MoveJournal
        # The copy is discarded and the original is untouched. An old part that fails its checks (for example a
        # v2.1.1 app toolbox without a newer package, or a half-built one) is set up again by the caller
        # ($failedMoves); cleanup retires the old one later.
        return $false
    }
    Repair-MoveJournal
    Log ("  Runtime component ready at " + $move.To) "Green"
    return $true
}

function Measure-TreeGb($path, $exclude){
    if (-not (Test-Path -LiteralPath $path -PathType Container)) { return 0 }
    try {
        $total = 0.0
        foreach ($entry in (Get-ChildItem -LiteralPath $path -Force -ErrorAction Stop)) {
            if ($entry.Name -in $exclude -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
            if ($entry.PSIsContainer) { $total += Measure-TreeGb $entry.FullName }
            else { $total += $entry.Length / 1GB }
        }
        return $total
    } catch { return 0 }
}

# Space checks use the same local probes and file lists as the install steps.
$TorchProbe = "try:`n    import torch`n    print('T|' + torch.__version__ + '|' + str(torch.version.cuda or 'cpu') + '|' + str(torch.cuda.is_available()))`nexcept Exception:`n    print('NONE')`n"
$GpuProbe = "import torch`nif not torch.cuda.is_available():`n    print('GPU_NO')`nelse:`n    try:`n        x = torch.ones(8, device='cuda')`n        print('GPU_OK' if float((x * 2).sum()) == 16.0 else 'GPU_FAIL|wrong result')`n    except Exception as e:`n        print('GPU_FAIL|' + (str(e).strip().splitlines() or [''])[0])`n"
$PythonPrefixProbe = "import os, sys, pip; assert os.path.normcase(os.path.abspath(sys.prefix)) == os.path.normcase(os.path.abspath(sys.argv[1])); "
$AppSmokeProbe = "import api; import ddgs; import e2k; import PIL; import pypdf; import docx; print('SMOKE_OK')"
$MemorySmokeProbe = "import fastapi; import uvicorn; import sentence_transformers; import huggingface_hub; print('SMOKE_OK')"
$AppModules = @("flask", "flask_cors", "requests", "tqdm", "langchain", "langchain_openai", "pydantic", "ddgs", "e2k", "PIL", "pypdf", "docx", "uv")
$VoiceModules = @("torchvision", "torchaudio", "transformers", "librosa", "gradio", "nltk", "soundfile", "faster_whisper")
function Get-TorchStatus($python, $build, $selector){
    $info = ""
    if ($python) { $info = (& $python -c $TorchProbe 2>&1 | Out-String).Trim() }
    elseif ($selector) { $info = (& $conda run @selector python -c $TorchProbe 2>&1 | Out-String).Trim() }
    $result = [regex]::Match($info, '(?m)^T\|([^|\r\n]+)\|([^|\r\n]+)\|(True|False)\s*$')
    $ready = $result.Success -and (
        ($build -eq 'cuda' -and $result.Groups[3].Value -eq 'True') -or
        ($build -eq 'cpu' -and $result.Groups[2].Value -eq 'cpu'))
    return [pscustomobject]@{ Ready = $ready; Version = $result.Groups[1].Value; Info = $info }
}

function Test-PythonModules($python, $modules){
    if (-not $python) { return $false }
    & $python -I -c "import importlib.util, sys; sys.exit(any(importlib.util.find_spec(m) is None for m in sys.argv[1:]))" @modules 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Test-VersionCommand($exe, $argument){
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $false }
    $result = & $exe $argument 2>&1 | Out-String
    Write-LogOnly ($exe + " " + $argument + ": " + $result.Trim())
    return ($LASTEXITCODE -eq 0 -and [bool]$result.Trim())
}

function Test-AppSmoke($python, $proj, $prefix){
    Push-Location (Join-Path $proj "backend") -ErrorAction Stop
    try {
        $probe = if ($prefix) { $PythonPrefixProbe + $AppSmokeProbe } else { $AppSmokeProbe }
        $out = & $python -B -c $probe $prefix 2>&1 | Out-String
        Write-LogOnly ("  backend smoke test output: " + $out.Trim())
        return ($LASTEXITCODE -eq 0 -and $out -match '(?m)^SMOKE_OK\s*$')
    } finally { Pop-Location }
}

function Test-MemorySmoke($venv, $base){
    $python = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { return $false }
    $probe = if ($base) {
        "import os, sys; assert os.path.normcase(os.path.abspath(sys.base_prefix)) == os.path.normcase(os.path.abspath(sys.argv[1])); " + $MemorySmokeProbe
    } else { $MemorySmokeProbe }
    $out = & $python -I -B -c $probe $base 2>&1 | Out-String
    Write-LogOnly ("  memory smoke test output: " + $out.Trim())
    return ($LASTEXITCODE -eq 0 -and $out -match '(?m)^SMOKE_OK\s*$')
}

function Test-VoiceSmoke($python, $build, $prefix){
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { return $false }
    $root = Split-Path $python -Parent
    $probe = "import torch, " + ($VoiceModules -join ", ") + ";" + [Environment]::NewLine
    if ($prefix) { $probe = $PythonPrefixProbe + $probe }
    if ($build -eq "cuda") { $probe += $GpuProbe }
    else { $probe += "assert torch.version.cuda is None; print('SMOKE_OK')" }
    $expected = if ($build -eq "cuda") { "GPU_OK" } else { "SMOKE_OK" }
    $oldPath = $env:PATH
    try {
        $env:PATH = "$root;$root\Library\bin;$root\Scripts;$oldPath"
        $out = & $python -I -B -c $probe $prefix 2>&1 | Out-String
        Write-LogOnly ("  voice smoke test output: " + $out.Trim())
        return ($LASTEXITCODE -eq 0 -and $out -match "(?m)^$expected\s*$")
    } finally { $env:PATH = $oldPath }
}

function Test-MovedPart($move, $repairMemory){
    $python = Join-Path $move.To "python.exe"
    switch ($move.Part) {
        app { return (Test-AppSmoke $python $proj $move.To) }
        cm {
            if ($repairMemory) { return (Test-MemorySmoke $repairMemory $move.To) }
            if ($move.Mode -ne "repair") { return $false }
            & $python -I -B -c ($PythonPrefixProbe + "import ssl") $move.To 2>$null | Out-Null
            return ($LASTEXITCODE -eq 0)
        }
        voice { return (Test-VoiceSmoke $python $voiceBuild $move.To) }
        memory { return (Test-MemorySmoke $move.To $cmTarget) }
        conda {
            $exe = Join-Path $move.To "Scripts\conda.exe"
            if (-not (Get-CondaVersion $exe)) { return $false }
            $base = (& $exe info --base 2>$null | Select-Object -Last 1)
            return ($LASTEXITCODE -eq 0 -and $base -and (Test-SamePath $base.Trim() $move.To))
        }
        node { $exe = Join-Path $move.To "node.exe"; return ((Test-VersionCommand $exe "--version") -and -not (Get-NodeProblem $exe)) }
        ffmpeg { return ((Test-VersionCommand (Join-Path $move.To "bin\ffmpeg.exe") "-version") -and
            (Test-VersionCommand (Join-Path $move.To "bin\ffprobe.exe") "-version")) }
        git { return (Test-VersionCommand (Join-Path $move.To "cmd\git.exe") "--version") }
        'git-lfs' { return (Test-VersionCommand (Join-Path $move.To "git-lfs.exe") "version") }
        speech { return (Test-SpeechFiles (Join-Path $Layout.Tools $SpeechSubdir)) }
        embed { return (Test-EmbedModelCached $Layout.HfHome) }
    }
    return $false
}

function Get-EnvMoves($candidates){
    $records = @{ app = "app_python.txt"; cm = "cm_python.txt"; voice = "voice_python.txt" }
    foreach ($part in @("app", "cm", "voice")) {
        $name = $EnvNames[$part]
        $target = Join-Path $Layout.Envs $name
        $recorded = Read-RuntimePath $proj $records[$part]
        $old = if ($recorded -and (Split-Path $recorded -Leaf) -eq "python.exe") { Split-Path $recorded -Parent }
        if ($old -and (Split-Path $old -Leaf) -ne $name) { $old = $null }
        if ($old -and (Test-Path -LiteralPath (Join-Path $target "python.exe")) -and
            $old -match '\\runtime\\envs\\[^\\]+$' -and -not (Test-Path -LiteralPath $recorded) -and -not (Test-SamePath $old $target)) {
            New-RuntimeMove $part $old $target "repair"
            continue
        }
        if (Test-EnvWorks $target) { continue }
        $source = Find-LegacyEnvPath $name $old
        if ($source) { New-RuntimeMove $part $source $target }
    }
}

function Get-ToolMoves($recordedTools){
    foreach ($part in $ToolMarkers.Keys) {
        if (Test-ToolPart $Layout.Tools $part) { continue }
        foreach ($base in (@($recordedTools, $Layout.LegacyTools) | Where-Object { $_ } | Select-Object -Unique)) {
            $source = Join-Path $base $part
            if ($source -in $legacyProtectedTools) { continue }
            # A linked tool may belong to a different install. Its old path can still be used.
            try { Assert-OrdinaryPath $source } catch { continue }
            if (-not (Test-SamePath $base $Layout.Tools) -and (Test-ToolPart $base $part)) {
                $mode = if (-not (Test-SamePath $base $Layout.LegacyTools)) { "shared" }
                New-RuntimeMove $part $source (Join-Path $ToolsDir $part) $mode
                break
            }
            if ((Test-SamePath $base $Layout.LegacyTools) -and (Test-Path -LiteralPath $source)) {
                Log "  Left an incomplete legacy tool at $source." "Yellow"
            }
        }
    }
}

function Get-CheckoutToolPaths($moves){
    foreach ($move in $moves) {
        $marker = switch ($move.Part) {
            'git' { 'cmd\git.exe' }
            'git-lfs' { 'git-lfs.exe' }
        }
        if (-not $marker) { continue }
        $exe = Join-Path $move.From $marker
        $argument = if ($move.Part -eq 'git') { '--version' } else { 'version' }
        try {
            Assert-OrdinaryPath $exe
            if (Test-VersionCommand $exe $argument) { Split-Path $exe -Parent }
        } catch { Write-LogOnly "  Could not use $exe for checkout." }
    }
}

function Initialize-ProjectGit($checkoutPaths = @()){
    Refresh-Path @() $checkoutPaths
    $git = Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $checkoutGit = $git -and (Split-Path $git.Source -Parent) -in $checkoutPaths
    if ($checkoutGit) {
        Log "  Using the legacy Git for the project checkout." "Green"
    } elseif ($git -and -not $preferOwnDevTools) {
        Log "  Git already present." "Green"
    } else {
        if (-not (Test-Path (Join-Path $GitDir "cmd\git.exe"))) {
            Install-PortableZip "Git 2.56.0.2 (MinGit)" "https://github.com/git-for-windows/git/releases/download/v2.56.0.windows.2/MinGit-2.56.0.2-64-bit.zip" 39806486 "da35e72aa21c005a5a0d298cfbae110bc1609a815730ea0dde84b01a1b3cd3be" "" $GitDir
        }
        Refresh-Path @() $checkoutPaths
        if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) {
            Die "Could not set up Git. Look at this window and the log."
        }
        Log ("  Git ready: " + $GitDir) "Green"
    }

    # MinGit does not include LFS. Keep the checkout Git on PATH through both probes.
    & (Resolve-Exe "git") lfs version 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0 -or ($preferOwnDevTools -and -not $checkoutPaths)) {
        if (-not (Test-Path (Join-Path $LfsDir "git-lfs.exe"))) {
            Install-PortableZip "Git LFS 3.8.0" "https://github.com/git-lfs/git-lfs/releases/download/v3.8.0/git-lfs-windows-amd64-v3.8.0.zip" 5862396 "b62e7b8ceddee635f691233d77de8eaa4b213e9209e0173811d8cfa77f7882c1" "git-lfs-3.8.0" $LfsDir
        }
        Refresh-Path @() $checkoutPaths
        & (Resolve-Exe "git") lfs version 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { Die "Could not set up Git LFS. Look at this window and the log." }
    }
    Log "  Git + LFS ready." "Green"
}

function Get-CondaMove {
    $existingExe = Join-Path $Layout.Conda "Scripts\conda.exe"
    $recorded = Read-RuntimePath $proj "conda_exe.txt"
    $old = if ($recorded -and $recorded -match '\\runtime\\miniconda3\\Scripts\\conda\.exe$') {
        Split-Path (Split-Path $recorded -Parent) -Parent
    }
    if ($old -and (Test-Path -LiteralPath $existingExe) -and -not (Test-SamePath $old $Layout.Conda)) {
        return (New-RuntimeMove "conda" $old $Layout.Conda "repair")
    }
    if ((Get-CondaVersion $existingExe) -or
        $LegacyCondaDir -notin $legacyEvidence.CondaRoots) { return }
    if ((Test-Path -LiteralPath (Join-Path $LegacyCondaDir "Scripts\conda.exe") -PathType Leaf) -and
        (Test-CondaEnvsEmpty $LegacyCondaDir)) {
        return (New-RuntimeMove 'conda' $LegacyCondaDir $Layout.Conda)
    }
}

function Get-MoveSpace($move){
    if ($move.Mode -notin @("copy", "shared") -and
        (-not $script:UpdateTransaction -or $move.Mode -eq "repair")) { return }
    $minimum = if ($move.Part -eq "embed") { $InstallGb.Embedder } else { 0 }
    try {
        Assert-MovePaths $move
        $bytes = (Get-TreeManifest $move.From $move.From ($move.Part -eq "embed") | Measure-Object Bytes -Sum).Sum
        Get-SpaceItem $move.To ([Math]::Max([double]$minimum, ($bytes / 1GB)))
    } catch {
        Write-LogOnly ("  Could not measure the migration source " + $move.From + ": " + $_.Exception.Message)
        if ($minimum) { Get-SpaceItem $move.To $minimum }
    }
}

function Get-SpaceItem($path, $gb){ return [pscustomobject]@{ Path = $path; Gb = [double]$gb } }
function Get-InstallDrive($path){ return [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($path)).TrimEnd('\').ToUpperInvariant() }
function Measure-InstallSpace($paths, $items, $headroom){
    $totals = [ordered]@{}
    foreach ($path in $paths) { $totals[(Get-InstallDrive $path)] = 0.0 }
    foreach ($item in $items) {
        if ($item.Gb -le 0) { continue }
        $drive = Get-InstallDrive $item.Path
        $totals[$drive] = [double]$totals[$drive] + $item.Gb
    }
    foreach ($drive in $totals.Keys) {
        [pscustomobject]@{ Drive = $drive; Gb = $totals[$drive] * (1 + $headroom) }
    }
}

function Get-VoiceSpace($envPath, $scratch, $build, $torchReady, $allPackages, $sizes){
    $envGb = if ($build -eq 'cuda') { $sizes.VoiceGpu } else { $sizes.VoiceCpu }
    $peakGb = if ($build -eq 'cuda') { $sizes.TorchGpuPeak } else { $sizes.TorchCpuPeak }
    if (-not $torchReady) {
        Get-SpaceItem $envPath $envGb
        Get-SpaceItem $scratch $peakGb
    } elseif (-not $allPackages) { Get-SpaceItem $envPath $sizes.VoiceCpu }
}

function Assert-InstallSpace($paths, $items){
    $lines = @()
    $shortfalls = @()
    foreach ($row in (Measure-InstallSpace $paths $items $InstallGb.Headroom)) {
        $free = Get-FreeDiskGb ($row.Drive + "\")
        $need = [math]::Ceiling($row.Gb * $DiskDisplayScale) / $DiskDisplayScale
        $available = if ($free -ge 0) { "{0:N1} GB" -f $free } else { "unknown" }
        if ($need -eq 0) {
            Log ("No extra space needed on {0} (free: {1})." -f $row.Drive, $available) "Cyan"
            continue
        }
        $lines += ("{0:N1} GB on {1} (free: {2})" -f $need, $row.Drive, $available)
        if ($free -ge 0 -and $free -lt $need) {
            $shortfalls += ("free about {0:N1} GB more on {1}" -f ($need - $free), $row.Drive)
        }
    }
    if ($lines) { Log ("Amadeus needs about " + ($lines -join " and ") + ".") "Cyan" }
    if ($shortfalls) { Die ("Not enough disk space. Please " + ($shortfalls -join " and ") + " and run this again, or use -InstallDir on a drive with more space.") }
}

function Get-RemainingFileBytes($path, $bytes){
    if ((Test-Path -LiteralPath $path -PathType Leaf) -and (Get-Item -LiteralPath $path).Length -eq $bytes) { return 0 }
    $part = Get-Item -LiteralPath ($path + ".part") -ErrorAction SilentlyContinue
    if ($part -and $part.Length -le $bytes) { return ($bytes - $part.Length) }
    return $bytes
}

function Get-ToolsSpace {
    $git = Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $gitMissing = -not $git
    if ($git -and -not (Test-ToolPart $ToolsDir 'git-lfs')) {
        & $git.Source lfs version 2>$null | Out-Null
        $gitMissing = $gitMissing -or $LASTEXITCODE -ne 0
    }
    $nodeMissing = $NodeNeedsSetup
    if ($preferOwnDevTools -and (-not (Test-ToolPart $ToolsDir 'git') -or -not (Test-ToolPart $ToolsDir 'git-lfs'))) {
        $gitMissing = $true
    }
    $ffmpegMissing = (-not (Test-FfmpegPair) -or $preferOwnFfmpeg) -and
        -not (Test-ToolPart $ToolsDir 'ffmpeg') -and -not $planned.ffmpeg
    $speechMissing = -not (Test-SpeechFiles $SpeechDir) -and -not $planned.speech
    if ($gitMissing -and $nodeMissing -and $ffmpegMissing -and $speechMissing) {
        Get-SpaceItem $ToolsDir $InstallGb.Tools
        return
    }
    if ($gitMissing) { Get-SpaceItem $ToolsDir $InstallGb.Git }
    if ($nodeMissing) { Get-SpaceItem $ToolsDir $InstallGb.Node }
    if ($ffmpegMissing) { Get-SpaceItem $ToolsDir $InstallGb.Ffmpeg }
    if ($speechMissing) { Get-SpaceItem $ToolsDir $InstallGb.Speech }
}

function Get-InstallSpace($proj, $choice, $hw, $build, $moves){
    $planned = @{}
    foreach ($move in $moves) {
        $planned[$move.Part] = if ($move.Mode -eq 'repair') { $move.To } else { $move.From }
    }
    $voicePath = if ($planned.voice) { $planned.voice } else { Get-EnvPath $EnvVoice }
    $voicePy = if (Test-EnvWorks $voicePath) { Join-Path $voicePath "python.exe" }
    $torch = Get-TorchStatus $voicePy $build
    $voiceReady = $torch.Ready -and (Test-PythonModules $voicePy $VoiceModules)
    Get-VoiceSpace (Join-Path $Layout.Envs $EnvVoice) $Layout.Cache $build $torch.Ready $voiceReady $InstallGb
    $appPath = if ($planned.app) { Join-Path $planned.app "python.exe" } else { Env-Python $EnvApp }
    if (-not (Test-PythonModules $appPath $AppModules)) {
        Get-SpaceItem $Layout.Envs $InstallGb.AppEnv
    }
    if (-not $planned.cm -and -not (Test-EnvWorks (Get-EnvPath $EnvCm))) {
        Get-SpaceItem $Layout.Envs $InstallGb.CmEnv
    }
    $venv, $venvMarker = Get-ActiveMemoryVenvPaths $proj
    if (-not ((Test-Path -LiteralPath (Join-Path $venv "Scripts\python.exe") -PathType Leaf) -and (Test-Path -LiteralPath $venvMarker -PathType Leaf))) {
        Get-SpaceItem $venv $InstallGb.MemoryVenv
    }
    if (-not $planned.embed -and -not (Test-EmbedModelCached)) { Get-SpaceItem (Get-HfHome) $InstallGb.Embedder }
    $baseSpace = 0
    if (-not $conda) { $baseSpace = $InstallGb.Miniconda }
    # Same condition as the move itself (Get-CondaMove): Amadeus' own old Miniconda, not a shared one.
    if ($migratePreviousInstall -and $LegacyCondaDir -in $legacyEvidence.CondaRoots -and
        (Get-InstallDrive $LegacyCondaDir) -ne (Get-InstallDrive $Layout.Conda) -and
        (Test-Path -LiteralPath (Join-Path $LegacyCondaDir "Scripts\\conda.exe") -PathType Leaf)) {
        $baseSpace = [math]::Max($baseSpace, (Measure-TreeGb $LegacyCondaDir @("envs")))
    }
    if ($baseSpace) { Get-SpaceItem $Layout.Conda $baseSpace }
    if (-not (Test-Complete $proj @("backend\main.py", "start_windows.bat")) -or
        -not (Test-Complete (Join-Path $proj "GPT-SoVITS") @("requirements.txt", "extra-req.txt"))) {
        Get-SpaceItem $proj $InstallGb.Project
    }
    if (-not (Test-Path -LiteralPath (Join-Path $proj "frontend\node_modules")) -or $NodeModulesNeedSetup) {
        Get-SpaceItem $proj $InstallGb.NodeModules
    }
    Get-ToolsSpace
    $voiceBytes = 0.0
    foreach ($file in (Get-VoiceFiles)) { $voiceBytes += Get-RemainingFileBytes $file[1] $file[2] }
    $voiceTotal = ($VoiceFileTable | ForEach-Object { $_[1] } | Measure-Object -Sum).Sum + $VoiceLidFile[2]
    Get-SpaceItem $proj ($InstallGb.VoiceModels * $voiceBytes / $voiceTotal)
    if (-not $SkipLlmDownload) {
        $llamaBuild = if ($choice.mode -eq "builtin") { $choice.build } elseif ($hw.choice.offered) { $hw.choice.build }
        if ($llamaBuild -and -not (Test-LlamaInstalled $llamaBuild)) { Get-SpaceItem $ModelsDir $InstallGb.Llama }
        if ($choice.mode -eq "builtin") {
            $model = $TierTable.models.($choice.model)
            Get-SpaceItem $ModelsDir ((Get-RemainingFileBytes (Join-Path $ModelsDir $model.file) $model.bytes) / 1GB)
            if ($model.mmproj) {
                Get-SpaceItem $ModelsDir ((Get-RemainingFileBytes (Join-Path $ModelsDir $model.mmproj.save_as) $model.mmproj.bytes) / 1GB)
            }
        }
    }
}

function Test-ExternalCleanupPath($path){
    return ((Test-InstallDirOk $path) -and -not (Test-SamePath $path $InstallDir) -and
        -not (Test-PathUnder $path $InstallDir) -and -not (Test-PathUnder $InstallDir $path))
}

function Get-LegacyInstallEvidence($proj){
    $evidence = @{ CondaRoots = @(); PreviousRun = $false; DevTools = $false }
    $projectLogs = Join-Path $proj "logs"
    $historyStarted = [IO.File]::Exists((Join-Path $projectLogs 'install-history\install-history.txt')) -or
        [IO.File]::Exists((Join-Path $InstallDir 'downloads\.install-history\install-history.txt')) -or
        [IO.File]::Exists((Join-Path $InstallDir 'downloads\.install-run'))
    $logOwners = @{
        'Install folder: ' = $InstallDir
        'App and voice files: ' = $proj
        'Install log also copied to: ' = (Join-Path $projectLogs 'install_log.txt')
    }
    $logs = Get-ChildItem -LiteralPath $InstallDir, $projectLogs -Filter "install_log*.txt" -File -ErrorAction SilentlyContinue
    foreach ($file in $logs) {
        try {
            Assert-OrdinaryPath $file.FullName
            $lines = @(Get-Content -LiteralPath $file.FullName -ErrorAction Stop |
                ForEach-Object { ($_ -replace '^\s*(?:\d{4}-\d\d-\d\d\s+)?(?:\d\d:\d\d:\d\d\s+)?', '').TrimEnd() })
            $otherOwner = $lines | Where-Object {
                $line = $_
                $logOwners.Keys | Where-Object { $line.StartsWith($_) -and
                    -not (Test-SamePath ($line.Substring($_.Length)) $logOwners[$_]) } | Select-Object -First 1
            } | Select-Object -First 1
            if ($otherOwner) { continue }
            $headerPattern = '^Amadeus install \(installer v[0-9]+(\.[0-9]+){0,2}(-pinned)?\) started (?<date>.+)$'
            $header = $lines | Where-Object { $_ -match $headerPattern } |
                Select-Object -First 1
            $oldDirect = $header -match '\(installer (v4\.11|v4\.12(\.1)?|v4\.13)(-pinned)?\)' -and
                ($lines -contains 'Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)...') -and
                -not ($lines | Where-Object { $_ -match '^Miniconda (download/install failed:|already present)' } | Select-Object -First 1)
            $used = @($lines | Where-Object { $_ -match '^Using conda: .+\\Scripts\\conda\.exe$' } |
                ForEach-Object { ($_ -replace '^Using conda: ', '') -replace '\\Scripts\\conda\.exe$', '' })
            $roots = @(foreach ($root in $used) {
                $direct = "Installing Miniconda into $root ..."
                if ((Test-ExternalCleanupPath $root) -and ($lines -contains $direct -or
                    (($oldDirect -or $lines -contains 'Installed Miniconda.') -and (Test-SamePath $root $DefaultCondaDir)))) { $root }
            })
            $evidence.CondaRoots += $roots
            $cleanupLead = $lines | Where-Object {
                $_ -match '^Installed (FFmpeg|Miniconda)\.$|^Installing Miniconda into |^Download(ing|ed) the memory model into |^Her memory''s search model .* starts downloading in the background now\.$'
            } | Select-Object -First 1
            $startDate = [datetime]::MinValue
            $boundHeader = $lines.Count -and $lines[0] -match $headerPattern -and
                ([datetime]::TryParse($Matches.date, [Globalization.CultureInfo]::InvariantCulture,
                    [Globalization.DateTimeStyles]::None, [ref]$startDate) -or
                    [datetime]::TryParse($Matches.date, [ref]$startDate))
            $boundOwner = $lines | Where-Object {
                $line = $_
                $logOwners.Keys | Where-Object { $line.StartsWith($_) } | Select-Object -First 1
            } | Select-Object -First 1
            if (($boundHeader -or $boundOwner) -and $file.Name -match '^install_log(?:_legacy_[0-9a-f]{32})?\.txt$') {
                $evidence.PreviousRun = $true
            }
            if ($header -match '\(installer (v2|v4\.11|v4\.12(\.1)?)\)' -and
                ($lines | Where-Object { $_ -match '^Installed (Git|Node\.js)\.$|^Git \+ LFS ready\.$' } | Select-Object -First 1)) {
                $evidence.DevTools = $true
            }
            if (-not $historyStarted -and ($roots.Count -or $cleanupLead -or $header) -and $file.Name -eq "install_log.txt") {
                $archive = Join-Path $file.DirectoryName ("install_log_legacy_" + [guid]::NewGuid().ToString('N') + ".txt")
                Copy-Item -LiteralPath $file.FullName -Destination $archive -ErrorAction Stop
            }
        } catch { Log ("  Could not preserve old install evidence in " + $file.FullName + ".") "Yellow" }
    }
    $evidence.CondaRoots = @($evidence.CondaRoots | Where-Object { Test-ExternalCleanupPath $_ } | Select-Object -Unique)
    return $evidence
}

function Get-LegacyCondaRoots($moves, $evidence){
    $roots = @($evidence.CondaRoots)
    foreach ($move in $moves) {
        if ($move.Part -notin @('app', 'cm', 'voice')) { continue }
        $envs = Split-Path $move.From -Parent
        if ((Split-Path $envs -Leaf) -eq 'envs') { $roots += Split-Path $envs -Parent }
    }
    return @($roots | Where-Object { (Test-ExternalCleanupPath $_) -and
        (Test-Path -LiteralPath (Join-Path $_ 'Scripts\conda.exe') -PathType Leaf) } | Select-Object -Unique)
}

function Get-LegacyWingetFfmpeg {
    $packages = @(
        if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages' }
        if ($env:ProgramFiles) { Join-Path $env:ProgramFiles 'WinGet\Packages' }
    )
    Get-ChildItem -LiteralPath $packages -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^Gyan\.FFmpeg(?:_|$)' -and (Test-ExternalCleanupPath $_.FullName) } |
        Select-Object -ExpandProperty FullName
}

function Test-CondaEnvsEmpty($root){
    try {
        $envs = Join-Path $root 'envs'
        Assert-OrdinaryPath $envs
        if (-not (Test-Path -LiteralPath $envs -ErrorAction Stop)) { return $true }
        return ((Test-Path -LiteralPath $envs -PathType Container -ErrorAction Stop) -and
            -not (Get-ChildItem -LiteralPath $envs -Force -ErrorAction Stop | Where-Object {
                $_.Name -cne '.conda_envs_dir_test' -or $_.PSIsContainer -or $_.Length -ne 0 -or
                    ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)
            } | Select-Object -First 1))
    } catch { return $false }
}

function Install-OwnFfmpeg($dir){
    Install-PortableZip "FFmpeg 9.0.2" "https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-essentials_build.zip" 114768076 "60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba" "ffmpeg-9.0.2-essentials_build" $dir
    Refresh-Path
}

function Show-SavedCache($label, $path){
    if (-not $path -or -not (Test-ExternalCleanupPath $path) -or
        -not (Test-Path -LiteralPath $path -PathType Container)) { return }
    Log ("  {0}: {1:N2} GB at {2}" -f $label, (Measure-TreeGb $path), $path) "Cyan"
}

function Test-CleanupStartup {
    if (-not ($appReady -and $memoryReady -and $voiceReady -and $embedReady -and $frontendReady) -or
        (Test-Path -LiteralPath $MoveJournal)) { Write-LogOnly "  startup check: a setup step did not finish"; return $false }
    # With "N" the envs and tool folders she keeps outside count as hers (Get-EnvPrefix / Get-ToolDir; Sandbox
    # v3.4.0 test: every "N" update failed this check and rolled back). With "Y" both return the inside paths.
    $appPrefix = Get-EnvPrefix $EnvApp
    $cmPrefix = Get-EnvPrefix $EnvCm
    $voicePrefix = Get-EnvPrefix $EnvVoice
    if (-not ((Test-SamePath $amPy (Join-Path $appPrefix 'python.exe')) -and
        (Test-SamePath $cmPy (Join-Path $cmPrefix 'python.exe')) -and
        (Test-SamePath $voicePy (Join-Path $voicePrefix 'python.exe')) -and
        (Test-PathUnder $activeMemoryVenv $InstallDir) -and (Test-PathUnder $ToolsDir $Layout.Runtime))) {
        Write-LogOnly "  startup check: her Python records do not match the planned environments"; return $false
    }

    $isolated = @('PYTHONPATH', 'PYTHONHOME', 'CONDA_PREFIX', 'VIRTUAL_ENV', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'REQUESTS_CA_BUNDLE')
    $settings = $isolated + @('Path', 'PYTHONNOUSERSITE', 'HF_HOME', 'HF_HUB_CACHE')
    $previous = @{}
    foreach ($name in $settings) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
    # With "N" an FFmpeg pair already on PATH (e.g. winget's, from v2.1.1-v3.3.0) is reused ("FFmpeg already
    # present"); the check must accept that pair, found before PATH is narrowed below (Sandbox v3.4.0 x2).
    # winget puts a symbolic link in WinGet\Links on PATH; the check runs the real file it points to (Sandbox y2).
    $pathFfmpeg = @(foreach ($name in @('ffmpeg', 'ffprobe')) {
        $found = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) {
            $source = $found.Source
            try {
                $item = Get-Item -LiteralPath $source -Force -ErrorAction Stop
                if ($item.LinkType) {
                    $target = @($item.Target)[0]
                    if ($target -and -not [IO.Path]::IsPathRooted($target)) { $target = Join-Path (Split-Path $source -Parent) $target }
                    if ($target) { $source = [IO.Path]::GetFullPath($target) }
                }
            } catch { }
            $source
        }
    })
    # With "N" she keeps using the PC's own Git, Git LFS and Node.js wherever they are (Scoop, nvm-windows, GitHub
    # Desktop, Git for Windows' bundled LFS): the app starts with the same full PATH, so the check accepts their folders
    # too (Linux tester v3.4.0, MH 2026-12-04: an update must never fail because a tool came from the PC).
    $pathTools = @()
    if ($script:KeepOutside) {
        foreach ($name in @('git', 'git-lfs', 'node', 'npm')) {
            $found = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $found) { continue }
            $pathTools += (Split-Path $found.Source -Parent)
            if ($name -eq 'git') {
                $bundled = Join-Path (Split-Path (Split-Path $found.Source -Parent) -Parent) 'mingw64\bin'
                if (Test-Path -LiteralPath (Join-Path $bundled 'git-lfs.exe') -PathType Leaf) { $pathTools += $bundled }
            }
        }
    }
    try {
        foreach ($path in @($amPy, $cmPy, $voicePy, $activeMemoryVenv, $ToolsDir)) { Assert-OrdinaryPath $path }
        $paths = @((Get-ToolDir 'node'), (Join-Path (Get-ToolDir 'git') 'cmd'), (Get-ToolDir 'git-lfs'),
            (Join-Path (Get-ToolDir 'ffmpeg') 'bin'))
        foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { $_ }) {
            $paths += (Join-Path $root 'nodejs'), (Join-Path $root 'Git\cmd'), (Join-Path $root 'Git LFS')
        }
        $paths += (Join-Path $env:SystemRoot 'System32'), $env:SystemRoot
        # Her folders must be ordinary (no links); the PC's own tool folders after "N" are the user's and may be
        # links (nvm-windows, Scoop "current", winget Links), so they skip that rule (Antigravity review 2026-12-04).
        $env:Path = (@($paths | Where-Object {
            try { Assert-OrdinaryPath $_; $true } catch { $false }
        }) + $pathTools) -join ';'
        foreach ($name in $isolated) { [Environment]::SetEnvironmentVariable($name, $null, 'Process') }
        $env:PYTHONNOUSERSITE = '1'
        $env:HF_HOME = Get-HfHome
        $env:HF_HUB_CACHE = Join-Path $env:HF_HOME 'hub'
        if (Test-PathUnder $conda $Layout.Runtime) {
            Assert-OrdinaryPath $conda
            if (-not (Test-VersionCommand $conda '--version')) { return $false }
        }
        foreach ($tool in @('git.exe', 'git-lfs.exe', 'npm.cmd', 'node.exe')) {
            $exe = Get-Command $tool -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $exe) { Write-LogOnly ("  startup check: " + $tool + " was not found"); return $false }
            if ((Split-Path $exe.Source -Parent) -notin $pathTools) { Assert-OrdinaryPath $exe.Source }
            $argument = if ($tool -eq 'git-lfs.exe') { 'version' } else { '--version' }
            if (-not (Test-VersionCommand $exe.Source $argument)) { Write-LogOnly ("  startup check: " + $exe.Source + " did not run"); return $false }
        }
        $ffmpeg, $ffprobe = @($ToolMarkers.ffmpeg | ForEach-Object { Join-Path (Split-Path (Get-ToolDir 'ffmpeg') -Parent) $_ })
        if ($script:KeepOutside -and -not (Test-Path -LiteralPath $ffmpeg -PathType Leaf) -and $pathFfmpeg.Count -eq 2) {
            $ffmpeg, $ffprobe = $pathFfmpeg
        }
        foreach ($exe in @($ffmpeg, $ffprobe)) {
            Assert-OrdinaryPath $exe
            if (-not (Test-VersionCommand $exe '-version')) { Write-LogOnly ("  startup check: " + $exe + " did not run"); return $false }
        }
        $smoke = ((Test-AppSmoke $amPy $proj $appPrefix) -and (Test-MemorySmoke $activeMemoryVenv $cmPrefix) -and
            (Test-VoiceSmoke $voicePy $voiceBuild $voicePrefix) -and (Test-SpeechFiles $SpeechDir))
        if (-not $smoke) { Write-LogOnly "  startup check: an environment smoke test or her speech files failed" }
        return $smoke
    } catch { Write-LogOnly ("  startup check: " + $_.Exception.Message); return $false }
    finally {
        foreach ($name in $settings) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
    }
}

function Test-PrivateDevTools {
    try {
        $git, $lfs, $node, $npm = @('git\cmd\git.exe', 'git-lfs\git-lfs.exe', 'node\node.exe', 'node\npm.cmd' |
            ForEach-Object { Join-Path $ToolsDir $_ })
        foreach ($exe in @($git, $lfs, $node, $npm)) {
            Assert-OrdinaryPath $exe
            if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $false }
            $argument = if ($exe -eq $lfs) { 'version' } else { '--version' }
            if (-not (Test-VersionCommand $exe $argument)) { return $false }
        }
        return $true
    } catch { return $false }
}

function Invoke-OutsideCleanup {
    $helper = Join-Path $proj 'scripts\installer_cleanup.py'
    if (-not (Test-Path -LiteralPath $helper -PathType Leaf) -or -not $amPy -or -not $conda) { return }
    try {
        Assert-OrdinaryPath $helper
        Assert-OrdinaryPath $amPy
        if (-not (Test-PathUnder $amPy $Layout.Envs) -and -not $script:KeepOutside) { return }
        $arguments = @('--install', $InstallDir, '--home', $env:USERPROFILE, '--hf-home', (Get-HfHome), '--active-conda', $conda)
        if ($env:LOCALAPPDATA) { $arguments += '--user-packages', (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages') }
        if ($OriginalInstallTemp) { $arguments += '--legacy-temp', $OriginalInstallTemp }
        foreach ($root in $legacyCondaCandidates) { $arguments += '--legacy-conda-root', $root }
        if ($env:ProgramFiles) { $arguments += '--machine-packages', (Join-Path $env:ProgramFiles 'WinGet\Packages') }
        if ($script:KeepOutside) {
            # "N": her old tools stay where they are; only junk and caches go.
            $arguments += '--keep-outside'
        } elseif (-not $script:RemoveAgreed) {
            # Leftovers of an earlier, deleted Amadeus (a fresh install, or a later run after its "N") go only when
            # the user says yes; an in-app update cannot ask and leaves them.
            & $amPy -I -B $helper --has-old-amadeus-items $InstallDir $env:USERPROFILE 2>$null | Out-Null
            if ($LASTEXITCODE -ne 0 -or -not (Confirm-RemoveOldLeftovers)) { $arguments += '--receipts-only' }
        }
        if ('--receipts-only' -notin $arguments -and -not $script:KeepOutside -and (Test-CleanupStartup)) {
            $arguments += '--apply', '--own-ffmpeg-ready'
            if (Test-PrivateDevTools) { $arguments += '--own-dev-tools-ready' }
        }
        & $amPy -I -B $helper @arguments 2>&1 | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { Write-LogOnly ($_.ToString()) }
            else { Log $_ 'Cyan' }
        }
    } catch { Log '  Could not finish checking older installations. See the install log for details.' 'Yellow' }
}

function Show-InstallSummary($proj, $appPy, $voicePy, $cmPy, $checkLegacyConda, $legacyCondaRoots, $legacyFfmpeg, $legacyEmbed){
    Log ""
    Log ("  App and voice files: " + $proj)
    Log ("  Local models: " + $ModelsDir)
    Log ("  Miniconda: " + $condaHome)
    Log ("  App Python: " + $appPy)
    Log ("  Voice Python: " + $voicePy)
    Log ("  Memory Python: " + $cmPy)
    Log ("  Tools: " + $ToolsDir)
    Log ("  Memory search model cache: " + (Get-HfHome))

    $insideText = "Amadeus uses about {0} GB in {1}."
    $outsideText = "About {0} GB is outside it: {1}."
    if ($checkLegacyConda) { $legacyCondaRoots = @($legacyCondaRoots) + $DefaultCondaDir }
    $legacyConda = @((@($legacyCondaRoots) + $condaHome) | Where-Object { $_ -and
        (Test-Path -LiteralPath (Join-Path $_ "Scripts\conda.exe") -PathType Leaf) -and
        -not (Test-SamePath $_ $InstallDir) -and -not (Test-PathUnder $_ $InstallDir) } | Select-Object -Unique)
    $legacyFfmpeg = @($legacyFfmpeg | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Container) -and
        (Get-ChildItem -LiteralPath $_ -Force -ErrorAction SilentlyContinue | Select-Object -First 1) })
    $trees = @($Layout.Conda)
    if ($condaHome) { $trees += $condaHome }
    $trees += $legacyConda + $legacyFfmpeg
    $trees += @($script:KeptToolRoots)
    $trees += @($appPy, $voicePy, $cmPy | Where-Object { $_ } | ForEach-Object { Split-Path $_ -Parent })
    $trees += @((Join-Path (Get-HfHome) $EmbedCacheFolder), $ToolsDir, (Join-Path $ModelsDir "llama.cpp"))
    $trees = @($trees | Select-Object -Unique)
    $sizes = @{}
    foreach ($path in $trees) {
        # A measured Conda base or shared tool tree may already include another entry.
        $parent = $trees | Where-Object { -not (Test-SamePath $_ $path) -and
            (Test-PathUnder $path $_) -and -not (Test-SamePath $_ $Layout.Conda) } | Select-Object -First 1
        if ($parent) { continue }
        $exclude = if (Test-SamePath $path $Layout.Conda) { @("envs") }
        $sizes[$path] = Measure-TreeGb $path $exclude
    }
    $venv, $marker = Get-ActiveMemoryVenvPaths $proj
    if ($marker -and (Test-Path -LiteralPath $marker -PathType Leaf)) {
        $sizes[$venv] += $InstallGb.MemoryVenv
    }
    $sizes[$proj] += $InstallGb.Project + $InstallGb.VoiceModels
    if (Test-Path -LiteralPath (Join-Path $proj "frontend\node_modules")) { $sizes[$proj] += $InstallGb.NodeModules }
    foreach ($model in $TierTable.models.PSObject.Properties.Value) {
        $files = @($model.file)
        if ($model.mmproj) { $files += $model.mmproj.save_as }
        foreach ($file in $files) {
            $item = Get-Item -LiteralPath (Join-Path $ModelsDir $file) -ErrorAction SilentlyContinue
            if ($item) { $sizes[$ModelsDir] += $item.Length / 1GB }
        }
    }

    $insideGb = $outsideGb = 0.0
    $outsidePlaces = @(foreach ($path in ($sizes.Keys | Sort-Object)) {
        $gb = $sizes[$path]
        if ((Test-SamePath $path $InstallDir) -or (Test-PathUnder $path $InstallDir)) {
            $insideGb += $gb
        } elseif ($gb -gt 0) {
            $outsideGb += $gb
            "{0} ({1:N1} GB)" -f $path, $gb
        }
    })
    Log ("  " + ($insideText -f ("{0:N1}" -f $insideGb), $InstallDir)) "Cyan"
    if ($outsidePlaces.Count) {
        Log ("  " + ($outsideText -f ("{0:N1}" -f $outsideGb), ($outsidePlaces -join ", "))) "Cyan"
        if ($script:KeepOutside) {
            Log ("  Your tools stay in your user folder. To move them into Amadeus's folder and free {0:N1} GB, run Update Amadeus.bat and answer Y." -f $outsideGb) "Yellow"
        }
    }
    if ($legacyEmbed -and -not (Test-SamePath $legacyEmbed (Join-Path $env:USERPROFILE '.cache\huggingface\hub\models--Qwen--Qwen3-Embedding-0.6B'))) {
        Show-SavedCache "Older copy of her memory model" $legacyEmbed
    }
}

if ($HardwareCheckOnly) {
    $hwDir = if ($InstallDir) { $InstallDir } else { Join-Path $env:USERPROFILE "Amadeus" }
    $hw = Invoke-HardwareCheck $hwDir
    if ($Json) { $hw | ConvertTo-Json -Depth 5 -Compress }
    else { Write-Host "Amadeus hardware check (nothing is installed):" -ForegroundColor Cyan; Format-HardwareCheck $hw | ForEach-Object { Write-Host $_ } }
    exit 0
}

if ($LlmScreensOnly) { $SkipLlmDownload = $true }
# First write of the run: the drive must also take files (nothing above writes to the disk).
Assert-InstallDrive $InstallDir $true
$Layout = Get-InstallLayout $InstallDir $env:USERPROFILE
$ToolsDir = $Layout.Tools
$LegacyCondaDir = Join-Path $Layout.LegacyTools "miniconda3"
$DefaultCondaDir = Join-Path $env:USERPROFILE "miniconda3"
$proj = Join-Path $InstallDir "Amadeus-Project"
$ownedCondaFile = Join-Path $proj ".runtime\conda_owned.txt"
$installLock = $null

if (-not $LlmScreensOnly) {
    try {
        Assert-OrdinaryPath $Layout.Runtime
        New-Item -ItemType Directory -Force -Path $Layout.Runtime -ErrorAction Stop | Out-Null
        $lockPath = Join-Path $Layout.Runtime ".install-lock"
        Assert-OrdinaryPath $lockPath
        $installLock = [IO.FileStream]::new($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite,
            [IO.FileShare]::None, 1, [IO.FileOptions]::DeleteOnClose)
    } catch {
        $why = $_.Exception.Message
        if ($_.Exception.InnerException) { $why = $_.Exception.InnerException.Message }
        $drive = Get-InstallDriveFacts $InstallDir
        $kind = $DriveKindWords[[string]$drive.DriveType]
        if (-not $kind) { $kind = $DriveKindWords.Unknown }
        Stop-InstallDrive ("Could not lock the folder " + $Layout.Runtime + " on drive " + $drive.Name + " (" + $kind +
            "): " + ([string]$why).Trim() + " Another installer or update may be running there; if not, the drive may not be usable.")
    }
}

try {
    New-Item -ItemType Directory -Force -Path $InstallDir -ErrorAction Stop | Out-Null
    if (-not $LlmScreensOnly -and (Test-Path -LiteralPath (Join-Path $Layout.Runtime '.update-transaction'))) {
        Invoke-InstallState @('recover', $InstallDir)
    }
    # Preserve ownership evidence before starting a new install log.
    $legacyEvidence = Get-LegacyInstallEvidence $proj
    if (-not $LlmScreensOnly) { Start-InstallHistory }
    Assert-OrdinaryPath $LogPath
    [IO.File]::WriteAllText($LogPath, ("Amadeus install (installer " + $InstallerVersion + ") started " + (Get-Date) + "`r`n"), (New-Object Text.UTF8Encoding $true))

    Log "============================================================" "Green"
    Log ("  AMADEUS INSTALLER " + $InstallerVersion + "  (safe to re-run - it resumes where it stopped)") "Green"
    Log "============================================================" "Green"
    Log "It downloads several gigabytes, so give it time. Keep this window open." "Yellow"
    if ($Source -or $Branch -ne "main" -or $EnvSuffix -or $SimulateVramGB -ge 0 -or $SimulateRamGB -ge 0 -or $SkipLlmDownload) {
        Log "TEST OPTIONS in use:" "Magenta"
        if ($Source)              { Log ("  code from this PC : " + $Source) "Magenta" }
        if ($Branch -ne "main")   { Log ("  branch            : " + $Branch) "Magenta" }
        if ($EnvSuffix)           { Log ("  environment suffix: " + $EnvSuffix) "Magenta" }
        if ($SimulateVramGB -ge 0){ Log ("  pretend graphics memory: " + $SimulateVramGB + " GB") "Magenta" }
        if ($SimulateRamGB -ge 0) { Log ("  pretend normal memory: " + $SimulateRamGB + " GB") "Magenta" }
        if ($SkipLlmDownload)     { Log "  no local-model downloads (screens + settings file only)" "Magenta" }
    }
    # Only when something is installed (not for -LlmScreensOnly, which shows the first screens only).
    if (-not $LlmScreensOnly) { Show-LongPathWarning $InstallDir | Out-Null }
    if ($script:PlainFolderMoved) {
        Log ("  Your user folder (" + $env:USERPROFILE + ") has letters outside plain English (A-Z), and Miniconda, " +
            "which runs her, cannot work in such a folder. So Amadeus goes in " + $InstallDir + " instead. " +
            "(To pick another folder, run the installer with -InstallDir followed by a folder.)") "Yellow"
    }
    if ($Source -and -not ($ForkUrl -and (Test-Path (Join-Path $ForkUrl ".git")))) {
        Die ("-Source must be a git project folder on this PC (with a .git folder inside): " + $Source)
    }
    if ($EnvSuffix -and $EnvSuffix -notmatch '^-?[A-Za-z0-9_]+$') {
        Die ("-EnvSuffix may contain only letters, digits and _ (got: " + $EnvSuffix + ")")
    }
    $hasCheckout = Test-Path -LiteralPath (Join-Path $proj '.git')
    $existingInstall = $hasCheckout -or (Test-Complete $proj @("backend\main.py", "start_windows.bat"))
    $migratePreviousInstall = $existingInstall -or $legacyEvidence.PreviousRun
    $recordedTools = Read-RuntimePath $proj "tools_dir.txt"
    if (-not (Test-SamePath $recordedTools $Layout.LegacyTools) -and $recordedTools -notmatch '\\runtime\\tools$') {
        $recordedTools = $null
    }
    $applyUpdatedDefaults = $false
    $updateTarget = $null
    $updateRevision = $null
    if (-not $LlmScreensOnly -and $existingInstall) {
        # Git may be in the legacy tools directory and must still work before we move it.
        Refresh-Path @($recordedTools, $Layout.LegacyTools)
        if ($hasCheckout) {
            $updateTarget = Get-ProjectUpdateTarget $proj
            if ($updateTarget) { $updateRevision = Get-ProjectRevision $proj $updateTarget }
            if (-not $updateRevision) { $updateTarget = $null }
        }
        if (-not (Test-ProjectUpdateBeforeMigration $proj $updateRevision -AllowRepair)) { exit 1 }
        if ((Get-ProjectRevision $proj 'HEAD') -eq $updateRevision) { Mark-RepairHistory }
        Begin-InstallUpdate
        if ($script:RepairProjectFiles -and -not (Test-ProjectUpdateBeforeMigration $proj $updateRevision)) { exit 1 }
    }
    $OriginalInstallTemp = if ($env:TEMP) { $env:TEMP } else { [IO.Path]::GetTempPath() }
    if (-not $LlmScreensOnly) { Start-InstallScratch $Layout }
    # The very first question, before anything is downloaded.
    Select-AppLanguage
    $hw = Invoke-HardwareCheck $InstallDir
    $llmChoice = Invoke-LlmChoice $hw
    if ($LlmScreensOnly) {
        $proj = Join-Path $InstallDir "Amadeus-Project"
        Install-LocalLlm $proj $llmChoice $hw | Out-Null
        Log "TEST: -LlmScreensOnly - stopping here (nothing else was installed)." "Magenta"
        Copy-InstallLogToProject $proj
        exit 0
    }
    $suffixFile = Join-Path $proj ".runtime\env_suffix.txt"
    $savedSuffix = ""
    if (Test-Path -LiteralPath $suffixFile) { $savedSuffix = [IO.File]::ReadAllText($suffixFile).Trim() }
    if ($savedSuffix -and $savedSuffix -notmatch '^-[A-Za-z0-9_]+$') {
        Die "This folder has an invalid Python environment suffix in .runtime\env_suffix.txt."
    }
    $sfx = $savedSuffix
    if ($EnvSuffix) {
        $sfx = "-" + $EnvSuffix.TrimStart("-")
        if ($savedSuffix -and $savedSuffix -ne $sfx) {
            Die ("This folder already uses the environments ending in '" + $savedSuffix + "'. Run again with -EnvSuffix " + $savedSuffix.TrimStart("-") + " (or install into a new folder).")
        }
    } elseif ($sfx) {
        Log ("  This install uses its own Python environments (ending in '" + $sfx + "') - keeping them.") "Yellow"
    }
    $EnvApp = "amadeus" + $sfx
    $EnvCm = "amadeus-cm" + $sfx
    $EnvVoice = "GPTSoVits" + $sfx
    $EnvNames = @{ app = $EnvApp; cm = $EnvCm; voice = $EnvVoice }
    $memoryPaths = @(Get-MemoryVenvPaths $proj)
    $MoveJournal = Join-Path $Layout.Runtime ".move-journal"
    $MoveBackups = Join-Path $Layout.Runtime ".move-backups"
    Repair-MoveJournal
    $cmTarget = Join-Path $Layout.Envs $EnvCm
    if (Test-Path -LiteralPath ($memoryPaths[0] + ".before-amadeus-move")) {
        Restore-MemoryVenv $memoryPaths (Test-MemorySmoke $memoryPaths[0])
    }
    $runtimeMemoryVenv = Join-Path $Layout.Envs "$EnvCm-venv"
    if (Test-Path -LiteralPath ($runtimeMemoryVenv + ".before-amadeus-move")) {
        Restore-MemoryVenv @($runtimeMemoryVenv) (Test-MemorySmoke $runtimeMemoryVenv)
    }
    $SpeechDir = Join-Path $ToolsDir $SpeechSubdir
    $ExcludedToolRoots = @($recordedTools, $Layout.LegacyTools) | Where-Object { $_ -and -not (Test-SamePath $_ $ToolsDir) }
    Refresh-Path

    $hasGpu = $false
    try { $nv = & nvidia-smi 2>&1 | Out-String; $hasGpu = $nv -match "NVIDIA" } catch {}
    $nvCard = if ($hasGpu) { Get-NvidiaCardDetails }
    $voiceBuild = Select-VoiceTorchBuild $hasGpu $nvCard.compute_cap
    $moved = @{}
    $failedMoves = @{}
    $candidates = @(Get-CondaCandidates $Layout.Conda $LegacyCondaDir $proj)
    $legacyCondaCandidates = @($candidates | Where-Object { -not (Test-PathUnder $_ $Layout.Runtime) } |
        ForEach-Object { Split-Path (Split-Path $_ -Parent) -Parent } | Select-Object -Unique)
    $legacyEnvPaths = @()
    $legacyProtectedTools = @()
    $moves = @()
    $legacyEmbed = $null
    $legacyFfmpeg = @()
    $legacyCondaRoots = @()
    if ($migratePreviousInstall) {
        # Estimate from saved paths, then date legacy bases after checkout.
        $legacyEvidence.CondaRoots = @()
        $moves += @(Get-EnvMoves $candidates)
    }
    if ($migratePreviousInstall) {
        $moves += @(Get-ToolMoves $recordedTools)
    }
    if ($migratePreviousInstall) {
        $recordedHf = Read-RuntimePath $proj "hf_home.txt"
        $legacyEmbed = Find-CachedEmbedFolder $recordedHf -External
        $legacyFfmpeg = @(Get-LegacyWingetFfmpeg)
        $legacyCondaRoots = @(Get-LegacyCondaRoots $moves $legacyEvidence)
        if (-not (Test-EmbedModelCached)) {
            $embedSource = Find-CachedEmbedFolder $recordedHf
            if ($embedSource) {
                $moves += New-RuntimeMove "embed" $embedSource (Join-Path $Layout.HfHome $EmbedCacheFolder) "shared"
                if (Test-ExternalCleanupPath $embedSource) { $legacyEmbed = $embedSource }
            }
        }
    }

    if ($migratePreviousInstall) {
        $outsideParts = @(Get-OutsideParts $moves)
        # Nothing of hers outside: nothing to keep or move. Leftovers then go only after a "yes" (a saved one, or
        # the "Remove them?" question at the end).
        $keep = $false
        if ($outsideParts.Count) { $keep = -not (Confirm-MoveToolsIn $outsideParts); $script:RemoveAgreed = -not $keep }
        else { $script:RemoveAgreed = (Get-SavedMigrateAnswer) -eq "yes" }
        if ($keep) {
            Use-OutsideTools $moves
            $moves = @()
            $cmTarget = Get-EnvPrefix $EnvCm     # her memory toolbox stays bound to the kept cm env
            $ExcludedToolRoots = @()
            $SpeechDir = Get-ToolDir $SpeechSubdir
            Refresh-Path
        }
    }
    Log ""
    if (-not $FromLauncher) { Read-Host "Press Enter to begin" | Out-Null }
    # Fresh installs too (MH 2026-12-02): reusing an earlier, deleted Amadeus's Miniconda or winget FFmpeg made the
    # "Remove them?" Y unable to remove them (Sandbox FRESHDELY). Only an update answered "N" keeps outside tools.
    $preferOwnConda = -not $script:KeepOutside
    $preferOwnFfmpeg = -not $script:KeepOutside
    $preferOwnDevTools = -not $script:KeepOutside
    $conda = Find-UsableConda @(Get-InstallCondaCandidates)
    $sysNode = Get-Command node -ErrorAction SilentlyContinue
    $NodeNeedsSetup = -not $sysNode -or [bool](Get-NodeProblem $sysNode.Source) -or
        ($preferOwnDevTools -and -not (Test-ToolPart $ToolsDir 'node'))
    $nodeRecordAtStart = Join-Path $proj "frontend\node_modules\.amadeus-node.txt"
    $nodeBefore = if (Test-Path -LiteralPath $nodeRecordAtStart) { [IO.File]::ReadAllText($nodeRecordAtStart).Trim() }
    $nodeIdAtStart = if ($sysNode) { Get-NodeId $sysNode.Source }
    $NodeModulesNeedSetup = $NodeNeedsSetup -or ($nodeBefore -and $nodeIdAtStart -and $nodeBefore -ne $nodeIdAtStart)
    $space = @(Get-InstallSpace $proj $llmChoice $hw $voiceBuild $moves)
    $space += @($moves | ForEach-Object { Get-MoveSpace $_ })
    Assert-InstallSpace @($InstallDir) $space

    $ReplaceDefaults = Confirm-NewDefaults $proj $updateRevision
    $script:DownloadsStarted = $true
    Start-BackgroundDownloads $llmChoice $hw

    # ---------- STEP 2: prerequisites ----------
    Step 2 "Installing required programs (only the ones you don't already have)"

    # One official portable zip -> $dest (replacing an older copy). $inner =
    # the folder inside the zip that holds the program ("" = the zip's root).
    function Install-PortableZip($label, $url, [double]$bytes, $sha256, $inner, $dest){
        $zip = Join-Path $env:TEMP ("amadeus-" + (Split-Path $url -Leaf))
        Get-VerifiedFile $url $zip $bytes $sha256 $label
        $unpack = Join-Path $env:TEMP ([Guid]::NewGuid().ToString("N"))
        if (Test-Path -LiteralPath $unpack) { Remove-Item -LiteralPath $unpack -Recurse -Force }
        Log ("  Unpacking " + $label + "...")
        Expand-ZipFile $zip $unpack
        New-Item -ItemType Directory -Path (Split-Path $dest -Parent) -Force -ErrorAction Stop | Out-Null
        $src = if ($inner) { Join-Path $unpack $inner } else { $unpack }
        if ($script:UpdateTransaction) {
            $stage = Start-PartReplacement $dest
            Move-Item -LiteralPath $src -Destination $stage -ErrorAction Stop
            Complete-PartReplacement $dest
        } else {
            Remove-MoveDirectory $dest
            Move-Item -LiteralPath $src -Destination $dest -ErrorAction Stop
        }
        Remove-Item -LiteralPath $unpack -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $zip, ($zip + ".verified") -Force -ErrorAction SilentlyContinue
    }
    $NodeDir   = Get-ToolDir "node"
    $GitDir    = Get-ToolDir "git"
    $LfsDir    = Get-ToolDir "git-lfs"
    $FfmpegDir = Get-ToolDir "ffmpeg"

    $checkoutPaths = @(Get-CheckoutToolPaths $moves)
    Initialize-ProjectGit $checkoutPaths

    # ---------- STEP 3: Amadeus project ----------
    Step 3 "Downloading the Amadeus project"
    $proj = Join-Path $InstallDir "Amadeus-Project"
    if ($existingInstall -or (Test-Complete $proj @("backend\main.py","start_windows.bat"))) {
        Log "  Already have Amadeus-Project - checking for updates." "Yellow"
        $updated = $false
        if (Test-Path (Join-Path $proj ".git")) {
            Push-Location $proj
            try {
                & (Resolve-Exe "git") lfs install --local >> $LogPath
                if ($LASTEXITCODE -ne 0) { throw 'Could not set up Git LFS in the Amadeus checkout.' }
                $target = $updateTarget
                if (-not $target) { $target = Get-ProjectUpdateTarget $proj }
                $revision = $updateRevision
                if (-not $revision -and $target) { $revision = Get-ProjectRevision $proj $target }
                $decision = Get-ProjectUpdateDecision $proj $revision
                $script:ProjectGitErrors = ""
                if ($decision.Action -eq 'fast-forward') {
                    $script:ProjectGitErrors = (& git merge --ff-only $revision 2>&1 | Out-String)
                    $updated = $LASTEXITCODE -eq 0 -or (-not (Test-DownloadFailure $script:ProjectGitErrors) -and
                        (Move-ToRewrittenHistory $revision $decision.Personal))
                } elseif ($decision.Action -in @('rewritten-history', 'switch')) {
                    $updated = Move-ToRewrittenHistory $revision $decision.Personal
                }
                if ($updated -and $decision.Action -eq 'switch') {
                    $script:ProjectGitErrors += (& git checkout -q -B $Branch 2>&1 | Out-String)
                    $updated = $LASTEXITCODE -eq 0
                    if ($updated) {
                        if ($target -ne 'FETCH_HEAD') { & git branch -q --set-upstream-to $target $Branch 2>$null | Out-Null }
                        if ($Branch -ne $LegacyBranch) { & git branch -q -D $LegacyBranch 2>$null | Out-Null }
                    }
                }
                if ($updated) { $updated = $revision -and (Get-ProjectRevision $proj 'HEAD') -eq $revision }
                if ($updated) {
                    Log "  Updated to the latest version." "Green"
                    $applyUpdatedDefaults = [bool]$ReplaceDefaults
                } else {
                    if ($script:ProjectGitErrors.Trim()) { Write-LogOnly ("  git: " + $script:ProjectGitErrors.Trim()) }
                    if ($decision.Action -eq 'skip') { Log ("  " + $decision.Reason) "Yellow" }
                    elseif (Test-DownloadFailure $script:ProjectGitErrors) { Log ("  " + $DownloadFailedText) "Yellow" }
                    else { Log "  The update did not apply to this project." "Yellow" }
                }
            } finally { Pop-Location }
        } else {
            Log "  The installed project has no Git checkout to update." "Yellow"
        }
        if (-not $updated) {
            if ($ReplaceDefaults) { Log "  Her personality and voice rules were NOT replaced: this copy could not be updated (see above)." "Yellow" }
            Copy-InstallLogToProject $proj
            exit 1
        }
    } else {
        Ensure-Clone $ForkUrl $proj $Branch @("backend\main.py","start_windows.bat") $true
        Invoke-Tool "Setting up Git LFS in Amadeus" (Resolve-Exe "git") @('-C', $proj, 'lfs', 'install', '--local')
        if ($LASTEXITCODE -ne 0) { Die "Could not set up Git LFS in the Amadeus checkout." }
    }

    # Keep the same environment suffix when this folder is updated again.
    if ($sfx -and -not $savedSuffix) {
        New-Item -ItemType Directory -Force -Path (Split-Path $suffixFile -Parent) | Out-Null
        Set-Content -Path $suffixFile -Value $sfx -NoNewline -Encoding ascii
    }
    if ($migratePreviousInstall -and -not $script:KeepOutside) {
        $cleanupHelper = Join-Path $proj 'scripts\installer_cleanup.py'
        Assert-OrdinaryPath $cleanupHelper
        $datePython = @(
            Read-RuntimePath $proj 'app_python.txt'
            Join-Path (Join-Path $Layout.Envs $EnvApp) 'python.exe'
            $candidates | ForEach-Object { Join-Path (Split-Path (Split-Path $_ -Parent) -Parent) 'python.exe' }
        ) | Where-Object {
            $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) -and
                $(try { Assert-OrdinaryPath $_; $true } catch { $false })
        } | Select-Object -First 1
        $datedToolMoves = @()
        if ($datePython) {
            $datedRoots = @(& $datePython -I -B $cleanupHelper --legacy-conda-roots $InstallDir $env:USERPROFILE 2>$null)
            if ($LASTEXITCODE -eq 0) { $legacyEvidence.CondaRoots = $datedRoots }
            $plan = @(& $datePython -I -B $cleanupHelper --legacy-migration-paths $InstallDir $env:USERPROFILE @legacyCondaCandidates 2>$null)
            if ($LASTEXITCODE -eq 0) {
                $legacyEnvPaths = @($plan | Where-Object { $_.StartsWith("env`t") } | ForEach-Object { $_.Substring(4) })
                $legacyProtectedTools = @($plan | Where-Object { $_.StartsWith("keep-tool`t") } | ForEach-Object { $_.Substring(10) })
                $datedToolMoves = @(Get-ToolMoves $recordedTools)
            }
        }
        $plannedEnvs = @($moves | Where-Object { $_.Part -in @('app', 'cm', 'voice') })
        $newEnvs = @(Get-EnvMoves $candidates)
        $moreSpace = @($newEnvs | Where-Object { $_.From -notin $plannedEnvs.From } | ForEach-Object { Get-MoveSpace $_ })
        if ($moreSpace.Count) { Assert-InstallSpace @($InstallDir) ($space + $moreSpace) }
        $moves = @($moves | Where-Object { $_.Part -eq 'embed' }) + $datedToolMoves + $newEnvs
        $legacyCondaRoots = @(Get-LegacyCondaRoots $moves $legacyEvidence)
    }
    # A rejected checkout leaves the legacy runtime in place.
    $embedMove = $null
    foreach ($move in $moves) {
        if ($move.Part -eq "embed") { $embedMove = $move; continue }
        if (Invoke-RuntimeMove $move) { $moved[$move.Part] = $true } else { $failedMoves[$move.Part] = $move }
    }
    if ($migratePreviousInstall -and -not $script:KeepOutside) {
        $condaMove = Get-CondaMove
        if ($condaMove -and -not (Invoke-RuntimeMove $condaMove)) { $failedMoves.conda = $condaMove }
    }
    Refresh-Path
    if ($failedMoves.git -or $failedMoves.'git-lfs' -or ($preferOwnDevTools -and $checkoutPaths)) {
        Initialize-ProjectGit
    }
    $conda = Find-UsableConda @(Get-InstallCondaCandidates | Where-Object {
        -not $failedMoves.conda -or -not (Test-PathUnder $_ $failedMoves.conda.To)
    })

    $CondaScratchPkgs = Join-Path $Layout.Cache "conda-pkgs"
    $env:CONDA_PKGS_DIRS = $CondaScratchPkgs
    $env:CONDA_ALLOW_SOFTLINKS = "false"
    # Her environments are used by path (-p), so Conda must not list them in ~\.conda\environments.txt (outside her
    # install), on fresh installs as well as updates. Linux and Mac do the same.
    $env:CONDA_REGISTER_ENVS = "false"
    if (-not $conda) {
        $condaInstall = $Layout.Conda
        if ($script:UpdateTransaction) { $condaInstall = Start-PartReplacement $Layout.Conda }
        elseif ($failedMoves.conda -and $failedMoves.conda.Mode -eq "repair") {
            Remove-MoveDirectory $Layout.Conda
        }
        if (-not (Install-MinicondaDirect $condaInstall)) { Die "Could not set up Miniconda. See the install log for details." }
        if ($script:UpdateTransaction) {
            Invoke-RuntimeRepair @('rebase', $condaInstall, $condaInstall, $Layout.Conda)
            Complete-PartReplacement $Layout.Conda
        }
        $conda = Join-Path $Layout.Conda "Scripts\conda.exe"
    }
    $condaHome = Split-Path (Split-Path $conda -Parent) -Parent
    Log ("  Using conda: " + $conda)

    # A Node.js the PC already has is used only when it can run her
    # web page (Get-NodeProblem); otherwise Amadeus gets her own copy, which
    # goes first on PATH (Refresh-Path; the launcher does the same). The
    # PC's own Node.js is left exactly as it is.
    $sysNode = Get-Command node -ErrorAction SilentlyContinue
    $sysNodeProblem = $null
    if ($sysNode) { $sysNodeProblem = Get-NodeProblem $sysNode.Source }
    if ($sysNode -and -not $sysNodeProblem -and -not $failedMoves.node -and -not $preferOwnDevTools) { Log ("  Node.js already present (" + $sysNode.Source + ").") "Green" }
    else {
        if ($sysNodeProblem) {
            Log ("  The Node.js on this PC (" + $sysNode.Source + ") cannot run her web page: " + $sysNodeProblem + ". Amadeus gets her own copy instead - yours stays as it is.") "Yellow"
            $script:NodeSwitched = $true
        }
        if ($failedMoves.node -or (Get-NodeProblem (Join-Path $NodeDir "node.exe"))) {
            Install-PortableZip "Node.js v24.22.1" "https://nodejs.org/dist/v24.22.1/node-v24.22.1-win-x64.zip" 37748064 "d2046d28c2c3dcd211ac5145c0bf30e2047ef9dfb306693c8c6e2eccd8b95fa5" "node-v24.22.1-win-x64" $NodeDir
        } else { Log "  Node.js already present (Amadeus' own copy)." "Green" }
        Refresh-Path
        $nowNode = Get-Command node -ErrorAction SilentlyContinue
        if (-not $nowNode) { Die "Could not set up Node.js. Look at this window and the log." }
        $nowProblem = Get-NodeProblem $nowNode.Source
        if ($nowProblem) { Die ("The Node.js now in use (" + $nowNode.Source + ") cannot run her web page: " + $nowProblem + ". Look at this window and the log.") }
        Log ("  Node.js ready: " + $NodeDir) "Green"
    }

    # FFmpeg (her voice engine reads audio with it; videos need ffmpeg AND
    # ffprobe). A complete user installation on PATH can be reused.
    if ((Test-FfmpegPair) -and -not $failedMoves.ffmpeg -and
        (-not $preferOwnFfmpeg -or (Test-ToolPart $ToolsDir 'ffmpeg'))) { Log "  FFmpeg already present." "Green" }
    else {
        try {
            Install-OwnFfmpeg $FfmpegDir
            if (-not (Test-ToolPart $ToolsDir 'ffmpeg')) { throw "FFmpeg or FFprobe is missing." }
            Log ("  FFmpeg ready: " + $FfmpegDir) "Green"
        } catch {
            if ($FromLauncher -or $failedMoves.ffmpeg -or ($preferOwnFfmpeg -and $migratePreviousInstall)) { throw }
            Log ("  FFmpeg could not be set up: " + $_.Exception.Message) "Yellow"
        }
    }

    # Speech model for videos (video plan, MH 2026-11-03: part of every
    # install, no question): faster-whisper "small", pinned like her other
    # downloads (backend/transcribe.py lists the same files - a test keeps
    # them equal). Never fatal: the app fetches it itself when it is missing.
    try {
        foreach ($f in $SpeechFiles) {
            Get-VerifiedFile ("https://huggingface.co/Systran/faster-whisper-small/resolve/" + $SpeechRev + "/" + $f[0]) (Join-Path $SpeechDir $f[0]) $f[1] $f[2] ("speech model " + $f[0])
        }
        Set-Content -LiteralPath (Join-Path $SpeechDir ".verified") -Value $SpeechRev -NoNewline -Encoding ascii
        Log "  Speech model for videos ready." "Green"
    } catch {
        if ($failedMoves.speech) { throw }
        Log ("  WARNING: the speech model for videos could not be downloaded now (" + $_.Exception.Message + "). Amadeus downloads it herself later.") "Yellow"
    }

    if (Test-SamePath $condaHome $Layout.Conda) { Write-Utf8File $ownedCondaFile $conda }
    Log ("  Python environments: " + $EnvApp + ", " + $EnvCm + ", " + $EnvVoice)

    # ---------- STEP 4: voice engine ----------
    Step 4 "Downloading the voice engine (GPT-SoVITS)"
    $gpt = Join-Path $proj "GPT-SoVITS"
    Ensure-Clone $GptSovitsUrl $gpt $null @("requirements.txt","extra-req.txt")
    Invoke-Tool "Setting up Git LFS in the voice checkout" (Resolve-Exe "git") @('-C', $gpt, 'lfs', 'install', '--local')
    if ($LASTEXITCODE -ne 0) { Die "Could not set up Git LFS in the voice checkout." }
    Set-GptSovitsVersion $gpt $GptSovitsCommit
    # Apply this project's voice patches to the GPT-SoVITS copy. The files
    # are committed in this project's repo and mirror the exact setup that is
    # proven in daily use: a prebuilt/optional Japanese text helper and pure
    # python text segmentation, so a fresh PC never needs a C compiler. The
    # copy preserves the folder structure.
    $voicePatch = Join-Path $proj "scripts\voice-patch"
    $patched = @(Get-ChildItem -Path $voicePatch -Recurse -File)
    foreach ($pf in $patched) {
        $rel = $pf.FullName.Substring($voicePatch.Length).TrimStart("\")
        $dest = Join-Path $gpt $rel
        $destDir = Split-Path $dest -Parent
        if (-not (Test-Path $destDir)) { New-Item -ItemType Directory -Force -Path $destDir | Out-Null }
        Copy-Item -LiteralPath $pf.FullName -Destination $dest -Force
    }
    Log ("  Voice patches applied (" + $patched.Count + " files - no C compiler needed).") "Green"

    # ---------- STEP 5: backend env ----------
    Step 5 "Setting up the Amadeus Python environments"
    Ensure-Env $EnvApp
    # The memory sidecar's package list needs a newer Python (3.12+) than the
    # app environment (3.10), so it gets its own environment; the sidecar's
    # venv is built from it at the end of this step.
    Ensure-Env $EnvCm "3.13"
    $amPy = Env-Python $EnvApp
    if (-not $amPy) { throw "The app environment is missing its Python interpreter." }
    $installAppPackages = -not $moved.app
    if ($installAppPackages) {
        Invoke-PipInEnv $EnvApp @("install", "--upgrade", "pip") "Updating pip (app)"
        Invoke-PipInEnv $EnvApp @("install", "Flask", "flask-cors", "requests", "tqdm", "langchain", "langchain-openai", "pydantic", "ddgs", "e2k", "pillow", "pypdf", "python-docx") "Installing the app packages"
        if ($LASTEXITCODE -ne 0) { throw ("Could not install the backend packages. The last lines were:" + [Environment]::NewLine + (Get-ToolTail)) }
    }
    # YouTube link watching (yt-dlp, the newest build that supports the app env's Python 3.10).
    # Runs in BOTH cases (normal update and "tools moved in", where the pip line above is
    # skipped); pip does nothing when it is already there. Not fatal: she works without it.
    Invoke-PipInEnv $EnvApp @("install", "yt-dlp==2026.10.21") "Installing yt-dlp (YouTube links)"
    if ($LASTEXITCODE -ne 0) { Log "  WARNING: yt-dlp could not be installed - YouTube links will use the transcript only." "Yellow" }
    $appReady = $moved.app -or (Test-AppSmoke $amPy $proj)
    if ($appReady) { Log "  Backend ready (startup smoke test passed)." "Green" }
    elseif ($FromLauncher -or $failedMoves.app) { throw "The backend did not pass its startup smoke test. See the install log." }
    else { Log "  WARNING: the backend did not pass its startup smoke test. See the install log." "Yellow" }

    if ($embedMove -and -not (Invoke-RuntimeMove $embedMove)) { $failedMoves.embed = $embedMove }

    # Her memory (the CharacterMemory sidecar: its venv + about 1.3 GB of
    # packages). Set up HERE, not on her first start (v4.13): a first launch
    # used to begin with this download, as a wall of text after the user
    # thought installing was done. The launcher's own setup code does the
    # work (launcher.py --setup-memory), so install and launch can never set
    # it up two different ways; the launcher still repairs it at start if
    # this step could not finish. Not fatal: she works without it.
    # uv, a much faster package installer, for her memory's fully pinned
    # package list (the same versions as pip, in about a third of the time).
    # Not for the voice engine: its list is not pinned and uv picks other
    # versions there (tested 2026-10-24). Not fatal: the launcher falls back
    # to pip without it.
    if ($installAppPackages) { Invoke-PipInEnv $EnvApp @("install", "uv==0.12.24") "Installing uv (a faster package installer)" }
    $cmPy = Env-Python $EnvCm
    if (-not $cmPy) { throw "The memory environment is missing its Python interpreter." }
    $activeMemoryVenv, $activeMemoryMarker = Get-ActiveMemoryVenvPaths $proj
    $activeRebuildPaths = @()
    if (Test-SamePath $activeMemoryVenv $memoryPaths[0]) { $activeRebuildPaths = $memoryPaths }
    elseif (Test-SamePath $activeMemoryVenv $runtimeMemoryVenv) { $activeRebuildPaths = @($runtimeMemoryVenv) }
    $memoryRebuildPaths = @()
    if ($activeRebuildPaths -and (Test-Path -LiteralPath $activeMemoryVenv -PathType Container)) {
        $memoryHome = Get-MemoryVenvHome $activeMemoryVenv
        $memoryPathsReady = $true
        if ($memoryHome -and -not (Test-SamePath $memoryHome $cmTarget)) {
            $memoryMove = New-RuntimeMove "memory" $memoryHome $activeMemoryVenv "repair"
            $memoryPathsReady = Invoke-RuntimeMove $memoryMove
        }
        if (-not $memoryPathsReady -or -not (Test-MemorySmoke $activeMemoryVenv)) {
            $memoryRebuildPaths = $activeRebuildPaths
        }
    }
    $memoryStage = $null
    if ($script:UpdateTransaction -and $activeRebuildPaths -and (Test-Path -LiteralPath $activeMemoryVenv -PathType Container) -and
        ($memoryRebuildPaths -or -not (Test-Path -LiteralPath $activeMemoryMarker -PathType Leaf))) {
        Assert-InstallSpace @($InstallDir) @(Get-SpaceItem $activeMemoryVenv $InstallGb.MemoryVenv)
        $memoryStage = Start-PartReplacement $activeMemoryVenv
    } elseif ($memoryRebuildPaths) {
        Assert-InstallSpace @($InstallDir) @(Get-SpaceItem $activeMemoryVenv $InstallGb.MemoryVenv)
        $MemoryMovePending = $true
        foreach ($path in $memoryRebuildPaths) {
            if (Test-Path -LiteralPath $path) {
                Assert-OrdinaryPath $path
                Move-Item -LiteralPath $path -Destination ($path + ".before-amadeus-move") -ErrorAction Stop
            }
        }
    }
    $launcherPy = Join-Path $proj "scripts\launcher.py"
    $memoryArgs = @($launcherPy, "--setup-memory", "--cm-python", $cmPy)
    if ($memoryStage) { $memoryArgs += @('--cm-venv', $memoryStage) }
    Invoke-Tool "Setting up her memory (about 1.3 GB)" $amPy $memoryArgs
    $memorySetupOk = $LASTEXITCODE -eq 0
    if ($memoryStage -and $memorySetupOk) {
        Invoke-RuntimeRepair @('rebase', $memoryStage, $memoryStage, $activeMemoryVenv)
        Complete-PartReplacement $activeMemoryVenv
        if (Test-SamePath $activeMemoryVenv $memoryPaths[0]) {
            Move-Item -LiteralPath (Join-Path $activeMemoryVenv '.venv_installed') -Destination $memoryPaths[1] -Force -ErrorAction Stop
        }
    }
    $activeMemoryVenv = (Get-ActiveMemoryVenvPaths $proj)[0]
    $memoryReady = $memorySetupOk -and (Test-MemorySmoke $activeMemoryVenv)
    if ($memoryReady) {
        Log "  Her memory is set up." "Green"
        Start-EmbedModelDownload $activeMemoryVenv
    } else {
        if ($MemoryMovePending -or $failedMoves.cm) { throw "The rebuilt memory environment did not pass its smoke test." }
        Log "  Her memory could not be set up right now. Amadeus finishes it when she starts." "Yellow"
    }

    # ---------- STEP 6: voice env (PyTorch first, then the rest) ----------
    Step 6 "Setting up the voice engine environment (big download, be patient)"
    Ensure-Env $EnvVoice
    $gptPy = Env-Python $EnvVoice
    if (-not $gptPy) { throw "The voice environment is missing its Python interpreter." }
    $pipLog = Join-Path $InstallDir "voice_pip.log"
    $voiceSelector = @(Get-EnvSelector $EnvVoice)
    $torch = if (-not $moved.voice) { Get-TorchStatus $gptPy $voiceBuild $voiceSelector }
    Write-LogOnly ("  PyTorch check: " + $torch.Info + " (NVIDIA card seen: " + $hasGpu + ", voice build: " + $voiceBuild + ")")
    if (-not $moved.voice) {
        Push-Location $gpt
        $VoicePipLog = $pipLog
        # A fresh voice_pip.log per run (the voice engine's pip output; the same
        # lines also go into install_log.txt).
        try { [IO.File]::WriteAllText($pipLog, ("Voice engine packages, installer " + $InstallerVersion + ", " + (Get-Date) + "`r`n"), $Utf8NoBom) } catch {}
        # Up-to-date pip first: its "raw" progress mode drives the progress line.
        Invoke-PipInEnv $EnvVoice @("install", "--upgrade", "pip") "Updating pip (voice engine)" $pipLog

        # --- 6a. Install PyTorch FIRST, with the build that matches your hardware.
        #         Doing it before requirements.txt means the big download happens once
        #         and the rest of the packages see torch as already installed.
        if ($nvCard) {
            $nvCudaVer = Get-NvidiaCudaVersion
            $nvCap = $nvCard.compute_cap
            Log ("  Graphics card: " + $nvCard.name + " - " + $nvCard.vram_mb + " MiB, driver " + $nvCard.driver + $(if ($nvCudaVer) { ", CUDA " + $nvCudaVer } else { "" }) + ", generation " + $(if ($null -ne $nvCap) { $nvCap.ToString("0.0", [Globalization.CultureInfo]::InvariantCulture) } else { "unknown" }))
        }
        # One fast local check (no download): what PyTorch build is already in
        # the toolbox, and can it already see the hardware? If the right kind
        # is present and working, the 2.5 GB download is skipped entirely - a
        # re-run on such a machine moves on in seconds. (On a fresh PC the
        # answer is 'none' and the normal download happens.)
        if ($torch.Ready) {
            Log ("  PyTorch " + $torch.Version + " is already in place and ready for this machine - skipping the download.") "Green"
        } else {
            Invoke-PipInEnv $EnvVoice @("uninstall", "-y", "torch", "torchvision", "torchaudio") "Removing an old PyTorch" $pipLog   # clear any stale copy
            if ($voiceBuild -eq 'cuda') {
                Log "  NVIDIA GPU found - installing PyTorch CUDA 12.8 (the graphics-card version)." "Green"
                Invoke-PipInEnv $EnvVoice @("install", "--no-cache-dir", "torch", "torchvision", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cu128") "Installing PyTorch (graphics-card version, about 2.5 GB)" $pipLog
            } else {
                if ($hasGpu) { Log "  This graphics card is too old for the voice engine's graphics-card version (it needs an RTX 20 / GTX 16 series card or newer). Her voice will run on the processor instead - it works, just slower." "Yellow" }
                else { Log "  No working NVIDIA GPU found - installing the CPU version (works, but voice is slower)." "Yellow" }
                Invoke-PipInEnv $EnvVoice @("install", "--no-cache-dir", "torch", "torchvision", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cpu") "Installing PyTorch (processor version)" $pipLog
            }
            if ($LASTEXITCODE -ne 0) {
                Pop-Location
                $tail = (Get-Content $pipLog -Tail 15) -join "`n"
                throw "PyTorch failed to install. The last lines of the error are in voice_pip.log (your Amadeus folder):`n$tail"
            }
        }

        # --- 6b. Install the remaining voice packages (any error is now captured).
        Invoke-PipInEnv $EnvVoice @("install", "-r", "extra-req.txt", "--no-deps") "Installing the voice engine extras" $pipLog
        Invoke-PipInEnv $EnvVoice @("install", "-r", "requirements.txt") "Installing the voice engine packages" $pipLog
        if ($LASTEXITCODE -ne 0) {
            # Last resort: install everything except the Japanese text helper
            # (pyopenjtalk). The patched voice code treats it as optional, so
            # voice still works without it.
            $reqAll  = Join-Path $gpt "requirements.txt"
            $reqCore = Join-Path $gpt "requirements-core.txt"
            Get-Content $reqAll | Where-Object { $_ -notmatch "pyopenjtalk" } | Set-Content -Path $reqCore -Encoding ascii
            Log "  Retrying the voice packages without the optional Japanese text helper..." "Yellow"
            Invoke-PipInEnv $EnvVoice @("install", "-r", $reqCore) "Installing the voice engine packages (without the Japanese text helper)" $pipLog
            if ($LASTEXITCODE -eq 0) {
                Log "  Voice packages installed (Japanese text helper skipped - voice still works)." "Yellow"
            } else {
                Pop-Location
                $tail = (Get-Content $pipLog -Tail 15) -join "`n"
                throw "The voice engine packages failed to install. The last lines of the error are in voice_pip.log (your Amadeus folder):`n$tail"
            }
        }
        Pop-Location
    }

    # ---------- STEP 7: confirm PyTorch can actually use your GPU ----------
    Step 7 "Checking that PyTorch can use your GPU"
    # A real calculation on the card, not just "is a card there?": a card
    # too old for this PyTorch says "available" and then fails here.
    $voiceReady = [bool]$moved.voice
    if ($voiceReady) {
        Log "  The relocated voice environment passed its startup test." "Green"
    } else {
        $gpuCheck = & $gptPy -c $GpuProbe 2>&1 | Out-String
        Write-LogOnly ("  PyTorch GPU check: " + $gpuCheck.Trim())
        if ($hasGpu -and $voiceBuild -eq 'cpu') {
            Log "  Running in CPU mode (graphics card too old for the voice engine - her voice uses the processor)." "Yellow"
        } elseif ($hasGpu) {
            if ($gpuCheck -match "GPU_OK") { Log "  PyTorch can use your GPU - voice synthesis will run on it." "Green" }
            elseif ($gpuCheck -match "GPU_FAIL\|.*(kernel image|not compatible|compute capability|sm_\d)") {
                # The card is seen but too old for this PyTorch: swap in the
                # processor version so her voice works instead of failing.
                Log "  Your graphics card could not run the voice engine's graphics-card version. Switching her voice to the processor (works, just slower)..." "Yellow"
                Invoke-PipInEnv $EnvVoice @("uninstall", "-y", "torch", "torchvision", "torchaudio") "Removing the graphics-card PyTorch" $pipLog
                Invoke-PipInEnv $EnvVoice @("install", "--no-cache-dir", "torch", "torchvision", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cpu") "Installing PyTorch (processor version)" $pipLog
                if ($LASTEXITCODE -ne 0) {
                    $tail = (Get-Content $pipLog -Tail 15) -join "`n"
                    throw "PyTorch (processor version) failed to install. The last lines of the error are in voice_pip.log (your Amadeus folder):`n$tail"
                }
                $voiceBuild = 'cpu'
                $gpuCheck = & $gptPy -c $GpuProbe 2>&1 | Out-String
                Log "  Her voice will run on the processor." "Yellow"
            }
            elseif ($gpuCheck -match "GPU_FAIL") { Log "  NOTE: PyTorch sees your GPU but a test calculation on it failed (details in install_log.txt). If her voice does not work, update your NVIDIA driver and re-run this installer once." "Yellow" }
            else { Log "  NOTE: PyTorch is installed but could not see the GPU yet. Update your NVIDIA driver, then re-run this installer once." "Yellow" }
        } else {
            Log "  Running in CPU mode (no GPU detected)." "Yellow"
        }
        $gpuExpected = if ($voiceBuild -eq 'cuda') { 'GPU_OK' } else { 'GPU_NO' }
        $voiceReady = $LASTEXITCODE -eq 0 -and $gpuCheck -match ("(?m)^" + $gpuExpected + '\s*$') -and
            (Test-VoiceSmoke $gptPy $voiceBuild)
    }
    if (-not $voiceReady -and ($FromLauncher -or $failedMoves.voice)) {
        throw "The voice environment did not pass its PyTorch check. See the install log."
    }

    # ---------- STEP 8: her voice's model files ----------
    # v4.13: only the files her voice loads (about 1.2 GB, see $VoiceFileTable),
    # each checked against its published checksum - they started downloading
    # in the background right after the first question. Before, this step
    # cloned the voice engine's whole model page (every engine version, ~6.5
    # GB) and left a ~13 GB copy in the temp folder.
    Step 8 "Her voice's model files (about 1.2 GB)"
    $dst = Join-Path $gpt "GPT_SoVITS\pretrained_models"
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    $voiceFiles = @(Get-VoiceFiles)
    if ($voiceFiles.Count -gt 0) {
        Wait-Background "voice" $voiceFiles "Downloading her voice files"
        foreach ($f in $voiceFiles) {
            $leaf = Split-Path $f[4] -Leaf
            try {
                Get-VerifiedFile $f[0] $f[1] $f[2] $f[3] ("voice file " + $leaf)
                New-Item -ItemType Directory -Force -Path (Split-Path $f[4] -Parent) | Out-Null
                Move-Item -LiteralPath $f[1] -Destination $f[4] -Force
                Remove-Item -LiteralPath ($f[1] + ".verified") -Force -ErrorAction SilentlyContinue
            } catch {
                # The language detector is optional: the engine fetches it
                # itself the first time she speaks. Every other file is needed.
                if ($leaf -ne "lid.176.bin") { throw }
                Log ("  Could not download the voice language model right now (" + $_.Exception.Message + "). No problem - the voice engine downloads it the first time she speaks.") "Yellow"
            }
        }
        Log "  Her voice files are in place." "Green"
    } else {
        Log "  Her voice files are already in place." "Yellow"
    }
    if (-not (Test-Path (Join-Path $dst "gsv-v2final-pretrained\s2G2333k.pth"))) { throw "Her voice files look incomplete (gsv-v2final-pretrained\s2G2333k.pth is missing). Run the installer again to retry." }
    # The engine only downloads the language detector itself when this
    # folder exists (fresh-VM test 2026-10-07: her first line failed).
    New-Item -ItemType Directory -Force -Path (Join-Path $dst "fast_langdetect") | Out-Null
    Remove-Item -LiteralPath (Join-Path $InstallDir "downloads\voice") -Recurse -Force -ErrorAction SilentlyContinue
    # Her Japanese pronunciation dictionary (open_jtalk, ~23 MB): the voice
    # engine's text library fetches it the first time she speaks, which made
    # her first line wait (2026-10-24 test). Fetch it now. Best effort: if
    # this fails, the library still fetches it on first use.
    $voicePy = Env-Python $EnvVoice
    if ($voicePy) {
        Invoke-Tool "Preparing her Japanese pronunciation dictionary" $voicePy @("-I", "-c", "import pyopenjtalk; pyopenjtalk.g2p('あ'); print('JTALK_OK')")
        if ((Get-ToolTail) -match "JTALK_OK") { Log "  Her Japanese pronunciation dictionary is in place." "Green" }
        else { Log "  Her Japanese pronunciation dictionary could not be prepared right now - it downloads the first time she speaks." "Yellow" }
    }
    # The voice engine reads Western-script words (the name you typed in,
    # "AI", ...) with a separate english text module. That module needs a
    # few small data files (a pronunciation dictionary + grammar patterns,
    # a few MB in total). A fresh PC does not have them, and the automatic
    # downloader inside the g2p_en package only knows the OLD file names -
    # while the newer text library a fresh install receives looks for the
    # renamed ones - so the first line containing a Western-script word
    # crashed the whole voice request (2026-10-07, fresh-VM test: her
    # wake-up line came out without voice). Pre-fetch every name into the
    # voice engine's own data folder (its first search path). Best effort:
    # if this fails (offline machine), the launcher checks again on every
    # start, and the engine fetches the rest on first use.
    $nltkDir = Join-Path $gpt "runtime\nltk_data"
    New-Item -ItemType Directory -Force -Path $nltkDir | Out-Null
    $nltkCode = "import os, sys, socket`nsocket.setdefaulttimeout(120)`nos.environ['NLTK_DATA'] = sys.argv[1]`nos.makedirs(sys.argv[1], exist_ok=True)`nimport nltk`nok = True`nfor res in sys.argv[2:]:`n    try:`n        nltk.data.find(res)`n        continue`n    except Exception:`n        pass`n    try:`n        if not nltk.download(res, quiet=True, download_dir=sys.argv[1]):`n            ok = False`n    except Exception:`n        ok = False`nprint('NLTK_DATA_OK' if ok else 'NLTK_DATA_INCOMPLETE')`n"
    # v4.11 field fix (2026-10-08, dev PC E: drive install): call the
    # voice env's python.exe directly instead of through `conda run`. The
    # conda-run form of this exact step deadlocked there: the call never
    # returned and no child process survived, stalling the install silently
    # (reproduced twice). Direct python.exe is the same interpreter the
    # wrapper would launch - it just skips the middleman - and it is the
    # same pattern the language-model step above uses, which worked fine.
    # The 120 s socket timeout in $nltkCode keeps a stalled download from
    # hanging forever (it then falls back to the yellow note + on-first-use
    # fetch, as before).
    $nltkPy = Env-Python $EnvVoice
    if ($nltkPy) {
        $nltkOut = & $nltkPy -c $nltkCode $nltkDir averaged_perceptron_tagger_eng averaged_perceptron_tagger cmudict 2>&1 | Out-String
    } else {
        # Fallback for exotic layouts where the env's python is elsewhere.
        $nltkOut = & $conda run @voiceSelector python -c $nltkCode $nltkDir averaged_perceptron_tagger_eng averaged_perceptron_tagger cmudict 2>&1 | Out-String
    }
    Write-LogOnly ("  voice text data fetch output: " + $nltkOut.Trim())
    if ($nltkOut -match "NLTK_DATA_OK") {
        Log "  Voice text data for Western-script words is in place." "Green"
    } else {
        Log "  Could not pre-fetch all of the voice text data right now (is your internet reachable?). No problem - Amadeus checks again every time she starts, and the voice engine fetches anything still missing the first time she speaks such a word." "Yellow"
    }

    # ---------- STEP 9: frontend ----------
    Step 9 "Setting up the web interface (frontend)"
    $feDir = Join-Path $proj "frontend"
    Push-Location $feDir
    # v4.13.1: the parts are set up again when the Node.js changed since the
    # last time (recorded in node_modules\.amadeus-node.txt), or - for parts
    # from an older installer, which wrote no record - when step 2 just
    # replaced an unusable Node.js with Amadeus' own copy.
    $nodeModules = Join-Path $feDir "node_modules"
    $nodeRecord = Join-Path $nodeModules ".amadeus-node.txt"
    $nodeNow = $null
    $nodeStage = $null
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    if ($nodeCmd) { $nodeNow = Get-NodeId $nodeCmd.Source }
    if (Test-Path -LiteralPath $nodeModules) {
        $nodeBefore = $null
        if (Test-Path -LiteralPath $nodeRecord) { $nodeBefore = ([IO.File]::ReadAllText($nodeRecord)).Trim() }
        if (($nodeBefore -and $nodeNow -and $nodeBefore -ne $nodeNow) -or (-not $nodeBefore -and $NodeSwitched)) {
            Log "  Her web page's parts were set up with a different Node.js - setting them up again." "Yellow"
            if ($script:UpdateTransaction) { $nodeStage = Start-PartReplacement $nodeModules }
            # cmd's rmdir copes with node_modules' long paths, where Remove-Item can fail.
            else { & (Join-Path $env:SystemRoot "System32\cmd.exe") /d /c rmdir /s /q "$nodeModules" 2>$null | Out-Null }
        }
    }
    # --no-audit --no-fund: skip npm's background registry checks - they
    # save nothing for an install and can add tens of seconds on fresh PCs.
    $npmArgs = @('/d', '/c', 'npm', 'install', '--no-audit', '--no-fund')
    if ($nodeStage) {
        $nodeWorkspace = Join-Path $Layout.Temp 'frontend-rebuild'
        New-Item -ItemType Directory -Path $nodeWorkspace -ErrorAction Stop | Out-Null
        Copy-Item -LiteralPath (Join-Path $feDir 'package.json') -Destination $nodeWorkspace -ErrorAction Stop
        $nodeLock = Join-Path $feDir 'package-lock.json'
        if (Test-Path -LiteralPath $nodeLock -PathType Leaf) { Copy-Item -LiteralPath $nodeLock -Destination $nodeWorkspace -ErrorAction Stop }
        $npmArgs += @('--prefix', $nodeWorkspace)
    }
    Invoke-Tool "Setting up the web interface" (Join-Path $env:SystemRoot "System32\cmd.exe") $npmArgs
    if ($LASTEXITCODE -ne 0) {
        # Sandbox v3.4.0: one network drop (ECONNRESET) left no page tools, yet the install ended "ALL DONE".
        Log "  The web page's package download did not finish - trying once more." "Yellow"
        Invoke-Tool "Setting up the web interface (second try)" (Join-Path $env:SystemRoot "System32\cmd.exe") $npmArgs
    }
    $frontendReady = $LASTEXITCODE -eq 0
    if (-not $frontendReady) {
        if ($FromLauncher) { throw "Could not set up the updated web interface. See the install log." }
        $npmOut = if ($nodeStage) { Join-Path $nodeWorkspace 'node_modules' } else { $nodeModules }
        if (-not (Test-Path -LiteralPath (Join-Path $npmOut '.bin\vite.cmd') -PathType Leaf)) {
            Pop-Location
            Die "Her web page's parts could not be downloaded (check your internet connection). Run the installer again: it resumes where it stopped."
        }
        Log "  npm install reported an issue, but her web page's parts are in place. Continuing." "Yellow"
    } else {
        if ($nodeStage) {
            Move-Item -LiteralPath (Join-Path $nodeWorkspace 'node_modules') -Destination $nodeStage -ErrorAction Stop
            Complete-PartReplacement $nodeModules
        }
        Log "  Frontend ready." "Green"
        if ($nodeNow -and (Test-Path -LiteralPath $nodeModules)) {
            try { [IO.File]::WriteAllText($nodeRecord, $nodeNow) } catch { Write-LogOnly ("  could not write " + $nodeRecord + ": " + $_) }
        }
    }
    Pop-Location

    Wait-EmbedModelDownload
    $embedReady = Test-EmbedModelCached
    if ($failedMoves.embed -and -not $embedReady) { throw "The memory search model could not be set up. See the install log." }
    New-Item -ItemType Directory -Force -Path $ToolsDir, (Get-HfHome) -ErrorAction Stop | Out-Null
    # Older records may point to another installation that predates this one.
    $arrivalHelper = Join-Path $proj 'scripts\installer_cleanup.py'
    if ($amPy -and ((Test-PathUnder $amPy $Layout.Envs) -or $script:KeepOutside) -and
        (Test-Path -LiteralPath $arrivalHelper -PathType Leaf)) {
        try {
            Assert-OrdinaryPath $amPy
            Assert-OrdinaryPath $arrivalHelper
            & $amPy -I -B $arrivalHelper --remember-first-arrival $InstallDir $env:USERPROFILE 2>&1 |
                ForEach-Object { Write-LogOnly $_ }
        } catch { Write-LogOnly "Could not save Amadeus's first installation date." }
    }
    $recordedToolsDir = if ($script:KeptToolRoots.Count) { $script:KeptToolRoots[0] } else { $ToolsDir }
    Save-RuntimePaths $proj $amPy $conda $voicePy $cmPy $recordedToolsDir (Get-HfHome)
    if ($MemoryMovePending) {
        Restore-MemoryVenv $memoryRebuildPaths $true
        $MemoryMovePending = $false
    }
    if ($appReady -and $memoryReady -and $voiceReady -and $embedReady -and (Test-FfmpegPair) -and
        (Test-SpeechFiles $SpeechDir) -and -not (Test-Path -LiteralPath $MoveJournal)) {
        $layoutMarker = Join-Path $proj ".runtime\layout.txt"
        Set-AtomicBytes $layoutMarker ($Utf8NoBom.GetBytes("one-folder v1"))
    }
    if ($script:UpdateTransaction) {
        if (-not (Test-CleanupStartup)) { throw "The updated runtime did not pass its startup check." }
        Invoke-InstallState @('commit', $InstallDir)
        $script:UpdateTransaction = $false
    }
    Save-AppLanguage $proj
    if ($applyUpdatedDefaults) { Apply-NewDefaults $proj }

    # Step 10 saves the user's model choice after the new runtime passes its checks.
    if ($llmChoice.mode -eq "builtin") {
        Step 10 ("Setting up her built-in local model - " + $TierTable.models.($llmChoice.model).label + " (big download, be patient)")
    } elseif ($hw.choice.offered) {
        Step 10 "Installing llama.cpp, so you can also run a GGUF model of your own on this PC"
    }
    $llmReady = Install-LocalLlm $proj $llmChoice $hw
    Stop-InstallRun
    Invoke-OutsideCleanup
    Show-InstallSummary $proj $amPy $voicePy $cmPy $migratePreviousInstall $legacyCondaRoots $legacyFfmpeg $legacyEmbed
    foreach ($link in (Get-RuntimeLinkRecords)) {
        if ([IO.Directory]::Exists($link.To) -and (Test-RecordedRuntimeLink $link.From $link.To)) {
            Log "  Left a link at $($link.From) so other Amadeus copies and programs can still find these files."
        }
    }

    # ---------- DONE ----------
    Step 11 "ALL DONE!"
    Log "" "Green"
    if ($llmChoice.mode -eq "builtin") {
        if ($llmReady) {
            Log ("Everything is installed. Amadeus thinks with her built-in local model (" + $TierTable.models.($llmChoice.model).label + ") - nothing to connect.") "Green"
        } else {
            Log "Everything is installed EXCEPT her built-in local model (see the messages above)." "Yellow"
            Log "Run this installer again when you can - it continues the download where it stopped." "Yellow"
        }
        Log "To START Amadeus, double-click this file:" "Green"
        Log ("       " + (Join-Path $proj "start_windows.bat"))
        Log "(You can switch to your own model or a cloud service any time in Settings -> Connection.)"
        Log "When a game needs the graphics memory, start her with 'Start Amadeus without her model.bat' instead (load her model later in Settings -> Connection, or unload it there any time)."
        Log ""
        Log ("(Install log saved to: " + $LogPath + ")")
        Copy-InstallLogToProject $proj
        $script:InstallOutcome = 'success'
        Offer-StartAmadeus $proj
        exit 0
    }
    if ($llmChoice.mode -eq "chatgpt") {
        Log "Everything is installed." "Green"
    } else {
        Log "Everything is installed. Amadeus needs a model to think with:" "Green"
        Log "  - a cloud model service (e.g. OpenRouter or OpenAI), or"
        Log "  - a local model server on this PC (e.g. KoboldCpp, Unsloth"
        Log "    Desktop, NInfer, Ollama or vLLM)."
    }
    Log "Here is what to do next:" "Green"
    Log "  1) Double-click this file to START Amadeus:"
    Log ("       " + (Join-Path $proj "start_windows.bat"))
    if ($llmChoice.mode -eq "chatgpt") {
        Log '  2) In Amadeus, go to Settings -> Connection and click "Sign in with ChatGPT".'
        Log "     You'll need a ChatGPT Plus or Pro plan."
    } else {
        Log "  2) When she opens in your browser, read her introduction message -"
        Log "     it walks you through connecting your model, step by step."
        Log "  3) (Shortcut) You can also open Settings -> Connection, pick your"
        Log "     provider (or type your server's address), paste its API key and"
        Log "     press Save. Then pick your model (type to search) and press Test."
    }
    Log "     Also enter your name under Preferences and press Save - she waits"
    Log "     for it."
    if ($llmReady) {
        Log "  To run a GGUF model on this PC instead: put the file in"
        Log ("       " + $ModelsDir)
        Log "     then choose Built-in in Settings -> Connection and press Refresh list."
    }
    Log ""
    Log ("(Install log saved to: " + $LogPath + ")")
    Copy-InstallLogToProject $proj
    $script:InstallOutcome = 'success'
    Offer-StartAmadeus $proj
    exit 0

} catch {
    if ($MemoryMovePending) {
        try { Restore-MemoryVenv $memoryRebuildPaths $false }
        catch { Log ("Could not restore her previous memory environment: " + $_.Exception.Message) "Red" }
        $MemoryMovePending = $false
    }
    Log ("UNEXPECTED ERROR: " + $_.Exception.Message) "Red"
    Log ("At line: " + $_.InvocationInfo.ScriptLineNumber) "Red"
    # A voice-package failure (step 6) throws: its log is sent with the
    # install log.
    $extra = if ($VoicePipLog -and (Test-Path $VoicePipLog)) { $VoicePipLog } else { $null }
    Die "Something unexpected went wrong." $extra
} finally {
    try { Stop-InstallRun }
    finally {
        Undo-InstallUpdate
        if ($script:InstallHistoryStarted) {
            try { Complete-InstallHistory $script:InstallOutcome }
            catch { Log "Could not archive the install log. $($_.Exception.Message)" "Yellow" }
        }
        if ($installLock) { $installLock.Dispose() }
    }
}
