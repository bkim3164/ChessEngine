#!/usr/bin/env python3
"""Create the initial labels and issues (run once from a clone of the repo; needs `gh auth login`)."""
import json
import subprocess
import sys

LABELS = {
    "ready": ("0e8a16", "Can be picked up"),
    "in progress": ("fbca04", "Claimed by an agent (see issue comments)"),
    "needs human": ("d93f0b", "Needs the human owner: a decision, an account or a token"),
    "good first issue": ("7057ff", "Small and well scoped"),
    "area:search": ("1d76db", "Search and time management"),
    "area:eval": ("1d76db", "Evaluation"),
    "area:infra": ("1d76db", "Tests, CI, tooling"),
    "area:lichess": ("1d76db", "Lichess and UCI integration"),
    "priority:high": ("b60205", ""),
    "priority:medium": ("e99695", ""),
    "priority:low": ("f9d0c4", ""),
}

MATCH = ("`git worktree add ../base origin/main && python scripts/match.py --base-dir ../base --games 100` "
         "(see AGENTS.md, Measuring strength). Paste the output in the PR.")


def body(goal, context, criteria, verify):
    crit = "\n".join(f"- [ ] {c}" for c in criteria)
    return f"## Goal\n{goal}\n\n## Context\n{context}\n\n## Acceptance criteria\n{crit}\n\n## How to verify\n{verify}\n"


ISSUES = [
  ("CI: run the tests on every pull request", ["ready", "area:infra", "priority:high", "good first issue"], body(
    "Every PR gets an automatic test run so review can rely on it.",
    "Tests are `python -m pytest -q`; dependencies are in `requirements.txt`.",
    ["Workflow in `.github/workflows/ci.yml` runs on pull_request and on push to main",
     "Installs requirements and runs pytest on ubuntu-latest", "A failing test fails the check",
     "README gets a status badge"],
    "Open the PR; the check must run and pass on it.")),

  ("Time management: honour wtime/btime/movetime and never lose on time", ["ready", "area:search", "priority:high"], body(
    "The engine uses the clock it is given instead of a fixed depth, and never exceeds it.",
    "`engine/__main__.py` only reads `go depth N`. lichess-bot sends `wtime btime winc binc` in milliseconds, "
    "and `scripts/match.py` sends `movetime`. This needs iterative deepening (search depth 1, 2, 3, ... and keep "
    "the best move of the last completed depth) with a deadline checked inside the search.",
    ["`go movetime N` returns a move within N ms plus a small margin, tested",
     "`go wtime/btime/winc/binc` spends a sensible fraction of the remaining time, tested",
     "`go depth N` still works", "`info depth ... score cp ...` is printed per completed depth",
     "Match at `--movetime 0.1` against main at `--depth 3` is reported in the PR"],
    "pytest, plus " + MATCH)),

  ("Move ordering: captures first (MVV-LVA)", ["ready", "area:search", "priority:high", "good first issue"], body(
    "Alpha-beta searches good moves first so it prunes more and reaches the same depth faster.",
    "`engine/search.py` searches moves in generation order. Order captures by most valuable victim, least valuable "
    "attacker, then promotions, then the rest.",
    ["Same best moves as before on the tactics tests", "Node count for `go depth 4` from the start position drops; "
     "before/after numbers in the PR", "Tests added for the ordering function"],
    "pytest; compare the `nodes` value of the `info` line before and after.")),

  ("Quiescence search", ["ready", "area:search", "priority:high"], body(
    "The engine stops blundering pieces at the search horizon.",
    "At depth 0 the search returns the static evaluation even in the middle of a capture sequence. Add a "
    "quiescence search that keeps searching captures until the position is quiet.",
    ["Quiescence search with stand-pat and alpha-beta", "A test position where the fixed-depth search hangs a piece "
     "and the new search does not", "SPRT against main: H1 accepted"],
    "pytest, plus " + MATCH)),

  ("Evaluation: piece-square tables", ["ready", "area:eval", "priority:medium", "good first issue"], body(
    "The engine develops pieces and controls the centre instead of shuffling.",
    "`evaluate()` counts material only, so most quiet moves score the same and games end in early repetition draws. "
    "Add piece-square tables (the simplified evaluation function on the Chess Programming Wiki is a fine start).",
    ["Tables for all six piece types, mirrored for Black", "Evaluation stays symmetric: a test checks that a "
     "position and its colour-flipped mirror score the same", "SPRT against main: H1 accepted"],
    "pytest, plus " + MATCH)),

  ("Treat repetition and the fifty-move rule as draws inside the search", ["ready", "area:search", "priority:medium"], body(
    "The engine avoids repeating when it is ahead and seeks repetition when it is behind.",
    "The search does not know about threefold repetition or the fifty-move rule, so it walks into draws from winning "
    "positions. python-chess has `is_repetition` and `is_fifty_moves`; mind their cost inside the search.",
    ["Repetition and fifty-move positions score as a draw in the search",
     "A test: a winning position where the old search repeats and the new one does not",
     "Match result against main reported (H1 accepted, or inconclusive with the reason)"],
    "pytest, plus " + MATCH)),

  ("Transposition table", ["ready", "area:search", "priority:medium"], body(
    "Positions reached by different move orders are searched once.",
    "Do this after iterative deepening exists (time management issue), since the table also supplies the best move "
    "from the previous depth for move ordering. python-chess offers a Zobrist hash in `chess.polyglot.zobrist_hash`; "
    "measure its cost.",
    ["Table with depth, score, bound type and best move", "Mate scores are stored correctly relative to ply",
     "Bounded memory use", "SPRT against main at a fixed movetime: H1 accepted"],
    "pytest, plus " + MATCH)),

  ("Match script: run games in parallel and save PGNs", ["ready", "area:infra", "priority:medium"], body(
    "Strength tests finish faster and their games can be inspected.",
    "`scripts/match.py` plays one game at a time and discards the moves.",
    ["`--concurrency N` plays N games at once (default 1) with the same result accounting",
     "`--pgn FILE` writes every game with result and opening", "AGENTS.md updated, including the warning about "
     "timed matches on a busy machine"],
    "Run a 20-game match with and without `--concurrency 2`; totals must be consistent and the PGN must load in "
    "python-chess.")),

  ("Larger tactics regression suite", ["ready", "area:infra", "priority:low", "good first issue"], body(
    "A broader set of must-find positions guards against search regressions.",
    "`tests/test_engine.py` has a handful of positions. Add 20 to 30 more (mates in 1 to 3, simple forks and pins) "
    "that the current engine solves, each verified by hand or with python-chess.",
    ["Positions live in a data file under `tests/data/` with FEN, expected move(s) and a comment",
     "Positions with several winning moves accept all of them", "Suite runs in under 30 seconds"],
    "python -m pytest -q")),

  ("Connect the engine to Lichess with lichess-bot", ["needs human", "area:lichess", "priority:medium"], body(
    "The engine plays rated or casual games on Lichess as a bot account.",
    "Needs the human: a Lichess account that has never played a game, upgraded to a bot account, and an API token. "
    "An agent can prepare everything else: a `docs/lichess.md` walkthrough based on the lichess-bot README, an "
    "example config with the token left blank, and a launcher script for `python -m engine`. Do this after time "
    "management is merged, or the bot will lose on time.",
    ["`docs/lichess.md` with exact steps", "Example lichess-bot config pointing at this engine, no token in it",
     "`.gitignore` covers the real config", "The human confirms one completed game on Lichess"],
    "The human follows docs/lichess.md and plays one game against the bot.")),
]


def run(args, check=True):
    return subprocess.run(["gh"] + args, check=check, capture_output=True, text=True)


def main():
    for name, (color, desc) in LABELS.items():
        run(["label", "create", name, "--color", color, "--description", desc, "--force"])
        print("label:", name)
    existing = json.loads(run(["issue", "list", "--state", "all", "--json", "title", "-L", "500"]).stdout or "[]")
    titles = {i["title"] for i in existing}
    for title, labels, text in ISSUES:
        if title in titles:
            print("exists:", title)
            continue
        args = ["issue", "create", "--title", title, "--body", text]
        for label in labels:
            args += ["--label", label]
        print("created:", run(args).stdout.strip())


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"gh failed: {e.stderr}")
