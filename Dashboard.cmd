@echo off
setlocal DisableDelayedExpansion
call "%~dp0P90.cmd" dashboard %*
if errorlevel 1 (
 if "%~1"=="" pause
 exit /b 2
)
