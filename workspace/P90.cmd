@echo off
if /i "%~1"=="dashboard" goto owner
if /i "%~1"=="snapshot" goto owner
"%~dp0..\P90.cmd" %*
exit /b %errorlevel%
:owner
echo Researcher view is unavailable in the proposal workspace. 1>&2
exit /b 2
