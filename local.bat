@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m config.windows_start %*
) else (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python.exe -m config.windows_start %*
    ) else (
        py.exe -3 -m config.windows_start %*
    )
)
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
