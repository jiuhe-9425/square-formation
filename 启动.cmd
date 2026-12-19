@echo off
rem =====================================================================
rem  Formation Planner - one-click launcher
rem  This file only starts the setup wizard; everything else happens there.
rem  Formation Planner - Chinese launcher (forces the Chinese interface).
rem  The file name is Chinese on purpose; keep this file content ASCII only,
rem  because cmd.exe reads .cmd files using the console code page (GBK on Chinese Windows).
rem
rem  TWO RULES FOR EDITORS (both enforced by scripts/tools/check-ps1.py):
rem    1) inside an "if ... (" block a bare ) closes the block and breaks
rem       the whole script - no message printed inside a block may contain
rem       a parenthesis. This really happened: the wizard never started.
rem    2) set "NAME=value" may not contain a quote in the value, cmd would
rem       strip the outer quotes and leave a stray quote character behind.
rem  TWO RULES FOR EDITORS (both enforced by scripts/tools/check-ps1.py):
rem    1) inside an "if ... (" block a bare ) closes the block and breaks
rem       the whole script - no message printed inside a block may contain
rem       a parenthesis. This really happened: the wizard never started.
rem    2) set "NAME=value" may not contain a quote in the value, cmd would
rem       strip the outer quotes and leave a stray quote character behind.
rem =====================================================================
setlocal
set "HERE=%~dp0"
set "PSEXE="

rem 1) PowerShell 7 (MSI build and Microsoft Store build both land here)
for %%I in (pwsh.exe) do if not defined PSEXE if exist "%%~$PATH:I" set "PSEXE=%%~$PATH:I"
if not defined PSEXE if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" set "PSEXE=%ProgramFiles%\PowerShell\7\pwsh.exe"
if not defined PSEXE if exist "%ProgramFiles%\PowerShell\7-preview\pwsh.exe" set "PSEXE=%ProgramFiles%\PowerShell\7-preview\pwsh.exe"

rem 2) Windows PowerShell 5.1 (shipped with Windows)
if not defined PSEXE if exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" set "PSEXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if not defined PSEXE (
  echo.
  echo [ERROR] No PowerShell was found on this computer.
  echo         This tool needs PowerShell 7, or the Windows PowerShell 5.1
  echo         that ships with Windows 10 and later.
  echo.
  if not defined CI pause
  exit /b 1
)

rem The wizard may sit one folder deeper (older zips shipped a nested folder).
set "BOOT=%HERE%launcher\Bootstrap.ps1"
if not exist "%BOOT%" if exist "%HERE%square-formation\launcher\Bootstrap.ps1" set "BOOT=%HERE%square-formation\launcher\Bootstrap.ps1"
if not exist "%BOOT%" (
  echo.
  echo [ERROR] launcher\Bootstrap.ps1 was not found next to this file.
  echo         Please unzip the whole package, not just some of its files.
  echo.
  if not defined CI pause
  exit /b 1
)

rem The wizard writes wizard-ok.flag once its window is up, and
rem wizard-err.flag if it crashes. Without this the window would just flash
rem and vanish and the user would never learn what went wrong.
set "OKFLAG=%HERE%wizard-ok.flag"
set "ERRFLAG=%HERE%wizard-err.flag"
del /q "%OKFLAG%" 2>nul
del /q "%ERRFLAG%" 2>nul

start "" "%PSEXE%" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%BOOT%" -Lang zh

set /a _WAIT=0
:WAIT_FOR_WIZARD
if exist "%ERRFLAG%" goto WIZARD_FAILED
if exist "%OKFLAG%" goto WIZARD_OK
set /a _WAIT+=1
if %_WAIT% GEQ 30 goto WIZARD_TIMEOUT
ping -n 2 127.0.0.1 >nul 2>&1
goto WAIT_FOR_WIZARD

:WIZARD_FAILED
echo.
echo [ERROR] The setup wizard could not start. Here is what it said:
echo.
if exist "%HERE%startup.log" type "%HERE%startup.log"
if exist "%ERRFLAG%" type "%ERRFLAG%"
echo.
echo         The full log is here: %HERE%startup.log
echo.
if not defined CI pause
exit /b 1

:WIZARD_TIMEOUT
echo.
echo [WARN] The setup wizard did not report back within 30 seconds.
echo        If no window appeared, your security software most likely blocked it.
echo        Start it by hand - copy this line into a PowerShell window:
echo            powershell -NoProfile -ExecutionPolicy Bypass -File "%BOOT%" -Lang zh
echo.
if not defined CI pause
exit /b 2

:WIZARD_OK
exit /b 0
