@echo off
title LectureLens
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\activate.bat" (
    echo Create the Python environment first. See README.md.
    exit /b 1
)
call ".venv\Scripts\activate.bat" || exit /b 1
if not exist ".env" copy /y ".env.example" ".env" >nul
if not exist ".env" exit /b 1
for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
    for %%K in (HF_HUB_DISABLE_XET HF_HUB_DOWNLOAD_TIMEOUT HF_HUB_DISABLE_SYMLINKS_WARNING) do (
        if "%%A"=="%%K" set "%%K=%%B"
    )
)
echo.
echo LectureLens environment is ready.
echo.
cmd /k
