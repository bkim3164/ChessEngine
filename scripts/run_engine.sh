#!/bin/sh
# Launcher for lichess-bot: starts the UCI engine from the repo root so `python -m engine` resolves.
cd "$(dirname "$0")/.." || exit 1
exec python -m engine
