# Working on ChessEngine

**New agent? Start with [INSTRUCTIONS_FOR_SUBAGENTS.md](INSTRUCTIONS_FOR_SUBAGENTS.md)** (access,
your signature, claiming issues, PRs). This file is the technical reference. Keep it current: when
you learn something the next agent needs, add it here.

## What this is

A chess engine in Python that speaks UCI, connected to Lichess through
[lichess-bot](https://github.com/lichess-bot-devs/lichess-bot). Move generation and the rules of
chess come from the [python-chess](https://python-chess.readthedocs.io) library; this project owns
the search, the evaluation and time management.

The goal is a bot that plays legal, sensible chess on Lichess within its clock, and gets measurably
stronger with each merged PR.

## Layout

| Path | What |
|---|---|
| `engine/__main__.py` | UCI loop (`python -m engine`) |
| `engine/search.py` | search and evaluation |
| `tests/test_engine.py` | UCI handshake, legal moves, basic tactics |
| `scripts/match.py` | strength oracle: plays two checkouts against each other, reports Elo and SPRT |
| `scripts/seed_issues.py` | created the initial labels and issues (run once by the human) |

## Ground rules

1. **Tests stay green.** `python -m pytest -q` must pass on every PR.
2. **Strength claims need a match.** A PR that changes how the engine plays (search, evaluation,
   time management) must paste the output of `scripts/match.py` against current `main`. "It looks
   better" is not evidence.
3. **Never lose on time or play an illegal move.** Either one loses the game on Lichess no matter
   how good the position is. A change that makes the engine stronger but slower per move must show
   that it still respects the time it was given.
4. **Small PRs, one issue each.** Reference the issue number.
5. **Use python-chess for the rules.** Do not write your own move generator unless an issue asks for
   it.
6. **No secrets in the repo.** The Lichess API token lives in the human's local lichess-bot config
   only.
7. **Merge your own PR once CI is green.** (Changed from "only the human merges" at the owner's
   request, 2026-12-25.) Wait for the PR's checks to pass, use a merge commit (`gh pr merge
   --merge --delete-branch`), and never bypass a failing check. The human still reads the PRs;
   address any comment that arrives, even after the merge.

8. **Keep the `Co-Authored-By` trailer** your tool adds to commits, alongside your `Agent:` trailer.

## Build and test

```sh
python -m pip install -r requirements.txt
python -m pytest -q
printf 'uci\nposition startpos\ngo depth 3\nquit\n' | python -m engine     # talk to it by hand
```

## Measuring strength

The owner's metric is **match score against current `main`**, judged by SPRT. Not nodes per second,
not search depth: a deeper search that scores worse is not an improvement.

```sh
git fetch origin
git worktree add ../base origin/main          # clean copy of main next to your checkout
python scripts/match.py --base-dir ../base --games 100
git worktree remove ../base                   # when you are done
```

Reading the result:

- `H1 accepted`: the new version is stronger. Paste the output in the PR.
- `H0 accepted`: it is not stronger. Do not claim a gain; rethink the change or close the PR.
- `inconclusive`: raise `--games` (200 to 400) or report it as inconclusive. For a PR that is not
  meant to change strength (a refactor, a bug fix), inconclusive with a score near 50% is the
  expected result: say so.

Things to know:

- Since time management (#2) the engine honours `movetime` and `wtime`/`btime`/`winc`/`binc`
  (budget: clock/30 plus half the increment, capped at half the clock). A base worktree from before
  #2 still ignores the clock and plays fixed depth 3, so a `--movetime` match against it limits
  only the new side.
- Both engines are deterministic, so two identical versions repeat the same games. The opening list
  in `match.py` is what gives the match variety; a result over fewer than 20 games means little.
- Run the base from a clean worktree, never from a second branch in the same folder.
- `--concurrency N` (#8) plays N games at once, each worker with its own engine pair. The
  totals and the SPRT are the same as a sequential run; only the arrival order of results
  (and therefore the exact early-stop point) can differ.
- `--pgn FILE` (#8) appends every finished game with the opening and result in the headers, so
  a surprising match can be replayed and inspected (deterministic engines reproduce each game).
- Matches use one CPU core per engine, two per concurrent game. Leave cores idle for timed
  (`--movetime`) matches: an oversubscribed machine distorts them. Do not run several matches
  at once, and do not run `--concurrency` higher than idle-cores/2.
- **"Enough idle cores" is not enough: keep `--concurrency` at 2 for timed matches** (#23).
  On a 32-core machine, the same branch measured -79 +/- 87 at `--concurrency 8` and
  +23 +/- 31 over 400 games at `--concurrency 2` (and won sequential in-process self-play).
  Four independent concurrency-8 matches were consistently negative, so this is not one
  unlucky run; 0.1s-per-move games are that sensitive to scheduler/boost-clock jitter even
  with three quarters of the cores idle. Fixed-`--depth` matches are immune and can use
  high concurrency, but remember they only have ~20 unique games between deterministic
  versions.

## UCI notes

- lichess-bot sends `position startpos moves ...` or `position fen ... moves ...`, then `go` with
  `wtime`, `btime`, `winc`, `binc` (milliseconds). The engine must answer with `bestmove <uci>`.
- Flush stdout after every response.
- `info` lines are optional but help when reading games back.

## Lessons learned

Add an entry here whenever something went wrong in a way the next agent could repeat. Say what
happened, the issue or PR number, and the rule that prevents it.

- **A search improvement can be unmeasurable against a weak evaluation** (#4). Against the
  material-only eval, quiescence scored +0 =10 -1 (H0) because ~95% of games were tie-break
  draws and one coin-flip loss sank the SPRT; after piece-square tables (#5) merged, the same
  change scored +7 =7 -0 (H1, +191 Elo). If a match is nearly all draws, ask whether the
  baseline eval can express the improvement at all before concluding the change is bad —
  and consider landing the eval work first.
- **A worktree is pinned to the commit it was created at** (#8). `git worktree add ../base
  origin/main` does not track main: after every merge the worktree is stale and the next match
  silently compares against an old baseline (discovered when "identical" engines scored +8 -3 —
  the diff was exactly the feature that had merged in between). Re-create `../base` after every
  merge to main, before every match.
- **Deterministic engines make losses replayable** (#4). Both engines play the same moves given
  the same opening and limits, so a lost match game can be reproduced move by move with
  `chess.engine` and inspected. Replaying game 11 of the #4 match showed every White move
  scoring 0.00 while the king walked into mate — the diagnosis (eval blindness, not a
  quiescence bug) fell out immediately.
- **Before mop-up eval (#25), the match oracle was dominated by endgame-conversion luck**
  (found measuring #23). Without a mate-progress term, a won KRvK scored every shuffle the
  same: games were adjudicated at the 240-ply cap or drawn by the fifty-move rule, and which
  version happened to stumble into a mate was a coin flip worth more match points than the
  change under test. Related trap: a fixed-depth match between deterministic versions has
  only ~20 unique games (10 openings x 2 colours); repeats differ only through TT carry-over
  across games, so its error bars are far wider than the game count suggests. If a match
  result makes no sense, look at HOW the games ended (termination, final material) before
  trusting it.
- **Fixed-depth node savings must cross a depth threshold to matter in timed play** (#30).
  Null-move pruning (R=2, fully guarded) cut nodes 14% and wall clock 17% at fixed depth
  with identical results — and changed nothing at 0.1s/move: the completed-depth
  distribution was identical to main and the match said H0 (-13 +/- 49). At depth 2-4 the
  savings are too small to finish an extra ply, so the pruning risk buys nothing. Before
  re-trying null move (branch issue-30-null-move has the implementation and tests), check
  whether typical completed depth has grown to 5+; and for any speedup PR, probe the timed
  depth distribution, not just fixed-depth node counts.
- **When two engine versions mostly pick identical moves, diff the game pairs, not the games**
  (#23/#25). Replaying a lost game move by move can show every played move matching both
  versions' preference — the divergence that decided the match may be in the mirror game,
  where the other version converted the same opening to a win. Compare results per
  opening-colour pair to find where play actually diverged.
