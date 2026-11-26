#!/usr/bin/env bash
# Demarre VoiceConnector (Linux / macOS : moteurs simules uniquement, Voicemeeter est propre a Windows).
#   ./lancer.sh            -> --demo
#   ./lancer.sh --demo --ui console
set -e
cd "$(dirname "$0")/voiceconnector"
[ -d .venv ] || python3 -m venv .venv
if [ ! -f .venv/installe.txt ]; then
  grep -vi pyinstaller requirements.txt > .venv/requirements-run.txt
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r .venv/requirements-run.txt
  echo ok > .venv/installe.txt
fi
if [ $# -eq 0 ]; then set -- --demo; fi
exec .venv/bin/python main.py "$@"
