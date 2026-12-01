@echo off
setlocal EnableExtensions DisableDelayedExpansion

rem The Amadeus help channel (one constant per script): the error message
rem below ends with this line + the exact folder to send.
set "DISCORD_URL=https://discord.gg/YxYkZPSVf3"

cd /d "%~dp0"
pushd ".."
set "INSTALL_DIR=%CD%"
popd
set "UPDATE_INSTALLER=%INSTALL_DIR%\downloads\updater\install_windows.ps1"
set "PENDING_UPDATE=%CD%\.runtime\pending_update.txt"
set "PENDING_UPDATE_ARGS=%CD%\.runtime\pending_update_args.txt"

call :recover_update
if errorlevel 1 goto :recovery_failed
call :find_python
if not defined AMADEUS_PY goto :missing_python

rem ---- WebUI fix (added by your helper) ------------------------------------
rem Windows is set to block PowerShell from running local scripts, which stops
rem the web interface (vite) from starting. These two lines fix it:
rem   1) tell npm to start vite with cmd.exe instead of PowerShell (instant fix)
rem   2) relax your user's PowerShell script policy as a backup
set "npm_config_script_shell=cmd.exe"
powershell -NoProfile -Command "Set-ExecutionPolicy -Scope CurrentUser RemoteSigned" >nul 2>&1

:launch
if exist "%CD%\scripts\runtime_repair.py" (
    "%AMADEUS_PY%" -I -S -B "%CD%\scripts\runtime_repair.py" launch "%CD%"
    if errorlevel 1 goto :runtime_repair_failed
)
"%AMADEUS_PY%" "%CD%\scripts\launcher.py" %*
set "EXIT_CODE=%errorlevel%"
if "%EXIT_CODE%"=="75" if exist "%UPDATE_INSTALLER%" goto :update

if not "%EXIT_CODE%"=="0" (
    echo.
    echo Amadeus launcher exited with an error.
    echo The details are in the logs folder: %CD%\logs
    echo Need help? Ask on our Discord: %DISCORD_URL% - and send the logs folder %CD%\logs.
    pause
)
exit /b %EXIT_CODE%

:update
set "UPDATE_TAG="
if exist "%PENDING_UPDATE%" set /p UPDATE_TAG=<"%PENDING_UPDATE%"
if defined UPDATE_TAG (
    echo Updating Amadeus to %UPDATE_TAG%...
) else (
    echo Updating Amadeus...
)
rem cmd reads this block before the installer can replace this batch file.
set "UPDATE_FAILED="
(
    if exist "%PENDING_UPDATE_ARGS%" (
        rem Read the entire record as data and keep its values out of cmd expansion.
        powershell -NoProfile -ExecutionPolicy RemoteSigned -Command "try { $record = [IO.File]::ReadAllText($env:PENDING_UPDATE_ARGS, [Text.UTF8Encoding]::new($false, $true)) } catch { $record = '' }; $options = @{ InstallDir = $env:INSTALL_DIR; Branch = 'main'; FromLauncher = $true }; if ($record -cmatch '\A([A-Za-z0-9_][A-Za-z0-9._/-]*)\t([^\p{Cc}\p{Cf}\p{Zl}\p{Zp}\x22\x27&|\x25!^<>`$;*?]*)\z') { $options.Branch = $Matches[1]; if ($Matches[2]) { $options.Source = $Matches[2] } }; $LASTEXITCODE = 1; & $env:UPDATE_INSTALLER @options; exit $LASTEXITCODE"
    ) else (
        rem The folder goes through the environment: a drive root (D:\) would end the quoted argument early.
        powershell -NoProfile -ExecutionPolicy RemoteSigned -Command "$LASTEXITCODE = 1; & $env:UPDATE_INSTALLER -InstallDir $env:INSTALL_DIR -Branch main -FromLauncher; exit $LASTEXITCODE"
    )
    if errorlevel 1 (
        set "UPDATE_FAILED=1"
    ) else if not errorlevel 0 (
        set "UPDATE_FAILED=1"
    )
    if exist "%PENDING_UPDATE%" del /q "%PENDING_UPDATE%"
    if exist "%PENDING_UPDATE_ARGS%" del /q "%PENDING_UPDATE_ARGS%"
    if exist "%UPDATE_INSTALLER%" del /q "%UPDATE_INSTALLER%"
    goto :resume_after_update
)

:resume_after_update
call :recover_update
if errorlevel 1 goto :recovery_failed
call :find_python
if not defined UPDATE_FAILED (
    echo Update finished. Starting Amadeus...
    if defined AMADEUS_PY goto :launch
    goto :missing_python
)
if defined AMADEUS_PY (
    echo The update did not finish. Trying to start Amadeus from this folder.
    goto :launch
)
echo The update did not finish. See "%INSTALL_DIR%\install_log.txt".
pause
exit /b 1

:recovery_failed
echo Could not recover the interrupted Amadeus update. See "%INSTALL_DIR%\install_log.txt".
exit /b 1

:runtime_repair_failed
echo Could not repair Amadeus's runtime paths. See "%INSTALL_DIR%\install_log.txt".
exit /b 1

:recover_update
if not exist "%INSTALL_DIR%\runtime\.update-transaction\" exit /b 0
set "RECOVERY_PYTHON=%INSTALL_DIR%\runtime\.update-python\python.exe"
if not exist "%RECOVERY_PYTHON%" exit /b 1
rem "%INSTALL_DIR%\." keeps a drive root (D:\) from ending the quoted argument early; Python drops the "\.".
"%RECOVERY_PYTHON%" -I -S -B "%INSTALL_DIR%\runtime\.update-recovery.py" recover "%INSTALL_DIR%\."
exit /b %errorlevel%

:missing_python
echo ERROR: Amadeus's Python (conda env "%AMADEUS_ENV%") could not be found.
echo Most often the install did not finish. Run the Amadeus installer again
echo (Update Amadeus.bat in this folder, or Install Amadeus.bat) - it continues
echo where it stopped.
echo If this message comes back, send your helper the file install_log.txt
echo from the folder that holds Amadeus-Project.
pause
exit /b 1

:find_python
rem ---- Amadeus Python -------------------------------------------------------
rem Locate Amadeus's Python (its conda environment) without hardcoding a
rem profile path. The launcher is run with THIS python directly instead of
rem `conda run -n amadeus python`: without the conda middleman, Ctrl+C is
rem handled cleanly by the launcher (no "CondaError: KeyboardInterrupt" and no
rem "Terminate batch job (Y/N)?" prompt on exit). GPT-SoVITS still starts
rem through `conda run -n GPTSoVITS` from inside the launcher, unchanged.
rem An install made with the installer's -EnvSuffix option has its own
rem environments (e.g. "amadeus-test"); the suffix is recorded here. Such an
rem install never falls back to the active conda env, which could belong to
rem another install on this PC.
set "ENV_SUFFIX="
if exist ".runtime\env_suffix.txt" set /p ENV_SUFFIX=<".runtime\env_suffix.txt"
set "AMADEUS_ENV=amadeus%ENV_SUFFIX%"
set "AMADEUS_PY="
rem 1) The runtime next to the project still works if the install was moved.
if exist "%INSTALL_DIR%\runtime\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%INSTALL_DIR%\runtime\envs\%AMADEUS_ENV%\python.exe"
rem 2) Where the installer (v4.13.3+) recorded it.
set "RECORDED_PY="
if not defined AMADEUS_PY if exist ".runtime\app_python.txt" set /p RECORDED_PY=<".runtime\app_python.txt"
if not defined AMADEUS_PY if defined RECORDED_PY if exist "%RECORDED_PY%" set "AMADEUS_PY=%RECORDED_PY%"
rem 3) Every place the installer accepts a Miniconda/Anaconda, plus the
rem    per-user folder conda uses when its own folder is not writable
rem    (an all-users install in C:\ProgramData - 2026-11-08 tester report).
if not defined AMADEUS_PY if exist "%USERPROFILE%\.amadeus-tools\miniconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%USERPROFILE%\.amadeus-tools\miniconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%USERPROFILE%\miniconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%USERPROFILE%\miniconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%USERPROFILE%\anaconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%USERPROFILE%\anaconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%LOCALAPPDATA%\miniconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%LOCALAPPDATA%\miniconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%LOCALAPPDATA%\anaconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%LOCALAPPDATA%\anaconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%LOCALAPPDATA%\Continuum\miniconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%LOCALAPPDATA%\Continuum\miniconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%ProgramData%\miniconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%ProgramData%\miniconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%ProgramData%\anaconda3\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%ProgramData%\anaconda3\envs\%AMADEUS_ENV%\python.exe"
if not defined AMADEUS_PY if exist "%USERPROFILE%\.conda\envs\%AMADEUS_ENV%\python.exe" set "AMADEUS_PY=%USERPROFILE%\.conda\envs\%AMADEUS_ENV%\python.exe"
if not defined ENV_SUFFIX if not defined AMADEUS_PY if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\python.exe" set "AMADEUS_PY=%CONDA_PREFIX%\python.exe"
exit /b
