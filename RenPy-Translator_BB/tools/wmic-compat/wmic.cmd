@echo off
setlocal
set "WMIC_SHIM_SCRIPT=%~dp0wmic.ps1"
if not exist "%WMIC_SHIM_SCRIPT%" (
    >&2 echo WMIC compatibility shim: wmic.ps1 was not found.
    endlocal & exit /b 2
)

set "WMIC_SHIM_PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%WMIC_SHIM_PS%" set "WMIC_SHIM_PS=powershell.exe"

"%WMIC_SHIM_PS%" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%WMIC_SHIM_SCRIPT%" %*
set "WMIC_SHIM_EXIT=%ERRORLEVEL%"
endlocal & exit /b %WMIC_SHIM_EXIT%
