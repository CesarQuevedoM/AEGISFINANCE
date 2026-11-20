@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 --version >nul 2>nul
    if not errorlevel 1 (
        set "PYTHON=py -3.12"
    ) else (
        set "PYTHON=python"
    )
) else (
    set "PYTHON=python"
)

%PYTHON% -c "import importlib.util,sys; modules=('numpy','pandas','openpyxl','matplotlib','reportlab','customtkinter','PyInstaller'); sys.exit(0 if all(importlib.util.find_spec(m) for m in modules) else 1)"
if errorlevel 1 (
    echo Installing AegisFinance build requirements...
    %PYTHON% -m pip install -r requirements-build.txt
    if errorlevel 1 (
        echo Dependency installation failed.
        exit /b 1
    )
)

%PYTHON% build_desktop.py
exit /b %ERRORLEVEL%
