@echo off
REM ===========================================================
REM  RC Design Suite - Build Script (Windows)
REM  Builds a single-file RCDesignSuite.exe using PyInstaller.
REM ===========================================================

echo Installing PyInstaller (if not already installed)...
pip install pyinstaller

echo.
echo Building RCDesignSuite.exe ...
pyinstaller --onefile --windowed --name RCDesignSuite main.py

echo.
echo Done! Your executable is at: dist\RCDesignSuite.exe
echo You can copy that single .exe file anywhere and run it directly.
pause
