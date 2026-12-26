@echo off
rem Launcher for lichess-bot: starts the UCI engine from the repo root so `python -m engine` resolves.
cd /d "%~dp0.."
python -m engine
