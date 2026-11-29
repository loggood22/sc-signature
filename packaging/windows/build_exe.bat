@echo off
rem Builds the client (one folder, PyInstaller) and the installer (Inno Setup 6) - see docs/INSTALLER.md.
rem Everything goes to the build folder given here (default D:\SCSignature-build), nothing to C:.
cd /d "%~dp0..\.."
set WORK=%1
if "%WORK%"=="" set WORK=D:\SCSignature-build
start "" /belownormal /wait /b powershell -NoProfile -ExecutionPolicy Bypass -File packaging\windows\build.ps1 -Work "%WORK%"
