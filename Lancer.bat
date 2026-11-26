@echo off
setlocal
rem VoiceConnector (interface Pulse) : installation au premier lancement, puis demarrage.
rem   Lancer.bat           : vrais moteurs (Voicemeeter / REAPER)
rem   Lancer.bat --demo    : moteurs simules, rien a installer cote audio
rem   Lancer.bat --ui console : la console d'origine
cd /d "%~dp0voiceconnector"

where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 ou plus recent est necessaire : https://www.python.org/downloads/ ^(cocher "Add python.exe to PATH"^)
  pause & exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Premiere installation : environnement Python + dependances ^(quelques minutes^)...
  %PY% -m venv .venv || (echo Impossible de creer l'environnement. & pause & exit /b 1)
)
if not exist ".venv\installe.txt" (
  findstr /v /i "pyinstaller" requirements.txt > ".venv\requirements-run.txt"
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r ".venv\requirements-run.txt" || (echo L'installation des dependances a echoue. & pause & exit /b 1)
  echo ok> ".venv\installe.txt"
)

".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
  echo.
  echo VoiceConnector s'est arrete avec une erreur. Essaie : Lancer.bat --ui console   ou   Lancer.bat --demo
  pause
)
