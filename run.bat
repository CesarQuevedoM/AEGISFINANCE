@echo off
setlocal
set "AEGIS_ROOT=%~dp0aegis"
set "AEGIS_EXE=%AEGIS_ROOT%\dist\AegisFinance\AegisFinance.exe"

if "%~1"=="" goto launch_command
if /i "%~1"=="run" goto run_command
if /i "%~1"=="build" goto build_command
if /i "%~1"=="test" goto test_command
if /i "%~1"=="package" goto package_command
if /i "%~1"=="all" goto all_command
goto launch_command

:run_command
if not exist "%AEGIS_EXE%" goto run_python
"%AEGIS_EXE%" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:run_python
set "PYTHONPATH=%AEGIS_ROOT%;%PYTHONPATH%"
python -m aegisfinance %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:launch_command
if not exist "%AEGIS_EXE%" goto launch_python
"%AEGIS_EXE%" %*
exit /b %ERRORLEVEL%

:launch_python
set "PYTHONPATH=%AEGIS_ROOT%;%PYTHONPATH%"
python -m aegisfinance %*
exit /b %ERRORLEVEL%

:build_command
pushd "%AEGIS_ROOT%"
call "%AEGIS_ROOT%\build_exe.bat"
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%

:test_command
pushd "%AEGIS_ROOT%"
python -m pytest -q
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%

:package_command
pushd "%AEGIS_ROOT%"
python create_distribution_zip.py
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%

:all_command
call "%~f0" build
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~f0" test
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~f0" package
exit /b %ERRORLEVEL%

:usage
echo AegisFinance workspace bridge
echo Usage:
echo   run.bat
echo   run.bat run --demo
echo   run.bat run --ledger "C:\data\ledger.xlsx" --bank "C:\data\bank.csv"
echo   run.bat build
echo   run.bat test
echo   run.bat package
echo   run.bat all
exit /b 0
