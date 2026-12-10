@echo off
REM Build lms-server.exe (run on the developer PC, inside the project folder).
REM Result: dist\lms-server\  -> copy this whole folder to the server PC.

echo [1/2] Building CSS...
tools\tailwindcss.exe -c frontend\tailwind\tailwind.config.js -i frontend\tailwind\input.css -o frontend\static\css\app.css --minify
if errorlevel 1 exit /b 1

echo [2/2] Building lms-server.exe...
.venv\Scripts\pyinstaller.exe --noconfirm --clean ^
  --name lms-server ^
  --onedir ^
  --specpath build ^
  --add-data "..\frontend\pages;frontend\pages" ^
  --add-data "..\frontend\static;frontend\static" ^
  --collect-submodules uvicorn ^
  run_server.py
if errorlevel 1 exit /b 1

echo.
echo Done: dist\lms-server\lms-server.exe
