#!/usr/bin/env python3
"""Play a match between two checkouts of the engine and report whether the new one is stronger.

This is the project's strength oracle: every PR that changes how the engine plays must paste
this script's output.

Typical use, from your feature branch:

    git worktree add ../base origin/main          # a clean copy of main next to your checkout
    python scripts/match.py --base-dir ../base --games 100

Each opening is played twice with colours swapped. The script stops early once the SPRT
(sequential probability ratio test) reaches a verdict:

    H1 accepted  -> the new version is stronger (by about --elo1 or more). Good to merge.
    H0 accepted  -> the new version is not stronger. Do not claim a strength gain.
    inconclusive -> ran out of games; raise --games or report it as inconclusive.

`--concurrency N` plays N games at once (each worker keeps its own pair of engine processes);
mind that a busy machine distorts timed (`--movetime`) results. `--pgn FILE` appends every
finished game so it can be replayed or inspected.
"""
import argparse
import math
import sys
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import chess
import chess.engine
import chess.pgn

# Short, varied openings (SAN) so the games are not all the same.
OPENINGS = [
    "e4 e5 Nf3 Nc6 Bb5",
    "e4 c5 Nf3 d6 d4",
    "d4 d5 c4 e6 Nc3",
    "d4 Nf6 c4 g6 Nc3",
    "e4 e6 d4 d5 Nc3",
    "e4 c6 d4 d5 Nc3",
    "c4 e5 Nc3 Nf6 Nf3",
    "Nf3 d5 g3 Nf6 Bg2",
    "e4 e5 Nf3 Nf6 Nxe5",
    "d4 d5 Nf3 Nf6 Bf4",
]
MAX_PLIES = 240  # adjudicate very long games as draws


def expected_score(elo):
    return 1.0 / (1.0 + 10 ** (-elo / 400.0))


def sprt_llr(wins, draws, losses, elo0, elo1):
    """Log-likelihood ratio (normal approximation) for H1: elo=elo1 against H0: elo=elo0."""
    n = wins + draws + losses
    if n == 0:
        return 0.0
    mean = (wins + 0.5 * draws) / n
    var = (wins * (1 - mean) ** 2 + draws * (0.5 - mean) ** 2 + losses * (0 - mean) ** 2) / n
    if var <= 0:
        return 0.0
    s0, s1 = expected_score(elo0), expected_score(elo1)
    return n * (s1 - s0) * (2 * mean - s0 - s1) / (2 * var)


def elo_estimate(wins, draws, losses):
    n = wins + draws + losses
    mean = (wins + 0.5 * draws) / n
    if mean <= 0 or mean >= 1:
        return (math.inf if mean >= 1 else -math.inf), math.inf
    if draws == n:
        return 0.0, 0.0
    var = (wins * (1 - mean) ** 2 + draws * (0.5 - mean) ** 2 + losses * mean ** 2) / n
    elo = -400 * math.log10(1 / mean - 1)
    stderr = math.sqrt(var / n)
    lo, hi = max(mean - 1.96 * stderr, 1e-6), min(mean + 1.96 * stderr, 1 - 1e-6)
    margin = (-400 * math.log10(1 / hi - 1) - -400 * math.log10(1 / lo - 1)) / 2
    return elo, margin


def play_game(white, black, opening, limit):
    """Returns (result string, final board) so the game can be written out as PGN."""
    board = chess.Board()
    for san in opening.split():
        board.push_san(san)
    while board.outcome(claim_draw=True) is None and board.ply() < MAX_PLIES:
        engine = white if board.turn == chess.WHITE else black
        result = engine.play(board, limit)
        if result.move is None or result.move not in board.legal_moves:
            # An illegal or missing move loses the game for the side that made it.
            return ("0-1" if board.turn == chess.WHITE else "1-0"), board
        board.push(result.move)
    outcome = board.outcome(claim_draw=True)
    return (outcome.result() if outcome else "1/2-1/2"), board


class EnginePool:
    """One pair of engine processes per worker thread, reused across its games."""

    def __init__(self, cmd, new_dir, base_dir):
        self.cmd, self.new_dir, self.base_dir = cmd, new_dir, base_dir
        self._local = threading.local()
        self._all = []
        self._lock = threading.Lock()

    def pair(self):
        if not hasattr(self._local, "pair"):
            new = chess.engine.SimpleEngine.popen_uci(self.cmd, cwd=self.new_dir)
            base = chess.engine.SimpleEngine.popen_uci(self.cmd, cwd=self.base_dir)
            with self._lock:
                self._all.extend([new, base])
            self._local.pair = (new, base)
        return self._local.pair

    def quit_all(self):
        for engine in self._all:
            try:
                engine.quit()
            except chess.engine.EngineError:
                engine.close()


def write_pgn(handle, board, game_index, opening, result, new_is_white):
    game = chess.pgn.Game.from_board(board)
    game.headers["Event"] = "ChessEngine match (new vs base)"
    game.headers["Round"] = str(game_index + 1)
    game.headers["White"] = "new" if new_is_white else "base"
    game.headers["Black"] = "base" if new_is_white else "new"
    game.headers["Result"] = result
    game.headers["Opening"] = opening
    print(game, file=handle, flush=True)
    print(file=handle)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new-dir", default=".", help="checkout of the version under test (default: .)")
    ap.add_argument("--base-dir", required=True, help="checkout of the baseline, e.g. a worktree of main")
    ap.add_argument("--games", type=int, default=100, help="maximum number of games (default 100)")
    ap.add_argument("--movetime", type=float, default=0.1, help="seconds per move (default 0.1)")
    ap.add_argument("--depth", type=int, help="fixed search depth instead of --movetime")
    ap.add_argument("--elo0", type=float, default=0.0, help="SPRT H0 (default 0)")
    ap.add_argument("--elo1", type=float, default=50.0, help="SPRT H1 (default 50)")
    ap.add_argument("--concurrency", type=int, default=1,
                    help="games to play at once (default 1); timed results need idle cores")
    ap.add_argument("--pgn", help="append every finished game to this PGN file")
    args = ap.parse_args()

    limit = chess.engine.Limit(depth=args.depth) if args.depth else chess.engine.Limit(time=args.movetime)
    cmd = [sys.executable, "-m", "engine"]
    pool = EnginePool(cmd, args.new_dir, args.base_dir)
    upper, lower = math.log(0.95 / 0.05), math.log(0.05 / 0.95)  # alpha = beta = 0.05

    def run_game(game_index):
        new, base = pool.pair()
        opening = OPENINGS[(game_index // 2) % len(OPENINGS)]
        new_is_white = game_index % 2 == 0
        white, black = (new, base) if new_is_white else (base, new)
        result, board = play_game(white, black, opening, limit)
        return game_index, opening, new_is_white, result, board

    wins = draws = losses = 0
    verdict = "inconclusive"
    pgn_handle = open(args.pgn, "a", encoding="utf-8") if args.pgn else None
    try:
        with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as executor:
            pending = {executor.submit(run_game, i) for i in range(args.games)}
            try:
                while pending:
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    for future in done:
                        game_index, opening, new_is_white, result, board = future.result()
                        if pgn_handle:
                            write_pgn(pgn_handle, board, game_index, opening, result, new_is_white)
                        if result == "1/2-1/2":
                            draws += 1
                        elif (result == "1-0") == new_is_white:
                            wins += 1
                        else:
                            losses += 1
                        llr = sprt_llr(wins, draws, losses, args.elo0, args.elo1)
                        played = wins + draws + losses
                        print(f"game {played:3d}: {result:7s} new as "
                              f"{'white' if new_is_white else 'black'}  "
                              f"+{wins} ={draws} -{losses}  LLR {llr:+.2f} [{lower:.2f}, {upper:.2f}]",
                              flush=True)
                        if llr >= upper:
                            verdict = "H1 accepted (new is stronger)"
                        elif llr <= lower:
                            verdict = "H0 accepted (new is not stronger)"
                        if verdict != "inconclusive":
                            break
                    if verdict != "inconclusive":
                        break
            finally:
                for future in pending:
                    future.cancel()
    finally:
        pool.quit_all()
        if pgn_handle:
            pgn_handle.close()

    n = wins + draws + losses
    elo, margin = elo_estimate(wins, draws, losses)
    print()
    print(f"Result for new vs base: +{wins} ={draws} -{losses} over {n} games")
    print(f"Elo difference: {elo:+.0f} +/- {margin:.0f} (95%)")
    print(f"SPRT [{args.elo0:g}, {args.elo1:g}]: {verdict}")


if __name__ == "__main__":
    main()
