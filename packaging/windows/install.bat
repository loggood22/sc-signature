@echo off
rem One-time setup: creates .venv in the repository root and installs the libraries.
cd /d "%~dp0..\.."
py -3 -m venv .venv || goto :nopython
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt || goto :fail
echo.
echo Done. Start the program with start.bat
pause
exit /b 0
:nopython
echo Python 3 was not found. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
pause
exit /b 1
:fail
echo Installing the libraries failed - see the messages above.
pause
exit /b 1
