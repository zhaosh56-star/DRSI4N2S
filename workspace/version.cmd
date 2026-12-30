@echo off
setlocal DisableDelayedExpansion
call "%~dp0..\config\environment.cmd"
if errorlevel 1 exit /b 3
if not exist "%P90_GIT%" exit /b 3
"%P90_GIT%" -C "%~dp0." %*
exit /b %errorlevel%
