@echo off
for %%I in ("%~dp0..") do set "P90_ROOT=%%~fI"
set "P90_PYTHON=D:\gongzuo\.venv\Scripts\python.exe"
set "JUDGE_NODE=D:\auto-canvas-huyangc\.local\preview\runtime\node.exe"
set "JUDGE_PLAYWRIGHT_ROOT=D:\auto-canvas-huyangc"
set "JUDGE_CHROMIUM=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "P90_GIT=D:\gongzuo\.cache\git-setup\mingit\cmd\git.exe"
set "P90_ENGINE=%P90_ROOT%\runtime\engines\netlist2schematic"
set "P90_DATA=%P90_ROOT%\experiment"
set "N2S_RSI_HOME=%P90_DATA%\study"
set "PYTHONPATH=%P90_ENGINE%\tools;%P90_ENGINE%"
set "PYTHONNOUSERSITE=1"
set "PYTHONSAFEPATH=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "PYTHONHOME="
set "JUDGE_R21="
set "JUDGE_DIR="
set "N2S_V3_TOOLS="
set "N2S_RSI_GALLERY_INDEX="
set "N2S_RSI_GALLERY="
set "N2S_RSI_FACTS="
set "N2S_RSI_ROOT="
if not exist "%P90_PYTHON%" (
 echo Missing Python runtime. Check config\environment.cmd. 1>&2
 exit /b 3
)
if not exist "%P90_ENGINE%\tools\n2s_rsi\paper\__main__.py" exit /b 3
exit /b 0
