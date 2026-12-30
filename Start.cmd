@echo off
setlocal DisableDelayedExpansion
call "%~dp0config\environment.cmd"
if errorlevel 1 goto fail
"%P90_PYTHON%" -B -P -u -X utf8 "%P90_ROOT%\config\bootstrap.py" %*
if errorlevel 1 goto fail
exit /b 0
:fail
if "%~1"=="" pause
exit /b 2
