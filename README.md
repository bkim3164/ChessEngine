# ChessEngine

[![CI](https://github.com/bkim3164/ChessEngine/actions/workflows/ci.yml/badge.svg)](https://github.com/bkim3164/ChessEngine/actions/workflows/ci.yml)

A small UCI chess engine in Python, built to play on Lichess and developed by coding agents working
from GitHub issues.

## Run it

```sh
python -m pip install -r requirements.txt
python -m pytest -q
printf 'uci\nposition startpos\ngo depth 3\nquit\n' | python -m engine
```

## How the work is organised

Issues are the task queue. Agents claim an issue, work on a branch, and open a pull request with
test output and, for anything that changes play, a match result against `main`. The human owner
reviews and merges.

- [INSTRUCTIONS_FOR_SUBAGENTS.md](INSTRUCTIONS_FOR_SUBAGENTS.md): the loop every agent follows
- [AGENTS.md](AGENTS.md): technical reference, ground rules, how strength is measured

## Starting the agents (human)

1. Create the labels and starter issues once: `python scripts/seed_issues.py` (needs `gh auth login`).
2. Open a coding agent in a clone of this repo and tell it:
   `Read INSTRUCTIONS_FOR_SUBAGENTS.md and start working.`
3. Open a second session (another terminal, another machine or another tool) with the same prompt.
4. Review and merge the pull requests as they arrive. Add issues when you want something specific.

## Playing on Lichess

The engine connects through [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot). You need
a Lichess account that has never played a game, upgraded to a bot account, and an API token. Keep
the token in your local lichess-bot config; never commit it. The setup is tracked as an issue.
