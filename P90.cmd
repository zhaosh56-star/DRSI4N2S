@echo off
setlocal DisableDelayedExpansion
call "%~dp0config\environment.cmd"
if errorlevel 1 exit /b 3
if /i "%~1"=="init" (
 echo Already provisioned. Do not reset this experiment. 1>&2
 exit /b 2
)
if not exist "%N2S_RSI_HOME%\journal.sqlite3" goto ensure
if exist "%P90_ROOT%\config\new-copy.json" if not exist "%P90_DATA%\instance.json" goto ensure
goto ready
:ensure
"%P90_PYTHON%" -B -P -X utf8 "%P90_ROOT%\config\bootstrap.py" --ensure
if errorlevel 1 exit /b 3
:ready
if /i "%~1"=="dashboard" goto monitor
if /i "%~1"=="snapshot" goto monitor
if /i "%~1"=="check" goto health
if /i "%~1"=="validate" goto validate
if "%~1"=="" goto status
"%P90_PYTHON%" -B -P -X utf8 -m n2s_rsi.paper --home "%N2S_RSI_HOME%" %*
exit /b %errorlevel%
:status
"%P90_PYTHON%" -B -P -X utf8 -m n2s_rsi.paper --home "%N2S_RSI_HOME%" status
exit /b %errorlevel%
:health
"%P90_PYTHON%" -B -P -X utf8 "%P90_ROOT%\config\verify.py"
exit /b %errorlevel%
:monitor
"%P90_PYTHON%" -B -P -u -X utf8 "%P90_ROOT%\monitor\main.py" %*
exit /b %errorlevel%
:validate
"%P90_PYTHON%" -B -P -X utf8 "%P90_ROOT%\config\independent.py"
exit /b %errorlevel%
